from __future__ import annotations

from tkinter import messagebox
import tkinter as tk
from typing import Callable

from core.models import TimelineEntry

VoicePreview = Callable[[int, str, Callable[[int], None]], None]


class TimelineVoiceReviewActions:
    def _init_voice_review(self, on_preview_voice: VoicePreview) -> None:
        self._on_preview_voice = on_preview_voice
        voice, speed, _pause = self._get_cfg()
        self._voice_review_config = (voice, speed)

    def _build_voice_review_bar(self) -> None:
        bar = tk.Frame(self, pady=2)
        bar.pack(fill=tk.X, pady=(0, 4))
        self._voice_preview_btn = tk.Button(
            bar,
            text="선택 문장 AI 음성 미리듣기",
            command=self._preview_selected_voice,
        )
        self._voice_preview_btn.pack(side=tk.LEFT, padx=(0, 4))
        self._voice_approve_btn = tk.Button(
            bar,
            text="현재 음성 승인",
            command=self._approve_selected_voice,
            state=tk.DISABLED,
        )
        self._voice_approve_btn.pack(side=tk.LEFT, padx=4)
        self._voice_review_status = tk.Label(bar, anchor=tk.W)
        self._voice_review_status.pack(side=tk.LEFT, padx=8)

    def _on_voice_config_changed(self, voice: str, speed: float) -> None:
        config = (voice, speed)
        if config != self._voice_review_config:
            entries = list(self._entries)
            entries.extend(getattr(self, "_previous_final_entries", []) or [])
            for entry in entries:
                entry.voice_previewed = False
                entry.voice_approved = False
            self._voice_review_config = config
            self._on_status("음성 설정이 바뀌어 기존 음성 검수를 초기화했습니다.")
        self._refresh_voice_review_status()

    def _preview_selected_voice(self) -> None:
        index = self._selected_idx
        if self._gen_busy or not 0 <= index < len(self._entries):
            return
        entry = self._entries[index]
        entry.voice_previewed = False
        entry.voice_approved = False
        text = entry.text
        config = self._voice_config()
        self._refresh_voice_review_status()

        def completed(completed_index: int) -> None:
            self.after(
                0,
                lambda: self._finish_voice_preview(
                    completed_index, entry, text, config
                ),
            )

        self._on_preview_voice(index, text, completed)

    def _finish_voice_preview(
        self,
        index: int,
        entry: TimelineEntry,
        text: str,
        config: tuple[str, float],
    ) -> None:
        if (
            index < 0
            or index >= len(self._entries)
            or self._entries[index] is not entry
            or self._entries[index].text != text
            or self._voice_config() != config
        ):
            self._refresh_voice_review_status()
            return
        self._entries[index].voice_previewed = True
        self._entries[index].voice_approved = False
        self._on_status(f"{index + 1}번 문장 미리듣기 완료. 음성을 승인하세요.")
        self._refresh_voice_review_status()

    def _approve_selected_voice(self) -> None:
        index = self._selected_idx
        if self._gen_busy or not 0 <= index < len(self._entries):
            return
        entry = self._entries[index]
        if not entry.voice_previewed:
            messagebox.showwarning(
                "미리듣기 필요", "선택 문장의 AI 음성을 먼저 들어보세요."
            )
            return
        if self._voice_config() != self._voice_review_config:
            self._on_voice_config_changed(*self._voice_config())
            return
        entry.voice_approved = True
        self._on_status(f"{index + 1}번 문장의 AI 음성을 승인했습니다.")
        self._refresh_voice_review_status()

    def _invalidate_voice_reviews(self, indices: list[int]) -> None:
        for index in indices:
            if 0 <= index < len(self._entries):
                entry = self._entries[index]
                entry.voice_previewed = False
                entry.voice_approved = False
        self._refresh_voice_review_status()

    def _voice_config(self) -> tuple[str, float]:
        voice, speed, _pause = self._get_cfg()
        return voice, speed

    def _voice_review_complete(
        self, config: tuple[str, float] | None = None
    ) -> bool:
        selected_config = config or self._voice_config()
        return bool(self._entries) and (
            selected_config == self._voice_review_config
            and all(
                entry.voice_previewed and entry.voice_approved
                for entry in self._entries
            )
        )

    def _refresh_voice_review_status(self) -> None:
        if not hasattr(self, "_voice_review_status"):
            return
        total = len(self._entries)
        approved = sum(entry.voice_approved for entry in self._entries)
        selected = (
            self._entries[self._selected_idx]
            if 0 <= self._selected_idx < total
            else None
        )
        if selected is None:
            selected_status = "선택된 문장 없음"
        elif selected.voice_approved:
            selected_status = "선택 문장 승인 완료"
        elif selected.voice_previewed:
            selected_status = "선택 문장 승인 대기"
        else:
            selected_status = "선택 문장 미리듣기 필요"
        self._voice_review_status.config(
            text=f"음성 검수 {approved}/{total} | {selected_status}"
        )
        ready = not self._gen_busy and selected is not None
        self._voice_preview_btn.config(
            state=tk.NORMAL if ready else tk.DISABLED
        )
        self._voice_approve_btn.config(
            state=(
                tk.NORMAL
                if ready
                and selected is not None
                and selected.voice_previewed
                and not selected.voice_approved
                and self._voice_config() == self._voice_review_config
                else tk.DISABLED
            )
        )
        self._final_btn.config(
            state=(
                tk.NORMAL
                if not self._gen_busy and self._voice_review_complete()
                else tk.DISABLED
            )
        )
