from __future__ import annotations

from pathlib import Path

from core.models import TimelineEntry
from core.subtitles.common import SubtitleDocument

_GSI_SIZE = 1024
_TTI_SIZE = 128
_TEXT_OFFSET = 16
_TEXT_SIZE = 112
_FILL = 0x8F
_NEWLINE = 0x8A
_DFC = {
    b"STL25.01": 25,
    b"STL30.01": 30,
}


def _bcd_value(value: int) -> int:
    high, low = value >> 4, value & 0x0F
    if high > 9 or low > 9:
        raise ValueError("EBU STL 타임코드의 BCD 값이 올바르지 않습니다.")
    return high * 10 + low


def _to_bcd(value: int) -> int:
    if not 0 <= value <= 99:
        raise ValueError("EBU STL 타임코드 범위를 벗어났습니다.")
    return (value // 10 << 4) | (value % 10)


def _time_ms(value: bytes, fps: int) -> int:
    if len(value) != 4:
        raise ValueError("EBU STL 타임코드 길이가 올바르지 않습니다.")
    hours, minutes, seconds, frames = map(_bcd_value, value)
    if hours > 23 or minutes > 59 or seconds > 59 or frames >= fps:
        raise ValueError("EBU STL 타임코드 범위가 올바르지 않습니다.")
    return round(
        ((hours * 3600 + minutes * 60 + seconds) + frames / fps) * 1000
    )


def _time_bytes(milliseconds: int, fps: int) -> bytes:
    if milliseconds < 0:
        raise ValueError("EBU STL 시간은 음수일 수 없습니다.")
    total_frames = round(milliseconds * fps / 1000)
    frames_per_hour = 3600 * fps
    if total_frames >= 24 * frames_per_hour:
        raise ValueError("EBU STL 시간은 24시간을 넘을 수 없습니다.")
    hours, remainder = divmod(total_frames, frames_per_hour)
    minutes, remainder = divmod(remainder, 60 * fps)
    seconds, frames = divmod(remainder, fps)
    return bytes(
        _to_bcd(value) for value in (hours, minutes, seconds, frames)
    )


def _layout(source: str) -> tuple[bytearray, int, list[list[int]]]:
    try:
        data = bytearray(source.encode("latin-1"))
    except UnicodeEncodeError as exc:
        raise ValueError("EBU STL 원본 바이트가 손실되었습니다.") from exc
    if len(data) < _GSI_SIZE or (len(data) - _GSI_SIZE) % _TTI_SIZE:
        raise ValueError("EBU STL 파일 크기 또는 블록 구성이 올바르지 않습니다.")
    fps = _DFC.get(bytes(data[3:11]))
    if fps is None:
        raise ValueError("지원하는 EBU STL 프레임 형식은 STL25.01/30.01입니다.")
    if bytes(data[12:14]) not in (b"00", b"  "):
        raise ValueError(
            "EBU STL은 CCT 00 Latin 문자표만 지원합니다."
        )
    grouped: dict[tuple[int, int], list[tuple[int, int]]] = {}
    for offset in range(_GSI_SIZE, len(data), _TTI_SIZE):
        block_index = (offset - _GSI_SIZE) // _TTI_SIZE
        subtitle_number = int.from_bytes(
            data[offset + 1:offset + 3], "big"
        )
        group = (data[offset], subtitle_number)
        grouped.setdefault(group, []).append((block_index, data[offset + 3]))

    groups = []
    for blocks in grouped.values():
        ebn = [value for _, value in blocks]
        valid_single = len(ebn) == 1 and ebn[0] in (0, 0xFF)
        expected = list(range(len(ebn) - 1)) + [0xFF]
        if not valid_single and ebn != expected:
            raise ValueError("EBU STL 확장 블록 순서를 지원하지 않습니다.")
        groups.append([index for index, _ in blocks])
    groups.sort(key=lambda indexes: indexes[0])
    return data, fps, groups


def _decode_text(data: bytearray, indexes: list[int]) -> str:
    characters = []
    for index in indexes:
        start = _GSI_SIZE + index * _TTI_SIZE + _TEXT_OFFSET
        field = data[start:start + _TEXT_SIZE]
        padding = next(
            (index for index, value in enumerate(field) if value == _FILL),
            len(field),
        )
        if any(value != _FILL for value in field[padding:]):
            raise ValueError("EBU STL 채움 문자가 올바르지 않습니다.")
        for value in field[:padding]:
            if value == _NEWLINE:
                characters.append("\n")
            elif 0x20 <= value <= 0x7E:
                characters.append(chr(value))
            else:
                raise ValueError(
                    "EBU STL의 제어 문자 또는 비ASCII 문자를 지원하지 않습니다."
                )
    return "".join(characters).rstrip("\n")


def parse(
    source: str,
    source_name: str,
    encoding: str = "latin-1",
) -> SubtitleDocument:
    data, fps, groups = _layout(source)
    entries = []
    for index, blocks in enumerate(groups):
        first = _GSI_SIZE + blocks[0] * _TTI_SIZE
        start_ms = _time_ms(bytes(data[first + 5:first + 9]), fps)
        end_ms = _time_ms(bytes(data[first + 9:first + 13]), fps)
        if end_ms <= start_ms:
            raise ValueError("EBU STL 자막 종료 시간은 시작 뒤여야 합니다.")
        text = _decode_text(data, blocks)
        if not text.strip():
            raise ValueError("EBU STL에 빈 자막 큐가 있습니다.")
        entries.append(TimelineEntry(index, text, start_ms, end_ms))
    if not entries:
        raise ValueError("EBU STL 자막 큐를 찾을 수 없습니다.")
    return SubtitleDocument(
        "stl",
        Path(source_name).name,
        source,
        entries,
        source_encoding=encoding,
        frame_rate=str(fps),
    )


def serialize(
    source_data: dict[str, str],
    entries: list[TimelineEntry],
) -> str:
    raw = source_data.get("source_text", "")
    data, fps, groups = _layout(raw)
    if len(groups) != len(entries):
        raise ValueError(
            "EBU STL 자막 행 수가 원본과 달라 저장할 수 없습니다."
        )
    for blocks, entry in zip(groups, entries):
        text = entry.text.replace("\r\n", "\n").replace("\r", "\n")
        if not text.strip():
            raise ValueError("EBU STL 빈 자막은 저장할 수 없습니다.")
        encoded = bytearray()
        for character in text:
            if character == "\n":
                encoded.append(_NEWLINE)
            elif 0x20 <= ord(character) <= 0x7E:
                encoded.append(ord(character))
            else:
                raise ValueError(
                    "EBU STL 내보내기는 ASCII 영문·숫자·기호만 지원합니다."
                )
        capacity = len(blocks) * _TEXT_SIZE
        if len(encoded) > capacity:
            raise ValueError("EBU STL 자막이 원본 블록 용량을 초과합니다.")
        encoded.extend([_FILL] * (capacity - len(encoded)))
        for part, block_index in enumerate(blocks):
            block_start = _GSI_SIZE + block_index * _TTI_SIZE
            text_start = block_start + _TEXT_OFFSET
            text_end = text_start + _TEXT_SIZE
            chunk_start = part * _TEXT_SIZE
            data[text_start:text_end] = encoded[
                chunk_start:chunk_start + _TEXT_SIZE
            ]
        first = _GSI_SIZE + blocks[0] * _TTI_SIZE
        data[first + 5:first + 9] = _time_bytes(entry.start_ms, fps)
        data[first + 9:first + 13] = _time_bytes(entry.end_ms, fps)
    return bytes(data).decode("latin-1")
