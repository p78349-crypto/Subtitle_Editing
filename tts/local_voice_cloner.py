from __future__ import annotations

import hashlib
import importlib
import json
import logging
from collections.abc import Callable
from pathlib import Path
import tempfile
import threading

import numpy as np

from core.voice_storage import OPENVOICE_DOWNLOAD_URL

_LOG = logging.getLogger(__name__)


def _save_unique_profile(
    store: Path,
    name: str,
    embedding: np.ndarray,
    source: str,
    base_voice: str,
) -> Path:
    if (
        not name
        or any(ch in name for ch in r'\/:*?"<>|')
        or name in (".", "..")
    ):
        raise ValueError("목소리 이름에 사용할 수 없는 문자가 있습니다.")
    store.mkdir(parents=True, exist_ok=True)
    existing: set[str] = set()
    for metadata in store.glob("*.json"):
        try:
            data = json.loads(metadata.read_text(encoding="utf-8"))
            label = data.get("name")
            if isinstance(label, str):
                existing.add(label.casefold())
        except (OSError, ValueError, AttributeError) as exc:
            _LOG.warning("목소리 정보 읽기 실패 (%s): %s", metadata, exc)

    for number in range(1, 1000000):
        candidate = name if number == 1 else f"{name}_{number}"
        if candidate.casefold() in existing:
            continue
        digest = hashlib.sha256(candidate.casefold().encode("utf-8"))
        voice_id = f"voice_{digest.hexdigest()}"
        npy_path = store / f"{voice_id}.npy"
        json_path = store / f"{voice_id}.json"
        try:
            json_file = json_path.open("x", encoding="utf-8")
        except FileExistsError:
            continue
        try:
            npy_file = npy_path.open("xb")
        except FileExistsError:
            json_file.close()
            json_path.unlink()
            continue
        try:
            with json_file, npy_file:
                np.save(npy_file, embedding, allow_pickle=False)
                json.dump(
                    {
                        "name": candidate,
                        "source": source,
                        "base_voice": base_voice,
                    },
                    json_file,
                    ensure_ascii=False,
                    indent=2,
                )
        except Exception:
            npy_path.unlink(missing_ok=True)
            json_path.unlink(missing_ok=True)
            raise
        return npy_path
    raise RuntimeError("사용할 수 있는 목소리 이름이 없습니다.")


class LocalVoiceCloner:
    def __init__(self, voices_dir: Path, checkpoint_dir: Path) -> None:
        self._voices_dir = voices_dir
        self._checkpoint_dir = checkpoint_dir
        self._lock = threading.Lock()
        self._converter = None

    def _load_converter(self) -> None:
        if self._converter is not None:
            return
        config = self._checkpoint_dir / "converter" / "config.json"
        checkpoint = self._checkpoint_dir / "converter" / "checkpoint.pth"
        if not config.is_file() or not checkpoint.is_file():
            raise FileNotFoundError(
                "OpenVoice V2 모델이 없습니다. 공식 체크포인트를 내려받아 "
                f"다음 폴더에 압축을 풀어 주세요:\n{self._checkpoint_dir}\n"
                f"다운로드: {OPENVOICE_DOWNLOAD_URL}"
            )
        import torch

        openvoice_api = importlib.import_module("openvoice.api")
        converter_type = openvoice_api.ToneColorConverter

        device = "cuda" if torch.cuda.is_available() else "cpu"
        converter = converter_type(str(config), device=device)
        converter.load_ckpt(str(checkpoint))
        self._converter = converter

    def _extract_embedding(
        self,
        path: Path,
        *,
        use_vad: bool,
        progress: Callable[[int, str], None] | None = None,
    ):
        if not use_vad:
            return self._converter.extract_se(str(path))
        librosa = importlib.import_module("librosa")
        import soundfile as sf
        from faster_whisper.vad import get_speech_timestamps

        if progress:
            progress(40, "음성 파일 읽는 중")
        audio, _ = librosa.load(str(path), sr=16000, mono=True)
        if progress:
            progress(50, "말소리 구간 분석 중")
        segments = get_speech_timestamps(audio)
        if not segments:
            raise ValueError("참조 파일에서 음성을 찾을 수 없습니다.")
        speech = np.concatenate([
            audio[segment["start"]:segment["end"]]
            for segment in segments
        ])
        with tempfile.TemporaryDirectory() as temp_dir:
            clean_path = Path(temp_dir) / "reference.wav"
            sf.write(str(clean_path), speech, 16000)
            if progress:
                progress(70, "음색 특징 추출 중")
            return self._converter.extract_se(str(clean_path))

    def extract_profile(
        self,
        audio_path: str | Path,
        profile_name: str,
        base_voice: str,
        progress: Callable[[int, str], None] | None = None,
    ) -> Path:
        path = Path(audio_path)
        if path.suffix.lower() != ".wav" or not path.is_file():
            raise ValueError("앱 전용 등록에는 임시 WAV 샘플이 필요합니다.")
        if progress:
            progress(10, "OpenVoice V2 모델 불러오는 중")
        with self._lock:
            self._load_converter()
            if progress:
                progress(20, "음성 샘플 분석 중")
            embedding = self._extract_embedding(
                path, use_vad=True, progress=progress
            )
        if progress:
            progress(85, "앱 전용 프로필 저장 중")
        saved = _save_unique_profile(
            self._voices_dir,
            profile_name.strip(),
            embedding.cpu().numpy(),
            path.name,
            base_voice,
        )
        if progress:
            progress(100, "목소리 등록 완료")
        return saved

    def apply_clone(
        self,
        base_audio: np.ndarray,
        sample_rate: int,
        voice_id: str,
    ) -> tuple[np.ndarray, int]:
        import soundfile as sf
        import torch

        if (
            sample_rate <= 0
            or base_audio.ndim != 1
            or not base_audio.size
            or not np.isfinite(base_audio).all()
        ):
            raise ValueError("기본 음성 데이터가 올바르지 않습니다.")
        with self._lock:
            self._load_converter()
            target_path = self._voices_dir / f"{voice_id}.npy"
            if not target_path.is_file():
                raise FileNotFoundError(f"앱 전용 프로필이 없습니다: {voice_id}")
            target = torch.from_numpy(
                np.load(str(target_path), allow_pickle=False)
            ).float()
            if target.ndim == 1:
                target = target[None, :, None]
            elif target.ndim == 2:
                target = target.unsqueeze(0)
            if (
                target.ndim != 3
                or target.shape[0] != 1
                or target.shape[-1] != 1
            ):
                raise ValueError("OpenVoice 프로필 배열 형식이 올바르지 않습니다.")
            target = target.to(self._converter.device)
            with tempfile.TemporaryDirectory() as temp_dir:
                source_path = Path(temp_dir) / "base.wav"
                output_path = Path(temp_dir) / "cloned.wav"
                sf.write(str(source_path), base_audio, sample_rate)
                source = self._converter.extract_se(str(source_path))
                self._converter.convert(
                    audio_src_path=str(source_path),
                    src_se=source,
                    tgt_se=target,
                    output_path=str(output_path),
                    message="@" + voice_id[-7:],
                )
                audio, output_rate = sf.read(
                    str(output_path), dtype="float32"
                )
        if audio.ndim > 1:
            audio = audio.mean(axis=1)
        return np.asarray(audio, dtype=np.float32), int(output_rate)
