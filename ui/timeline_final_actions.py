from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import tkinter as tk
from tkinter import messagebox
from typing import Callable

import numpy as np

from core.final_output import FinalOutputPlan
from core.models import TimelineEntry
from ui.timeline_actions import run_tts_auto_async


FinalOutputCommit = Callable[
    [
        FinalOutputPlan,
        list[TimelineEntry],
        np.ndarray,
        int,
        tuple[str, float, float],
        list[TimelineEntry],
        np.ndarray | None,
        int,
        str,
    ],
    None,
]


class TimelineFinalActions:
    def _init_final_output_actions(
        self,
        prepare: Callable[[], FinalOutputPlan | None],
        commit: FinalOutputCommit,
    ) -> None:
        self._prepare_final_output = prepare
        self._commit_final_output = commit
        self._final_output: dict[str, str] | None = None
        self._previous_final_entries: list[TimelineEntry] | None = None
        self._previous_final_audio: np.ndarray | None = None
        self._previous_final_audio_sr = 16000
        self._previous_final_audio_path = ""
        self._final_generation_entries: list[TimelineEntry] = []

    def _build_final_bar(self) -> None:
        bar = tk.Frame(self, pady=2)
        bar.pack(fill=tk.X, pady=(0, 4))
        self._final_btn = tk.Button(
            bar,
            text="최종 TTS·WAV·자막·프로젝트 생성",
            command=self._start_final_output,
        )
        self._final_btn.pack(side=tk.LEFT, padx=(0, 6))
        self._restore_final_btn = tk.Button(
            bar,
            text="생성 전 타임라인 복원",
            command=self._restore_final_snapshot,
            state=tk.DISABLED,
        )
        self._restore_final_btn.pack(side=tk.LEFT)

    def _set_previous_final_snapshot(
        self,
        entries: list[TimelineEntry],
        audio: np.ndarray | None,
        sample_rate: int,
        audio_path: str,
    ) -> None:
        self._previous_final_entries = [replace(entry) for entry in entries]
        self._previous_final_audio = audio.copy() if audio is not None else None
        self._previous_final_audio_sr = sample_rate
        self._previous_final_audio_path = audio_path
        self._restore_final_btn.config(
            state=tk.NORMAL if entries else tk.DISABLED
        )

    def _invalidate_final_output(self) -> None:
        if self._final_output is None:
            return
        self._final_output = None
        self._previous_final_entries = None
        self._previous_final_audio = None
        self._previous_final_audio_path = ""
        self._restore_final_btn.config(state=tk.DISABLED)
        self._audio_pcm = None
        self._audio_path = ""
        self._audio_lbl.config(text="(외부 음성 없음)")

    def _start_final_output(self) -> None:
        if self._gen_busy or not self._entries or not self.confirm_draft():
            return
        if any(not entry.text.strip() for entry in self._entries):
            messagebox.showwarning(
                "빈 자막 행",
                "최종 출력을 만들기 전에 빈 자막 행을 채우세요.",
            )
            return
        if not self._voice_review_complete():
            pending = sum(
                not entry.voice_approved for entry in self._entries
            )
            messagebox.showwarning(
                "음성 검수 필요",
                f"최종 생성 전에 미승인 문장 {pending}개를 "
                "미리듣고 승인하세요.",
            )
            return
        if not messagebox.askyesno(
            "최종 TTS 생성",
            "모든 자막을 다시 합성해 타임라인을 바꾸고 WAV·자막·"
            "프로젝트 파일을 생성합니다. 계속하시겠습니까?",
        ):
            return
        plan = self._prepare_final_output()
        if plan is None:
            return
        self._gen_stop.clear()
        self._final_generation_entries = [
            replace(entry) for entry in self._entries
        ]
        previous_entries = [replace(entry) for entry in self._entries]
        previous_audio = (
            self._audio_pcm.copy() if self._audio_pcm is not None else None
        )
        previous_audio_sr = self._audio_sr
        previous_audio_path = self._audio_path
        config = self._get_cfg()
        self._set_busy(True)
        run_tts_auto_async(
            self._final_generation_entries,
            self._tts,
            config,
            self._gen_stop,
            on_progress=lambda msg: self.after(
                0, lambda: self._on_status(msg)
            ),
            on_done=lambda entries, audio, sr: self.after(
                0,
                lambda: self._finish_final_output(
                    plan,
                    entries,
                    audio,
                    sr,
                    config,
                    previous_entries,
                    previous_audio,
                    previous_audio_sr,
                    previous_audio_path,
                ),
            ),
            on_err=lambda msg: self.after(
                0, lambda: self._fail_final_output(msg)
            ),
        )

    def _finish_final_output(
        self,
        plan: FinalOutputPlan,
        entries: list[TimelineEntry],
        audio: np.ndarray,
        sample_rate: int,
        config: tuple[str, float, float],
        previous_entries: list[TimelineEntry],
        previous_audio: np.ndarray | None,
        previous_audio_sr: int,
        previous_audio_path: str,
    ) -> None:
        if self._gen_stop.is_set():
            self._fail_final_output("최종 TTS 생성이 취소되었습니다.")
            return
        if len(entries) != len(self._final_generation_entries):
            self._fail_final_output(
                "일부 자막의 음성 생성이 끝나지 않아 저장하지 않았습니다."
            )
            return
        if (
            self._voice_config() != config[:2]
            or not self._voice_review_complete(config[:2])
            or [entry.text for entry in entries]
            != [entry.text for entry in self._final_generation_entries]
        ):
            self._fail_final_output(
                "음성 설정 또는 자막이 검수 후 변경되어 저장하지 않았습니다."
            )
            return
        for entry, reviewed in zip(entries, previous_entries):
            entry.voice_previewed = reviewed.voice_previewed
            entry.voice_approved = reviewed.voice_approved
        self._commit_final_output(
            plan,
            entries,
            audio,
            sample_rate,
            config,
            previous_entries,
            previous_audio,
            previous_audio_sr,
            previous_audio_path,
        )

    def _fail_final_output(self, error: str) -> None:
        self._set_busy(False)
        messagebox.showerror("최종 TTS 생성 오류", error)

    def _restore_final_snapshot(self) -> None:
        entries = self._previous_final_entries
        if not entries or self._gen_busy:
            return
        if not messagebox.askyesno(
            "타임라인 복원",
            "최종 생성 전 타임라인과 음성으로 복원하시겠습니까?",
        ):
            return
        self.set_entries(
            [replace(entry) for entry in entries], invalidate_final=False
        )
        self._audio_pcm = (
            self._previous_final_audio.copy()
            if self._previous_final_audio is not None
            else None
        )
        self._audio_sr = self._previous_final_audio_sr
        self._audio_path = self._previous_final_audio_path
        self._audio_lbl.config(
            text=Path(self._audio_path).name or "(외부 음성 없음)"
        )
        self._final_output = None
        self._previous_final_entries = None
        self._previous_final_audio = None
        self._previous_final_audio_path = ""
        self._restore_final_btn.config(state=tk.DISABLED)
        self._on_status("최종 생성 전 타임라인과 음성을 복원했습니다.")
