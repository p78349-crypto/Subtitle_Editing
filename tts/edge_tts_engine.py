from __future__ import annotations

import asyncio
import io

import numpy as np

from core.models import VoiceInfo
from tts.base import TTSEngine

_VOICES = [
    VoiceInfo("edge", "ko-KR-SunHiNeural", "Edge 선희 (한국어 여성)", "ko"),
    VoiceInfo("edge", "ko-KR-InJoonNeural", "Edge 인준 (한국어 남성)", "ko"),
    VoiceInfo(
        "edge",
        "ko-KR-HyunsuMultilingualNeural",
        "Edge 현수 (한/영 남성)",
        "ko",
    ),
    VoiceInfo("edge", "en-US-AriaNeural", "Edge Aria (영어 여성)", "en"),
    VoiceInfo("edge", "en-US-GuyNeural", "Edge Guy (영어 남성)", "en"),
    VoiceInfo("edge", "ja-JP-NanamiNeural", "Edge Nanami (일본어)", "ja"),
    VoiceInfo("edge", "zh-CN-XiaoxiaoNeural", "Edge Xiaoxiao (중국어)", "zh"),
    VoiceInfo("edge", "es-ES-XimenaNeural", "Edge Ximena (스페인어)", "es"),
    VoiceInfo(
        "edge",
        "fr-FR-VivienneMultilingualNeural",
        "Edge Vivienne (프랑스어)",
        "fr",
    ),
    VoiceInfo("edge", "de-DE-TanjaNeural", "Edge Tanja (독일어)", "de"),
    VoiceInfo(
        "edge",
        "it-IT-GiuseppeMultilingualNeural",
        "Edge Giuseppe (이탈리아어)",
        "it",
    ),
    VoiceInfo(
        "edge",
        "pt-BR-ThalitaMultilingualNeural",
        "Edge Thalita (포르투갈어)",
        "pt",
    ),
    VoiceInfo("edge", "ru-RU-DmitryNeural", "Edge Dmitry (러시아어)", "ru"),
    VoiceInfo("edge", "vi-VN-HoaiMyNeural", "Edge HoaiMy (베트남어)", "vi"),
    VoiceInfo("edge", "th-TH-NiwatNeural", "Edge Niwat (태국어)", "th"),
    VoiceInfo("edge", "id-ID-ArdiNeural", "Edge Ardi (인도네시아어)", "id"),
    VoiceInfo("edge", "ar-SA-HamedNeural", "Edge Hamed (아랍어)", "ar"),
    VoiceInfo("edge", "hi-IN-MadhurNeural", "Edge Madhur (힌디어)", "hi"),
]


def _speed_to_rate(speed: float) -> str:
    pct = int(round((speed - 1.0) * 100))
    pct = max(-50, min(100, pct))
    return f"{pct:+d}%"


def _decode_mp3_bytes(mp3_bytes: bytes) -> tuple[np.ndarray, int]:
    import av

    container = av.open(io.BytesIO(mp3_bytes), format="mp3")
    stream = container.streams.audio[0]
    resampler = av.AudioResampler(format="fltp", layout="mono")
    chunks: list[np.ndarray] = []
    sr = stream.rate or 24000

    for frame in container.decode(stream):
        for resampled in resampler.resample(frame):
            arr = resampled.to_ndarray()
            chunks.append(arr.reshape(-1))
            sr = resampled.rate
    container.close()

    if not chunks:
        return np.zeros(0, dtype=np.float32), sr
    audio = np.concatenate(chunks).astype(np.float32, copy=False)
    return audio, sr


class EdgeTTSEngine(TTSEngine):
    """Edge-TTS + PyAV 메모리 디코딩 기반 TTS 엔진."""

    @property
    def name(self) -> str:
        return "Edge-TTS"

    def list_voices(self) -> list[VoiceInfo]:
        return list(_VOICES)

    async def _fetch_mp3(
        self, text: str, voice_id: str, rate: str, pitch: str
    ) -> bytes:
        import edge_tts

        comm = edge_tts.Communicate(
            text, voice_id, rate=rate, pitch=pitch
        )
        buf = io.BytesIO()
        async for chunk in comm.stream():
            if chunk["type"] == "audio":
                buf.write(chunk["data"])
        return buf.getvalue()

    def synthesize(
        self,
        text: str,
        voice_id: str,
        speed: float = 1.0,
        pitch: str = "+0Hz",
    ) -> tuple[np.ndarray, int]:
        rate = _speed_to_rate(speed)
        mp3_bytes = asyncio.run(
            self._fetch_mp3(text, voice_id, rate, pitch)
        )
        if not mp3_bytes:
            return np.zeros(0, dtype=np.float32), 24000
        return _decode_mp3_bytes(mp3_bytes)
