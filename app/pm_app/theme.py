"""现代极简主题色板、响应式三断点与通用 UI 构件。"""

from __future__ import annotations

import inspect
import os
from dataclasses import dataclass
from typing import Callable, Optional, Tuple

import flet as ft

BREAKPOINT_WIDE = 960
BREAKPOINT_MEDIUM = 600

IS_WINDOWS_DESKTOP = os.name == "nt" and not os.environ.get("FLET_APP_STORAGE_DATA")


def _pick_windows_font(candidates: list[tuple[str, str]], fallback: str) -> str:
    """按优先级检测本机已安装的现代字体，避免退回生硬旧字体。"""
    if not IS_WINDOWS_DESKTOP:
        return fallback
    font_dirs = [
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "Windows", "Fonts"),
        os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"),
    ]
    for family, filename in candidates:
        for d in font_dirs:
            if d and os.path.exists(os.path.join(d, filename)):
                return family
    return fallback


UI_FONT_WINDOWS = _pick_windows_font(
    [
        ("Noto Sans SC", "NotoSansSC-VF.ttf"),
        ("DengXian", "Deng.ttf"),
        ("Microsoft YaHei", "msyh.ttc"),
    ],
    "Microsoft YaHei",
)
MONO_FONT = (
    _pick_windows_font(
        [
            ("Cascadia Mono", "CascadiaMono.ttf"),
            ("Consolas", "consola.ttf"),
        ],
        "Consolas",
    )
    if IS_WINDOWS_DESKTOP
    else "monospace"
)


@dataclass(frozen=True)
class Palette:
    bg: str
    surface: str
    surface_alt: str
    border: str
    text: str
    text_muted: str
    text_faint: str
    primary: str
    primary_soft: str
    danger: str
    danger_soft: str
    warning: str
    warning_soft: str
    success: str
    success_soft: str
    selected_bg: str
    hover_bg: str = "#F1F5F9"
    input_bg: str = "#FFFFFF"
    shadow: str = "#1F0F172A"


LIGHT = Palette(
    bg="#F6F8FB",
    surface="#FFFFFF",
    surface_alt="#F8FAFC",
    border="#E6ECF2",
    text="#0F172A",
    text_muted="#475569",
    text_faint="#94A3B8",
    primary="#2563EB",
    primary_soft="#EFF6FF",
    danger="#DC2626",
    danger_soft="#FEF2F2",
    warning="#D97706",
    warning_soft="#FFFBEB",
    success="#059669",
    success_soft="#ECFDF5",
    selected_bg="#EBF3FF",
    hover_bg="#F1F5F9",
    input_bg="#FFFFFF",
    shadow="#220F172A",
)

DARK = Palette(
    bg="#0B1120",
    surface="#111827",
    surface_alt="#1E293B",
    border="#243044",
    text="#F1F5F9",
    text_muted="#94A3B8",
    text_faint="#64748B",
    primary="#3B82F6",
    primary_soft="#172554",
    danger="#F87171",
    danger_soft="#450A0A",
    warning="#FBBF24",
    warning_soft="#451A03",
    success="#34D399",
    success_soft="#064E3B",
    selected_bg="#1B2E4B",
    hover_bg="#1E293B",
    input_bg="#0F172A",
    shadow="#66000000",
)

_AVATAR_PAIRS_LIGHT = [
    ("#FFFFFF", "#1E293B"),
    ("#FFFFFF", "#DC2626"),
    ("#FFFFFF", "#EA580C"),
    ("#FFFFFF", "#2563EB"),
    ("#FFFFFF", "#059669"),
    ("#FFFFFF", "#7C3AED"),
    ("#FFFFFF", "#0284C7"),
    ("#FFFFFF", "#4F46E5"),
]

_AVATAR_PAIRS_DARK = [
    ("#FFFFFF", "#334155"),
    ("#FFFFFF", "#DC2626"),
    ("#FFFFFF", "#EA580C"),
    ("#FFFFFF", "#2563EB"),
    ("#FFFFFF", "#059669"),
    ("#FFFFFF", "#7C3AED"),
    ("#FFFFFF", "#0284C7"),
    ("#FFFFFF", "#4F46E5"),
]


