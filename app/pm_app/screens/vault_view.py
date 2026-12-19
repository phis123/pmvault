"""响应式三断点主界面：
- 宽屏（>= 960px，Windows 桌面 / 平板横屏）：左分类与快捷工具栏 + 中实时搜索与快捷复制列表 + 右详情/编辑
- 中屏（600–959px，平板竖屏 / 桌面小窗）：左条目列表 + 右详情/编辑，分类与工具收进侧边抽屉
- 窄屏（< 600px，Android 手机竖屏）：双行清爽顶栏 + 右下角单手 FAB + 持久化 Stack 栈式导航（返回列表不丢搜索、筛选与滚动位置）
"""

from __future__ import annotations

from typing import Callable, Dict, List, Optional

import flet as ft

from pm_core import Credential, sorting
from ..state import AppState
from ..theme import (
    Palette,
    avatar_colors,
    avatar_initials,
    focus_control,
    layout_mode,
    pill,
    responsive_width,
)
from .detail_view import DetailView
from .dialogs import (
    close_dlg,
    open_confirm_dialog,
    open_dual_export_dialog,
    open_generator_dialog,
    open_import_dialog,
    open_settings_dialog,
    show_dlg,
)
from .editor_view import EditorView

_CAT_LABELS = {
    "all": "全部账号",
    "favorites": "收藏",
    "totp": "2FA 动态码",
    "weak": "弱密码",
    "duplicate": "重复密码",
    "old": "过期密码",
    "trash": "回收站",
}


