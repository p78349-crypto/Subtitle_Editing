from __future__ import annotations

import tkinter as tk
from typing import Callable

from core.models import SentenceItem
from ui.themes import Theme, apply_widget_theme


class SentenceListPanel(tk.Frame):
    """좌측 문장 목록 패널 (저사양용 Listbox)."""

    def __init__(
        self,
        master: tk.Misc,
        title: str,
        on_select: Callable[[int], None],
    ) -> None:
        super().__init__(master, padx=6, pady=6)
        self._on_select = on_select

        hdr = tk.Frame(self)
        hdr.pack(fill=tk.X)
        tk.Label(hdr, text=title, font=("맑은 고딕", 10, "bold")).pack(
            side=tk.LEFT
        )
        self._count_lbl = tk.Label(hdr, text="0문장", fg="#555555")
        self._count_lbl.pack(side=tk.RIGHT)

        body = tk.Frame(self)
        body.pack(fill=tk.BOTH, expand=True, pady=(4, 0))

        scroll = tk.Scrollbar(body, orient=tk.VERTICAL)
        self._listbox = tk.Listbox(
            body,
            exportselection=False,
            activestyle="dotbox",
            font=("맑은 고딕", 10),
            yscrollcommand=scroll.set,
        )
        scroll.config(command=self._listbox.yview)
        self._listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)

        self._listbox.bind("<<ListboxSelect>>", self._handle_select)

    def apply_theme(self, theme: Theme) -> None:
        apply_widget_theme(self, theme, theme.sidebar_bg)
        self._listbox.configure(
            bg=theme.bg,
            fg=theme.fg,
            selectbackground=theme.highlight_bg,
            selectforeground=theme.highlight_fg,
        )
        self._count_lbl.configure(fg=theme.muted_fg)

    def _handle_select(self, _event: tk.Event) -> None:
        sel = self._listbox.curselection()
        if sel:
            self._on_select(int(sel[0]))

    def refresh(self, items: list[SentenceItem], active_idx: int) -> None:
        """목록을 다시 채우고 현재 선택 문장을 강조."""
        self._listbox.delete(0, tk.END)
        done_cnt = 0
        for it in items:
            mark = "✓" if it.reviewed else " "
            if it.reviewed:
                done_cnt += 1
            preview = it.text[:48] + ("…" if len(it.text) > 48 else "")
            self._listbox.insert(
                tk.END, f"[{mark}] {it.index + 1:03d}. {preview}"
            )
        self._count_lbl.config(text=f"{done_cnt}/{len(items)} 완료")
        if 0 <= active_idx < len(items):
            self._listbox.selection_clear(0, tk.END)
            self._listbox.selection_set(active_idx)
            self._listbox.see(active_idx)
