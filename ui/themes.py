from __future__ import annotations

from dataclasses import dataclass
import json
import logging
import os
from pathlib import Path
import tkinter as tk
from tkinter import ttk

_LOG = logging.getLogger("SubtitleEditing.themes")


@dataclass(frozen=True)
class Theme:
    """UI 색상 팔레트."""

    name: str
    bg: str
    surface: str
    sidebar_bg: str
    fg: str
    muted_fg: str
    highlight_bg: str
    highlight_fg: str
    accent: str
    accent_fg: str
    border: str
    player_bg: str


THEMES: dict[str, Theme] = {
    "세피아": Theme(
        name="세피아",
        bg="#F6F0E4",
        surface="#EFE7D6",
        sidebar_bg="#EAE0CC",
        fg="#2D241C",
        muted_fg="#8B7E6D",
        highlight_bg="#E8D3A2",
        highlight_fg="#1C150E",
        accent="#8C5A2B",
        accent_fg="#FFFFFF",
        border="#D8CCB8",
        player_bg="#EAE0CC",
    ),
    "다크": Theme(
        name="다크",
        bg="#181A1F",
        surface="#21252B",
        sidebar_bg="#14161A",
        fg="#E2E6ED",
        muted_fg="#7D8590",
        highlight_bg="#263B59",
        highlight_fg="#FFFFFF",
        accent="#4F9CF9",
        accent_fg="#FFFFFF",
        border="#2D323B",
        player_bg="#14161A",
    ),
    "라이트": Theme(
        name="라이트",
        bg="#FFFFFF",
        surface="#F6F8FA",
        sidebar_bg="#F0F3F6",
        fg="#1F2328",
        muted_fg="#8B949E",
        highlight_bg="#DDEEFF",
        highlight_fg="#0A3069",
        accent="#2563EB",
        accent_fg="#FFFFFF",
        border="#D8DEE4",
        player_bg="#F6F8FA",
    ),
    "노드 오로라": Theme(
        name="노드 오로라",
        bg="#1E242E",
        surface="#29313E",
        sidebar_bg="#181D26",
        fg="#ECEFF4",
        muted_fg="#94A3B8",
        highlight_bg="#2E435A",
        highlight_fg="#FFFFFF",
        accent="#38BDF8",
        accent_fg="#FFFFFF",
        border="#434C5E",
        player_bg="#181D26",
    ),
    "웜 차콜": Theme(
        name="웜 차콜",
        bg="#191817",
        surface="#242220",
        sidebar_bg="#141312",
        fg="#F5F3EF",
        muted_fg="#A8A29E",
        highlight_bg="#1F3D34",
        highlight_fg="#FFFFFF",
        accent="#10B981",
        accent_fg="#FFFFFF",
        border="#44403C",
        player_bg="#141312",
    ),
}

DEFAULT_THEME = "세피아"


def _settings_path() -> Path:
    appdata = os.environ.get("APPDATA")
    base = Path(appdata) if appdata else Path.home() / ".config"
    return base / "SubtitleEditing" / "settings.json"


