"""PMVault 双端统一主入口（Windows 桌面 + Android 手机/平板）。"""

from __future__ import annotations

import asyncio
from typing import Callable, Optional

import flet as ft

from .screens.login import LoginScreen
from .screens.onboarding import MandatoryResetScreen, RecoveryDisplayScreen, V1UpgradeScreen
from .screens.vault_view import VaultScreen
from .state import APP_TITLE, AppState
from .theme import DARK, IS_WINDOWS_DESKTOP, LIGHT, UI_FONT_WINDOWS


def main(page: ft.Page) -> None:
    state = AppState()
    state.page = page

    page.title = APP_TITLE
    page.padding = 0
    page.spacing = 0

    # Windows 桌面端采用现代清晰无衬线字体；移动端沿用系统默认无衬线字体
    if IS_WINDOWS_DESKTOP:
        try:
            page.theme = ft.Theme(font_family=UI_FONT_WINDOWS, color_scheme_seed=LIGHT.primary)
            page.dark_theme = ft.Theme(font_family=UI_FONT_WINDOWS, color_scheme_seed=DARK.primary)
        except Exception:
            page.theme = ft.Theme(font_family=UI_FONT_WINDOWS)
            page.dark_theme = ft.Theme(font_family=UI_FONT_WINDOWS)
        try:
            page.window.width = 1200
            page.window.height = 760
            page.window.min_width = 360
            page.window.min_height = 540
        except Exception:
            pass
    else:
        try:
            page.theme = ft.Theme(color_scheme_seed=LIGHT.primary)
            page.dark_theme = ft.Theme(color_scheme_seed=DARK.primary)
        except Exception:
            pass

    state.apply_theme()

    vault_screen: Optional[VaultScreen] = None
    active_resize_cb: Optional[Callable[[], None]] = None
    running = True

    def _set_view(ctrl: ft.Control, on_resize: Optional[Callable[[], None]] = None) -> None:
        nonlocal active_resize_cb
        active_resize_cb = on_resize
        page.controls.clear()
        page.add(ctrl)
        page.update()

    def _show_login() -> None:
        nonlocal vault_screen
        vault_screen = None
        state.lock()
        state.apply_theme()
        screen = LoginScreen(
            state,
            on_unlocked=_show_vault,
            on_need_v1_upgrade=_show_v1_upgrade,
            on_need_recovery_reset=_show_mandatory_reset,
            on_vault_created=lambda rk, kf_note: _show_recovery_display(
                title="密码库已创建，请保存一次性恢复码",
                subtitle="这是您忘记主密码或丢失本机密钥时的唯一兜底凭证。",
                recovery_key=rk,
                keyfile_note=kf_note,
            ),
        )
        _set_view(screen.build(), on_resize=screen.on_resize)

    def _show_recovery_display(title: str, subtitle: str, recovery_key: str, keyfile_note: str = "") -> None:
        nonlocal vault_screen
        vault_screen = None
        screen = RecoveryDisplayScreen(
            state,
            title=title,
            subtitle=subtitle,
            recovery_key=recovery_key,
            keyfile_note=keyfile_note,
            on_continue=_show_vault,
        )
        _set_view(screen.build())

    def _show_v1_upgrade() -> None:
        nonlocal vault_screen
        vault_screen = None
        screen = V1UpgradeScreen(
            state,
            on_upgraded=lambda new_rk, kf_note: _show_recovery_display(
                title="旧版密码库已升级为新版",
                subtitle="原文件已自动保留 .v1.bak 备份，旧恢复码已失效。请妥善保存以下全新一次性恢复码：",
                recovery_key=new_rk,
                keyfile_note=kf_note,
            ),
            on_cancel=_show_login,
        )
        _set_view(screen.build())

    def _show_mandatory_reset() -> None:
        nonlocal vault_screen
        vault_screen = None
        screen = MandatoryResetScreen(
            state,
            on_reset_done=lambda new_rk, kf_note: _show_recovery_display(
                title="主密码已重设，请保存新的一次性恢复码",
                subtitle="您刚才使用的旧恢复码已彻底作废。请立即保存下面全新生成的一次性恢复码：",
                recovery_key=new_rk,
                keyfile_note=kf_note,
            ),
            on_cancel=_show_login,
        )
        _set_view(screen.build())

    def _show_vault() -> None:
        nonlocal vault_screen
        state.apply_theme()
        vault_screen = VaultScreen(
            state,
            on_lock=_show_login,
            on_show_new_recovery=lambda title, rk: _show_recovery_display(
                title=title,
                subtitle="旧恢复码已立即失效，请妥善保存以下全新一次性恢复码。",
                recovery_key=rk,
            ),
            on_theme_changed=lambda: _show_vault(),
        )
        _set_view(vault_screen.build(), on_resize=vault_screen._render_layout)

    # 响应式窗口尺寸变化
    def _on_resize(_e) -> None:
        if active_resize_cb is not None:
            active_resize_cb()

    page.on_resize = _on_resize

    # 桌面快捷键 + Esc/返回键导航
    def _on_keyboard(e: ft.KeyboardEvent) -> None:
        if vault_screen is None:
            return
        state.touch_activity()
        key = (e.key or "").lower()
        ctrl = bool(getattr(e, "ctrl", False) or getattr(e, "meta", False))
        if ctrl and key == "f":
            vault_screen.focus_search()
        elif ctrl and key == "n":
            vault_screen.open_new_entry()
        elif ctrl and key == "s":
            vault_screen.save_if_editing()
        elif ctrl and key == "e":
            vault_screen.edit_selected()
        elif ctrl and key == "g":
            vault_screen.open_generator()
        elif ctrl and key == "l":
            _show_login()
        elif key in ("escape", "go back"):
            vault_screen.handle_escape()

    page.on_keyboard_event = _on_keyboard

    # 后台轻量心跳：每秒刷新 2FA 动态码倒计时 & 检测无操作自动锁定
    async def _ticker() -> None:
        while running:
            await asyncio.sleep(1.0)
            if state.vault is not None:
                if state.is_idle_expired():
                    _show_login()
                    state.toast("长时间无操作，已自动锁定密码库")
                elif vault_screen is not None:
                    vault_screen.tick_totp()

    def _on_disconnect(_e) -> None:
        nonlocal running
        running = False

    page.on_disconnect = _on_disconnect
    _show_login()
    try:
        page.run_task(_ticker)
    except Exception:
        pass