def get_palette(page: Optional[ft.Page], mode: str = "system") -> Palette:
    if mode == "dark":
        return DARK
    if mode == "light":
        return LIGHT
    if page is not None:
        pb = getattr(page, "platform_brightness", None)
        if pb == ft.Brightness.DARK:
            return DARK
    return LIGHT


def layout_mode(width: Optional[float]) -> str:
    """返回 'wide' (三栏桌面/平板横屏) | 'medium' (双栏平板竖屏) | 'narrow' (单栏手机)。"""
    w = float(width or 1080)
    if w >= BREAKPOINT_WIDE:
        return "wide"
    if w >= BREAKPOINT_MEDIUM:
        return "medium"
    return "narrow"


def page_width(page: Optional[ft.Page], default: float = 1080.0) -> float:
    w = getattr(page, "width", None) if page is not None else None
    try:
        val = float(w) if w else default
        return val if val > 0 else default
    except Exception:
        return default


def page_height(page: Optional[ft.Page], default: float = 720.0) -> float:
    h = getattr(page, "height", None) if page is not None else None
    try:
        val = float(h) if h else default
        return val if val > 0 else default
    except Exception:
        return default


def is_narrow(page: Optional[ft.Page]) -> bool:
    return layout_mode(page_width(page)) == "narrow"


def responsive_width(page: Optional[ft.Page], max_width: float, *, margin: float = 32.0, min_width: float = 260.0) -> float:
    avail = max(min_width, page_width(page) - margin)
    return min(max_width, avail)


def dialog_max_height(page: Optional[ft.Page], *, ratio: float = 0.66, max_height: float = 560.0) -> float:
    avail = max(240.0, page_height(page) * ratio)
    return min(max_height, avail)


def avatar_colors(name: str, pal: Palette) -> Tuple[str, str]:
    """根据条目名称返回稳定的 (前景色, 背景色)，提升列表扫描效率。"""
    key = (name or "?").strip().lower()
    idx = sum(ord(ch) for ch in key) % len(_AVATAR_PAIRS_LIGHT)
    pairs = _AVATAR_PAIRS_DARK if pal == DARK else _AVATAR_PAIRS_LIGHT
    return pairs[idx]


def avatar_initials(name: str) -> str:
    """生成 1Password 风格徽章文字：中文取首字，纯英文取首字母缩写或前两字母（如 GitHub -> GH, Cloudflare 控制台 -> CL）。"""
    s = (name or "?").strip()
    if not s:
        return "?"
    first = s[0]
    if ord(first) > 127:
        return first
    parts = [p for p in s.replace("-", " ").replace("_", " ").split() if p]
    if (
        len(parts) >= 2
        and parts[0][0].isascii()
        and parts[0][0].isalnum()
        and parts[1][0].isascii()
        and parts[1][0].isalnum()
    ):
        return (parts[0][0] + parts[1][0]).upper()
    # CamelCase in first ASCII word like GitHub -> GH
    w0 = parts[0] if parts else s
    uppers = [ch for ch in w0 if ch.isascii() and ch.isupper()]
    if len(uppers) >= 2:
        return (uppers[0] + uppers[1]).upper()
    ascii_chars = "".join(ch for ch in w0 if ch.isascii() and ch.isalnum())
    return (ascii_chars[:2] or s[:2]).upper()


def focus_control(page: Optional[ft.Page], ctrl: ft.Control) -> None:
    """跨 Flet 1.0.4 同步/异步安全聚焦输入框，兼容无事件循环测试环境。"""
    if page is None or not hasattr(ctrl, "focus"):
        return
    try:
        fn = ctrl.focus
        if inspect.iscoroutinefunction(fn):
            if hasattr(page, "run_task"):
                page.run_task(fn)
            return
        res = fn()
        if inspect.iscoroutine(res):
            if hasattr(page, "run_task"):
                async def _await_res(coro=res) -> None:
                    await coro
                page.run_task(_await_res)
            else:
                res.close()
    except Exception:
        pass


