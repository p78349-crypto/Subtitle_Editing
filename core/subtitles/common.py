from __future__ import annotations

from dataclasses import dataclass
import html
from pathlib import Path
import re
from typing import Callable

from core.models import TimelineEntry

_TAG_RE = re.compile(r"<[^>]*>")
_WRAPPED_TAGS = re.compile(
    r"^(?P<open>(?:<(?:i|b|u|em|strong)>)+)"
    r"(?P<body>.*)"
    r"(?P<close>(?:</(?:i|b|u|em|strong)>)+)$",
    re.IGNORECASE | re.DOTALL,
)


@dataclass(frozen=True)
class SubtitleDocument:
    format: str
    source_name: str
    source_text: str
    entries: list[TimelineEntry]
    source_path: str = ""
    source_encoding: str = "utf-8"
    frame_rate: str = ""

    def to_project_data(self) -> dict[str, str]:
        return {
            "format": self.format,
            "source_name": self.source_name,
            "source_text": self.source_text,
            "source_path": self.source_path,
            "source_encoding": self.source_encoding,
            "frame_rate": self.frame_rate,
        }


class FrameRateRequiredError(ValueError):
    """MicroDVD subtitles need a known frames-per-second value."""


@dataclass(frozen=True)
class CueSpan:
    start_span: tuple[int, int] | None
    end_span: tuple[int, int] | None
    text_span: tuple[int, int]
    start_ms: int
    end_ms: int
    source_text: str
    end_is_duration: bool = False


def create_document(
    fmt: str,
    source_name: str,
    source: str,
    spans: list[CueSpan],
    source_encoding: str = "utf-8",
    frame_rate: str = "",
    display_text: Callable[[str], str] | None = None,
) -> SubtitleDocument:
    if not spans:
        raise ValueError(f"{fmt.upper()} 자막 큐를 찾을 수 없습니다.")
    entries = [
        TimelineEntry(
            i,
            (display_text or visible_text)(cue.source_text),
            cue.start_ms,
            cue.end_ms,
        )
        for i, cue in enumerate(spans)
    ]
    return SubtitleDocument(
        fmt,
        Path(source_name).name,
        source,
        entries,
        source_encoding=source_encoding,
        frame_rate=frame_rate,
    )


def visible_text(raw: str, extra_pattern: re.Pattern[str] | None = None) -> str:
    text = _TAG_RE.sub("", raw)
    if extra_pattern:
        text = extra_pattern.sub("", text)
    return html.unescape(text)


def format_preserved_text(
    original: str,
    edited: str,
    newline: str,
    extra_pattern: re.Pattern[str] | None = None,
) -> str:
    display = visible_text(original, extra_pattern).strip()
    if display == edited:
        return original
    if not _TAG_RE.search(original) and not (
        extra_pattern and extra_pattern.search(original)
    ):
        return edited.replace("\n", newline)
    wrapped = _WRAPPED_TAGS.fullmatch(original)
    if wrapped and visible_text(wrapped.group("body")).strip() == display:
        return (
            f"{wrapped.group('open')}"
            f"{edited.replace(chr(10), newline)}"
            f"{wrapped.group('close')}"
        )
    raise ValueError(
        "부분 서식이 있는 자막 문장은 서식 손실 방지를 위해 "
        "원본 형식으로 저장할 수 없습니다."
    )


def apply_replacements(
    source: str, replacements: list[tuple[int, int, str]]
) -> str:
    for start, end, value in sorted(replacements, reverse=True):
        source = source[:start] + value + source[end:]
    return source


def serialize_cues(
    source: str,
    spans: list[CueSpan],
    entries: list[TimelineEntry],
    format_start: Callable[[int], str],
    format_end: Callable[[int], str],
    format_text: Callable[[str, str], str],
) -> str:
    if len(spans) != len(entries):
        raise ValueError(
            "자막 행 수가 원본과 달라 원본 형식으로 저장할 수 없습니다."
        )
    replacements = []
    for cue, entry in zip(spans, entries):
        if cue.start_span:
            replacements.append((*cue.start_span, format_start(entry.start_ms)))
        if cue.end_span:
            replacements.append((*cue.end_span, format_end(entry.end_ms)))
        replacements.append(
            (*cue.text_span, format_text(cue.source_text, entry.text))
        )
    return apply_replacements(source, replacements)
