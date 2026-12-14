from __future__ import annotations

from difflib import SequenceMatcher
from io import BytesIO
import logging
from pathlib import Path
import re
from typing import Callable
import wave

import numpy as np

from core.models import SentenceItem, TimelineEntry
from tts import TTSManager

_LOG = logging.getLogger("SubtitleEditing.timeline")
_TC_RE = re.compile(
    r"^(?:(\d+):)?(\d{1,2}):(\d{1,2})(?:[,.](\d{1,3}))?$"
)


def format_tc(ms: int, sep: str = ",") -> str:
    """밀리초를 HH:MM:SS,mmm (또는 .mmm) 문자열로 변환."""
    clamped = max(0, int(ms))
    h = clamped // 3_600_000
    m = (clamped % 3_600_000) // 60_000
    s = (clamped % 60_000) // 1_000
    rem = clamped % 1_000
    return f"{h:02d}:{m:02d}:{s:02d}{sep}{rem:03d}"


def parse_tc(raw: str) -> int:
    """타임코드(HH:MM:SS,mmm / MM:SS.mmm / 초.밀리초)를 ms로 파싱."""
    txt = raw.strip()
    if not txt:
        raise ValueError("타임코드가 비어 있습니다.")
    m = _TC_RE.match(txt)
    if m:
        h = int(m.group(1) or 0)
        mins = int(m.group(2))
        secs = int(m.group(3))
        ms_str = (m.group(4) or "0").ljust(3, "0")[:3]
        return ((h * 3600) + (mins * 60) + secs) * 1000 + int(ms_str)
    try:
        return max(0, int(round(float(txt) * 1000)))
    except ValueError as exc:
        raise ValueError(f"잘못된 타임코드 형식: {raw}") from exc


def sync_entries_with_sentences(
    sentences: list[SentenceItem],
    existing: list[TimelineEntry],
) -> list[TimelineEntry]:
    """1단계 문장 목록으로 타임라인을 동기화 (동일 문장은 기존 시간 유지)."""
    texts = [s.text.strip() for s in sentences if s.text.strip()]
    out = [TimelineEntry(i, text, 0, 0) for i, text in enumerate(texts)]
    matcher = SequenceMatcher(
        None, [e.text for e in existing], texts, autojunk=False
    )
    for tag, old_start, old_end, new_start, new_end in matcher.get_opcodes():
        if tag != "equal" and not (
            tag == "replace" and old_end - old_start == new_end - new_start
        ):
            continue
        for offset in range(new_end - new_start):
            old = existing[old_start + offset]
            new = out[new_start + offset]
            new.start_ms, new.end_ms = old.start_ms, old.end_ms
    return out


def _resample_linear(
    audio: np.ndarray, src_sr: int, dst_sr: int
) -> np.ndarray:
    if src_sr == dst_sr or len(audio) == 0:
        return audio
    new_len = max(1, int(round(len(audio) * dst_sr / float(src_sr))))
    xp = np.linspace(0.0, 1.0, len(audio), endpoint=False)
    x = np.linspace(0.0, 1.0, new_len, endpoint=False)
    return np.interp(x, xp, audio).astype(np.float32, copy=False)


def build_tts_timeline_with_audio(
    entries: list[TimelineEntry],
    tts: TTSManager,
    voice_key: str,
    speed: float,
    pause_sec: float,
    on_progress: Callable[[int, int], None] | None = None,
    should_stop: Callable[[], bool] | None = None,
) -> tuple[list[TimelineEntry], np.ndarray, int]:
    """문장별 TTS 길이로 타임라인을 생성하고 전체 합성 음성도 함께 반환."""
    cursor_frames = 0
    total = len(entries)
    out: list[TimelineEntry] = []
    chunks: list[np.ndarray] = []
    target_sr = 24000

    for i, entry in enumerate(entries):
        if should_stop and should_stop():
            break
        if on_progress:
            on_progress(i + 1, total)
        audio, sr = tts.synthesize(voice_key, entry.text, speed=speed)
        if sr <= 0 or len(audio) == 0:
            raise ValueError(f"{i + 1}번 문장의 음성을 생성하지 못했습니다.")
        if i == 0 and sr > 0:
            target_sr = sr
        pcm = _resample_linear(audio, sr, target_sr)
        min_frames = int(np.ceil(target_sr * 0.4))
        if len(pcm) < min_frames:
            pcm = np.pad(pcm, (0, min_frames - len(pcm)))
        start_ms = round(cursor_frames * 1000 / target_sr)
        cursor_frames += len(pcm)
        end_ms = round(cursor_frames * 1000 / target_sr)
        out.append(TimelineEntry(i, entry.text, start_ms, end_ms))
        chunks.append(pcm)
        if pause_sec > 0 and i < total - 1:
            gap_frames = max(0, int(round(target_sr * pause_sec)))
            chunks.append(np.zeros(gap_frames, dtype=np.float32))
            cursor_frames += gap_frames
    full_audio = (
        np.concatenate(chunks).astype(np.float32, copy=False)
        if chunks
        else np.zeros(0, dtype=np.float32)
    )
    _LOG.info("TTS 타임라인+음성 생성 완료: %d건", len(out))
    return out, full_audio, target_sr


