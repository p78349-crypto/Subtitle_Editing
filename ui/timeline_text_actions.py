from __future__ import annotations

import logging
import tkinter as tk
from tkinter import messagebox

from core.text_transfer import move_text_between_rows
from core.timeline_service import parse_tc
from ui.timeline_actions import export_preserved_subtitle_dialog

_LOG = logging.getLogger("SubtitleEditing.tl_text")


class TimelineTextActions:
    def _init_text_actions(self) -> None:
        self._subtitle_source: dict[str, str] | None = None
        self._text_undo: list[list[str]] = []
        self._text_redo: list[list[str]] = []

    def _build_source_export_button(self, parent: tk.Widget) -> None:
        self._source_export_btn = tk.Button(
            parent,
            text="원본 형식 저장",
            command=self._export_source,
            state=tk.DISABLED,
        )
        self._source_export_btn.pack(side=tk.RIGHT, padx=4)

    def _build_text_move_bar(self) -> None:
        bar = tk.Frame(self, pady=2)
        bar.pack(fill=tk.X)
        self._move_up_btn = tk.Button(
            bar,
            text="선택/전체 텍스트 위로 이동",
            command=lambda: self._move_text(-1),
        )
        self._move_up_btn.pack(side=tk.LEFT, padx=(0, 4))
        self._move_down_btn = tk.Button(
            bar,
            text="선택/전체 텍스트 아래로 이동",
            command=lambda: self._move_text(1),
        )
        self._move_down_btn.pack(side=tk.LEFT, padx=4)
        self._undo_text_btn = tk.Button(
            bar, text="텍스트 이동 취소", command=self._undo_text_move
        )
        self._undo_text_btn.pack(side=tk.RIGHT, padx=4)
        self._redo_text_btn = tk.Button(
            bar, text="텍스트 이동 다시 실행", command=self._redo_text_move
        )
        self._redo_text_btn.pack(side=tk.RIGHT, padx=4)
        self._update_text_action_states()

    def set_subtitle_source(
        self, source: dict[str, str] | None
    ) -> None:
        self._subtitle_source = dict(source) if source else None
        state = tk.NORMAL if source else tk.DISABLED
        self._source_export_btn.config(state=state)
        converted_state = tk.DISABLED if source else tk.NORMAL
        for button in self._converted_export_buttons:
            button.config(state=converted_state)
        self._update_text_action_states()

    def _update_text_action_states(self) -> None:
        active = self._subtitle_source is not None and not self._gen_busy
        self._move_up_btn.config(
            state=tk.NORMAL if active else tk.DISABLED
        )
        self._move_down_btn.config(
            state=tk.NORMAL if active else tk.DISABLED
        )
        self._undo_text_btn.config(
            state=tk.NORMAL if active and self._text_undo else tk.DISABLED
        )
        self._redo_text_btn.config(
            state=tk.NORMAL if active and self._text_redo else tk.DISABLED
        )

    def _on_select(self, _event: tk.Event) -> None:
        selection = self._tree.selection()
        if not selection or int(selection[0]) == self._selected_idx:
            return
        index = int(selection[0])
        if self._gen_busy or not self.confirm_draft():
            if self._selected_idx >= 0:
                self._tree.selection_set(str(self._selected_idx))
            return
        self._tree.selection_set(str(index))
        self._load_row_fields(index)

    def _move_text(self, delta: int) -> None:
        source_idx = self._selected_idx
        if (
            self._gen_busy
            or self._subtitle_source is None
            or not 0 <= source_idx < len(self._entries)
        ):
            return
        target_idx = source_idx + delta
        try:
            if not 0 <= target_idx < len(self._entries):
                raise ValueError("가장자리 행에서는 이동할 이웃 행이 없습니다.")
            if (
                parse_tc(self._start_var.get())
                != self._entries[source_idx].start_ms
                or parse_tc(self._end_var.get())
                != self._entries[source_idx].end_ms
            ):
                raise ValueError(
                    "미적용 시간 변경이 있습니다. 시간을 먼저 적용하거나 "
                    "되돌린 뒤 텍스트를 이동하세요."
                )
            selection = None
            if self._text_entry.selection_present():
                selection = (
                    self._text_entry.index("sel.first"),
                    self._text_entry.index("sel.last"),
                )
            updated = move_text_between_rows(
                self._entries,
                source_idx,
                target_idx,
                selection,
                self._txt_var.get(),
            )
        except ValueError as exc:
            messagebox.showwarning("텍스트 이동", str(exc))
            return
        self._text_undo.append([entry.text for entry in self._entries])
        self._text_redo.clear()
        self._invalidate_final_output()
        changed = [
            index
            for index, (old, new) in enumerate(zip(self._entries, updated))
            if old.text != new.text
        ]
        self._entries = updated
        self._invalidate_voice_reviews(changed)
        self._refresh_tree(target_idx)
        self._on_status("타임라인 사이 텍스트를 이동했습니다.")

    def _restore_texts(self, texts: list[str]) -> None:
        self._invalidate_final_output()
        changed = []
        for index, (entry, text) in enumerate(zip(self._entries, texts)):
            if entry.text != text:
                changed.append(index)
            entry.text = text
        self._invalidate_voice_reviews(changed)
        self._refresh_tree(self._selected_idx)

    def _undo_text_move(self) -> None:
        if not self._text_undo or self._gen_busy:
            return
        self._text_redo.append([entry.text for entry in self._entries])
        self._restore_texts(self._text_undo.pop())

    def _redo_text_move(self) -> None:
        if not self._text_redo or self._gen_busy:
            return
        self._text_undo.append([entry.text for entry in self._entries])
        self._restore_texts(self._text_redo.pop())

    def _export_source(self) -> None:
        if self._subtitle_source is None:
            return
        if any(not entry.text.strip() for entry in self._entries):
            messagebox.showwarning(
                "빈 자막 행",
                "원본 형식으로 저장하기 전에 빈 자막 행을 채우세요.",
            )
            return
        try:
            msg = export_preserved_subtitle_dialog(
                self._subtitle_source, self._entries
            )
        except (OSError, ValueError) as exc:
            _LOG.exception("원본 형식 자막 저장 실패")
            messagebox.showerror("자막 저장 오류", str(exc))
            return
        if msg:
            self._on_status(msg)
