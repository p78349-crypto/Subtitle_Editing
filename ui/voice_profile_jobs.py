from __future__ import annotations

from dataclasses import dataclass
import logging
import os
from pathlib import Path
import queue
import tempfile
import threading
import time
from typing import Callable
import wave

import numpy as np

from core.voice_sample import (
    MAX_SAMPLE_SECONDS,
    SAMPLE_RATE,
    TARGET_SAMPLE_SECONDS,
    load_audio_sample,
    suggest_sample_range,
)
from core.models import VoiceInfo
from tts import TTSManager

_LOG = logging.getLogger("SubtitleEditing.ui")


@dataclass(frozen=True)
class AudioLoaded:
    audio: np.ndarray
    suggested: tuple[float, float]
    status: str


@dataclass(frozen=True)
class JobProgress:
    percent: int
    stage: str


@dataclass(frozen=True)
class JobError:
    message: str


@dataclass(frozen=True)
class ProfileRegistered:
    voice_key: str
    voices: list[VoiceInfo]


VoiceProfileEvent = AudioLoaded | JobProgress | JobError | ProfileRegistered


class VoiceProfileJobs:
    """음성 파일 처리와 OpenVoice 등록을 UI 비동기로 실행한다."""

    def __init__(self, tts: TTSManager) -> None:
        self.events: queue.Queue[VoiceProfileEvent] = queue.Queue()
        self._tts = tts

    def load_file(self, path: Path) -> None:
        self._start(self._load_file, path)

    def record(self, stop_event: threading.Event) -> None:
        self._start(self._record_audio, stop_event)

    def register(
        self, path: Path, name: str, base_voice: str
    ) -> None:
        self._start(self._register_profile, path, name, base_voice)

    @staticmethod
    def write_sample(audio: np.ndarray) -> Path:
        fd, filename = tempfile.mkstemp(suffix="_voice_sample.wav")
        os.close(fd)
        path = Path(filename)
        pcm = np.rint(np.clip(audio, -1.0, 1.0) * 32767).astype("<i2")
        try:
            with wave.open(str(path), "wb") as wav:
                wav.setnchannels(1)
                wav.setsampwidth(2)
                wav.setframerate(SAMPLE_RATE)
                wav.writeframes(pcm.tobytes())
        except Exception:
            path.unlink(missing_ok=True)
            raise
        return path

    def _start(
        self, target: Callable[..., None], *args: object
    ) -> None:
        threading.Thread(
            target=target, args=args, daemon=True
        ).start()

    def _load_file(self, path: Path) -> None:
        try:
            audio, sample_rate = load_audio_sample(path)
            self._analyze(audio, sample_rate)
        except Exception as exc:
            _LOG.exception("음성 파일을 불러오지 못했습니다: %s", path)
            self.events.put(JobError(str(exc)))

    def _record_audio(self, stop_event: threading.Event) -> None:
        try:
            import sounddevice as sd

            max_samples = round(MAX_SAMPLE_SECONDS * SAMPLE_RATE)
            chunks: list[np.ndarray] = []
            sample_count = 0
            lock = threading.Lock()

            def receive(
                data: np.ndarray,
                frames: int,
                _time_info: object,
                status: object,
            ) -> None:
                del _time_info
                nonlocal sample_count
                if status:
                    _LOG.warning("마이크 입력 상태: %s", status)
                with lock:
                    remaining = max_samples - sample_count
                    if remaining <= 0:
                        stop_event.set()
                        return
                    chunk = data[:min(frames, remaining), 0].copy()
                    chunks.append(chunk)
                    sample_count += len(chunk)
                    if sample_count >= max_samples:
                        stop_event.set()

            with sd.InputStream(
                samplerate=SAMPLE_RATE,
                channels=1,
                dtype="float32",
                callback=receive,
            ):
                started = time.monotonic()
                while (
                    not stop_event.wait(0.1)
                    and time.monotonic() - started < MAX_SAMPLE_SECONDS
                ):
                    pass
            audio = np.concatenate(chunks) if chunks else np.empty(0)
            if len(audio) < round(10 * SAMPLE_RATE):
                raise ValueError("녹음은 최소 10초 이상이어야 합니다.")
            self._analyze(audio.astype(np.float32), SAMPLE_RATE)
        except Exception as exc:
            _LOG.exception("마이크 녹음 실패")
            self.events.put(JobError(str(exc)))

    def _analyze(self, audio: np.ndarray, sample_rate: int) -> None:
        try:
            suggested = suggest_sample_range(audio, sample_rate)
            status = "자동 추천 구간입니다. 듣고 필요하면 시간을 조정하세요."
        except Exception as exc:
            _LOG.warning("음성 구간 자동 추천 실패: %s", exc)
            end = min(TARGET_SAMPLE_SECONDS, len(audio) / sample_rate)
            suggested = (0.0, end)
            status = f"자동 추천 실패: {exc} 직접 구간을 확인해 주세요."
        self.events.put(AudioLoaded(audio, suggested, status))

    def _register_profile(
        self, path: Path, name: str, base_voice: str
    ) -> None:
        try:
            voice_key = self._tts.register_voice_profile(
                str(path),
                name,
                base_voice,
                on_progress=lambda percent, stage: self.events.put(
                    JobProgress(percent, stage)
                ),
            )
            voices = self._tts.list_voices(lang="ko")
            if voice_key not in {voice.key for voice in voices}:
                raise RuntimeError(
                    "목소리는 등록했지만 음성 목록에 나타나지 않습니다."
                )
            self.events.put(ProfileRegistered(voice_key, voices))
        except Exception as exc:
            _LOG.exception("OpenVoice 목소리 등록 실패")
            self.events.put(JobError(str(exc)))
