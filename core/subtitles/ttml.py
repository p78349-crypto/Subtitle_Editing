from __future__ import annotations

import re
from xml.etree import ElementTree
from xml.sax.saxutils import escape

from core.models import TimelineEntry
from core.subtitles.common import (
    CueSpan,
    SubtitleDocument,
    apply_replacements,
    create_document,
    format_preserved_text,
)
from core.timeline_service import format_tc, parse_tc

_P = re.compile(
    r"<(?P<tag>(?:[\w.-]+:)?p)\b(?P<attrs>[^>]*)>"
    r"(?P<text>.*?)</(?P=tag)\s*>",
    re.IGNORECASE | re.DOTALL,
)
_ATTR = re.compile(
    r"(?P<name>(?:[\w.-]+:)?(?:begin|end|dur))\s*=\s*"
    r"(?P<quote>[\"'])(?P<value>.*?)(?P=quote)",
    re.IGNORECASE | re.DOTALL,
)
_CLOCK = re.compile(r"(?:(?:\d{2}):)?\d{2}:\d{2}(?:\.\d{1,3})?$")
_OFFSET = re.compile(r"(?P<value>\d+(?:\.\d+)?)(?P<unit>ms|s|m|h)$")
_WRAPPED_TEXT = re.compile(
    r"^(?P<open>(?:<(?:i|b|u|em|strong)>)+)"
    r"(?P<body>.*)"
    r"(?P<close>(?:</(?:i|b|u|em|strong)>)+)$",
    re.IGNORECASE | re.DOTALL,
)


def _parse_time(value: str) -> int:
    value = value.strip()
    if _CLOCK.fullmatch(value):
        return parse_tc(value)
    match = _OFFSET.fullmatch(value)
    if not match:
        raise ValueError(f"지원하지 않는 TTML 시간 형식입니다: {value}")
    factors = {"ms": 1, "s": 1000, "m": 60000, "h": 3600000}
    return round(float(match.group("value")) * factors[match.group("unit")])


def _format_time(value: str, milliseconds: int) -> str:
    if _CLOCK.fullmatch(value.strip()):
        return format_tc(milliseconds, ".")
    match = _OFFSET.fullmatch(value.strip())
    if not match:
        raise ValueError(f"지원하지 않는 TTML 시간 형식입니다: {value}")
    unit = match.group("unit")
    factors = {"ms": 1, "s": 1000, "m": 60000, "h": 3600000}
    amount = milliseconds / factors[unit]
    formatted = f"{amount:.3f}".rstrip("0").rstrip(".")
    return f"{formatted}{unit}"


def _spans(
    source: str, source_name: str
) -> list[CueSpan]:
    try:
        root = ElementTree.fromstring(source)
    except ElementTree.ParseError as exc:
        raise ValueError("TTML/XML 자막 문서가 올바르지 않습니다.") from exc
    local_name = root.tag.split("}")[-1].lower()
    namespace = root.tag.partition("}")[0].lstrip("{").lower()
    if local_name != "tt":
        raise ValueError("XML 파일이 TTML 문서가 아닙니다.")
    if (
        source_name.lower().endswith(".xml")
        and "ttml" not in namespace
        and "ttaf" not in namespace
    ):
        raise ValueError("일반 XML은 자막 파일로 열 수 없습니다.")
    matches = list(_P.finditer(source))
    tree_paragraphs = [
        node for node in root.iter()
        if node.tag.split("}")[-1].lower() == "p"
    ]
    if len(matches) != len(tree_paragraphs):
        raise ValueError("TTML의 빈 자막 또는 자체 닫힌 p 태그는 지원하지 않습니다.")
    spans = []
    for match in matches:
        attrs_offset = match.start("attrs")
        attributes = {}
        for attr in _ATTR.finditer(match.group("attrs")):
            name = attr.group("name").split(":")[-1].lower()
            value = attr.group("value")
            value_span = (
                attrs_offset + attr.start("value"),
                attrs_offset + attr.end("value"),
            )
            attributes[name] = (value, value_span)
        if "begin" not in attributes:
            raise ValueError("TTML 각 자막 p 태그에 begin 시간이 필요합니다.")
        if "end" not in attributes and "dur" not in attributes:
            raise ValueError("TTML 자막 p 태그에 end 또는 dur 시간이 필요합니다.")
        start_ms = _parse_time(attributes["begin"][0])
        end_is_duration = "end" not in attributes
        if end_is_duration:
            end_ms = start_ms + _parse_time(attributes["dur"][0])
            end_span = attributes["dur"][1]
        else:
            end_ms = _parse_time(attributes["end"][0])
            end_span = attributes["end"][1]
        spans.append(
            CueSpan(
                attributes["begin"][1],
                end_span,
                match.span("text"),
                start_ms,
                end_ms,
                match.group("text"),
                end_is_duration,
            )
        )
    return spans


def parse(
    source: str,
    source_name: str,
    fmt: str,
    encoding: str = "utf-8",
) -> SubtitleDocument:
    spans = _spans(source, source_name)
    return create_document(fmt, source_name, source, spans, encoding)


def serialize(
    source_data: dict[str, str], entries: list[TimelineEntry]
) -> str:
    raw = source_data.get("source_text", "")
    source_name = source_data.get("source_name", "")
    spans = _spans(raw, source_name)
    if len(spans) != len(entries):
        raise ValueError(
            "자막 행 수가 원본과 달라 원본 형식으로 저장할 수 없습니다."
        )
    newline = "\r\n" if "\r\n" in raw else "\n"
    replacements = []
    for cue, entry in zip(spans, entries):
        start_value = raw[slice(*cue.start_span)]
        end_value = raw[slice(*cue.end_span)]
        end_ms = (
            entry.end_ms - entry.start_ms
            if cue.end_is_duration
            else entry.end_ms
        )
        text = format_preserved_text(cue.source_text, entry.text, newline)
        if text != cue.source_text:
            wrapped = _WRAPPED_TEXT.fullmatch(text)
            escaped = escape(entry.text).replace("\n", newline)
            text = (
                f"{wrapped.group('open')}{escaped}{wrapped.group('close')}"
                if wrapped
                else escaped
            )
        replacements.extend(
            [
                (
                    *cue.start_span,
                    _format_time(start_value, entry.start_ms),
                ),
                (*cue.end_span, _format_time(end_value, end_ms)),
                (*cue.text_span, text),
            ]
        )
    return apply_replacements(raw, replacements)
