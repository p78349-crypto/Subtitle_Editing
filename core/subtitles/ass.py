from __future__ import annotations

import re

from core.models import TimelineEntry
from core.subtitles.common import (
    CueSpan,
    SubtitleDocument,
    create_document,
    format_preserved_text,
    serialize_cues,
    visible_text,
)
from core.timeline_service import parse_tc

_ASS_TAG = re.compile(r"\{[^}]*\}")
_WRAPPED_ASS_TAGS = re.compile(
    r"^(?P<open>(?:\{[^}]*\})+)(?P<body>.*?)"
    r"(?P<close>(?:\{[^}]*\})+)$",
    re.DOTALL,
)
_TIME = re.compile(r"\d+:\d{2}:\d{2}\.\d{2}")


def _trimmed_span(start: int, value: str) -> tuple[int, int]:
    leading = len(value) - len(value.lstrip())
    trailing = len(value) - len(value.rstrip())
    return start + leading, start + len(value) - trailing


def _spans(source: str, fmt: str) -> list[CueSpan]:
    in_events = False
    fields: list[str] = []
    spans = []
    offset = 0
    for line in source.splitlines(keepends=True):
        body = line.rstrip("\r\n")
        stripped = body.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            in_events = stripped.lower() == "[events]"
            fields = []
        elif in_events and stripped.lower().startswith("format:"):
            fields = [
                field.strip().lower()
                for field in stripped.split(":", 1)[1].split(",")
            ]
            if not fields or fields[-1] != "text":
                raise ValueError(
                    "ASS/SSA 이벤트 형식의 Text 열은 마지막이어야 합니다."
                )
        elif in_events and stripped.lower().startswith("dialogue:"):
            if not fields:
                raise ValueError("ASS/SSA Events Format 항목이 없습니다.")
            colon = body.lower().find("dialogue:")
            rest_start = colon + len("dialogue:")
            while rest_start < len(body) and body[rest_start].isspace():
                rest_start += 1
            values = body[rest_start:].split(",", len(fields) - 1)
            if len(values) != len(fields):
                raise ValueError("ASS/SSA Dialogue 항목 수가 올바르지 않습니다.")
            try:
                start_idx = fields.index("start")
                end_idx = fields.index("end")
                text_idx = fields.index("text")
            except ValueError as exc:
                raise ValueError("ASS/SSA에 Start/End/Text 열이 필요합니다.") from exc
            field_starts = []
            cursor = rest_start
            for value in values:
                field_starts.append(cursor)
                cursor += len(value) + 1
            start_span = _trimmed_span(
                field_starts[start_idx], values[start_idx]
            )
            end_span = _trimmed_span(field_starts[end_idx], values[end_idx])
            text_span = _trimmed_span(field_starts[text_idx], values[text_idx])
            start_text = values[start_idx].strip()
            end_text = values[end_idx].strip()
            text = values[text_idx].strip()
            if not _TIME.fullmatch(start_text) or not _TIME.fullmatch(end_text):
                raise ValueError("ASS/SSA 시간 형식은 H:MM:SS.cc여야 합니다.")
            spans.append(
                CueSpan(
                    (offset + start_span[0], offset + start_span[1]),
                    (offset + end_span[0], offset + end_span[1]),
                    (offset + text_span[0], offset + text_span[1]),
                    parse_tc(start_text),
                    parse_tc(end_text),
                    text,
                )
            )
        offset += len(line)
    if not spans:
        raise ValueError(f"{fmt.upper()} Dialogue 큐를 찾을 수 없습니다.")
    return spans


def parse(
    source: str, source_name: str, encoding: str = "utf-8"
) -> SubtitleDocument:
    fmt = source_name.rsplit(".", 1)[-1].lower()
    spans = _spans(source, fmt)
    return create_document(
        fmt,
        source_name,
        source,
        spans,
        encoding,
        display_text=lambda raw: visible_text(raw, _ASS_TAG),
    )


def _format_ass_time(milliseconds: int) -> str:
    total_cs = max(0, round(milliseconds / 10))
    hours, remainder = divmod(total_cs, 360000)
    minutes, remainder = divmod(remainder, 6000)
    seconds, centiseconds = divmod(remainder, 100)
    return f"{hours}:{minutes:02}:{seconds:02}.{centiseconds:02}"


def _format_ass_text(original: str, edited: str) -> str:
    display = visible_text(original, _ASS_TAG).strip()
    if display == edited:
        return original
    if _ASS_TAG.search(original):
        wrapped = _WRAPPED_ASS_TAGS.fullmatch(original)
        if (
            wrapped
            and visible_text(wrapped.group("body"), _ASS_TAG).strip()
            == display
        ):
            return f"{wrapped.group('open')}{edited}{wrapped.group('close')}"
        raise ValueError(
            "부분 ASS/SSA 서식이 있는 문장은 원본 형식 내보내기를 "
            "지원하지 않습니다."
        )
    return format_preserved_text(
        original, edited, "\n"
    )


def serialize(
    source_data: dict[str, str], entries: list[TimelineEntry]
) -> str:
    fmt = source_data.get("format", "")
    raw = source_data.get("source_text", "")
    spans = _spans(raw, fmt)
    return serialize_cues(
        raw,
        spans,
        entries,
        _format_ass_time,
        _format_ass_time,
        _format_ass_text,
    )
