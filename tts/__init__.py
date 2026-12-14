"""TTS 엔진 추상화 및 통합 매니저 (Edge-TTS + Windows 폴백)."""

from __future__ import annotations

import logging
import time
from typing import Callable

import numpy as np

from core.models import VoiceInfo
from tts.base import TTSEngine
from tts.edge_tts_engine import EdgeTTSEngine
from tts.openvoice_engine import OpenVoiceEngine
from tts.windows_tts_engine import WindowsTTSEngine

_LOG = logging.getLogger("SubtitleEditing.tts")


class TTSManager:
    """Edge, Windows and app-local OpenVoice TTS manager."""

    def __init__(self) -> None:
        self._engines: dict[str, TTSEngine] = {"edge": EdgeTTSEngine()}
        if WindowsTTSEngine.is_available():
            self._engines["win"] = WindowsTTSEngine()
        self._openvoice = OpenVoiceEngine()
        self.openvoice_error = self._openvoice.availability_error()
        self._edge_offline_until = 0.0

    def list_voices(self, lang: str | None = "ko") -> list[VoiceInfo]:
        """지정 언어(또는 전체)의 사용 가능 음성 목록 반환."""
        voices: list[VoiceInfo] = []
        for key in ("edge", "win"):
            if key not in self._engines:
                continue
            for v in self._engines[key].list_voices():
                if lang is None or v.lang == lang:
                    voices.append(v)
        if lang is None or lang == "ko":
            self.openvoice_error = self._openvoice.availability_error()
            voices.extend(self._openvoice.list_voices())
        return voices

    def _offline_fallback(
        self, text: str, speed: float
    ) -> tuple[np.ndarray, int]:
        win = self._engines.get("win")
        if win is not None:
            voices = win.list_voices()
            ko = [v for v in voices if v.lang == "ko"]
            target = ko[0] if ko else (voices[0] if voices else None)
            if target is not None:
                return win.synthesize(text, target.voice_id, speed=speed)
        raise RuntimeError("사용 가능한 오프라인 TTS 엔진이 없습니다.")

    def synthesize(
        self,
        voice_key: str,
        text: str,
        speed: float = 1.0,
        pitch: str = "+0Hz",
    ) -> tuple[np.ndarray, int]:
        engine_name, _, voice_id = voice_key.partition(":")
        if engine_name == "clone":
            profile = self._openvoice.get_profile(voice_id)
            base_audio, sample_rate = self.synthesize(
                profile["base_voice"], text, speed, pitch
            )
            return self._openvoice.synthesize(
                voice_id, base_audio, sample_rate
            )
        if engine_name == "supertonic":
            raise RuntimeError(
                "이 프로젝트의 Supertonic 음성은 독립 배포본에서 "
                "지원하지 않습니다. 다른 음성을 선택해 주세요."
            )
        engine = self._engines.get(engine_name)
        if engine is None:
            raise ValueError(f"지원하지 않는 TTS 엔진입니다: {engine_name}")
        is_edge_down = (
            engine_name == "edge"
            and time.monotonic() < self._edge_offline_until
        )
        if is_edge_down:
            return self._offline_fallback(text, speed)
        try:
            res = engine.synthesize(
                text, voice_id, speed=speed, pitch=pitch
            )
            if engine_name == "edge":
                self._edge_offline_until = 0.0
            return res
        except Exception as exc:
            if engine_name == "edge":
                self._edge_offline_until = time.monotonic() + 60.0
                _LOG.info("Edge-TTS 오프라인 전환(60초): %s", exc)
                return self._offline_fallback(text, speed)
            raise

    def register_voice_profile(
        self,
        audio_path: str,
        profile_name: str,
        base_voice: str,
        on_progress: Callable[[int, str], None] | None = None,
    ) -> str:
        base_key = (
            base_voice
            if ":" in base_voice
            else f"edge:{base_voice}"
        )
        edge_voices = {
            voice.key for voice in self._engines["edge"].list_voices()
        }
        if base_key not in edge_voices:
            raise ValueError("기본 음성은 지원되는 Edge 음성 중에서 선택하세요.")
        voice_id = self._openvoice.register_profile(
            audio_path,
            profile_name,
            base_key,
            on_progress,
        )
        return f"clone:{voice_id}"

    def rename_voice_profile(self, voice_key: str, new_name: str) -> None:
        engine_name, separator, voice_id = voice_key.partition(":")
        if not separator or engine_name != "clone":
            raise ValueError("앱 전용 목소리 프로필을 선택해 주세요.")
        self._openvoice.rename_profile(voice_id, new_name)

    def delete_voice_profile(self, voice_key: str) -> None:
        engine_name, separator, voice_id = voice_key.partition(":")
        if not separator or engine_name != "clone":
            raise ValueError("앱 전용 목소리 프로필을 선택해 주세요.")
        self._openvoice.delete_profile(voice_id)

    def close(self) -> None:
        for eng in self._engines.values():
            eng.close()
