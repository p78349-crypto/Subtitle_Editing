from __future__ import annotations

import re

from core.models import TimelineEntry
from core.subtitles.common import (
    CueSpan,
    SubtitleDocument,
    apply_replacements,
    create_document,
)

_TIME = re.compile(
    r"(?m)^\[(?P<time>(?P<minutes>\d{2,}):"
    r"(?P<seconds>\d{2})\.(?P<fraction>\d{2,3}))\]"
    r"(?P<text>[^\r\n]*)(?=\r?$)"
)
_TIME_CANDIDATE = re.compile(r"(?m)^\[(?P<value>\d{2,}:[^\]\r\n]*)\]")
_OFFSET = re.compile(
    r"(?im)^\[offset:(?P<value>[+-]?\d+)\][ \t]*\r?$"
)


def _offset(source: str) -> int:
    matches = list(_OFFSET.finditer(source))
    if len(matches) > 1:
        raise ValueError("LRC 파일에는 offset 태그를 하나만 사용할 수 있습니다.")
    return int(matches[0].group("value")) if matches else 0


def _spans(source: str, offset_ms: int) -> list[CueSpan]:
    matches = list(_TIME.finditer(source))
    valid_starts = {match.start() for match in matches}
    for candidate in _TIME_CANDIDATE.finditer(source):
        if candidate.start() not in valid_starts:
            raise ValueError(
                f"잘못된 LRC 타임스탬프: {candidate.group('value')}"
            )
    spans = []
    for index, match in enumerate(matches):
        seconds = int(match.group("seconds"))
        if seconds > 59:
            raise ValueError("LRC 타임스탬프의 초는 00~59여야 합니다.")
        if re.match(
            r"\s*\[\d{2,}:\d{2}\.\d{2,3}\]", match.group("text")
        ):
            raise ValueError(
                "한 LRC 행에 여러 타임스탬프가 있습니다. "
                "각 타임스탬프를 별도 행으로 분리하세요."
            )
        fraction = match.group("fraction")
        fractional_ms = int(fraction.ljust(3, "0"))
        start_ms = (
            int(match.group("minutes")) * 60_000
            + seconds * 1_000
            + fractional_ms
            + offset_ms
        )
        if start_ms < 0:
            raise ValueError("LRC offset 적용 후 음수 시간이 됩니다.")
        end_ms = (
            int(matches[index + 1].group("minutes")) * 60_000
            + int(matches[index + 1].group("seconds")) * 1_000
            + int(matches[index + 1].group("fraction").ljust(3, "0"))
            + offset_ms
            if index + 1 < len(matches)
            else start_ms + 3_000
        )
        spans.append(
            CueSpan(
                match.span("time"),
                None,
                match.span("text"),
                start_ms,
                end_ms,
                match.group("text"),
            )
        )
    if any(
        spans[index].start_ms >= spans[index + 1].start_ms
        for index in range(len(spans) - 1)
    ):
        raise ValueError("LRC 타임스탬프는 증가하는 순서여야 합니다.")
    return spans


def parse(
    source: str,
    source_name: str,
    encoding: str = "utf-8",
) -> SubtitleDocument:
    offset_ms = _offset(source)
    spans = _spans(source, offset_ms)
    return create_document(
        "lrc",
        source_name,
        source,
        spans,
        encoding,
        display_text=lambda text: text,
    )


def _format_time(milliseconds: int, offset_ms: int, digits: int) -> str:
    time_ms = milliseconds - offset_ms
    if time_ms < 0:
        raise ValueError("LRC offset을 적용한 타임스탬프가 음수입니다.")
    units = 100 if digits == 2 else 1
    total_units = round(time_ms / (10 if digits == 2 else 1))
    minutes, remainder = divmod(total_units, 60 * units)
    seconds, fraction = divmod(remainder, units)
    return f"{minutes:02}:{seconds:02}.{fraction:0{digits}d}"


def serialize(
    source_data: dict[str, str],
    entries: list[TimelineEntry],
) -> str:
    raw = source_data.get("source_text", "")
    offset_ms = _offset(raw)
    spans = _spans(raw, offset_ms)
    if len(spans) != len(entries):
        raise ValueError(
            "LRC 행 수가 원본과 달라 원본 형식으로 저장할 수 없습니다."
        )
    replacements = []
    for index, (cue, entry) in enumerate(zip(spans, entries)):
        if (
            index + 1 < len(entries)
            and entry.start_ms >= entries[index + 1].start_ms
        ):
            raise ValueError("LRC 타임스탬프는 증가하는 순서여야 합니다.")
        expected_end = (
            entries[index + 1].start_ms
            if index + 1 < len(entries)
            else entry.start_ms + 3_000
        )
        if entry.end_ms != expected_end:
            raise ValueError(
                "LRC에는 종료 시각이 없습니다. 종료 시각은 다음 행 시작 "
                "또는 마지막 행 시작 후 3초로 유지해야 합니다."
            )
        if "\n" in entry.text or "\r" in entry.text:
            raise ValueError("LRC 한 행의 가사에는 줄바꿈을 넣을 수 없습니다.")
        time_text = raw[cue.start_span[0]:cue.start_span[1]]
        digits = len(time_text.rsplit(".", 1)[1])
        replacements.append(
            (
                *cue.start_span,
                _format_time(entry.start_ms, offset_ms, digits),
            )
        )
        replacements.append((*cue.text_span, entry.text))
    return apply_replacements(raw, replacements)
