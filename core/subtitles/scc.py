from __future__ import annotations

import re
from pathlib import Path

from core.models import TimelineEntry
from core.subtitles.common import SubtitleDocument

_HEADER = "Scenarist_SCC V1.0"
_TIMECODE = re.compile(
    r"^(?P<hours>\d{2}):(?P<minutes>\d{2}):"
    r"(?P<seconds>\d{2})(?P<separator>[:;])(?P<frames>\d{2})$"
)
_ALLOWED_CONTROLS = {
    (0x14, 0x20),
    (0x14, 0x2C),
    (0x14, 0x2E),
    (0x14, 0x2F),
    (0x14, 0x70),
}
_RCL = (0x14, 0x20)
_EDM = (0x14, 0x2C)
_ENM = (0x14, 0x2E)
_EOC = (0x14, 0x2F)
_PAC = (0x14, 0x70)


def _is_pac(pair: tuple[int, int]) -> bool:
    return 0x10 <= pair[0] <= 0x17 and 0x40 <= pair[1] <= 0x7F


def _is_tab_offset(pair: tuple[int, int]) -> bool:
    return pair[0] == 0x17 and 0x21 <= pair[1] <= 0x23


def _time_ms(raw: str) -> int:
    match = _TIMECODE.fullmatch(raw)
    if match is None:
        raise ValueError(f"SCC 타임코드 형식이 올바르지 않습니다: {raw}")
    hours, minutes, seconds, frames = (
        int(match.group(name))
        for name in ("hours", "minutes", "seconds", "frames")
    )
    if minutes > 59 or seconds > 59 or frames > 29:
        raise ValueError("SCC 타임코드 범위가 올바르지 않습니다.")
    total_minutes = hours * 60 + minutes
    frame_count = (
        (hours * 3600 + minutes * 60 + seconds) * 30 + frames
    )
    if match.group("separator") == ";":
        if minutes % 10 and seconds == 0 and frames < 2:
            raise ValueError("SCC drop-frame 타임코드 번호가 생략되었습니다.")
        frame_count -= 2 * (total_minutes - total_minutes // 10)
    return round(frame_count * 1001 / 30)


def _timecode(milliseconds: int, drop_frame: bool) -> str:
    if milliseconds < 0:
        raise ValueError("SCC 시간은 음수일 수 없습니다.")
    frames = round(milliseconds * 30 / 1001)
    separator = ":"
    if drop_frame:
        tens, remainder = divmod(frames, 17_982)
        frames += 18 * tens + 2 * max(0, (remainder - 2) // 1_798)
        separator = ";"
    hours, remainder = divmod(frames, 30 * 3600)
    minutes, remainder = divmod(remainder, 30 * 60)
    seconds, frames = divmod(remainder, 30)
    if hours > 99:
        raise ValueError("SCC 시간은 100시간을 넘을 수 없습니다.")
    return (
        f"{hours:02}:{minutes:02}:{seconds:02}"
        f"{separator}{frames:02}"
    )


def _uses_drop_frame(source: str) -> bool:
    for line in source.splitlines():
        fields = line.strip().split()
        if fields and (match := _TIMECODE.fullmatch(fields[0])):
            return match.group("separator") == ";"
    raise ValueError("SCC 타임코드를 찾을 수 없습니다.")


def _parity_byte(value: int) -> int:
    value &= 0x7F
    return value | (0x80 if value.bit_count() % 2 == 0 else 0)


def _read_word(raw: str) -> tuple[int, int]:
    if not re.fullmatch(r"[0-9A-Fa-f]{4}", raw):
        raise ValueError(f"SCC 코드워드가 올바르지 않습니다: {raw}")
    first, second = int(raw[:2], 16), int(raw[2:], 16)
    if first.bit_count() % 2 != 1 or second.bit_count() % 2 != 1:
        raise ValueError("SCC 코드워드의 홀수 패리티가 올바르지 않습니다.")
    return first & 0x7F, second & 0x7F


def _parse_words(
    words: list[str],
    timestamp: int,
    pending: list[str],
    entries: list[TimelineEntry],
    active: list[TimelineEntry | None],
) -> None:
    previous_control = None
    for raw in words:
        first, second = _read_word(raw)
        pair = (first, second)
        if 0x10 <= first <= 0x1F and 0x20 <= second <= 0x7F:
            if (
                pair not in _ALLOWED_CONTROLS
                and not _is_pac(pair)
                and not _is_tab_offset(pair)
            ):
                raise ValueError(
                    "SCC의 색상·위치·확장 제어 코드는 지원하지 않습니다."
                )
            if pair == previous_control:
                continue
            previous_control = pair
            if _is_pac(pair) and pending:
                raise ValueError("SCC 여러 행 자막은 지원하지 않습니다.")
            if _is_tab_offset(pair) and pending:
                raise ValueError("SCC 행 중간 위치 변경은 지원하지 않습니다.")
            if pair == _EDM and active[0] is not None:
                if timestamp <= active[0].start_ms:
                    raise ValueError("SCC 자막 종료 시간이 올바르지 않습니다.")
                active[0].end_ms = timestamp
                active[0] = None
            elif pair == _EOC:
                text = "".join(pending).strip()
                pending.clear()
                if not text:
                    continue
                if active[0] is not None:
                    if timestamp <= active[0].start_ms:
                        raise ValueError("SCC 자막 순서가 올바르지 않습니다.")
                    active[0].end_ms = timestamp
                entry = TimelineEntry(
                    len(entries), text, timestamp, timestamp + 3_000
                )
                entries.append(entry)
                active[0] = entry
            continue
        previous_control = None
        for value in (first, second):
            if value == 0:
                continue
            if not 0x20 <= value <= 0x7E:
                raise ValueError(
                    "SCC는 기본 ASCII 영문 자막만 지원합니다."
                )
            pending.append(chr(value))


def parse(
    source: str,
    source_name: str,
    encoding: str = "utf-8",
) -> SubtitleDocument:
    lines = source.splitlines()
    if not lines or lines[0].strip() != _HEADER:
        raise ValueError("SCC Scenarist_SCC V1.0 헤더가 없습니다.")
    entries: list[TimelineEntry] = []
    pending: list[str] = []
    active: list[TimelineEntry | None] = [None]
    separators = set()
    for line in lines[1:]:
        stripped = line.strip()
        if not stripped:
            continue
        fields = stripped.split()
        if len(fields) < 2:
            raise ValueError("SCC 시간 또는 코드워드가 없습니다.")
        time_match = _TIMECODE.fullmatch(fields[0])
        if time_match is None:
            raise ValueError("SCC 타임코드 줄을 읽을 수 없습니다.")
        separators.add(time_match.group("separator"))
        if len(separators) > 1:
            raise ValueError("SCC 파일에 혼합된 타임코드가 있습니다.")
        timestamp = _time_ms(fields[0])
        _parse_words(fields[1:], timestamp, pending, entries, active)
    if pending:
        raise ValueError("SCC 끝에 화면 표시 완료(EOC)되지 않은 자막이 있습니다.")
    if not entries:
        raise ValueError("SCC 자막 큐를 찾을 수 없습니다.")
    return SubtitleDocument(
        "scc",
        Path(source_name).name,
        source,
        entries,
        source_encoding=encoding,
        frame_rate="29.97",
    )


def _word(first: int, second: int) -> str:
    return f"{_parity_byte(first):02x}{_parity_byte(second):02x}"


def _text_words(text: str) -> list[str]:
    if not text or len(text) > 32 or "\n" in text or "\r" in text:
        raise ValueError("SCC 한 줄 자막은 1~32자여야 합니다.")
    values = []
    for character in text:
        code = ord(character)
        if not 0x20 <= code <= 0x7E:
            raise ValueError("SCC 내보내기는 기본 ASCII만 지원합니다.")
        values.append(code)
    if len(values) % 2:
        values.append(0)
    return [
        _word(values[index], values[index + 1])
        for index in range(0, len(values), 2)
    ]


def serialize(
    source_data: dict[str, str],
    entries: list[TimelineEntry],
) -> str:
    source = source_data.get("source_text", "")
    parsed = parse(
        source,
        source_data.get("source_name", "source.scc"),
        source_data.get("source_encoding", "utf-8"),
    )
    if len(parsed.entries) != len(entries):
        raise ValueError("SCC 자막 행 수가 원본과 달라 저장할 수 없습니다.")
    drop_frame = _uses_drop_frame(source)
    newline = "\r\n" if "\r\n" in source else "\n"
    events: list[tuple[int, int, str]] = []
    for index, entry in enumerate(entries):
        if entry.end_ms <= entry.start_ms:
            raise ValueError("SCC 종료 시간은 시작 시간 뒤여야 합니다.")
        if (
            index + 1 < len(entries)
            and entry.end_ms > entries[index + 1].start_ms
        ):
            raise ValueError("SCC 단일 채널 자막은 서로 겹칠 수 없습니다.")
        words = [
            _word(*_ENM), _word(*_ENM),
            _word(*_RCL), _word(*_RCL),
            _word(*_PAC), _word(*_PAC),
            *_text_words(entry.text),
            _word(*_EOC), _word(*_EOC),
        ]
        events.append(
            (entry.start_ms, 1, " ".join(words))
        )
        events.append(
            (
                entry.end_ms,
                0,
                " ".join((_word(*_EDM), _word(*_EDM))),
            )
        )
    events.sort(key=lambda event: (event[0], event[1]))
    output = [_HEADER, ""]
    for milliseconds, _, words in events:
        output.append(
            f"{_timecode(milliseconds, drop_frame)}\t{words}"
        )
    return newline.join(output) + newline