def load_theme_name(path: Path | None = None) -> str:
    """사용자 설정에서 테마를 읽고 없거나 잘못된 경우 기본 테마를 쓴다."""
    settings_path = path or _settings_path()
    try:
        settings = json.loads(settings_path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return DEFAULT_THEME
    except (OSError, json.JSONDecodeError) as exc:
        _LOG.warning("테마 설정을 읽지 못했습니다: %s", exc)
        return DEFAULT_THEME

    if isinstance(settings, dict):
        name = settings.get("theme")
        if isinstance(name, str) and name in THEMES:
            return name
    _LOG.warning("테마 설정 값이 올바르지 않습니다: %s", settings_path)
    return DEFAULT_THEME


def save_theme_name(name: str, path: Path | None = None) -> None:
    """선택한 테마를 사용자 설정에 저장한다."""
    if name not in THEMES:
        raise ValueError(f"지원하지 않는 테마입니다: {name}")
    settings_path = path or _settings_path()
    settings_path.parent.mkdir(parents=True, exist_ok=True)
    settings_path.write_text(
        json.dumps({"theme": name}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def apply_ttk_theme(root: tk.Misc, theme: Theme) -> None:
    """Combobox와 Treeview에 팔레트를 적용한다."""
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure(
        "Subtitle.TCombobox",
        fieldbackground=theme.surface,
        background=theme.surface,
        foreground=theme.fg,
        arrowcolor=theme.fg,
    )
    style.map(
        "Subtitle.TCombobox",
        fieldbackground=[("readonly", theme.surface)],
        foreground=[("readonly", theme.fg)],
    )
    style.configure(
        "Subtitle.TEntry",
        fieldbackground=theme.surface,
        foreground=theme.fg,
        insertcolor=theme.fg,
    )
    style.configure(
        "Subtitle.Treeview",
        background=theme.bg,
        fieldbackground=theme.bg,
        foreground=theme.fg,
        rowheight=24,
    )
    style.map(
        "Subtitle.Treeview",
        background=[("selected", theme.highlight_bg)],
        foreground=[("selected", theme.highlight_fg)],
    )
    style.configure(
        "Subtitle.Treeview.Heading",
        background=theme.surface,
        foreground=theme.fg,
        relief=tk.FLAT,
    )
    style.map(
        "Subtitle.Treeview.Heading",
        background=[("active", theme.border)],
    )


def _apply_round_region(btn: tk.Button, radius: int = 12) -> None:
    if os.name != "nt":
        return

    def _round(_event=None) -> None:
        try:
            import ctypes

            w, h = btn.winfo_width(), btn.winfo_height()
            if w <= 2 or h <= 2:
                return
            rgn = ctypes.windll.gdi32.CreateRoundRectRgn(0, 0, w + 1, h + 1, radius, radius)
            ctypes.windll.user32.SetWindowRgn(btn.winfo_id(), rgn, True)
        except Exception:
            pass

    if not getattr(btn, "_round_bound", False):
        btn._round_bound = True  # type: ignore[attr-defined]
        btn.bind("<Configure>", _round, add="+")
    _round()


def apply_widget_theme(
    widget: tk.Misc, theme: Theme, background: str
) -> None:
    """Tk 위젯 트리에 공통 테마 색상을 적용한다."""
    if isinstance(widget, (tk.Frame, tk.PanedWindow)):
        widget.configure(bg=background)
    elif isinstance(widget, ttk.Combobox):
        widget.configure(style="Subtitle.TCombobox")
    elif isinstance(widget, ttk.Entry):
        widget.configure(style="Subtitle.TEntry")
    elif isinstance(widget, tk.Label):
        widget.configure(bg=background, fg=theme.fg)
    elif isinstance(widget, tk.Button):
        widget.configure(
            bg=theme.surface,
            fg=theme.fg,
            activebackground=theme.border,
            activeforeground=theme.fg,
            relief=tk.FLAT,
            bd=0,
            padx=8,
            pady=3,
        )
        _apply_round_region(widget)
    elif isinstance(widget, tk.Entry):
        widget.configure(
            bg=theme.surface,
            fg=theme.fg,
            insertbackground=theme.fg,
            selectbackground=theme.highlight_bg,
            selectforeground=theme.highlight_fg,
        )
    elif isinstance(widget, tk.Text):
        widget.configure(
            bg=theme.surface,
            fg=theme.fg,
            insertbackground=theme.fg,
            selectbackground=theme.highlight_bg,
            selectforeground=theme.highlight_fg,
        )
    elif isinstance(widget, tk.Listbox):
        widget.configure(
            bg=theme.bg,
            fg=theme.fg,
            selectbackground=theme.highlight_bg,
            selectforeground=theme.highlight_fg,
        )
    elif isinstance(widget, tk.Scrollbar):
        widget.configure(
            bg=theme.surface,
            activebackground=theme.border,
            troughcolor=background,
        )

    for child in widget.winfo_children():
        apply_widget_theme(child, theme, background)
