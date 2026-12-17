from __future__ import annotations

import re

from core.models import TimelineEntry
from core.subtitles.common import (
    CueSpan,
    FrameRateRequiredError,
    SubtitleDocument,
    apply_replacements,
    create_document,
    visible_text,
)

_HEADER = re.compile(
    r"(?m)^\{1\}\{1\}(?P<rate>\d+(?:\.\d+)?)\s*$"
)
_CUE = re.compile(
    r"(?m)^\{(?P<start>\d+)\}\{(?P<end>\d+)\}"
    r"(?P<text>[^\r\n]*)(?:\r?\n|\Z)"
)
_STYLE = re.compile(r"\{[yc]:[^}]*\}", re.IGNORECASE)


def detect_frame_rate(source: str) -> float | None:
    match = _HEADER.search(source)
    if not match:
        return None
    rate = float(match.group("rate"))
    return rate if 1 <= rate <= 240 else None


def _spans(source: str, rate: float) -> list[CueSpan]:
    spans = []
    header = _HEADER.search(source)
    for match in _CUE.finditer(source):
        if header and match.start() == header.start():
            continue
        start = int(match.group("start"))
        end = int(match.group("end"))
        text_span = match.span("text")
        spans.append(
            CueSpan(
                match.span("start"),
                match.span("end"),
                text_span,
                round(start * 1000 / rate),
                round(end * 1000 / rate),
                match.group("text"),
            )
        )
    return spans


def parse(
    source: str,
    source_name: str,
    encoding: str = "utf-8",
    frame_rate: float | None = None,
) -> SubtitleDocument:
    rate = frame_rate or detect_frame_rate(source)
    if rate is None:
        raise FrameRateRequiredError(
            "MicroDVD .sub 파일의 FPS를 확인할 수 없습니다. "
            "프레임 속도를 입력하세요."
        )
    if not 1 <= rate <= 240:
        raise ValueError("FPS는 1에서 240 사이여야 합니다.")
    return create_document(
        "sub",
        source_name,
        source,
        _spans(source, rate),
        encoding,
        frame_rate=f"{rate:g}",
        display_text=lambda raw: visible_text(raw, _STYLE),
    )


def _format_text(original: str, edited: str) -> str:
    shown = visible_text(original, _STYLE).strip()
    if shown == edited:
        return original
    tags = "".join(_STYLE.findall(original))
    if tags and original.startswith(tags) and original.count("{") == len(
        _STYLE.findall(original)
    ):
        return f"{tags}{edited}"
    if _STYLE.search(original):
        raise ValueError(
            "부분 MicroDVD 서식이 있는 문장은 원본 형식 내보내기를 "
            "지원하지 않습니다."
        )
    return edited


def serialize(
    source_data: dict[str, str], entries: list[TimelineEntry]
) -> str:
    raw = source_data.get("source_text", "")
    try:
        rate = float(source_data.get("frame_rate", ""))
    except ValueError as exc:
        raise ValueError("프로젝트에 MicroDVD FPS가 없습니다.") from exc
    spans = _spans(raw, rate)
    if len(spans) != len(entries):
        raise ValueError(
            "자막 행 수가 원본과 달라 원본 형식으로 저장할 수 없습니다."
        )
    replacements = []
    for cue, entry in zip(spans, entries):
        start_frame = round(entry.start_ms * rate / 1000)
        end_frame = round(entry.end_ms * rate / 1000)
        replacements.extend(
            [
                (*cue.start_span, str(start_frame)),
                (*cue.end_span, str(end_frame)),
                (*cue.text_span, _format_text(cue.source_text, entry.text)),
            ]
        )
    return apply_replacements(raw, replacements)
