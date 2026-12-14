from __future__ import annotations

from abc import ABC, abstractmethod

import numpy as np

from core.models import VoiceInfo


class TTSEngine(ABC):
    """메모리 기반 TTS 엔진 추상 인터페이스."""

    @property
    @abstractmethod
    def name(self) -> str:
        """엔진 표시 이름."""

    @abstractmethod
    def list_voices(self) -> list[VoiceInfo]:
        """사용 가능한 음성 목록 반환."""

    @abstractmethod
    def synthesize(
        self,
        text: str,
        voice_id: str,
        speed: float = 1.0,
        pitch: str = "+0Hz",
    ) -> tuple[np.ndarray, int]:
        """텍스트를 (float32 mono ndarray, sample_rate)로 합성."""

    def close(self) -> None:
        """리소스 정리."""
