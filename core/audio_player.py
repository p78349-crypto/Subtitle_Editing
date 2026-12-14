from __future__ import annotations

from concurrent.futures import Future, ThreadPoolExecutor
import logging
import threading
import time
from typing import Callable

import numpy as np

from core.models import SentenceItem
from tts import TTSManager

_LOG = logging.getLogger("SubtitleEditing.player")


def _play_pcm(
    audio: np.ndarray,
    sr: int,
    stop_evt: threading.Event,
    pause_evt: threading.Event,
) -> bool:
    if len(audio) == 0:
        return True
    import sounddevice as sd

    pcm = np.asarray(audio, dtype=np.float32).reshape(-1, 1)
    chunk_size = max(1, int(sr * 0.05))
    with sd.OutputStream(samplerate=sr, channels=1, dtype="float32") as stream:
        for start in range(0, len(pcm), chunk_size):
            while pause_evt.is_set():
                if stop_evt.wait(0.05):
                    return False
            if stop_evt.is_set():
                return False
            stream.write(pcm[start:start + chunk_size])
    return not stop_evt.is_set()


class AudioPlayer:
    """저사양 환경용 경량 프리페치 TTS 재생기."""

    def __init__(
        self,
        tts: TTSManager,
        on_position: Callable[[int], None],
        on_status: Callable[[str], None],
        on_finished: Callable[[], None],
    ) -> None:
        self._tts = tts
        self._on_position = on_position
        self._on_status = on_status
        self._on_finished = on_finished
        self._voice_key = "edge:ko-KR-SunHiNeural"
        self._speed = 1.0
        self._pause_sec = 0.2
        self._stop_evt = threading.Event()
        self._pause_evt = threading.Event()
        self._thread: threading.Thread | None = None

    def configure(
        self, voice_key: str, speed: float, pause_sec: float = 0.2
    ) -> None:
        self._voice_key = voice_key
        self._speed = max(0.5, min(2.0, speed))
        self._pause_sec = max(0.0, min(2.0, pause_sec))

    @property
    def is_playing(self) -> bool:
        t = self._thread
        return bool(t and t.is_alive() and not self._pause_evt.is_set())

    def play_single(
        self,
        index: int,
        text: str,
        on_complete: Callable[[int], None] | None = None,
    ) -> None:
        """선택 문장 1개만 즉시 합성·재생."""
        self.stop()
        if not text.strip():
            return
        self._stop_evt = threading.Event()
        self._pause_evt = threading.Event()
        self._thread = threading.Thread(
            target=self._run_single,
            args=(index, text, self._stop_evt, self._pause_evt, on_complete),
            daemon=True,
        )
        self._thread.start()

    def play_pcm_slice(
        self,
        index: int,
        audio: np.ndarray,
        sr: int,
        start_ms: int,
        end_ms: int,
    ) -> None:
        """외부 오디오의 [start_ms, end_ms] 구간만 재생."""
        self.stop()
        s = max(0, int((start_ms / 1000.0) * sr))
        e = min(len(audio), int((end_ms / 1000.0) * sr))
        if e <= s:
            return
        self._stop_evt = threading.Event()
        self._pause_evt = threading.Event()
        self._thread = threading.Thread(
            target=self._run_pcm_slice,
            args=(index, audio[s:e], sr, self._stop_evt, self._pause_evt),
            daemon=True,
        )
        self._thread.start()

    def _run_pcm_slice(
        self, index: int, pcm: np.ndarray, sr: int,
        stop_evt: threading.Event, pause_evt: threading.Event,
    ) -> None:
        self._on_status(f"{index + 1}번 구간 재생 중")
        completed = False
        try:
            completed = _play_pcm(pcm, sr, stop_evt, pause_evt)
        except Exception as exc:
            _LOG.error("구간 재생 오류: %s", exc)
            self._on_status(f"재생 오류: {exc}")
        finally:
            if completed and not stop_evt.is_set():
                self._on_finished()

    def play_sequence(
        self, start_idx: int, get_items: Callable[[], list[SentenceItem]]
    ) -> None:
        """시작 인덱스부터 끝까지 다음 1문장 프리페치로 연속 재생."""
        self.stop()
        self._stop_evt = threading.Event()
        self._pause_evt = threading.Event()
        self._thread = threading.Thread(
            target=self._run_sequence,
            args=(start_idx, get_items, self._stop_evt, self._pause_evt),
            daemon=True,
        )
        self._thread.start()

    def toggle_pause(self) -> bool:
        """일시정지 토글. 반환값은 현재 일시정지 여부."""
        if self._pause_evt.is_set():
            self._pause_evt.clear()
            return False
        self._pause_evt.set()
        return True

    def stop(self) -> None:
        self._stop_evt.set()
        self._pause_evt.clear()
        try:
            import sounddevice as sd

            sd.stop()
        except Exception as exc:
            _LOG.info("sounddevice 정지 알림: %s", exc)
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.5)
        self._thread = None

    def _run_single(
        self, index: int, text: str, stop_evt: threading.Event,
        pause_evt: threading.Event,
        on_complete: Callable[[int], None] | None = None,
    ) -> None:
        self._on_position(index)
        self._on_status(f"{index + 1}번 문장 음성 생성 중...")
        completed = False
        try:
            audio, sr = self._tts.synthesize(
                self._voice_key, text, speed=self._speed
            )
            if stop_evt.is_set():
                return
            if not len(audio):
                raise RuntimeError("생성된 음성이 비어 있습니다.")
            self._on_status(f"{index + 1}번 문장 재생 중")
            completed = _play_pcm(audio, sr, stop_evt, pause_evt)
        except Exception as exc:
            _LOG.error("단일 문장 재생 오류: %s", exc)
            self._on_status(f"재생 오류: {exc}")
        finally:
            if completed and not stop_evt.is_set():
                self._on_finished()
                if on_complete is not None:
                    on_complete(index)

    def _run_sequence(
        self, start_idx: int, get_items: Callable[[], list[SentenceItem]],
        stop_evt: threading.Event, pause_evt: threading.Event,
    ) -> None:
        pool = ThreadPoolExecutor(max_workers=1)
        next_fut: Future[tuple[np.ndarray, int]] | None = None
        next_idx = -1
        idx = start_idx
        completed = False
        try:
            while not stop_evt.is_set():
                while pause_evt.is_set():
                    if stop_evt.is_set():
                        return
                    self._on_status("일시정지")
                    time.sleep(0.1)
                items = get_items()
                if idx >= len(items):
                    break
                text = items[idx].text.strip()
                if not text:
                    idx += 1
                    continue

                self._on_position(idx)
                self._on_status(f"{idx + 1}/{len(items)} 문장 준비 중...")
                if next_fut is not None and next_idx == idx:
                    fut = next_fut
                else:
                    fut = pool.submit(
                        self._tts.synthesize,
                        self._voice_key,
                        text,
                        self._speed,
                    )

                if idx + 1 < len(items) and items[idx + 1].text.strip():
                    next_idx = idx + 1
                    next_fut = pool.submit(
                        self._tts.synthesize,
                        self._voice_key,
                        items[next_idx].text.strip(),
                        self._speed,
                    )
                else:
                    next_fut = None

                audio, sr = fut.result()
                if stop_evt.is_set():
                    break
                if not len(audio):
                    raise RuntimeError("생성된 음성이 비어 있습니다.")
                self._on_status(f"{idx + 1}/{len(items)} 문장 재생 중")
                done = _play_pcm(audio, sr, stop_evt, pause_evt)
                if not done:
                    break
                if self._pause_sec > 0:
                    time.sleep(self._pause_sec)
                idx += 1
            completed = not stop_evt.is_set()
        except Exception as exc:
            _LOG.error("연속 재생 오류: %s", exc)
            self._on_status(f"재생 오류: {exc}")
        finally:
            pool.shutdown(wait=False, cancel_futures=True)
            if completed and not stop_evt.is_set():
                self._on_finished()
