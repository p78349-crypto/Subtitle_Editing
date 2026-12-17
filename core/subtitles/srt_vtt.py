from __future__ import annotations

import re

from core.models import TimelineEntry
from core.subtitles.common import (
    CueSpan,
    SubtitleDocument,
    create_document,
    format_preserved_text,
    serialize_cues,
)
from core.timeline_service import format_tc, parse_tc

_SRT_TIME = r"\d{1,2}:\d{2}:\d{2}[,.]\d{1,3}"
_VTT_TIME = r"(?:\d{2}:)?\d{2}:\d{2}\.\d{3}"
_SRT_CUE = re.compile(
    rf"(?m)^[ \t]*(?:\d+[ \t]*\r?\n)?"
    rf"(?P<start>{_SRT_TIME})[ \t]*-->[ \t]*"
    rf"(?P<end>{_SRT_TIME})(?P<settings>[^\r\n]*)\r?\n"
    r"(?P<text>.*?)(?=\r?\n[ \t]*\r?\n|\Z)",
    re.DOTALL,
)
_VTT_CUE = re.compile(
    rf"(?m)^(?:[^\r\n]+[ \t]*\r?\n)?"
    rf"(?P<start>{_VTT_TIME})[ \t]+-->[ \t]+"
    rf"(?P<end>{_VTT_TIME})(?P<settings>[^\r\n]*)\r?\n"
    r"(?P<text>.*?)(?=\r?\n[ \t]*\r?\n|\Z)",
    re.DOTALL,
)


def _spans(source: str, fmt: str) -> list[CueSpan]:
    pattern = _SRT_CUE if fmt == "srt" else _VTT_CUE
    result = []
    for match in pattern.finditer(source):
        text = match.group("text")
        trailing = len(text) - len(text.rstrip("\r\n"))
        start, end = match.span("text")
        result.append(
            CueSpan(
                match.span("start"),
                match.span("end"),
                (start, end - trailing),
                parse_tc(match.group("start")),
                parse_tc(match.group("end")),
                text[:-trailing] if trailing else text,
            )
        )
    return result


def parse(
    source: str,
    source_name: str,
    fmt: str,
    encoding: str = "utf-8",
) -> SubtitleDocument:
    spans = _spans(source, fmt)
    return create_document(fmt, source_name, source, spans, encoding)


def serialize(
    source_data: dict[str, str], entries: list[TimelineEntry]
) -> str:
    fmt = source_data.get("format", "")
    raw = source_data.get("source_text", "")
    if fmt not in ("srt", "vtt"):
        raise ValueError("원본 SRT/VTT 형식 정보가 올바르지 않습니다.")
    spans = _spans(raw, fmt)
    newline = "\r\n" if "\r\n" in raw else "\n"
    separator = "," if fmt == "srt" else "."
    return serialize_cues(
        raw,
        spans,
        entries,
        lambda value: format_tc(value, separator),
        lambda value: format_tc(value, separator),
        lambda old, new: format_preserved_text(old, new, newline),
    )
