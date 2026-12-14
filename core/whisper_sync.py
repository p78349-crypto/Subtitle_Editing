from __future__ import annotations

from dataclasses import dataclass
from difflib import SequenceMatcher
import logging
from pathlib import Path
import re
from typing import Callable

import numpy as np

from core.models import TimelineEntry
from core.voice_storage import WHISPER_MODEL_ROOT

_LOG = logging.getLogger("SubtitleEditing.whisper")


@dataclass(frozen=True)
class WordStamp:
    """Whisper 단어 단위 타임스탬프."""

    text: str
    start_ms: int
    end_ms: int


def find_whisper_model() -> str:
    """로컬 faster-whisper 모델 경로 탐색 (없으면 기본 모델명 반환)."""
    local_model = WHISPER_MODEL_ROOT / "faster-whisper-large-v3-turbo"
    if (local_model / "model.bin").is_file():
        return str(local_model)
    return "large-v3-turbo"


def decode_audio_16k(audio_path: str | Path) -> tuple[np.ndarray, int]:
    """WAV/MP3 등 오디오를 16kHz mono float32 배열로 디코딩."""
    import av

    path = Path(audio_path)
    if not path.is_file():
        raise FileNotFoundError(f"오디오 파일을 찾을 수 없습니다: {path}")

    container = av.open(str(path))
    stream = container.streams.audio[0]
    resampler = av.AudioResampler(
        format="fltp", layout="mono", rate=16000
    )
    chunks: list[np.ndarray] = []
    for frame in container.decode(stream):
        for res in resampler.resample(frame):
            chunks.append(res.to_ndarray().reshape(-1))
    container.close()

    if not chunks:
        return np.zeros(0, dtype=np.float32), 16000
    audio = np.concatenate(chunks).astype(np.float32, copy=False)
    return audio, 16000


def _norm_chars(text: str) -> str:
    return re.sub(r"[^0-9A-Za-z가-힣ぁ-んァ-ヶ一-龥]", "", text).lower()


def transcribe_words(
    audio_16k: np.ndarray,
    lang: str = "ko",
    model_path: str | None = None,
    on_status: Callable[[str], None] | None = None,
) -> list[WordStamp]:
    """faster-whisper로 오디오의 단어별 타임스탬프를 추출."""
    from faster_whisper import WhisperModel

    target = model_path or find_whisper_model()
    if on_status:
        on_status("Whisper 모델 로드 중...")
    try:
        model = WhisperModel(
            target,
            device="auto",
            compute_type="auto",
            download_root=str(WHISPER_MODEL_ROOT),
        )
    except Exception as exc:
        _LOG.info("자동 장치 로드 실패, CPU int8 전환: %s", exc)
        model = WhisperModel(
            target,
            device="cpu",
            compute_type="int8",
            download_root=str(WHISPER_MODEL_ROOT),
        )

    if on_status:
        on_status("음성 인식 및 타임스탬프 추출 중...")
    segments, _ = model.transcribe(
        audio_16k, language=lang, word_timestamps=True, vad_filter=True
    )
    stamps: list[WordStamp] = []
    for seg in segments:
        words = getattr(seg, "words", None) or []
        if not words:
            stamps.append(
                WordStamp(
                    seg.text.strip(),
                    int(round(seg.start * 1000)),
                    int(round(seg.end * 1000)),
                )
            )
            continue
        for w in words:
            txt = (w.word or "").strip()
            if txt:
                stamps.append(
                    WordStamp(
                        txt,
                        int(round(w.start * 1000)),
                        int(round(w.end * 1000)),
                    )
                )
    _LOG.info("Whisper 단어 추출 완료: %d개", len(stamps))
    return stamps


