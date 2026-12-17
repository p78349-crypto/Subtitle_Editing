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

_TIME = r"\d{1,2}:\d{2}:\d{2}\.\d{3}"
_CUE = re.compile(
    rf"(?m)^(?P<start>{_TIME}),(?P<end>{_TIME})\r?\n"
    r"(?P<text>.*?)(?=\r?\n[ \t]*\r?\n|\Z)",
    re.DOTALL,
)


def _spans(source: str) -> list[CueSpan]:
    spans = []
    for match in _CUE.finditer(source):
        text = match.group("text")
        trailing = len(text) - len(text.rstrip("\r\n"))
        start, end = match.span("text")
        spans.append(
            CueSpan(
                match.span("start"),
                match.span("end"),
                (start, end - trailing),
                parse_tc(match.group("start")),
                parse_tc(match.group("end")),
                text[:-trailing] if trailing else text,
            )
        )
    return spans


def parse(
    source: str, source_name: str, encoding: str = "utf-8"
) -> SubtitleDocument:
    return create_document(
        "sbv", source_name, source, _spans(source), encoding
    )


def serialize(
    source_data: dict[str, str], entries: list[TimelineEntry]
) -> str:
    raw = source_data.get("source_text", "")
    spans = _spans(raw)
    newline = "\r\n" if "\r\n" in raw else "\n"
    return serialize_cues(
        raw,
        spans,
        entries,
        lambda value: format_tc(value, "."),
        lambda value: format_tc(value, "."),
        lambda old, new: format_preserved_text(old, new, newline),
    )
