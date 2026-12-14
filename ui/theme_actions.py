from __future__ import annotations

import logging
import tkinter as tk
from tkinter import messagebox, ttk

from i18n.loader import SUPPORTED_LANGUAGES
from ui.themes import (
    THEMES,
    Theme,
    apply_ttk_theme,
    apply_widget_theme,
    load_theme_name,
    save_theme_name,
)

_LOG = logging.getLogger("SubtitleEditing.ui")


class ThemeActions:
    """메인 창의 테마 선택·적용 동작."""

    def _init_theme(self) -> None:
        self._theme_name = load_theme_name()
        self._theme: Theme = THEMES[self._theme_name]

    def _build_toolbar(self) -> None:
        bar = tk.Frame(self._root, padx=8, pady=6, bd=1, relief=tk.RAISED)
        bar.pack(fill=tk.X)
        self._toolbar = bar
        self._toolbar_buttons: list[tk.Button] = []
        for idx, (key, cmd) in enumerate([
            ("btn_open", self._open_file), ("btn_paste", self._paste_text),
            ("btn_save", self._save_file), ("btn_copy", self._copy_all),
            ("btn_voice_profile", self._open_voice_profile),
            ("btn_manage_voice_profiles", self._manage_voice_profiles),
        ]):
            px = (0, 4) if idx == 0 else 4
            button = tk.Button(bar, text=self._i18n.t(key), command=cmd)
            button.pack(side=tk.LEFT, padx=px)
            self._toolbar_buttons.append(button)
        self._timeline_btn = tk.Button(
            bar, text=self._i18n.t("btn_timeline_to"), command=self._toggle_mode
        )
        self._timeline_btn.pack(side=tk.RIGHT)
        self._build_theme_picker(bar)

        project_bar = tk.Frame(self._root, padx=8)
        project_bar.pack(fill=tk.X)
        self._project_bar = project_bar
        self._project_buttons: list[tk.Button] = []
        for label, action in (
            ("프로젝트 저장", lambda: self._projects.save()),
            ("프로젝트 불러오기", lambda: self._projects.open()),
        ):
            button = tk.Button(project_bar, text=label, command=action)
            button.pack(side=tk.LEFT, padx=(0, 4))
            self._project_buttons.append(button)

    def _build_theme_picker(self, parent: tk.Widget) -> None:
        self._theme_var = tk.StringVar(value=self._theme_name)
        self._theme_combo = ttk.Combobox(
            parent,
            textvariable=self._theme_var,
            values=list(THEMES),
            state="readonly",
            width=9,
            style="Subtitle.TCombobox",
        )
        self._theme_combo.pack(side=tk.RIGHT, padx=(4, 8))
        self._theme_combo.bind(
            "<<ComboboxSelected>>", self._on_theme_selected
        )
        self._theme_label = tk.Label(parent, text="테마")
        self._theme_label.pack(side=tk.RIGHT, padx=(4, 0))

        self._lang_names = {name: code for code, name in SUPPORTED_LANGUAGES}
        cur_name = next((n for c, n in SUPPORTED_LANGUAGES if c == self._i18n.lang), "한국어")
        self._lang_var = tk.StringVar(value=cur_name)
        self._lang_combo = ttk.Combobox(
            parent,
            textvariable=self._lang_var,
            values=[n for _, n in SUPPORTED_LANGUAGES],
            state="readonly",
            width=11,
            style="Subtitle.TCombobox",
        )
        self._lang_combo.pack(side=tk.RIGHT, padx=(4, 4))
        self._lang_combo.bind("<<ComboboxSelected>>", self._on_lang_selected)

    def _on_lang_selected(self, _event=None) -> None:
        code = self._lang_names.get(self._lang_var.get(), "ko")
        self._i18n.load(code)
        self._root.title(self._i18n.t("app_title"))
        keys = [
            "btn_open", "btn_paste", "btn_save", "btn_copy",
            "btn_voice_profile", "btn_manage_voice_profiles",
        ]
        for btn, key in zip(self._toolbar_buttons, keys):
            btn.config(text=self._i18n.t(key))
        self._timeline_btn.config(
            text=self._i18n.t("btn_timeline_back" if self._mode == "timeline" else "btn_timeline_to")
        )
        if hasattr(self, "_status_var"):
            self._status_var.set(self._i18n.t("status_ready"))

    def _apply_theme(self) -> None:
        theme = self._theme
        self._root.configure(bg=theme.bg)
        apply_ttk_theme(self._root, theme)
        apply_widget_theme(self._root, theme, theme.bg)
        apply_widget_theme(self._toolbar, theme, theme.surface)
        apply_widget_theme(self._project_bar, theme, theme.surface)
        self._content_frame.configure(bg=theme.bg)
        self._toolbar.configure(bg=theme.surface)
        self._project_bar.configure(bg=theme.surface)
        self._theme_label.configure(bg=theme.surface, fg=theme.fg)
        self._theme_combo.configure(style="Subtitle.TCombobox")
        self._timeline_btn.configure(
            bg=theme.accent,
            fg=theme.accent_fg,
            activebackground=theme.accent,
            activeforeground=theme.accent_fg,
        )
        for button in self._toolbar_buttons + self._project_buttons:
            button.configure(bg=theme.surface, fg=theme.fg)
        self._edit_pane.configure(bg=theme.border)
        self._list_panel.apply_theme(theme)
        self._tok_panel.apply_theme(theme)
        self._player_bar.apply_theme(theme)
        self._timeline_panel.apply_theme(theme)
        self._status_label.configure(bg=theme.bg, fg=theme.muted_fg)

    def _on_theme_selected(self, _event: tk.Event) -> None:
        name = self._theme_var.get()
        try:
            save_theme_name(name)
        except OSError as exc:
            _LOG.exception("테마 설정 저장 실패")
            messagebox.showerror("테마 저장 오류", str(exc))
            self._theme_var.set(self._theme_name)
            return
        self._theme_name = name
        self._theme = THEMES[name]
        self._apply_theme()
        _LOG.info("테마 변경: %s", name)
