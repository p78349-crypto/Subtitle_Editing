from __future__ import annotations

from dataclasses import replace

from core.models import TimelineEntry


def move_text_between_rows(
    entries: list[TimelineEntry],
    source_index: int,
    target_index: int,
    selection: tuple[int, int] | None = None,
    source_text: str | None = None,
) -> list[TimelineEntry]:
    if (
        not 0 <= source_index < len(entries)
        or not 0 <= target_index < len(entries)
        or abs(source_index - target_index) != 1
    ):
        raise ValueError("문장은 바로 위 또는 아래 타임라인으로만 이동할 수 있습니다.")

    text = entries[source_index].text if source_text is None else source_text
    if selection is None:
        start, end = 0, len(text)
    else:
        start, end = selection
        if not 0 <= start < end <= len(text):
            raise ValueError("이동할 텍스트 선택 범위가 올바르지 않습니다.")
    moved = text[start:end].strip()
    if not moved:
        raise ValueError("이동할 텍스트가 없습니다.")

    result = [replace(entry) for entry in entries]
    result[source_index].text = (text[:start] + text[end:]).strip()
    target = result[target_index].text.strip()
    result[target_index].text = f"{target} {moved}".strip()
    return result
