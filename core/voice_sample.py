from __future__ import annotations

from collections.abc import Sequence
import math
from pathlib import Path

import numpy as np

from core.whisper_sync import decode_audio_16k

SAMPLE_RATE = 16000
MIN_SAMPLE_SECONDS = 10.0
MAX_SAMPLE_SECONDS = 20.0
TARGET_SAMPLE_SECONDS = 15.0


def load_audio_sample(path: str | Path) -> tuple[np.ndarray, int]:
    audio, sample_rate = decode_audio_16k(path)
    if sample_rate != SAMPLE_RATE or audio.ndim != 1 or not audio.size:
        raise ValueError("오디오 파일에서 사용할 음성을 읽지 못했습니다.")
    if not np.isfinite(audio).all():
        raise ValueError("오디오 파일에 유효하지 않은 샘플이 있습니다.")
    if len(audio) < round(MIN_SAMPLE_SECONDS * sample_rate):
        raise ValueError("음성 샘플은 최소 10초 이상이어야 합니다.")
    return np.ascontiguousarray(audio, dtype=np.float32), sample_rate


def suggest_sample_range(
    audio: np.ndarray, sample_rate: int
) -> tuple[float, float]:
    if sample_rate != SAMPLE_RATE:
        raise ValueError("자동 구간 분석은 16kHz 오디오가 필요합니다.")
    from faster_whisper.vad import get_speech_timestamps

    segments = get_speech_timestamps(
        audio, sampling_rate=sample_rate
    )
    return choose_speech_window(len(audio), sample_rate, segments)


def choose_speech_window(
    total_samples: int,
    sample_rate: int,
    segments: Sequence[dict[str, int]],
) -> tuple[float, float]:
    if sample_rate <= 0 or total_samples < 0:
        raise ValueError("오디오 길이 또는 샘플레이트가 올바르지 않습니다.")
    duration = total_samples / sample_rate
    if duration < MIN_SAMPLE_SECONDS:
        raise ValueError("음성 샘플은 최소 10초 이상이어야 합니다.")
    if not segments:
        raise ValueError("말소리 구간을 찾지 못했습니다.")

    window_seconds = min(TARGET_SAMPLE_SECONDS, duration)
    window_samples = round(window_seconds * sample_rate)
    max_start = total_samples - window_samples
    step = max(1, sample_rate // 2)
    candidates = set(range(0, max_start + 1, step))
    candidates.add(max_start)
    intervals = []
    for segment in segments:
        start = max(0, min(total_samples, int(segment["start"])))
        end = max(0, min(total_samples, int(segment["end"])))
        if end > start:
            intervals.append((start, end))
            candidates.add(min(max_start, start))
            candidates.add(min(max_start, max(0, end - window_samples)))
    if not intervals:
        raise ValueError("유효한 말소리 구간을 찾지 못했습니다.")

    start_sample = max(
        candidates,
        key=lambda start: (
            _speech_overlap(start, start + window_samples, intervals),
            -start,
        ),
    )
    return (
        start_sample / sample_rate,
        (start_sample + window_samples) / sample_rate,
    )


def _speech_overlap(
    start: int,
    end: int,
    intervals: Sequence[tuple[int, int]],
) -> int:
    return sum(
        max(0, min(end, segment_end) - max(start, segment_start))
        for segment_start, segment_end in intervals
    )


def extract_sample(
    audio: np.ndarray,
    sample_rate: int,
    start_seconds: float,
    end_seconds: float,
) -> np.ndarray:
    if sample_rate != SAMPLE_RATE or audio.ndim != 1:
        raise ValueError("음성 샘플 형식이 올바르지 않습니다.")
    if not math.isfinite(start_seconds) or not math.isfinite(end_seconds):
        raise ValueError("선택 구간 시간이 올바르지 않습니다.")
    duration = end_seconds - start_seconds
    if not MIN_SAMPLE_SECONDS <= duration <= MAX_SAMPLE_SECONDS:
        raise ValueError("선택 구간은 10초 이상 20초 이하여야 합니다.")
    if start_seconds < 0 or end_seconds > len(audio) / sample_rate:
        raise ValueError("선택 구간이 음성 파일 범위를 벗어났습니다.")
    start = round(start_seconds * sample_rate)
    end = round(end_seconds * sample_rate)
    if end <= start:
        raise ValueError("선택한 음성 구간이 비어 있습니다.")
    sample = np.ascontiguousarray(audio[start:end], dtype=np.float32)
    if not sample.size or not np.isfinite(sample).all():
        raise ValueError("선택 구간에 유효한 음성이 없습니다.")
    return sample