def align_sentences_to_words(
    entries: list[TimelineEntry],
    stamps: list[WordStamp],
    total_dur_ms: int,
) -> list[TimelineEntry]:
    """사용자 문장을 Whisper 단어 타임스탬프에 강제 시퀀스 정렬."""
    if not entries:
        return []
    if not stamps:
        raise ValueError("음성에서 인식된 단어가 없어 싱크를 만들 수 없습니다.")

    w_chars: list[str] = []
    w_times: list[tuple[int, int]] = []
    for st in stamps:
        norm = _norm_chars(st.text)
        for ch in norm:
            w_chars.append(ch)
            w_times.append((st.start_ms, st.end_ms))

    u_chars: list[str] = []
    sent_ranges: list[tuple[int, int]] = []
    for e in entries:
        s_pos = len(u_chars)
        u_chars.extend(_norm_chars(e.text))
        sent_ranges.append((s_pos, len(u_chars)))

    matcher = SequenceMatcher(None, u_chars, w_chars, autojunk=False)
    u_to_w: dict[int, int] = {}
    for block in matcher.get_matching_blocks():
        for k in range(block.size):
            u_to_w[block.a + k] = block.b + k
    if not u_to_w:
        raise ValueError("입력 문장과 인식된 음성이 일치하지 않습니다.")

    raw_bounds: list[tuple[int | None, int | None]] = []
    for s_pos, e_pos in sent_ranges:
        matched = [u_to_w[idx] for idx in range(s_pos, e_pos) if idx in u_to_w]
        if matched:
            raw_bounds.append(
                (w_times[matched[0]][0], w_times[matched[-1]][1])
            )
        else:
            raw_bounds.append((None, None))

    result = _fill_missing_bounds(entries, raw_bounds, total_dur_ms)
    if any(entry.end_ms > total_dur_ms for entry in result):
        raise ValueError("싱크 결과가 음성 길이를 초과합니다. 문장을 확인하세요.")
    return result


def _fill_missing_bounds(
    entries: list[TimelineEntry],
    bounds: list[tuple[int | None, int | None]],
    total_dur_ms: int,
) -> list[TimelineEntry]:
    n = len(entries)
    max_ms = max(total_dur_ms, (bounds[-1][1] or 0) if bounds else 0, n * 500)
    resolved: list[tuple[int, int]] = [(0, 0)] * n

    idx = 0
    while idx < n:
        s_val, e_val = bounds[idx]
        if s_val is not None and e_val is not None:
            resolved[idx] = (s_val, max(s_val + 300, e_val))
            idx += 1
            continue
        run_end = idx
        while run_end < n and bounds[run_end][0] is None:
            run_end += 1
        left_ms = resolved[idx - 1][1] if idx > 0 else 0
        right_ms = bounds[run_end][0] if run_end < n else max_ms
        if right_ms is None or right_ms <= left_ms:
            right_ms = left_ms + (run_end - idx) * 1000
        step = max(300, (right_ms - left_ms) // max(1, run_end - idx))
        for j in range(idx, run_end):
            st = left_ms + (j - idx) * step
            en = min(right_ms, st + step) if j < run_end - 1 else right_ms
            resolved[j] = (st, max(st + 300, en))
        idx = run_end

    out: list[TimelineEntry] = []
    prev_end = 0
    for i, e in enumerate(entries):
        st, en = resolved[i]
        if st < prev_end:
            st = prev_end
        if en <= st:
            en = st + 400
        out.append(TimelineEntry(i, e.text, st, en))
        prev_end = en
    return out


def run_whisper_sync(
    audio_path: str | Path,
    entries: list[TimelineEntry],
    lang: str = "ko",
    on_status: Callable[[str], None] | None = None,
) -> tuple[list[TimelineEntry], np.ndarray, int]:
    """외부 오디오 디코딩 + Whisper 단어 추출 + 문장 싱크 정렬 일괄 실행."""
    if on_status:
        on_status("오디오 디코딩 중...")
    audio, sr = decode_audio_16k(audio_path)
    total_ms = int(round((len(audio) / float(max(1, sr))) * 1000))
    stamps = transcribe_words(audio, lang=lang, on_status=on_status)
    aligned = align_sentences_to_words(entries, stamps, total_ms)
    return aligned, audio, sr
