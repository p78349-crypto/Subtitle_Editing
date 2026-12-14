from __future__ import annotations

from collections.abc import Callable
import importlib.util
import json
import logging
import os
from pathlib import Path
import re
import sys
import tempfile
import threading

import numpy as np

from core.models import VoiceInfo
from core.voice_storage import (
    OPENVOICE_CHECKPOINT_DIR,
    OPENVOICE_DOWNLOAD_URL,
    VOICE_PROFILE_DIR,
)
from tts.local_voice_cloner import LocalVoiceCloner

_LOG = logging.getLogger("SubtitleEditing.tts")
_PROFILE_ID = re.compile(r"voice_[0-9a-f]{64}\Z")
_UNSAFE_NAME = re.compile(r'[\\/:*?"<>|]')


class OpenVoiceEngine:
    """OpenVoice V2 profiles isolated to this application's data directory."""

    def __init__(
        self,
        voices_dir: Path = VOICE_PROFILE_DIR,
        checkpoint_dir: Path = OPENVOICE_CHECKPOINT_DIR,
    ) -> None:
        self._voices_dir = Path(voices_dir)
        self._checkpoint_dir = Path(checkpoint_dir)
        self._lock = threading.RLock()
        self._cloner = LocalVoiceCloner(
            self._voices_dir, self._checkpoint_dir
        )
        self._add_vendored_openvoice()

    @staticmethod
    def _add_vendored_openvoice() -> None:
        root = Path(__file__).resolve().parents[1]
        vendor = root / "runtime" / "vendor" / "OpenVoice"
        if (vendor / "openvoice").is_dir():
            path = str(vendor)
            if path not in sys.path:
                sys.path.insert(0, path)

    def availability_error(self) -> str:
        try:
            installed = importlib.util.find_spec("openvoice") is not None
        except (ImportError, ValueError):
            installed = False
        if not installed:
            return (
                "앱에 포함된 OpenVoice 엔진을 찾을 수 없습니다. "
                "독립 배포본의 runtime\\vendor\\OpenVoice 폴더를 "
                "확인해 주세요."
            )
        config = self._checkpoint_dir / "converter" / "config.json"
        checkpoint = self._checkpoint_dir / "converter" / "checkpoint.pth"
        if not config.is_file() or not checkpoint.is_file():
            return (
                "OpenVoice V2 모델을 찾을 수 없습니다. 공식 체크포인트를 "
                f"다운로드해 {self._checkpoint_dir}에 압축을 풀어 주세요.\n"
                f"다운로드: {OPENVOICE_DOWNLOAD_URL}"
            )
        return ""

    def list_voices(self) -> list[VoiceInfo]:
        voices: list[VoiceInfo] = []
        if not self._voices_dir.is_dir():
            return voices
        for path in sorted(self._voices_dir.glob("voice_*.npy")):
            voice_id = path.stem
            if not _PROFILE_ID.fullmatch(voice_id):
                _LOG.warning("잘못된 앱 목소리 프로필 ID를 건너뜁니다: %s", path)
                continue
            try:
                profile = self._read_profile(voice_id)
            except (OSError, ValueError, TypeError) as exc:
                _LOG.warning("앱 목소리 프로필을 읽지 못했습니다: %s", exc)
                continue
            voices.append(
                VoiceInfo("clone", voice_id, f"OpenVoice · {profile['name']}")
            )
        return voices

    def get_profile(self, voice_id: str) -> dict[str, str]:
        if not _PROFILE_ID.fullmatch(voice_id):
            raise ValueError(
                "앱 전용 목소리 프로필이 없습니다. 다시 등록하고 "
                "프로젝트에서 새 목소리를 선택해 주세요."
            )
        return self._read_profile(voice_id)

    def _read_profile(self, voice_id: str) -> dict[str, str]:
        if not _PROFILE_ID.fullmatch(voice_id):
            raise ValueError(
                "앱 전용 목소리 프로필이 없습니다. 다시 등록하고 "
                "프로젝트에서 새 목소리를 선택해 주세요."
            )
        metadata_path = self._voices_dir / f"{voice_id}.json"
        profile_path = self._voices_dir / f"{voice_id}.npy"
        if not profile_path.is_file() or not metadata_path.is_file():
            raise FileNotFoundError(
                "앱 전용 목소리 프로필이 없습니다. 다시 등록해 주세요."
            )
        data = json.loads(metadata_path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("목소리 프로필 정보 형식이 올바르지 않습니다.")
        name = data.get("name")
        base_voice = data.get("base_voice")
        if (
            not isinstance(name, str)
            or not name.strip()
            or not isinstance(base_voice, str)
            or not base_voice.strip()
        ):
            raise ValueError("목소리 프로필 정보가 불완전합니다.")
        return {"name": name, "base_voice": base_voice}

    def register_profile(
        self,
        audio_path: str | Path,
        profile_name: str,
        base_voice: str,
        on_progress: Callable[[int, str], None] | None = None,
    ) -> str:
        saved = self._cloner.extract_profile(
            audio_path,
            profile_name,
            base_voice,
            on_progress,
        )
        return saved.stem

    def synthesize(
        self,
        voice_id: str,
        base_audio: np.ndarray,
        sample_rate: int,
    ) -> tuple[np.ndarray, int]:
        self.get_profile(voice_id)
        return self._cloner.apply_clone(
            base_audio, sample_rate, voice_id
        )

    def rename_profile(self, voice_id: str, new_name: str) -> None:
        name = new_name.strip()
        if not name or _UNSAFE_NAME.search(name) or name in (".", ".."):
            raise ValueError("목소리 이름이 비어 있거나 사용할 수 없습니다.")
        with self._lock:
            self.get_profile(voice_id)
            for other in self.list_voices():
                if other.voice_id == voice_id:
                    continue
                if self.get_profile(other.voice_id)["name"].casefold() == (
                    name.casefold()
                ):
                    raise ValueError("같은 이름의 목소리가 이미 있습니다.")
            metadata_path = self._voices_dir / f"{voice_id}.json"
            metadata = json.loads(
                metadata_path.read_text(encoding="utf-8")
            )
            if not isinstance(metadata, dict):
                raise ValueError("목소리 프로필 정보 형식이 올바르지 않습니다.")
            metadata["name"] = name
            temp_path: Path | None = None
            try:
                with tempfile.NamedTemporaryFile(
                    mode="w",
                    encoding="utf-8",
                    dir=self._voices_dir,
                    suffix=".tmp",
                    delete=False,
                ) as stream:
                    temp_path = Path(stream.name)
                    json.dump(metadata, stream, ensure_ascii=False, indent=2)
                os.replace(temp_path, metadata_path)
            except OSError:
                if temp_path is not None:
                    temp_path.unlink(missing_ok=True)
                raise

    def delete_profile(self, voice_id: str) -> None:
        with self._lock:
            self.get_profile(voice_id)
            metadata_path = self._voices_dir / f"{voice_id}.json"
            profile_path = self._voices_dir / f"{voice_id}.npy"
            profile_path.unlink()
            metadata_path.unlink()
