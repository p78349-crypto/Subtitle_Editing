from __future__ import annotations

import re

from core.models import TimelineEntry
from core.subtitles.common import (
    CueSpan,
    SubtitleDocument,
    apply_replacements,
    create_document,
    format_preserved_text,
    visible_text,
)

_SYNC = re.compile(
    r"(?is)<SYNC\b(?P<attrs>[^>]*)>(?P<body>.*?)(?=<SYNC\b|\Z)"
)
_START = re.compile(r"\bStart\s*=\s*(?P<value>\d+)", re.IGNORECASE)
_CLASS = re.compile(
    r"""\bClass\s*=\s*(?:"(?P<double>[^"]*)"|'(?P<single>[^']*)'|"""
    r"""(?P<bare>[^\s>]+))""",
    re.IGNORECASE,
)
_PARAGRAPH = re.compile(
    r"(?is)<P\b(?P<attrs>[^>]*)>(?P<text>.*?)</P\s*>"
)


def _spans(source: str) -> list[CueSpan]:
    syncs = list(_SYNC.finditer(source))
    parsed_syncs = []
    classes = set()
    for sync in syncs:
        start = _START.search(sync.group("attrs"))
        if start is None:
            raise ValueError("SAMI SYNC 태그에 Start 시간이 없습니다.")
        start_span = (
            sync.start("attrs") + start.start("value"),
            sync.start("attrs") + start.end("value"),
        )
        paragraphs = []
        for paragraph in _PARAGRAPH.finditer(sync.group("body")):
            class_match = _CLASS.search(paragraph.group("attrs"))
            if class_match:
                class_name = next(
                    (
                        value for value in class_match.groups()
                        if value is not None
                    ),
                    "",
                )
                if class_name:
                    classes.add(class_name.casefold())
            text = paragraph.group("text")
            if visible_text(text).replace("\xa0", " ").strip():
                paragraphs.append(paragraph)
        if len(paragraphs) > 1:
            raise ValueError(
                "여러 언어 자막이 함께 있는 SAMI는 한 언어만 분리한 뒤 "
                "불러오세요."
            )
        parsed_syncs.append(
            (sync, int(start.group("value")), start_span, paragraphs)
        )
    if len(classes) > 1:
        raise ValueError(
            "여러 언어 자막이 함께 있는 SAMI는 한 언어만 분리한 뒤 "
            "불러오세요."
        )

    spans = []
    for index, (sync_match, start_ms, start_span, paragraphs) in enumerate(
        parsed_syncs
    ):
        if not paragraphs:
            continue
        if index + 1 >= len(parsed_syncs):
            raise ValueError("SAMI 마지막 자막의 종료 SYNC를 찾을 수 없습니다.")
        next_sync = parsed_syncs[index + 1]
        paragraph = paragraphs[0]
        text_span = (
            paragraph.start("text") + sync_match.start("body"),
            paragraph.end("text") + sync_match.start("body"),
        )
        spans.append(
            CueSpan(
                start_span,
                next_sync[2],
                text_span,
                start_ms,
                next_sync[1],
                paragraph.group("text"),
            )
        )
    return spans


def parse(
    source: str, source_name: str, encoding: str = "utf-8"
) -> SubtitleDocument:
    if not re.search(r"<SAMI\b", source, re.IGNORECASE):
        raise ValueError("SAMI 문서 시작 태그를 찾을 수 없습니다.")
    return create_document(
        "smi",
        source_name,
        source,
        _spans(source),
        encoding,
    )


def serialize(
    source_data: dict[str, str], entries: list[TimelineEntry]
) -> str:
    raw = source_data.get("source_text", "")
    spans = _spans(raw)
    if len(spans) != len(entries):
        raise ValueError(
            "자막 행 수가 원본과 달라 원본 형식으로 저장할 수 없습니다."
        )
    replacements: dict[tuple[int, int], int | str] = {}
    for cue, entry in zip(spans, entries):
        values = (
            (cue.start_span, entry.start_ms),
            (cue.end_span, entry.end_ms),
        )
        for span, milliseconds in values:
            if span is None:
                continue
            previous = replacements.get(span)
            if previous is not None and previous != milliseconds:
                raise ValueError(
                    "SAMI 종료 시간은 다음 SYNC 시작 시간과 같아야 합니다."
                )
            replacements[span] = milliseconds
        newline = "\r\n" if "\r\n" in raw else "\n"
        replacements[cue.text_span] = format_preserved_text(
            cue.source_text, entry.text, newline
        )
    return apply_replacements(
        raw,
        [
            (
                start,
                end,
                str(value) if isinstance(value, int) else value,
            )
            for (start, end), value in replacements.items()
        ],
    )
