"""登录与多密码库选择页（支持日常主密码解锁、一次性恢复码兜底登入、新建库、导入库）。"""

from __future__ import annotations

from typing import Callable, Optional

import flet as ft

from pm_core import (
    KeyfileMismatchError,
    KeyfileRequiredError,
    Vault,
    WrongPasswordError,
    crypto,
)
from ..state import APP_TITLE, AppState
from ..theme import (
    MONO_FONT,
    card,
    focus_control,
    is_narrow,
    pill,
    responsive_width,
    wrap_checkbox,
)
from .dialogs import close_dlg, open_import_dialog, show_dlg


class LoginScreen:
    def __init__(
        self,
        state: AppState,
        *,
        on_unlocked: Callable[[], None],
        on_need_v1_upgrade: Callable[[], None],
        on_need_recovery_reset: Callable[[], None],
        on_vault_created: Callable[[str, str], None],
    ) -> None:
        self.state = state
        self.on_unlocked = on_unlocked
        self.on_need_v1_upgrade = on_need_v1_upgrade
        self.on_need_recovery_reset = on_need_recovery_reset
        self.on_vault_created = on_vault_created
        self._recovery_mode = False
        self._card_holder: Optional[ft.Container] = None
        self._root = ft.Container(expand=True)

    def build(self) -> ft.Control:
        self._render()
        return self._root

    def on_resize(self) -> None:
        if self._card_holder is not None:
            self._card_holder.width = responsive_width(self.state.page, 450, margin=32)
            if self.state.page:
                self.state.page.update()

    def _error_banner(self, pal) -> tuple[ft.Container, ft.Text]:
        txt = ft.Text("", size=12, color=pal.danger, expand=True)
        box = ft.Container(
            visible=False,
            padding=ft.Padding.symmetric(horizontal=12, vertical=10),
            border_radius=10,
            bgcolor=pal.danger_soft,
            border=ft.Border.all(1, pal.danger),
            content=ft.Row(
                [ft.Icon(ft.Icons.ERROR_OUTLINE, size=16, color=pal.danger), txt],
                spacing=8,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
        )
        return box, txt

    def _render(self) -> None:
        pal = self.state.palette()
        narrow = is_narrow(self.state.page)
        self.state.registry.reload()
        vaults = self.state.registry.list_vaults()
        selected_id = self.state.ensure_selected_vault_id()
        current_info = next((v for v in vaults if v["id"] == selected_id), None)

        header = ft.Column(
            [
                ft.Container(
                    content=ft.Icon(ft.Icons.SHIELD_OUTLINED, size=32, color="#FFFFFF"),
                    width=58,
                    height=58,
                    border_radius=16,
                    bgcolor=pal.primary,
                    alignment=ft.Alignment(0, 0),
                    shadow=ft.BoxShadow(
                        spread_radius=0,
                        blur_radius=14,
                        color=pal.shadow,
                        offset=ft.Offset(0, 4),
                    ),
                ),
                ft.Text(APP_TITLE, size=24, weight=ft.FontWeight.BOLD, color=pal.text),
                ft.Text("离线加密密码库 · 零云端依赖 · 双端同步", size=13, color=pal.text_muted, text_align=ft.TextAlign.CENTER),
            ],
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            spacing=6,
        )

        if not vaults:
            main_card = self._build_create_first_card(narrow=narrow)
        else:
            main_card = self._build_unlock_card(vaults, current_info, narrow=narrow)

        self._card_holder = ft.Container(
            width=responsive_width(self.state.page, 450, margin=32),
            content=main_card,
        )

        self._root.content = ft.SafeArea(
            expand=True,
            content=ft.Container(
                expand=True,
                alignment=ft.Alignment(0, 0),
                padding=ft.Padding.symmetric(horizontal=16, vertical=20),
                content=ft.Column(
                    [
                        header,
                        ft.Container(height=10),
                        self._card_holder,
                        ft.Container(height=16),
                    ],
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    alignment=ft.MainAxisAlignment.CENTER,
                    scroll=ft.ScrollMode.AUTO,
                    spacing=8,
                ),
            ),
        )
        if self.state.page:
            self.state.page.update()

    # ------------------------------------------------------------ 首次创建向导
    def _build_create_first_card(self, *, narrow: bool) -> ft.Control:
        pal = self.state.palette()
        name_tf = ft.TextField(label="密码库名称", value="我的密码库", dense=True)
        pw_tf = ft.TextField(label="设置主密码", password=True, can_reveal_password=True, autofocus=True, dense=True)
        cfm_tf = ft.TextField(label="确认主密码", password=True, can_reveal_password=True, dense=True)
        st_bar = ft.ProgressBar(value=0.0, color=pal.border, bgcolor=pal.surface_alt, height=4, visible=False)
        st_txt = ft.Text("", size=12, color=pal.text_muted, visible=False)
        use_kf, use_kf_row = wrap_checkbox("启用本机密钥文件（推荐：好记短密码也能抗离线穷举）", value=True, pal=pal)
        err_box, err_txt = self._error_banner(pal)

        def _on_pw_change(_e) -> None:
            val = pw_tf.value or ""
            if not val:
                st_bar.visible = False
                st_txt.visible = False
            else:
                st = crypto.password_strength(val)
                colors = [pal.danger, pal.danger, pal.warning, pal.success, pal.success]
                st_bar.visible = True
                st_txt.visible = True
                st_bar.value = max(0.12, (st["score"] + 1) / 5.0)
                st_bar.color = colors[st["score"]]
                st_txt.value = f"主密码强度：{st['label']}（约 {st['entropy']} bit）"
                st_txt.color = colors[st["score"]]
            if self.state.page:
                self.state.page.update()

        pw_tf.on_change = _on_pw_change

        def _show_err(msg: str) -> None:
            err_txt.value = msg
            err_box.visible = bool(msg)
            if self.state.page:
                self.state.page.update()

        def _create(_e=None) -> None:
            pw1, pw2 = pw_tf.value or "", cfm_tf.value or ""
            if pw1 != pw2:
                _show_err("两次输入的主密码不一致")
                return
            pw_err = crypto.validate_master_password(pw1, has_keyfile=bool(use_kf.value))
            if pw_err:
                _show_err(pw_err)
                return
            try:
                rec, vault, kf_path = self.state.registry.create_vault(
                    name_tf.value or "我的密码库",
                    pw1,
                    device=self.state.device_name,
                    use_keyfile=bool(use_kf.value),
                )
                self.state.select_vault_id(rec.id)
                self.state.vault = vault
                self.state.active_keyfile_bytes = self.state.load_keyfile_for_current()
                kf_note = f"本机密钥已隔离保存（指纹 {vault.header.keyfile_id}）：{kf_path}" if kf_path else ""
                self.on_vault_created(vault.last_recovery_key or "", kf_note)
            except Exception as exc:
                _show_err(str(exc))

        name_tf.on_submit = lambda _e: focus_control(self.state.page, pw_tf)
        pw_tf.on_submit = lambda _e: focus_control(self.state.page, cfm_tf)
        cfm_tf.on_submit = _create

        return card(
            ft.Column(
                [
                    ft.Text("创建你的第一个密码库", size=18, weight=ft.FontWeight.W_600, color=pal.text),
                    name_tf,
                    pw_tf,
                    st_bar,
                    st_txt,
                    cfm_tf,
                    use_kf_row,
                    err_box,
                    ft.FilledButton(
                        "创建并生成一次性恢复码",
                        icon=ft.Icons.ADD_MODERATOR,
                        on_click=_create,
                        height=48,
                    ),
                    ft.Row(
                        [
                            ft.TextButton(
                                "导入已有密码库 / 同步文件",
                                icon=ft.Icons.DOWNLOAD,
                                on_click=lambda _e: open_import_dialog(
                                    self.state, allow_merge_current=False, on_done=lambda _k: self._render()
                                ),
                            )
                        ],
                        alignment=ft.MainAxisAlignment.CENTER,
                    ),
                ],
                spacing=12,
                horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
            ),
            pal,
            padding=18 if narrow else 24,
            elevated=True,
        )

    # ------------------------------------------------------------ 多库选择 + 解锁卡片
    def _build_unlock_card(self, vaults: list[dict], current: Optional[dict], *, narrow: bool) -> ft.Control:
        pal = self.state.palette()
        assert current is not None

        def _on_vault_change(e) -> None:
            if e.control.value:
                self.state.select_vault_id(e.control.value)
                self._recovery_mode = False
                self._render()

        dd = ft.Dropdown(
            label="当前密码库",
            value=current["id"],
            options=[
                ft.dropdown.Option(
                    v["id"],
                    f"{v['name']}" + (" [旧版 v1]" if v["is_v1"] else "") + (" · 本机密钥" if v["keyfile_required"] else ""),
                )
                for v in vaults
            ],
            on_select=_on_vault_change,
            dense=True,
            expand=True,
        )

        badges: list[ft.Control] = []
        if current["is_v1"]:
            badges.append(pill("旧版 v1 · 解锁后自动升级", pal.warning, pal.warning_soft))
        else:
            badges.append(pill(f"v{current['version']} · 修订 #{current['revision']}", pal.text_muted, pal.surface_alt))
        if current["keyfile_required"]:
            if current["keyfile_exists"]:
                badges.append(pill(f"本机密钥就绪 ({current['keyfile_id']})", pal.success, pal.success_soft, icon=ft.Icons.CHECK_CIRCLE_OUTLINE))
            else:
                badges.append(pill(f"缺少本机密钥 ({current['keyfile_id']})", pal.danger, pal.danger_soft, icon=ft.Icons.WARNING_AMBER_ROUNDED))

        err_box, err_txt = self._error_banner(pal)

        def _show_err(msg: str) -> None:
            err_txt.value = msg
            err_box.visible = bool(msg)
            if self.state.page:
                self.state.page.update()

        kf_missing = bool(not self._recovery_mode and current["keyfile_required"] and not current["keyfile_exists"])
        kf_input = ft.TextField(
            label=f"导入本机密钥（编号 {current['keyfile_id']}）：粘贴 PMKEY1:... 或文件路径",
            dense=True,
            visible=kf_missing,
            text_style=ft.TextStyle(font_family=MONO_FONT),
        )

        if not self._recovery_mode:
            secret_tf = ft.TextField(
                label="主密码",
                password=True,
                can_reveal_password=True,
                autofocus=not kf_missing,
                dense=True,
            )
            btn_text = "解锁密码库"
            btn_icon = ft.Icons.LOCK_OPEN
            switch_text = "忘记主密码？使用一次性恢复码登入"
        else:
            secret_tf = ft.TextField(
                label="一次性恢复码",
                hint_text="XXXX-XXXX-XXXX-XXXX-XXXX-XXXX",
                autofocus=True,
                dense=True,
                text_style=ft.TextStyle(font_family=MONO_FONT),
            )
            btn_text = "验证恢复码并重设主密码"
            btn_icon = ft.Icons.KEY
            switch_text = "返回常规主密码登录"

        def _unlock(_e=None) -> None:
            wait = self.state.throttle.cooldown_remaining()
            if wait > 0:
                _show_err(f"尝试次数过多，请等待 {int(wait) + 1} 秒后再试")
                return

            val = (secret_tf.value or "").strip() if self._recovery_mode else (secret_tf.value or "")
            if not val:
                _show_err("请输入一次性恢复码" if self._recovery_mode else "请输入主密码")
                return

            if self._recovery_mode:
                try:
                    vault = Vault.unlock_with_recovery_key(current["path"], val)
                except Exception as exc:
                    self.state.throttle.register_failure()
                    _show_err(str(exc))
                    return
                self.state.throttle.register_success()
                self.state.vault = vault
                self.state.active_keyfile_bytes = None
                self.state.touch_activity()
                self.on_need_recovery_reset()
                return

            # 常规主密码解锁（如启用本机密钥则加载）
            kf_bytes: Optional[bytes] = None
            if current["keyfile_required"]:
                try:
                    if current["keyfile_exists"]:
                        _, kf_bytes = crypto.load_keyfile(current["keyfile_path"])
                    else:
                        raw_in = (kf_input.value or "").strip().strip('"')
                        if not raw_in:
                            raise KeyfileRequiredError(current["keyfile_id"])
                        if raw_in.startswith("PMKEY1:"):
                            _, kf_bytes = crypto.decode_keyfile_qr(raw_in)
                        else:
                            _, kf_bytes = crypto.load_keyfile(raw_in)
                        if crypto.keyfile_fingerprint(kf_bytes) != current["keyfile_id"]:
                            raise KeyfileMismatchError(current["keyfile_id"], crypto.keyfile_fingerprint(kf_bytes))
                        self.state.registry.save_keyfile_for_vault(current["id"], kf_bytes)
                except Exception as exc:
                    _show_err(str(exc))
                    return

            try:
                vault = Vault.unlock(current["path"], val, keyfile_bytes=kf_bytes)
            except WrongPasswordError as exc:
                w = self.state.throttle.register_failure()
                _show_err(f"{exc}" + (f"（已触发退避，请 {int(w)} 秒后重试）" if w > 0 else ""))
                return
            except Exception as exc:
                _show_err(str(exc))
                return

            self.state.throttle.register_success()
            self.state.vault = vault
            self.state.active_keyfile_bytes = kf_bytes
            self.state.touch_activity()
            if vault.migrated_from_v1:
                self.state.active_master_password_hint = val
                self.on_need_v1_upgrade()
            else:
                self.on_unlocked()

        kf_input.on_submit = lambda _e: focus_control(self.state.page, secret_tf)
        secret_tf.on_submit = _unlock

        def _toggle_mode(_e) -> None:
            self._recovery_mode = not self._recovery_mode
            self._render()

        def _open_new_vault_dlg(_e) -> None:
            self._open_create_vault_dialog()

        def _open_import(_e) -> None:
            open_import_dialog(self.state, allow_merge_current=False, on_done=lambda _k: self._render())

        # 窄屏将新建/导入按钮放到独立行，避免挤压密码库下拉框
        if narrow:
            vault_picker_block: list[ft.Control] = [
                ft.Row([dd]),
                ft.Row(badges, wrap=True, spacing=6, run_spacing=6),
            ]
            footer_actions: ft.Control = ft.Row(
                [
                    ft.OutlinedButton("新建库", icon=ft.Icons.ADD, on_click=_open_new_vault_dlg, expand=True, height=42),
                    ft.OutlinedButton("导入库 / 同步", icon=ft.Icons.DOWNLOAD, on_click=_open_import, expand=True, height=42),
                ],
                spacing=10,
            )
        else:
            vault_picker_block = [
                ft.Row(
                    [
                        dd,
                        ft.IconButton(ft.Icons.ADD, tooltip="新建密码库", on_click=_open_new_vault_dlg),
                        ft.IconButton(ft.Icons.DOWNLOAD, tooltip="导入密码库 / 双通道同步", on_click=_open_import),
                    ],
                    spacing=4,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),
                ft.Row(badges, wrap=True, spacing=6, run_spacing=6),
            ]
            footer_actions = ft.Container(height=0)

        controls: list[ft.Control] = list(vault_picker_block)
        if self._recovery_mode:
            controls.append(
                ft.Container(
                    padding=ft.Padding.symmetric(horizontal=12, vertical=8),
                    border_radius=8,
                    bgcolor=pal.warning_soft,
                    border=ft.Border.all(1, pal.warning),
                    content=ft.Text(
                        "使用一次性恢复码登入后，系统将强制要求重设主密码并签发新恢复码。",
                        size=12,
                        color=pal.text,
                    ),
                )
            )
        if kf_missing:
            controls.append(kf_input)
        controls.extend(
            [
                secret_tf,
                err_box,
                ft.FilledButton(btn_text, icon=btn_icon, on_click=_unlock, height=48),
                ft.Row(
                    [ft.TextButton(switch_text, on_click=_toggle_mode)],
                    alignment=ft.MainAxisAlignment.CENTER,
                ),
            ]
        )
        if narrow:
            controls.extend([ft.Divider(height=6, color=pal.border), footer_actions])

        return card(
            ft.Column(
                controls,
                spacing=12,
                horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
            ),
            pal,
            padding=18 if narrow else 24,
            elevated=True,
        )

    def _open_create_vault_dialog(self) -> None:
        page = self.state.page
        if page is None:
            return
        pal = self.state.palette()
        name_tf = ft.TextField(label="新密码库名称", hint_text="如：工作库、个人日常库", autofocus=True, dense=True)
        pw_tf = ft.TextField(label="主密码", password=True, can_reveal_password=True, dense=True)
        cfm_tf = ft.TextField(label="确认主密码", password=True, can_reveal_password=True, dense=True)
        use_kf, use_kf_row = wrap_checkbox("启用本机密钥文件防离线穷举（推荐）", value=True, pal=pal)
        err = ft.Text("", size=12, color=pal.danger)

        def _submit(_e=None) -> None:
            if (pw_tf.value or "") != (cfm_tf.value or ""):
                err.value = "两次输入的主密码不一致"
                page.update()
                return
            pw_err = crypto.validate_master_password(pw_tf.value or "", has_keyfile=bool(use_kf.value))
            if pw_err:
                err.value = pw_err
                page.update()
                return
            try:
                rec, vault, kf_path = self.state.registry.create_vault(
                    name_tf.value or "新密码库",
                    pw_tf.value or "",
                    device=self.state.device_name,
                    use_keyfile=bool(use_kf.value),
                )
                close_dlg(page, dlg)
                self.state.select_vault_id(rec.id)
                self.state.vault = vault
                self.state.active_keyfile_bytes = self.state.load_keyfile_for_current()
                kf_note = f"本机密钥已隔离保存（指纹 {vault.header.keyfile_id}）：{kf_path}" if kf_path else ""
                self.on_vault_created(vault.last_recovery_key or "", kf_note)
            except Exception as exc:
                err.value = str(exc)
                page.update()

        name_tf.on_submit = lambda _e: focus_control(page, pw_tf)
        pw_tf.on_submit = lambda _e: focus_control(page, cfm_tf)
        cfm_tf.on_submit = _submit

        dlg = ft.AlertDialog(
            modal=True,
            title=ft.Text("新建独立密码库", weight=ft.FontWeight.W_600),
            content=ft.Container(
                width=responsive_width(page, 400, margin=56),
                content=ft.Column(
                    [name_tf, pw_tf, cfm_tf, use_kf_row, err],
                    spacing=10,
                    tight=True,
                    scroll=ft.ScrollMode.AUTO,
                    horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
                ),
            ),
            actions=[
                ft.TextButton("取消", on_click=lambda _e: close_dlg(page, dlg)),
                ft.FilledButton("创建", on_click=_submit, height=42),
            ],
        )
        show_dlg(page, dlg)
