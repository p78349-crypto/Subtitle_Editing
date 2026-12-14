from __future__ import annotations

import re
import tkinter as tk
from typing import Callable

from i18n.loader import I18n
from ui.themes import Theme, apply_widget_theme


class TokenEditorPanel(tk.Frame):
    """자유 텍스트 편집 + 어절 이동/합치기 지원 에디터."""

    def __init__(
        self,
        master: tk.Misc,
        i18n: I18n,
        callbacks: dict[str, Callable[..., None]],
    ) -> None:
        super().__init__(master, padx=8, pady=6)
        self._cb = callbacks
        self._suppress_sync = False

        hdr = tk.Frame(self)
        hdr.pack(fill=tk.X)
        tk.Label(
            hdr,
            text=i18n.t("lbl_editor"),
            font=("맑은 고딕", 10, "bold"),
        ).pack(side=tk.LEFT)
        self._pos_lbl = tk.Label(hdr, text="줄 0/0", fg="#555555")
        self._pos_lbl.pack(side=tk.RIGHT)

        txt_frame = tk.Frame(self)
        scroll = tk.Scrollbar(txt_frame, orient=tk.VERTICAL)
        self._text = tk.Text(
            txt_frame,
            wrap=tk.WORD,
            undo=True,
            autoseparators=True,
            maxundo=-1,
            font=("맑은 고딕", 12),
            spacing1=4,
            spacing3=4,
            padx=8,
            pady=6,
            yscrollcommand=scroll.set,
        )
        scroll.config(command=self._text.yview)
        self._text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self._text.tag_configure("active_line", background="#E8F2FF")

        self._text.bind("<KeyRelease>", self._on_cursor_or_edit)
        self._text.bind("<ButtonRelease-1>", self._on_cursor_or_edit)
        self._text.bind("<<Paste>>", self._on_paste_or_cut)
        self._text.bind("<<Cut>>", self._on_paste_or_cut)

        row1 = tk.Frame(self)
        row3 = tk.Frame(self)
        tk.Button(
            row1,
            text=i18n.t("btn_move_left"),
            command=lambda: self.move_word_at_cursor(-1),
        ).pack(side=tk.LEFT, padx=(0, 4))
        tk.Button(
            row1,
            text=i18n.t("btn_move_right"),
            command=lambda: self.move_word_at_cursor(1),
        ).pack(side=tk.LEFT, padx=4)
        tk.Button(
            row1,
            text=i18n.t("btn_comma"),
            command=self.toggle_comma_at_cursor,
        ).pack(side=tk.LEFT, padx=4)
        tk.Button(
            row3,
            text=i18n.t("btn_reviewed"),
            command=lambda: self._cb["reviewed"](),
        ).pack(side=tk.LEFT)

        row2 = tk.Frame(self)
        tk.Button(
            row2,
            text=i18n.t("btn_split"),
            command=self.split_at_cursor,
        ).pack(side=tk.LEFT, padx=(0, 4))
        tk.Button(
            row2,
            text=i18n.t("btn_merge_space"),
            command=lambda: self.merge_with_next(True),
        ).pack(side=tk.LEFT, padx=4)
        tk.Button(
            row2,
            text=i18n.t("btn_merge_tight"),
            command=lambda: self.merge_with_next(False),
        ).pack(side=tk.LEFT, padx=4)
        tk.Button(
            row3, text=i18n.t("btn_redo"), command=self.redo
        ).pack(side=tk.RIGHT, padx=(4, 0))
        tk.Button(
            row3, text=i18n.t("btn_undo"), command=self.undo
        ).pack(side=tk.RIGHT, padx=4)
        row3.pack(side=tk.BOTTOM, fill=tk.X, pady=(3, 0))
        row2.pack(side=tk.BOTTOM, fill=tk.X, pady=(3, 0))
        row1.pack(side=tk.BOTTOM, fill=tk.X, pady=(6, 3))
        txt_frame.pack(fill=tk.BOTH, expand=True, pady=(4, 0))

    @property
    def text_widget(self) -> tk.Text:
        return self._text

    def apply_theme(self, theme: Theme) -> None:
        apply_widget_theme(self, theme, theme.surface)
        self._text.tag_configure(
            "active_line", background=theme.highlight_bg
        )
        self._pos_lbl.configure(fg=theme.muted_fg)

    def set_lines(self, lines: list[str], active_idx: int = 0) -> None:
        if self._text.get("1.0", "end-1c") == "\n".join(lines):
            self.focus_line(active_idx if lines else 0)
            return
        self._suppress_sync = True
        self._text.delete("1.0", tk.END)
        if lines:
            self._text.insert("1.0", "\n".join(lines))
        self._text.edit_reset()
        self._suppress_sync = False
        self.focus_line(active_idx if lines else 0)

    def get_lines(self) -> list[str]:
        raw = self._text.get("1.0", "end-1c")
        return raw.split("\n") if raw else []

    def current_line_index(self) -> int:
        pos = self._text.index("insert")
        return max(0, int(pos.split(".")[0]) - 1)

    def focus_line(self, idx: int, focus_widget: bool = False) -> None:
        total = max(1, int(self._text.index("end-1c").split(".")[0]))
        target = max(0, min(total - 1, idx))
        self._text.mark_set("insert", f"{target + 1}.0")
        self._text.see(f"{target + 1}.0")
        if focus_widget:
            self._text.focus_set()
        self._highlight_active_line()

    def _highlight_active_line(self) -> None:
        self._text.tag_remove("active_line", "1.0", tk.END)
        ln = self.current_line_index() + 1
        total = int(self._text.index("end-1c").split(".")[0])
        self._text.tag_add("active_line", f"{ln}.0", f"{ln}.end+1c")
        self._pos_lbl.config(text=f"줄 {ln}/{total}")

    def _on_paste_or_cut(self, _event: tk.Event) -> None:
        self.after_idle(self._emit_sync)

    def _on_cursor_or_edit(self, _event: tk.Event) -> None:
        self._emit_sync()

    def _emit_sync(self) -> None:
        if self._suppress_sync:
            return
        self._highlight_active_line()
        self._cb["sync"](self.current_line_index())

    def _line_and_col(self) -> tuple[int, int, str]:
        ln_s, col_s = self._text.index("insert").split(".")
        ln, col = int(ln_s), int(col_s)
        return ln, col, self._text.get(f"{ln}.0", f"{ln}.end")

    def _word_spans(self, line_text: str) -> list[tuple[int, int, str]]:
        return [(m.start(), m.end(), m.group(0))
                for m in re.finditer(r"\S+", line_text)]

    def _word_idx_at(
        self, spans: list[tuple[int, int, str]], col: int
    ) -> int:
        for i, (s, e, _) in enumerate(spans):
            if s <= col <= e:
                return i
        for i, (s, _e, _) in enumerate(spans):
            if col < s:
                return i
        return len(spans) - 1 if spans else -1

    def move_word_at_cursor(self, delta: int) -> bool:
        ln, col, text = self._line_and_col()
        spans = self._word_spans(text)
        idx = self._word_idx_at(spans, col)
        target = idx + delta
        if idx < 0 or not (0 <= target < len(spans)):
            return False
        words = [w for _, _, w in spans]
        words[idx], words[target] = words[target], words[idx]
        new_line = " ".join(words)
        new_col = sum(len(w) + 1 for w in words[:target])
        self._text.edit_separator()
        self._text.replace(f"{ln}.0", f"{ln}.end", new_line)
        self._text.mark_set("insert", f"{ln}.{new_col}")
        self._emit_sync()
        return True

    def toggle_comma_at_cursor(self) -> bool:
        ln, col, text = self._line_and_col()
        spans = self._word_spans(text)
        idx = self._word_idx_at(spans, col)
        if idx < 0:
            return False
        words = [w for _, _, w in spans]
        tok = words[idx]
        if tok.endswith(","):
            words[idx] = tok[:-1]
        elif tok[-1:] not in (".", "!", "?", "。", "！", "？"):
            words[idx] = tok + ","
        else:
            return False
        new_line = " ".join(words)
        new_col = sum(len(w) + 1 for w in words[:idx])
        self._text.edit_separator()
        self._text.replace(f"{ln}.0", f"{ln}.end", new_line)
        self._text.mark_set("insert", f"{ln}.{new_col}")
        self._emit_sync()
        return True

    def split_at_cursor(self) -> None:
        ln, col, text = self._line_and_col()
        left = text[:col].rstrip()
        right = text[col:].lstrip()
        self._text.edit_separator()
        self._text.replace(f"{ln}.0", f"{ln}.end", f"{left}\n{right}")
        self._text.mark_set("insert", f"{ln + 1}.0")
        self._emit_sync()

    def merge_with_next(self, keep_space: bool) -> bool:
        ln, _col, cur = self._line_and_col()
        total = int(self._text.index("end-1c").split(".")[0])
        if ln >= total:
            return False
        nxt = self._text.get(f"{ln + 1}.0", f"{ln + 1}.end")
        sep = " " if keep_space else ""
        merged = f"{cur.rstrip()}{sep}{nxt.lstrip()}"
        self._text.edit_separator()
        self._text.replace(f"{ln}.0", f"{ln + 1}.end", merged)
        self._text.mark_set("insert", f"{ln}.{len(cur.rstrip())}")
        self._emit_sync()
        return True

    def undo(self) -> None:
        try:
            self._text.edit_undo()
            self._emit_sync()
        except tk.TclError:
            pass

    def redo(self) -> None:
        try:
            self._text.edit_redo()
            self._emit_sync()
        except tk.TclError:
            pass