class VaultScreen:
    def __init__(
        self,
        state: AppState,
        *,
        on_lock: Callable[[], None],
        on_show_new_recovery: Callable[[str, str], None],
        on_theme_changed: Callable[[], None],
    ) -> None:
        self.state = state
        self.on_lock = on_lock
        self.on_show_new_recovery = on_show_new_recovery
        self.on_theme_changed = on_theme_changed

        # 窄屏当前子页：'list' | 'detail' | 'editor'
        self._sub_view: str = "list"
        self._editor_return_view: str = "list"
        self._right_mode: str = "detail"  # 'detail' | 'editor'
        self._rendered_shell_key: Optional[tuple] = None
        self._current_entries: List[Credential] = []
        self._tile_map: Dict[str, ft.Container] = {}

        # 窄屏持久化层引用（保活 ListView 滚动状态）
        self._narrow_overlay: Optional[ft.Container] = None
        self._narrow_fab: Optional[ft.Container] = None
        self._right_host: Optional[ft.Container] = None
        self._mobile_title_txt = ft.Text(
            "",
            size=16,
            weight=ft.FontWeight.BOLD,
            max_lines=1,
            overflow=ft.TextOverflow.ELLIPSIS,
            expand=True,
        )

        self._search_clear_btn = ft.IconButton(
            ft.Icons.CLEAR,
            icon_size=18,
            tooltip="清空搜索",
            visible=bool(self.state.search_query),
            on_click=self._on_search_clear,
        )
        self.search_tf = ft.TextField(
            value=self.state.search_query,
            hint_text="搜索账号、网址、标签...",
            prefix_icon=ft.Icons.SEARCH,
            dense=True,
            expand=True,
            border_radius=10,
            on_change=self._on_search_change,
            on_submit=self._on_search_submit,
            suffix=self._search_clear_btn,
        )

        self.detail = DetailView(
            state,
            on_edit=self.open_editor,
            on_changed=self.refresh,
            on_back=self.back_to_list,
            on_new_entry=self.open_new_entry,
            on_item_updated=self._on_item_updated,
        )
        self.editor = EditorView(
            state,
            on_saved=self._on_editor_saved,
            on_cancel=self._on_editor_cancel,
        )

        self._sidebar_col = ft.Column([], spacing=2, scroll=ft.ScrollMode.AUTO, expand=True)
        self._sidebar_footer = ft.Column([], spacing=2)
        self._filter_bar = ft.Container(visible=False)
        self._list_view = ft.ListView(
            expand=True,
            spacing=6,
            padding=ft.Padding.only(left=10, right=10, top=8, bottom=14),
        )
        self._status_bar = ft.Text("", size=11, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS)
        self._root = ft.Container(expand=True)

    def build(self) -> ft.Control:
        self.refresh()
        return self._root

    def tick_totp(self) -> None:
        if self._right_mode == "detail":
            self.detail.tick_totp()

    def focus_search(self) -> None:
        if self._current_mode() == "narrow" and self._sub_view != "list":
            self.back_to_list()
        focus_control(self.state.page, self.search_tf)

    def open_new_entry(self) -> None:
        self.open_editor(None)

    def open_generator(self) -> None:
        self.state.touch_activity()
        open_generator_dialog(self.state)

    def save_if_editing(self) -> None:
        if self._right_mode == "editor" or self._sub_view == "editor":
            self.editor.save()

    def edit_selected(self) -> None:
        if self._right_mode == "editor" or self._sub_view == "editor":
            return
        vault = self.state.vault
        if vault is None or not self.state.selected_id:
            return
        cred = vault.get(self.state.selected_id)
        if cred is not None and not cred.is_deleted:
            self.open_editor(cred)

    def open_editor(self, cred: Optional[Credential]) -> None:
        self.state.touch_activity()
        self._editor_return_view = "detail" if self._sub_view == "detail" else "list"
        self._right_mode = "editor"
        self._sub_view = "editor"
        self.editor.load(cred)
        self._render_layout()

    def back_to_list(self) -> None:
        self._sub_view = "list"
        self._right_mode = "detail"
        self._render_layout()

    def handle_back(self) -> bool:
        """响应 Android 系统返回键或 Esc，已处理返回 True。"""
        if self._current_mode() == "narrow":
            if self._sub_view == "editor":
                target = self._editor_return_view if self._editor_return_view in ("list", "detail") else "list"
                self._right_mode = "detail"
                self._sub_view = target
                self._render_layout()
                return True
            if self._sub_view == "detail":
                self.back_to_list()
                return True
        if self._right_mode == "editor":
            self._right_mode = "detail"
            self._render_layout()
            return True
        return False

    def handle_escape(self) -> bool:
        """桌面 Esc 优先退出编辑/返回详情，其次清空当前搜索词。"""
        if self.handle_back():
            return True
        if self.state.search_query:
            self._on_search_clear()
            return True
        return False

    def _on_editor_saved(self, cred: Credential) -> None:
        self.state.selected_id = cred.id
        self._right_mode = "detail"
        self._sub_view = "detail"
        self.refresh()

    def _on_editor_cancel(self) -> None:
        self._right_mode = "detail"
        if self._current_mode() == "narrow":
            target = (
                self._editor_return_view
                if (self._editor_return_view == "detail" and self.state.selected_id)
                else "list"
            )
            self._sub_view = target
        self._render_layout()

    def _on_item_updated(self, _cred: Credential) -> None:
        self.refresh()

    def _on_search_change(self, _e=None) -> None:
        self.state.touch_activity()
        raw = self.search_tf.value or ""
        self.state.search_query = raw.strip()
        self._search_clear_btn.visible = bool(raw)
        self._refresh_list_only()

    def _on_search_submit(self, _e=None) -> None:
        self.state.touch_activity()
        self.state.search_query = (self.search_tf.value or "").strip()
        self._search_clear_btn.visible = bool(self.state.search_query)
        self._refresh_list_only()
        if self._current_entries and self._current_mode() != "narrow":
            self._select_entry(self._current_entries[0].id, open_detail_narrow=False)

    def _on_search_clear(self, _e=None) -> None:
        self.state.touch_activity()
        self.search_tf.value = ""
        self.state.search_query = ""
        self._search_clear_btn.visible = False
        self._refresh_list_only()

    def _current_mode(self) -> str:
        w = getattr(self.state.page, "width", None) or 1080
        return layout_mode(w)

    # ------------------------------------------------------------ 多库快速切换弹窗
    def _open_switch_vault_dialog(self) -> None:
        page = self.state.page
        if page is None:
            return
        pal = self.state.palette()
        self.state.registry.reload()
        vaults = self.state.registry.list_vaults()

        rows: list[ft.Control] = []
        for v in vaults:
            is_cur = v["id"] == self.state.current_vault_id

            def _pick_vault(_e, vid=v["id"], current=is_cur) -> None:
                close_dlg(page, dlg)
                if current:
                    return
                self.state.select_vault_id(vid)
                self.on_lock()

            rows.append(
                ft.Container(
                    padding=ft.Padding.symmetric(horizontal=12, vertical=10),
                    border_radius=10,
                    bgcolor=pal.selected_bg if is_cur else pal.surface_alt,
                    border=ft.Border.all(1, pal.primary if is_cur else pal.border),
                    on_click=_pick_vault,
                    content=ft.Row(
                        [
                            ft.Icon(
                                ft.Icons.SHIELD if is_cur else ft.Icons.SHIELD_OUTLINED,
                                color=pal.primary if is_cur else pal.text_muted,
                                size=20,
                            ),
                            ft.Column(
                                [
                                    ft.Text(v["name"], size=14, weight=ft.FontWeight.W_600, color=pal.text),
                                    ft.Text(
                                        f"修订 #{v['revision']}" + (" · 本机密钥" if v["keyfile_required"] else ""),
                                        size=11,
                                        color=pal.text_faint,
                                    ),
                                ],
                                spacing=2,
                                expand=True,
                            ),
                            pill("当前", pal.primary, pal.primary_soft)
                            if is_cur
                            else ft.Icon(ft.Icons.SWAP_HORIZ, size=18, color=pal.text_muted),
                        ],
                        spacing=10,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                )
            )

        dlg = ft.AlertDialog(
            modal=True,
            title=ft.Text("切换或锁定密码库", weight=ft.FontWeight.W_600),
            content=ft.Container(
                width=responsive_width(page, 380, margin=56),
                content=ft.Column(rows, spacing=8, tight=True, scroll=ft.ScrollMode.AUTO),
            ),
            actions=[
                ft.TextButton("取消", on_click=lambda _e: close_dlg(page, dlg)),
                ft.FilledTonalButton(
                    "立即锁定",
                    icon=ft.Icons.LOCK_OUTLINE,
                    on_click=lambda _e: (close_dlg(page, dlg), self.on_lock()),
                    height=40,
                ),
            ],
        )
        show_dlg(page, dlg)

    # ------------------------------------------------------------ 数据刷新 + 布局重绘
    def refresh(self) -> None:
        vault = self.state.vault
        if vault is None:
            return
        pal = self.state.palette()
        old_days = self.state.old_days()
        stats = vault.stats(old_days=old_days)

        # 1. 重建侧边分类导航与快捷工具栏
        weak_icon = ft.Icons.GPP_BAD_OUTLINED if hasattr(ft.Icons, "GPP_BAD_OUTLINED") else ft.Icons.WARNING_AMBER_ROUNDED
        nav_items = [
            ("all", "全部账号", ft.Icons.ALL_INBOX_OUTLINED, stats["count"], pal.primary),
            ("favorites", "收藏", ft.Icons.STAR_OUTLINE, stats["favorites"], pal.warning),
            ("totp", "2FA 动态码", ft.Icons.VERIFIED_USER_OUTLINED, stats["totp_count"], pal.primary),
            ("weak", "弱密码", weak_icon, stats["weak"], pal.danger if stats["weak"] else pal.text_muted),
            ("duplicate", "重复密码", ft.Icons.CONTENT_COPY, stats["duplicate_count"], pal.warning if stats["duplicate_count"] else pal.text_muted),
            ("old", f"过期 (>{old_days}天)", ft.Icons.SCHEDULE, stats["old"], pal.warning if stats["old"] else pal.text_muted),
            ("trash", "回收站", ft.Icons.DELETE_OUTLINE, stats["trash_count"], pal.text_muted),
        ]

        def _close_drawer_if_open() -> None:
            page = self.state.page
            if page is not None and getattr(page, "drawer", None) is not None:
                try:
                    page.run_task(page.close_drawer)
                except Exception:
                    pass

        def _select_cat(cat: str, tag: str = "") -> None:
            self.state.touch_activity()
            self.state.category = cat
            self.state.active_tag = tag
            _close_drawer_if_open()
            self.refresh()

        def _tool_item(label: str, icon: str, on_click, *, accent: Optional[str] = None) -> ft.Control:
            return ft.Container(
                padding=ft.Padding.symmetric(horizontal=12, vertical=9),
                margin=ft.Margin.symmetric(horizontal=8, vertical=1),
                border_radius=8,
                on_click=lambda _e: (_close_drawer_if_open(), on_click()),
                content=ft.Row(
                    [
                        ft.Icon(icon, size=18, color=accent or pal.text_muted),
                        ft.Text(label, size=13, color=accent or pal.text, expand=True),
                    ],
                    spacing=10,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),
            )

        def _build_nav_controls(*, include_tools: bool = False) -> list[ft.Control]:
            items: list[ft.Control] = [
                ft.Container(
                    padding=ft.Padding.only(left=12, right=8, top=12, bottom=10),
                    content=ft.Row(
                        [
                            ft.Container(
                                width=32,
                                height=32,
                                border_radius=9,
                                bgcolor=pal.primary,
                                alignment=ft.Alignment(0, 0),
                                content=ft.Icon(ft.Icons.SHIELD, color="#FFFFFF", size=18),
                            ),
                            ft.Column(
                                [
                                    ft.Text(
                                        stats["vault_name"],
                                        size=14,
                                        weight=ft.FontWeight.BOLD,
                                        color=pal.text,
                                        max_lines=1,
                                        overflow=ft.TextOverflow.ELLIPSIS,
                                    ),
                                    ft.Text(f"{stats['count']} 条安全记录", size=11, color=pal.text_faint),
                                ],
                                spacing=1,
                                expand=True,
                            ),
                            ft.IconButton(
                                ft.Icons.SWAP_HORIZ,
                                icon_size=19,
                                tooltip="切换 / 锁定密码库",
                                on_click=lambda _e: (_close_drawer_if_open(), self._open_switch_vault_dialog()),
                            ),
                        ],
                        spacing=8,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                ),
                ft.Divider(height=1, color=pal.border),
                ft.Container(height=4),
            ]
            for cat_id, label, icon, cnt, cnt_color in nav_items:
                active = self.state.category == cat_id and not self.state.active_tag
                items.append(
                    ft.Container(
                        content=ft.Row(
                            [
                                ft.Icon(icon, size=18, color=pal.primary if active else pal.text_muted),
                                ft.Text(
                                    label,
                                    size=13,
                                    weight=ft.FontWeight.W_600 if active else ft.FontWeight.NORMAL,
                                    color=pal.primary if active else pal.text,
                                    expand=True,
                                ),
                                ft.Container(
                                    padding=ft.Padding.symmetric(horizontal=7, vertical=2),
                                    border_radius=999,
                                    bgcolor=pal.primary_soft if active else pal.surface_alt,
                                    content=ft.Text(
                                        str(cnt),
                                        size=11,
                                        weight=ft.FontWeight.W_600 if cnt else ft.FontWeight.NORMAL,
                                        color=pal.primary
                                        if active
                                        else (
                                            cnt_color
                                            if cnt and cat_id in ("weak", "duplicate", "old")
                                            else pal.text_faint
                                        ),
                                    ),
                                ),
                            ],
                            spacing=10,
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        ),
                        padding=ft.Padding.symmetric(horizontal=12, vertical=10),
                        margin=ft.Margin.symmetric(horizontal=8, vertical=1),
                        border_radius=9,
                        bgcolor=pal.selected_bg if active else None,
                        on_click=lambda _e, c=cat_id: _select_cat(c),
                    )
                )

            tags_local = vault.all_tags()
            if tags_local:
                items.append(ft.Divider(height=16, color=pal.border))
                items.append(
                    ft.Container(
                        padding=ft.Padding.symmetric(horizontal=14, vertical=4),
                        content=ft.Text("标签", size=11, weight=ft.FontWeight.W_600, color=pal.text_faint),
                    )
                )
                for tag_name, cnt in tags_local:
                    active = self.state.active_tag == tag_name
                    items.append(
                        ft.Container(
                            content=ft.Row(
                                [
                                    ft.Icon(
                                        ft.Icons.LABEL_OUTLINE,
                                        size=16,
                                        color=pal.primary if active else pal.text_muted,
                                    ),
                                    ft.Text(
                                        tag_name,
                                        size=13,
                                        weight=ft.FontWeight.W_600 if active else ft.FontWeight.NORMAL,
                                        color=pal.primary if active else pal.text,
                                        expand=True,
                                        max_lines=1,
                                        overflow=ft.TextOverflow.ELLIPSIS,
                                    ),
                                    ft.Text(str(cnt), size=11, color=pal.primary if active else pal.text_faint),
                                ],
                                spacing=8,
                                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                            ),
                            padding=ft.Padding.symmetric(horizontal=12, vertical=9),
                            margin=ft.Margin.symmetric(horizontal=8, vertical=1),
                            border_radius=9,
                            bgcolor=pal.selected_bg if active else None,
                            on_click=lambda _e, t=tag_name: _select_cat("all", t),
                        )
                    )

            if include_tools:
                items.extend(
                    [
                        ft.Divider(height=16, color=pal.border),
                        ft.Container(
                            padding=ft.Padding.symmetric(horizontal=14, vertical=4),
                            content=ft.Text("工具与安全", size=11, weight=ft.FontWeight.W_600, color=pal.text_faint),
                        ),
                        _tool_item("密码生成器", ft.Icons.AUTO_AWESOME, self.open_generator),
                        _tool_item(
                            "双通道导出（文件+二维码）",
                            ft.Icons.QR_CODE_2,
                            lambda: open_dual_export_dialog(self.state),
                        ),
                        _tool_item(
                            "导入同步文件 / 密码库",
                            ft.Icons.DOWNLOAD,
                            lambda: open_import_dialog(self.state, on_done=lambda _k: self.refresh()),
                        ),
                        _tool_item(
                            "设置与安全",
                            ft.Icons.SETTINGS_OUTLINED,
                            lambda: open_settings_dialog(
                                self.state,
                                on_theme_or_setting_changed=self.on_theme_changed,
                                on_show_new_recovery=self.on_show_new_recovery,
                            ),
                        ),
                        _tool_item("锁定 / 切换密码库", ft.Icons.LOCK_OUTLINE, self.on_lock, accent=pal.danger),
                        ft.Container(height=12),
                    ]
                )
            return items

        self._build_nav_controls_fn = _build_nav_controls
        self._sidebar_col.controls = _build_nav_controls(include_tools=False)
        self._sidebar_footer.controls = [
            ft.Divider(height=1, color=pal.border),
            ft.Container(height=4),
            _tool_item("密码生成器", ft.Icons.AUTO_AWESOME, self.open_generator),
            _tool_item("双通道导出", ft.Icons.QR_CODE_2, lambda: open_dual_export_dialog(self.state)),
            _tool_item(
                "导入同步 / 库",
                ft.Icons.DOWNLOAD,
                lambda: open_import_dialog(self.state, on_done=lambda _k: self.refresh()),
            ),
            _tool_item(
                "设置与安全",
                ft.Icons.SETTINGS_OUTLINED,
                lambda: open_settings_dialog(
                    self.state,
                    on_theme_or_setting_changed=self.on_theme_changed,
                    on_show_new_recovery=self.on_show_new_recovery,
                ),
            ),
            _tool_item("锁定密码库", ft.Icons.LOCK_OUTLINE, self.on_lock, accent=pal.danger),
            ft.Container(height=6),
        ]

        # 2. 更新列表、筛选条与详情
        self._refresh_list_only(update_page=False)
        self._render_layout()

    def _refresh_list_only(self, *, update_page: bool = True) -> None:
        vault = self.state.vault
        if vault is None:
            return
        pal = self.state.palette()
        mode = self._current_mode()
        old_days = self.state.old_days()
        stats = vault.stats(old_days=old_days)

        entries = vault.search(
            self.state.search_query,
            sort_key=self.state.sort_key(),
            sort_desc=self.state.sort_desc(),
            category=self.state.category,
            tag=self.state.active_tag,
            old_days=old_days,
        )
        self._current_entries = entries
        self._tile_map = {}

        # 更新移动端标题
        if self.state.active_tag:
            title_txt = f"# {self.state.active_tag} ({len(entries)})"
        elif self.state.category != "all":
            cat_name = _CAT_LABELS.get(self.state.category, "账号")
            title_txt = f"{cat_name} ({len(entries)})"
        else:
            title_txt = f"{stats['vault_name']} ({len(entries)})"
        self._mobile_title_txt.value = title_txt
        self._mobile_title_txt.color = pal.text

        # 上下文筛选横幅（当存在分类、标签或搜索筛选时显示一键重置）
        has_filter = bool(self.state.active_tag or self.state.category != "all" or self.state.search_query)
        if has_filter:
            parts: list[str] = []
            if self.state.active_tag:
                parts.append(f"标签 #{self.state.active_tag}")
            elif self.state.category != "all":
                parts.append(_CAT_LABELS.get(self.state.category, self.state.category))
            if self.state.search_query:
                parts.append(f"搜索「{self.state.search_query}」")

            def _reset_filters(_e) -> None:
                self.state.category = "all"
                self.state.active_tag = ""
                self.state.search_query = ""
                self.search_tf.value = ""
                self._search_clear_btn.visible = False
                self.refresh()

            self._filter_bar.visible = True
            self._filter_bar.padding = ft.Padding.symmetric(horizontal=12, vertical=6)
            self._filter_bar.bgcolor = pal.primary_soft
            self._filter_bar.border = ft.Border.only(bottom=ft.BorderSide(1, pal.border))
            self._filter_bar.content = ft.Row(
                [
                    ft.Text(
                        " · ".join(parts) + f"（{len(entries)} 条）",
                        size=12,
                        weight=ft.FontWeight.W_600,
                        color=pal.primary,
                        max_lines=1,
                        overflow=ft.TextOverflow.ELLIPSIS,
                        expand=True,
                    ),
                    ft.TextButton("重置", on_click=_reset_filters),
                ],
                spacing=4,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            )
        else:
            self._filter_bar.visible = False
            self._filter_bar.content = None

        dup_hashes = vault._duplicate_password_hashes()
        tiles: list[ft.Control] = []

        if self.state.category == "trash" and entries:
            def _empty(_e) -> None:
                def _confirm_empty() -> None:
                    n = vault.empty_trash()
                    self.state.selected_id = None
                    self.state.toast(f"已清空回收站（{n} 条）")
                    self.refresh()

                open_confirm_dialog(
                    self.state,
                    title="清空回收站",
                    message=f"确定要永久清空回收站中的 {len(entries)} 条记录吗？清空后无法找回。",
                    confirm_text="确认清空",
                    on_confirm=_confirm_empty,
                    danger=True,
                )

            tiles.append(
                ft.Container(
                    padding=ft.Padding.symmetric(horizontal=8, vertical=6),
                    border_radius=10,
                    bgcolor=pal.warning_soft,
                    border=ft.Border.all(1, pal.warning),
                    content=ft.Row(
                        [
                            ft.Text("回收站条目可恢复或彻底删除", size=12, color=pal.text, expand=True),
                            ft.TextButton("清空回收站", on_click=_empty),
                        ],
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                )
            )

        if not entries:
            empty_msg = (
                f"没有找到与「{self.state.search_query}」匹配的条目"
                if self.state.search_query
                else "当前分类暂无条目"
            )
            tiles.append(
                ft.Container(
                    padding=ft.Padding.symmetric(horizontal=20, vertical=48),
                    alignment=ft.Alignment(0, 0),
                    content=ft.Column(
                        [
                            ft.Icon(
                                ft.Icons.SEARCH if self.state.search_query else ft.Icons.ALL_INBOX_OUTLINED,
                                size=38,
                                color=pal.text_faint,
                            ),
                            ft.Text(empty_msg, size=13, color=pal.text_muted, text_align=ft.TextAlign.CENTER),
                        ],
                        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                        spacing=8,
                    ),
                )
            )
        else:
            for cred in entries:
                tile = self._build_entry_tile(cred, pal, old_days, dup_hashes, mode=mode)
                self._tile_map[cred.id] = tile
                tiles.append(tile)

        # 窄屏底部给悬浮 FAB 留出安全滚动余量
        self._list_view.padding = ft.Padding.only(
            left=10,
            right=10,
            top=8,
            bottom=88 if mode == "narrow" else 14,
        )
        self._list_view.controls = tiles

        # 3. 同步详情页数据（窄屏不自动跳进详情）
        if self._right_mode == "detail":
            selected = vault.get(self.state.selected_id) if self.state.selected_id else None
            if selected is None and entries and mode != "narrow":
                selected = entries[0]
                self.state.selected_id = selected.id
                if selected.id in self._tile_map:
                    self._apply_tile_selected_style(self._tile_map[selected.id], pal, True)
            self.detail.set_credential(selected, show_back=(mode == "narrow"))

        # 4. 状态栏
        self._status_bar.value = (
            f"{stats['count']} 条 · 弱 {stats['weak']} · 重 {stats['duplicate_count']} · "
            f"旧 {stats['old']} · {sorting.sort_label(self.state.sort_key(), self.state.sort_desc())}"
        )
        self._status_bar.color = pal.text_faint

        if update_page and self.state.page:
            self.state.page.update()

    def _apply_tile_selected_style(self, tile: ft.Container, pal: Palette, selected: bool) -> None:
        tile.bgcolor = pal.selected_bg if selected else pal.surface
        tile.border = ft.Border.all(1.5 if selected else 1, pal.primary if selected else pal.border)

    def _select_entry(self, cid: str, *, open_detail_narrow: bool = True) -> None:
        vault = self.state.vault
        if vault is None:
            return
        self.state.touch_activity()
        pal = self.state.palette()
        mode = self._current_mode()
        prev_id = self.state.selected_id
        self.state.selected_id = cid
        self._right_mode = "detail"

        cred = vault.get(cid)
        if mode == "narrow":
            self.detail.set_credential(cred, show_back=True)
            if open_detail_narrow:
                self._sub_view = "detail"
            self._render_layout()
            return

        # 宽屏/中屏：原地切换高亮态，绝不重建 ListView 避免滚动抖动
        if prev_id and prev_id in self._tile_map:
            self._apply_tile_selected_style(self._tile_map[prev_id], pal, False)
        if cid in self._tile_map:
            self._apply_tile_selected_style(self._tile_map[cid], pal, True)
        self.detail.set_credential(cred, show_back=False)
        self._render_layout()

    def _build_entry_tile(
        self,
        cred: Credential,
        pal: Palette,
        old_days: int,
        dup_hashes: set,
        *,
        mode: str,
    ) -> ft.Container:
        selected = cred.id == self.state.selected_id and mode != "narrow"
        markers = self.state.vault.markers(cred, old_days=old_days, dup_hashes=dup_hashes) if self.state.vault else []
        av_fg, av_bg = avatar_colors(cred.name, pal)

        sub_parts = [cred.username] if cred.username else []
        if not sub_parts and cred.url:
            sub_parts.append(cred.url)
        if cred.api_keys:
            sub_parts.append(f"· {len(cred.api_keys)} 密钥")
        if cred.tags and mode != "narrow":
            sub_parts.append("· #" + cred.tags[0])

        meta_badges: list[ft.Control] = []
        if cred.favorite:
            meta_badges.append(ft.Icon(ft.Icons.STAR, size=14, color=pal.warning))
        if (cred.totp_secret or "").strip():
            meta_badges.append(pill("2FA", pal.primary, pal.primary_soft, size=10))
        for txt, col in markers:
            meta_badges.append(
                pill(
                    txt,
                    col,
                    pal.danger_soft if txt == "弱" else pal.warning_soft if txt == "重" else pal.surface_alt,
                    size=10,
                )
            )

        # 行内一键快捷复制（无需点进详情）
        quick_actions: list[ft.Control] = []
        if not cred.is_deleted:
            if mode != "narrow":
                if cred.username:
                    quick_actions.append(
                        ft.IconButton(
                            ft.Icons.PERSON_OUTLINE,
                            icon_size=17,
                            icon_color=pal.text_muted,
                            tooltip="快捷复制账号",
                            on_click=lambda _e, u=cred.username: self.state.copy_text(u, "账号"),
                        )
                    )
                if cred.password:
                    quick_actions.append(
                        ft.IconButton(
                            ft.Icons.KEY,
                            icon_size=17,
                            icon_color=pal.primary,
                            tooltip="快捷复制密码",
                            on_click=lambda _e, p=cred.password: self.state.copy_text(p, "密码", is_secret=True),
                        )
                    )
            else:
                if cred.password:
                    quick_actions.append(
                        ft.IconButton(
                            ft.Icons.CONTENT_COPY,
                            icon_size=20,
                            icon_color=pal.primary,
                            tooltip="一键复制密码",
                            on_click=lambda _e, p=cred.password: self.state.copy_text(p, "密码", is_secret=True),
                        )
                    )

        title_row_controls: list[ft.Control] = [
            ft.Text(
                cred.name,
                size=14,
                weight=ft.FontWeight.W_600,
                color=pal.text,
                max_lines=1,
                overflow=ft.TextOverflow.ELLIPSIS,
                expand=True,
            ),
        ]
        if meta_badges:
            title_row_controls.append(ft.Row(meta_badges, spacing=4, tight=True))

        return ft.Container(
            content=ft.Row(
                [
                    ft.Container(
                        content=ft.Text(avatar_initials(cred.name), size=15, weight=ft.FontWeight.BOLD, color=av_fg),
                        width=40,
                        height=40,
                        border_radius=11,
                        bgcolor=av_bg,
                        alignment=ft.Alignment(0, 0),
                    ),
                    ft.Column(
                        [
                            ft.Row(title_row_controls, spacing=6, vertical_alignment=ft.CrossAxisAlignment.CENTER),
                            ft.Text(
                                " ".join(sub_parts) or "—",
                                size=12,
                                color=pal.text_muted,
                                max_lines=1,
                                overflow=ft.TextOverflow.ELLIPSIS,
                            ),
                        ],
                        spacing=3,
                        expand=True,
                    ),
                    ft.Row(quick_actions, spacing=0, tight=True) if quick_actions else ft.Container(width=0),
                ],
                spacing=10,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            padding=ft.Padding.symmetric(horizontal=12, vertical=10 if mode == "narrow" else 9),
            border_radius=11,
            bgcolor=pal.selected_bg if selected else pal.surface,
            border=ft.Border.all(1.5 if selected else 1, pal.primary if selected else pal.border),
            on_click=lambda _e, cid=cred.id: self._select_entry(cid),
        )

    # ------------------------------------------------------------ 顶部工具栏与响应式装配
    def _open_sort_dialog(self) -> None:
        page = self.state.page
        if page is None:
            return
        rg_key = ft.RadioGroup(
            value=self.state.sort_key(),
            content=ft.Column(
                [ft.Radio(value=k, label=sorting.SORT_LABELS[k]) for k in sorting.SORT_KEYS],
                spacing=4,
            ),
        )
        rg_dir = ft.RadioGroup(
            value="desc" if self.state.sort_desc() else "asc",
            content=ft.Row([ft.Radio(value="asc", label="递增"), ft.Radio(value="desc", label="递减")]),
        )

        def _apply(_e) -> None:
            self.state.set_sort(rg_key.value or sorting.DEFAULT_SORT_KEY, rg_dir.value == "desc")
            close_dlg(page, dlg)
            self.refresh()

        dlg = ft.AlertDialog(
            title=ft.Text("排序方式", weight=ft.FontWeight.W_600),
            content=ft.Container(
                width=responsive_width(page, 340, margin=56),
                content=ft.Column([rg_key, ft.Divider(), rg_dir], tight=True, spacing=8),
            ),
            actions=[
                ft.TextButton("取消", on_click=lambda _e: close_dlg(page, dlg)),
                ft.FilledButton("应用", on_click=_apply, height=40),
            ],
        )
        show_dlg(page, dlg)

    def _build_action_menu(self) -> ft.PopupMenuButton:
        return ft.PopupMenuButton(
            icon=ft.Icons.MORE_VERT,
            tooltip="更多操作",
            items=[
                ft.PopupMenuItem(
                    content=ft.Text("排序方式"),
                    icon=ft.Icons.SWAP_VERT,
                    on_click=lambda _e: self._open_sort_dialog(),
                ),
                ft.PopupMenuItem(
                    content=ft.Text("密码生成器"),
                    icon=ft.Icons.AUTO_AWESOME,
                    on_click=lambda _e: open_generator_dialog(self.state),
                ),
                ft.PopupMenuItem(
                    content=ft.Text("双通道导出（文件+二维码）"),
                    icon=ft.Icons.QR_CODE_2,
                    on_click=lambda _e: open_dual_export_dialog(self.state),
                ),
                ft.PopupMenuItem(
                    content=ft.Text("导入同步文件 / 密码库"),
                    icon=ft.Icons.DOWNLOAD,
                    on_click=lambda _e: open_import_dialog(self.state, on_done=lambda _k: self.refresh()),
                ),
                ft.PopupMenuItem(
                    content=ft.Text("设置与安全"),
                    icon=ft.Icons.SETTINGS_OUTLINED,
                    on_click=lambda _e: open_settings_dialog(
                        self.state,
                        on_theme_or_setting_changed=self.on_theme_changed,
                        on_show_new_recovery=self.on_show_new_recovery,
                    ),
                ),
                ft.PopupMenuItem(
                    content=ft.Text("切换 / 锁定密码库"),
                    icon=ft.Icons.LOCK_OUTLINE,
                    on_click=lambda _e: self._open_switch_vault_dialog(),
                ),
            ],
        )

    def _open_drawer_action(self, pal: Palette):
        async def _open_drawer(_e) -> None:
            page = self.state.page
            if page is None:
                return
            nav_fn = getattr(self, "_build_nav_controls_fn", None)
            nav_items = nav_fn(include_tools=True) if nav_fn else []
            page.drawer = ft.NavigationDrawer(
                bgcolor=pal.surface,
                controls=[ft.SafeArea(content=ft.Column(nav_items, spacing=2))],
            )
            page.update()
            try:
                await page.show_drawer()
            except Exception:
                pass

        return _open_drawer

    def _build_list_column(self, pal: Palette, *, mode: str) -> ft.Control:
        if mode == "narrow":
            # 手机窄屏：双行清爽顶栏（应用栏 + 全宽搜索栏），触控热区 >= 44px
            header_block = ft.Container(
                bgcolor=pal.surface,
                border=ft.Border.only(bottom=ft.BorderSide(1, pal.border)),
                padding=ft.Padding.only(left=6, right=6, top=6, bottom=10),
                content=ft.Column(
                    [
                        ft.Row(
                            [
                                ft.IconButton(
                                    ft.Icons.MENU,
                                    icon_size=24,
                                    tooltip="分类与工具",
                                    on_click=self._open_drawer_action(pal),
                                ),
                                self._mobile_title_txt,
                                ft.IconButton(
                                    ft.Icons.SWAP_VERT,
                                    icon_size=22,
                                    tooltip="排序",
                                    on_click=lambda _e: self._open_sort_dialog(),
                                ),
                                self._build_action_menu(),
                            ],
                            spacing=2,
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        ),
                        ft.Container(
                            padding=ft.Padding.symmetric(horizontal=6),
                            content=ft.Row([self.search_tf]),
                        ),
                    ],
                    spacing=6,
                ),
            )
        else:
            top_controls: list[ft.Control] = []
            if mode == "medium":
                top_controls.append(
                    ft.IconButton(
                        ft.Icons.MENU,
                        icon_size=22,
                        tooltip="分类与工具",
                        on_click=self._open_drawer_action(pal),
                    )
                )
            top_controls.extend(
                [
                    self.search_tf,
                    ft.IconButton(
                        ft.Icons.SWAP_VERT,
                        icon_size=20,
                        tooltip="排序方式",
                        on_click=lambda _e: self._open_sort_dialog(),
                    ),
                    ft.FilledButton(
                        "新建",
                        icon=ft.Icons.ADD,
                        on_click=lambda _e: self.open_new_entry(),
                        height=38,
                    )
                    if mode == "wide"
                    else ft.IconButton(
                        ft.Icons.ADD,
                        icon_size=22,
                        icon_color=pal.primary,
                        tooltip="新增账号 (Ctrl+N)",
                        on_click=lambda _e: self.open_new_entry(),
                    ),
                ]
            )
            if mode == "medium":
                top_controls.append(self._build_action_menu())
            header_block = ft.Container(
                content=ft.Row(top_controls, spacing=6, vertical_alignment=ft.CrossAxisAlignment.CENTER),
                padding=ft.Padding.symmetric(horizontal=10, vertical=10),
                bgcolor=pal.surface,
                border=ft.Border.only(bottom=ft.BorderSide(1, pal.border)),
            )

        return ft.Column(
            [
                header_block,
                self._filter_bar,
                self._list_view,
                ft.Container(
                    content=self._status_bar,
                    padding=ft.Padding.symmetric(horizontal=12, vertical=6),
                    bgcolor=pal.surface_alt,
                    border=ft.Border.only(top=ft.BorderSide(1, pal.border)),
                ),
            ],
            spacing=0,
            expand=True,
        )

    def _sync_narrow_overlay(self) -> None:
        if self._narrow_overlay is None or self._narrow_fab is None:
            return
        if self._sub_view == "editor":
            self._narrow_overlay.content = self.editor.control()
            self._narrow_overlay.visible = True
            self._narrow_fab.visible = False
        elif self._sub_view == "detail":
            self._narrow_overlay.content = self.detail.control()
            self._narrow_overlay.visible = True
            self._narrow_fab.visible = False
        else:
            self._narrow_overlay.visible = False
            self._narrow_overlay.content = None
            self._narrow_fab.visible = True

    def _render_layout(self, *, force: bool = False) -> None:
        pal = self.state.palette()
        mode = self._current_mode()
        shell_key = (mode, pal.bg)

        # 同模式下原地切换子视图，避免重建整棵树（窄屏彻底保留 ListView 滚动位置）
        if not force and self._rendered_shell_key == shell_key and self._root.content is not None:
            if mode == "narrow":
                self._sync_narrow_overlay()
            elif self._right_host is not None:
                self._right_host.content = (
                    self.editor.control() if self._right_mode == "editor" else self.detail.control()
                )
            if self.state.page:
                self.state.page.update()
            return

        self._rendered_shell_key = shell_key
        right_panel = self.editor.control() if self._right_mode == "editor" else self.detail.control()

        if mode == "wide":
            self._narrow_overlay = None
            self._narrow_fab = None
            self._right_host = ft.Container(expand=True, bgcolor=pal.bg, content=right_panel)
            # 宽屏三栏：左导航与快捷工具 228px + 中条目列表 360px + 右详情/编辑自适应
            body: ft.Control = ft.Row(
                [
                    ft.Container(
                        width=228,
                        bgcolor=pal.surface,
                        border=ft.Border.only(right=ft.BorderSide(1, pal.border)),
                        content=ft.Column(
                            [self._sidebar_col, self._sidebar_footer],
                            spacing=0,
                            expand=True,
                        ),
                    ),
                    ft.Container(
                        width=360,
                        bgcolor=pal.bg,
                        border=ft.Border.only(right=ft.BorderSide(1, pal.border)),
                        content=self._build_list_column(pal, mode="wide"),
                    ),
                    self._right_host,
                ],
                spacing=0,
                expand=True,
            )
        elif mode == "medium":
            self._narrow_overlay = None
            self._narrow_fab = None
            self._right_host = ft.Container(expand=True, bgcolor=pal.bg, content=right_panel)
            # 中屏（平板竖屏 / 桌面小窗）：双栏 + 抽屉导航
            body = ft.Row(
                [
                    ft.Container(
                        width=310,
                        bgcolor=pal.bg,
                        border=ft.Border.only(right=ft.BorderSide(1, pal.border)),
                        content=self._build_list_column(pal, mode="medium"),
                    ),
                    self._right_host,
                ],
                spacing=0,
                expand=True,
            )
        else:
            # 窄屏（手机竖屏）：Stack 保活底层 ListView + 右下角单手 FAB + 覆盖层详情/编辑
            self._right_host = None
            self._narrow_overlay = ft.Container(expand=True, bgcolor=pal.bg, visible=False)
            self._narrow_fab = ft.Container(
                right=18,
                bottom=22,
                width=56,
                height=56,
                border_radius=16,
                bgcolor=pal.primary,
                alignment=ft.Alignment(0, 0),
                tooltip="新增账号",
                shadow=ft.BoxShadow(
                    spread_radius=0,
                    blur_radius=14,
                    color=pal.shadow,
                    offset=ft.Offset(0, 4),
                ),
                on_click=lambda _e: self.open_new_entry(),
                content=ft.Icon(ft.Icons.ADD, color="#FFFFFF", size=28),
            )
            self._sync_narrow_overlay()
            body = ft.Stack(
                [
                    ft.Container(expand=True, bgcolor=pal.bg, content=self._build_list_column(pal, mode="narrow")),
                    self._narrow_fab,
                    self._narrow_overlay,
                ],
                expand=True,
            )

        self._root.content = ft.SafeArea(content=body, expand=True)
        if self.state.page:
            self.state.page.update()
