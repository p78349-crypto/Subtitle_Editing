from __future__ import annotations

from dataclasses import dataclass


@dataclass
class SentenceItem:
    """교정 대상 문장 항목."""

    index: int
    text: str
    reviewed: bool = False


@dataclass
class TimelineEntry:
    """자막 타임라인 항목 (2단계)."""

    index: int
    text: str
    start_ms: int = 0
    end_ms: int = 0
    voice_previewed: bool = False
    voice_approved: bool = False

    @property
    def duration_ms(self) -> int:
        return max(0, self.end_ms - self.start_ms)


@dataclass(frozen=True)
class VoiceInfo:
    """TTS 음성 정보."""

    engine: str
    voice_id: str
    label: str
    lang: str = "ko"

    @property
    def key(self) -> str:
        return f"{self.engine}:{self.voice_id}"