def build_tts_timeline(
    entries: list[TimelineEntry],
    tts: TTSManager,
    voice_key: str,
    speed: float,
    pause_sec: float,
    on_progress: Callable[[int, int], None] | None = None,
    should_stop: Callable[[], bool] | None = None,
) -> list[TimelineEntry]:
    """각 문장의 실제 TTS 길이를 측정해 연속 타임라인을 생성."""
    out, _, _ = build_tts_timeline_with_audio(
        entries, tts, voice_key, speed, pause_sec, on_progress, should_stop
    )
    return out


def encode_wav(audio: np.ndarray, sr: int) -> bytes:
    """float32 mono 배열을 16-bit PCM WAV 바이트로 변환."""
    if sr <= 0 or audio.ndim != 1:
        raise ValueError("WAV 음성 데이터가 올바르지 않습니다.")
    clipped = np.clip(audio, -1.0, 1.0)
    pcm_i16 = (clipped * 32767.0).astype("<i2")
    buffer = BytesIO()
    with wave.open(buffer, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(int(sr))
        wf.writeframes(pcm_i16.tobytes())
    return buffer.getvalue()


def save_wav_file(
    audio: np.ndarray, sr: int, file_path: str | Path
) -> Path:
    """float32 mono 배열을 16-bit PCM WAV 파일로 저장."""
    path = Path(file_path)
    path.write_bytes(encode_wav(audio, sr))
    _LOG.info("합성 음성 WAV 저장 완료: %s", path.name)
    return path


def validate_timeline(entries: list[TimelineEntry]) -> list[str]:
    """역전/미설정/인접 겹침 오류 메시지 목록 반환."""
    issues: list[str] = []
    for i, e in enumerate(entries):
        if e.end_ms <= e.start_ms:
            issues.append(f"{i + 1}번: 종료 시간이 시작 시간보다 작거나 같습니다.")
        if i > 0 and entries[i - 1].end_ms > e.start_ms:
            issues.append(f"{i}번과 {i + 1}번 자막 시간이 겹칩니다.")
    return issues


def format_srt(entries: list[TimelineEntry]) -> str:
    """TimelineEntry 목록을 SRT 문자열로 직렬화."""
    blocks: list[str] = []
    for i, e in enumerate(entries, 1):
        s_tc = format_tc(e.start_ms, ",")
        e_tc = format_tc(e.end_ms, ",")
        blocks.append(f"{i}\n{s_tc} --> {e_tc}\n{e.text}")
    return "\n\n".join(blocks) + ("\n" if blocks else "")


def format_vtt(entries: list[TimelineEntry]) -> str:
    """TimelineEntry 목록을 WebVTT 문자열로 직렬화."""
    blocks = ["WEBVTT"]
    for i, e in enumerate(entries, 1):
        s_tc = format_tc(e.start_ms, ".")
        e_tc = format_tc(e.end_ms, ".")
        blocks.append(f"{i}\n{s_tc} --> {e_tc}\n{e.text}")
    return "\n\n".join(blocks) + "\n"


def save_subtitle_file(
    entries: list[TimelineEntry], file_path: str | Path, fmt: str = "srt"
) -> Path:
    """SRT 또는 VTT 자막 파일 저장."""
    path = Path(file_path)
    text = format_vtt(entries) if fmt.lower() == "vtt" else format_srt(entries)
    path.write_text(text, encoding="utf-8")
    _LOG.info("자막 저장 완료: %s (%d건)", path.name, len(entries))
    return path
