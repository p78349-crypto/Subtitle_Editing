from __future__ import annotations

from collections.abc import Callable
import logging
from pathlib import Path
import queue
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import wave

import numpy as np

from core.voice_sample import (
    SAMPLE_RATE,
    TARGET_SAMPLE_SECONDS,
    extract_sample,
)
from core.models import VoiceInfo
from tts import TTSManager
from ui.themes import Theme, apply_widget_theme
from ui.voice_profile_jobs import (
    AudioLoaded,
    JobError,
    JobProgress,
    ProfileRegistered,
    VoiceProfileJobs,
)

_LOG = logging.getLogger("SubtitleEditing.ui")
_BASE_VOICES = (
    ("여성 기본 음성", "ko-KR-SunHiNeural"),
    ("남성 기본 음성", "ko-KR-InJoonNeural"),
)


class VoiceProfileDialog(tk.Toplevel):
    """10~20초 음성 구간을 확인한 뒤 OpenVoice 프로필로 등록한다."""

    def __init__(
        self,
        parent: tk.Misc,
        tts: TTSManager,
        theme: Theme,
        on_changed: Callable[[str, list[VoiceInfo]], None],
        before_audio: Callable[[], None],
    ) -> None:
        super().__init__(parent)
        self.title("내 목소리 등록")
        self.geometry("570x340")
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()

        self._theme = theme
        self._on_changed = on_changed
        self._before_audio = before_audio
        self._audio: np.ndarray | None = None
        self._sample_path: Path | None = None
        self._busy = False
        self._recording = False
        self._record_stop = threading.Event()
        self._jobs = VoiceProfileJobs(tts)
        self._poll_id: str | None = None

        self.protocol("WM_DELETE_WINDOW", self._close)
        self._build_ui()
        apply_widget_theme(self, theme, theme.bg)
        self._update_buttons()
        self._poll_id = self.after(100, self._poll_events)

    def _build_ui(self) -> None:
        theme = self._theme
        self.configure(bg=theme.bg, padx=14, pady=12)

        name_row = tk.Frame(self, bg=theme.bg)
        name_row.pack(fill=tk.X, pady=(0, 8))
        tk.Label(name_row, text="목소리 이름", bg=theme.bg).pack(side=tk.LEFT)
        self._name = tk.StringVar()
        tk.Entry(name_row, textvariable=self._name, width=22).pack(
            side=tk.LEFT, padx=(8, 18)
        )
        tk.Label(name_row, text="기본 음역", bg=theme.bg).pack(side=tk.LEFT)
        self._base_voice = tk.StringVar(value=_BASE_VOICES[0][1])
        ttk.Combobox(
            name_row,
            textvariable=self._base_voice,
            values=[voice[1] for voice in _BASE_VOICES],
            state="readonly",
            width=25,
        ).pack(side=tk.LEFT, padx=8)

        tk.Label(
            self,
            text=(
                "녹음 또는 음성 파일을 선택하세요. 자동 추천 구간을 확인하고 "
                "시작·종료 시간을 조정할 수 있습니다."
            ),
            bg=theme.bg,
            wraplength=530,
            justify=tk.LEFT,
        ).pack(fill=tk.X, pady=(0, 10))

        source_row = tk.Frame(self, bg=theme.bg)
        source_row.pack(fill=tk.X, pady=(0, 10))
        self._import_button = tk.Button(
            source_row, text="음성 파일 불러오기", command=self._import_audio
        )
        self._import_button.pack(side=tk.LEFT, padx=(0, 6))
        self._record_button = tk.Button(
            source_row, text="마이크 녹음 (최대 20초)",
            command=self._start_recording,
        )
        self._record_button.pack(side=tk.LEFT, padx=6)
        self._stop_record_button = tk.Button(
            source_row, text="녹음 완료", command=self._stop_recording
        )
        self._stop_record_button.pack(side=tk.LEFT, padx=6)

        range_row = tk.Frame(self, bg=theme.bg)
        range_row.pack(fill=tk.X, pady=(0, 10))
        tk.Label(range_row, text="선택 구간 (초)", bg=theme.bg).pack(
            side=tk.LEFT
        )
        self._start = tk.StringVar(value="0.000")
        self._end = tk.StringVar(value=f"{TARGET_SAMPLE_SECONDS:.3f}")
        tk.Entry(range_row, textvariable=self._start, width=9).pack(
            side=tk.LEFT, padx=(10, 4)
        )
        tk.Label(range_row, text="~", bg=theme.bg).pack(side=tk.LEFT)
        tk.Entry(range_row, textvariable=self._end, width=9).pack(
            side=tk.LEFT, padx=(4, 8)
        )
        tk.Label(range_row, text="(10~20초)", bg=theme.bg).pack(side=tk.LEFT)

        self._status = tk.StringVar(value="음성 파일을 선택하거나 녹음하세요.")
        tk.Label(
            self,
            textvariable=self._status,
            bg=theme.bg,
            fg=theme.muted_fg,
            anchor=tk.W,
            wraplength=530,
        ).pack(fill=tk.X, expand=True, pady=(0, 10))

        action_row = tk.Frame(self, bg=theme.bg)
        action_row.pack(fill=tk.X, side=tk.BOTTOM)
        self._preview_button = tk.Button(
            action_row, text="선택 구간 듣기", command=self._preview
        )
        self._preview_button.pack(side=tk.LEFT)
        self._register_button = tk.Button(
            action_row, text="이 구간으로 목소리 등록",
            command=self._register,
        )
        self._register_button.pack(side=tk.LEFT, padx=8)
        tk.Button(action_row, text="닫기", command=self._close).pack(
            side=tk.RIGHT
        )

    def _update_buttons(self) -> None:
        source_state = (
            tk.DISABLED if self._busy or self._recording else tk.NORMAL
        )
        self._import_button.configure(state=source_state)
        self._record_button.configure(state=source_state)
        self._stop_record_button.configure(
            state=tk.NORMAL if self._recording else tk.DISABLED
        )
        sample_state = (
            tk.NORMAL
            if (
                self._audio is not None
                and not self._busy
                and not self._recording
            )
            else tk.DISABLED
        )
        self._preview_button.configure(state=sample_state)
        self._register_button.configure(state=sample_state)

    def _set_busy(self, busy: bool, message: str) -> None:
        self._busy = busy
        self._status.set(message)
        self._update_buttons()

    def _import_audio(self) -> None:
        path = filedialog.askopenfilename(
            parent=self,
            title="음성 파일 선택",
            filetypes=[
                ("음성 파일", "*.wav *.mp3 *.m4a *.flac *.ogg"),
                ("모든 파일", "*.*"),
            ],
        )
        if path:
            self._set_busy(True, "음성을 읽고 말소리 구간을 분석합니다...")
            self._jobs.load_file(Path(path))

    def _start_recording(self) -> None:
        self._record_stop.clear()
        self._recording = True
        self._status.set("녹음 중입니다. 10초 이상 읽은 뒤 녹음 완료를 누르세요.")
        self._update_buttons()
        self._jobs.record(self._record_stop)

    def _stop_recording(self) -> None:
        self._record_stop.set()
        self._stop_record_button.configure(state=tk.DISABLED)
        self._status.set("녹음을 마무리하고 있습니다...")

    def _preview(self) -> None:
        try:
            sample = self._selected_sample()
            import sounddevice as sd

            self._before_audio()
            sd.stop()
            sd.play(sample, samplerate=SAMPLE_RATE)
            self._status.set("선택한 구간을 재생합니다.")
        except Exception as exc:
            _LOG.exception("선택 구간 재생 실패")
            messagebox.showerror("음성 미리 듣기 실패", str(exc), parent=self)

    def _selected_sample(self) -> np.ndarray:
        if self._audio is None:
            raise ValueError("먼저 음성 파일을 불러오거나 녹음하세요.")
        try:
            start = float(self._start.get())
            end = float(self._end.get())
        except ValueError as exc:
            raise ValueError("시작·종료 시간은 숫자로 입력하세요.") from exc
        return extract_sample(self._audio, SAMPLE_RATE, start, end)

    def _register(self) -> None:
        name = self._name.get().strip()
        if not name:
            messagebox.showwarning(
                "목소리 이름", "등록할 목소리 이름을 입력하세요.", parent=self
            )
            return
        try:
            sample = self._selected_sample()
            sample_path = VoiceProfileJobs.write_sample(sample)
        except (OSError, ValueError, wave.Error) as exc:
            messagebox.showerror("음성 구간 확인", str(exc), parent=self)
            return

        if self._sample_path is not None:
            self._sample_path.unlink(missing_ok=True)
        self._sample_path = sample_path
        self._set_busy(True, "OpenVoice 목소리 프로필을 등록합니다...")
        base_voice = self._base_voice.get()
        self._jobs.register(sample_path, name, base_voice)

    def _poll_events(self) -> None:
        try:
            while True:
                event = self._jobs.events.get_nowait()
                if isinstance(event, AudioLoaded):
                    self._audio = event.audio
                    self._start.set(f"{event.suggested[0]:.3f}")
                    self._end.set(f"{event.suggested[1]:.3f}")
                    self._recording = False
                    self._set_busy(False, event.status)
                elif isinstance(event, JobProgress):
                    self._status.set(f"{event.stage} ({event.percent}%)")
                elif isinstance(event, ProfileRegistered):
                    self._set_busy(False, "목소리 등록을 완료했습니다.")
                    self._on_changed(event.voice_key, event.voices)
                    self._close()
                    return
                elif isinstance(event, JobError):
                    self._recording = False
                    self._set_busy(False, event.message)
                    messagebox.showerror(
                        "목소리 등록/불러오기 실패",
                        event.message,
                        parent=self,
                    )
        except queue.Empty:
            pass
        self._poll_id = self.after(100, self._poll_events)

    def _close(self) -> None:
        if self._busy or self._recording:
            messagebox.showinfo(
                "작업 중", "현재 작업이 끝난 뒤 창을 닫을 수 있습니다.",
                parent=self,
            )
            return
        if self._poll_id is not None:
            self.after_cancel(self._poll_id)
            self._poll_id = None
        if self._sample_path is not None:
            self._sample_path.unlink(missing_ok=True)
        self.destroy()