def open_url(page: Optional[ft.Page], url: str, fallback: Optional[Callable[[], None]] = None) -> None:
    """安全打开外部链接，兼容 Flet 1.0.4 与 DummyPage。"""
    if page is None:
        return
    try:
        launcher = getattr(ft, "UrlLauncher", None)
        if launcher is not None and hasattr(page, "run_task"):
            async def _go() -> None:
                await launcher().launch_url(url)
            page.run_task(_go)
            return
        fn = getattr(page, "launch_url", None)
        if fn is not None:
            if inspect.iscoroutinefunction(fn):
                if hasattr(page, "run_task"):
                    page.run_task(fn, url)
                    return
            else:
                fn(url)
                return
    except Exception:
        pass
    if fallback is not None:
        fallback()


def card(
    content: ft.Control,
    pal: Palette,
    *,
    padding: int | ft.Padding = 16,
    radius: int = 12,
    bgcolor: Optional[str] = None,
    border_color: Optional[str] = None,
    elevated: bool = False,
) -> ft.Container:
    return ft.Container(
        content=content,
        padding=padding,
        border_radius=radius,
        bgcolor=bgcolor or pal.surface,
        border=ft.Border.all(1, border_color or pal.border),
        shadow=(
            ft.BoxShadow(
                spread_radius=0,
                blur_radius=16,
                color=pal.shadow,
                offset=ft.Offset(0, 4),
            )
            if elevated
            else None
        ),
    )


def pill(text: str, color: str, bgcolor: str, size: int = 11, icon: Optional[str] = None) -> ft.Container:
    if icon:
        inner: ft.Control = ft.Row(
            [
                ft.Icon(icon, size=size + 2, color=color),
                ft.Text(text, size=size, color=color, weight=ft.FontWeight.W_600),
            ],
            spacing=4,
            tight=True,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        )
    else:
        inner = ft.Text(text, size=size, color=color, weight=ft.FontWeight.W_600)
    return ft.Container(
        content=inner,
        padding=ft.Padding.symmetric(horizontal=9, vertical=3),
        border_radius=999,
        bgcolor=bgcolor,
    )


def section_title(
    text: str,
    pal: Palette,
    icon: Optional[str] = None,
    trailing: Optional[ft.Control] = None,
) -> ft.Row:
    left: list[ft.Control] = [ft.Icon(icon, size=16, color=pal.primary)] if icon else []
    left.append(ft.Text(text, size=13, weight=ft.FontWeight.W_600, color=pal.text_muted, expand=True))
    controls: list[ft.Control] = [ft.Row(left, spacing=6, expand=True, vertical_alignment=ft.CrossAxisAlignment.CENTER)]
    if trailing is not None:
        controls.append(trailing)
    return ft.Row(
        controls,
        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
    )


def wrap_checkbox(
    label: str,
    *,
    value: bool = False,
    on_change=None,
    disabled: bool = False,
    pal: Optional[Palette] = None,
):
    """支持长文本自动换行且触控友好的复选框。返回 (checkbox, row_control)。"""
    cb = ft.Checkbox(value=value, on_change=on_change, disabled=disabled)

    def _tap(e) -> None:
        if cb.disabled:
            return
        cb.value = not bool(cb.value)
        if on_change is not None:
            on_change(e)
        if cb.page:
            cb.page.update()

    text_color = None
    if pal is not None:
        text_color = pal.text_faint if disabled else pal.text

    row = ft.Container(
        padding=ft.Padding.symmetric(vertical=2),
        content=ft.Row(
            [
                cb,
                ft.Container(
                    content=ft.Text(label, size=13, color=text_color),
                    expand=True,
                    padding=ft.Padding.symmetric(vertical=6),
                    on_click=_tap,
                ),
            ],
            spacing=4,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        ),
    )
    return cb, row
