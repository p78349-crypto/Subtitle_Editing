from __future__ import annotations

import json
from io import BytesIO
import os
from pathlib import Path
import re
import tempfile
import zipfile
import wave

import numpy as np

PREVIOUS_AUDIO_ASSET = "timeline_before_final_audio.npy"


def save_project(
    path: str,
    state: dict,
    audio: np.ndarray | None,
    assets: dict[str, bytes] | None = None,
) -> None:
    target = Path(path)
    _validate_assets(assets or {})
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            dir=target.parent, suffix=".tmp", delete=False
        ) as temp:
            temp_path = Path(temp.name)
        with zipfile.ZipFile(temp_path, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr(
                "project.json", json.dumps(state, ensure_ascii=False)
            )
            if audio is not None:
                with archive.open("audio.npy", "w", force_zip64=True) as out:
                    np.save(out, audio, allow_pickle=False)
            for name, content in (assets or {}).items():
                archive.writestr(name, content)
        os.replace(temp_path, target)
    finally:
        if temp_path is not None and temp_path.exists():
            temp_path.unlink()


def load_project(path: str) -> tuple[dict, np.ndarray | None]:
    with zipfile.ZipFile(path, "r") as archive:
        state = json.loads(archive.read("project.json").decode("utf-8"))
        validate_project(state)
        audio = None
        names = set(archive.namelist())
        final_output = state.get("final_output")
        if final_output:
            required = {
                final_output["audio_asset"],
                final_output["subtitle_asset"],
            }
            if not required.issubset(names):
                raise ValueError("프로젝트 최종 결과 파일이 없습니다.")
        if "audio.npy" in archive.namelist():
            with archive.open("audio.npy") as source:
                audio = np.load(source, allow_pickle=False)
            if audio.ndim != 1 or audio.dtype.kind != "f":
                raise ValueError("프로젝트 음성 데이터가 올바르지 않습니다.")
        elif final_output:
            audio_name = final_output["audio_asset"]
            audio, sample_rate = _decode_wav(archive.read(audio_name))
            if sample_rate != state["audio_sr"]:
                raise ValueError("프로젝트 최종 WAV 샘플레이트가 다릅니다.")
        before_audio = state.get("timeline_before_final_audio_asset")
        if before_audio:
            if before_audio not in names:
                raise ValueError("프로젝트 생성 전 음성이 없습니다.")
            old_audio = np.load(
                BytesIO(archive.read(before_audio)), allow_pickle=False
            )
            if old_audio.ndim != 1 or old_audio.dtype.kind != "f":
                raise ValueError("프로젝트 생성 전 음성 데이터가 올바르지 않습니다.")
            state["_runtime_timeline_before_audio"] = old_audio
    return state, audio


def load_project_assets(path: str) -> dict[str, bytes]:
    with zipfile.ZipFile(path, "r") as archive:
        state = json.loads(archive.read("project.json").decode("utf-8"))
        validate_project(state)
        names = set(archive.namelist())
        asset_names = []
        output = state.get("final_output")
        if output:
            asset_names.extend(
                (output["audio_asset"], output["subtitle_asset"])
            )
        before_audio = state.get("timeline_before_final_audio_asset")
        if before_audio:
            asset_names.append(before_audio)
        if not set(asset_names).issubset(names):
            raise ValueError("프로젝트 최종 결과 파일이 없습니다.")
        return {name: archive.read(name) for name in asset_names}


def _decode_wav(raw: bytes) -> tuple[np.ndarray, int]:
    try:
        with wave.open(BytesIO(raw), "rb") as wav:
            if wav.getnchannels() != 1 or wav.getsampwidth() != 2:
                raise ValueError("프로젝트 최종 WAV 형식이 올바르지 않습니다.")
            sample_rate = wav.getframerate()
            if sample_rate <= 0:
                raise ValueError(
                    "프로젝트 최종 WAV 샘플레이트가 올바르지 않습니다."
                )
            frame_count = wav.getnframes()
            samples = np.frombuffer(
                wav.readframes(frame_count), dtype="<i2"
            )
            if len(samples) != frame_count:
                raise ValueError("프로젝트 최종 WAV 데이터가 잘렸습니다.")
    except wave.Error as exc:
        raise ValueError("프로젝트 최종 WAV 파일이 손상되었습니다.") from exc
    audio = np.clip(samples.astype(np.float32) / 32767.0, -1.0, 1.0)
    return audio, sample_rate


def _validate_assets(assets: dict[str, bytes]) -> None:
    for name, content in assets.items():
        if (
            not isinstance(name, str)
            or not name
            or Path(name).name != name
            or name in (".", "..")
            or not isinstance(content, bytes)
        ):
            raise ValueError("프로젝트 첨부 파일 정보가 올바르지 않습니다.")


def validate_project(state: object) -> None:
    if not isinstance(state, dict) or state.get("version") != 1:
        raise ValueError("지원하지 않는 프로젝트 형식입니다.")
    text = state.get("text")
    reviewed = state.get("reviewed")
    entries = state.get("timeline")
    if not isinstance(text, str) or not isinstance(reviewed, list):
        raise ValueError("문장 데이터가 올바르지 않습니다.")
    if not all(isinstance(item, bool) for item in reviewed):
        raise ValueError("교정 완료 상태가 올바르지 않습니다.")
    if not isinstance(entries, list):
        raise ValueError("타임라인 데이터가 올바르지 않습니다.")
    _validate_timeline_entries(entries, "타임라인")
    before_entries = state.get("timeline_before_final")
    if before_entries is not None:
        if not isinstance(before_entries, list):
            raise ValueError("생성 전 타임라인 스냅샷이 올바르지 않습니다.")
        _validate_timeline_entries(before_entries, "생성 전 타임라인")
    before_audio = state.get("timeline_before_final_audio_asset")
    if before_audio is not None and before_audio != PREVIOUS_AUDIO_ASSET:
        raise ValueError("생성 전 음성 파일 정보가 올바르지 않습니다.")
    before_audio_path = state.get("timeline_before_final_audio_path", "")
    before_audio_sr = state.get("timeline_before_final_audio_sr", 1)
    if not isinstance(before_audio_path, str):
        raise ValueError("생성 전 음성 경로가 올바르지 않습니다.")
    if type(before_audio_sr) is not int or before_audio_sr <= 0:
        raise ValueError("생성 전 음성 샘플레이트가 올바르지 않습니다.")
    final_output = state.get("final_output")
    if final_output is not None:
        if not isinstance(final_output, dict):
            raise ValueError("최종 결과 정보가 올바르지 않습니다.")
        if not isinstance(before_entries, list) or not before_entries:
            raise ValueError("최종 생성 전 타임라인이 없습니다.")
        audio_asset = final_output.get("audio_asset")
        subtitle_asset = final_output.get("subtitle_asset")
        if (
            not _safe_asset_name(audio_asset, ".wav")
            or not _safe_asset_name(subtitle_asset)
            or audio_asset == subtitle_asset
            or final_output.get("audio_name") != audio_asset
            or final_output.get("subtitle_name") != subtitle_asset
        ):
            raise ValueError("최종 결과 파일 정보가 올바르지 않습니다.")
    if state.get("mode") not in ("edit", "timeline"):
        raise ValueError("편집 모드가 올바르지 않습니다.")
    locked = state.get("subtitle_locked", False)
    if type(locked) is not bool:
        raise ValueError("자막 전용 잠금 상태가 올바르지 않습니다.")
    source = state.get("subtitle_source")
    if source is not None:
        if (
            not isinstance(source, dict)
            or source.get("format") not in {
                "srt", "vtt", "sbv", "ass", "ssa",
                "smi", "sami", "ttml", "dfxp", "xml", "sub",
                "lrc", "scc", "stl",
            }
            or not isinstance(source.get("source_name"), str)
            or not isinstance(source.get("source_text"), str)
            or not isinstance(source.get("source_path", ""), str)
            or not isinstance(source.get("source_encoding", "utf-8"), str)
            or not isinstance(source.get("frame_rate", ""), str)
        ):
            raise ValueError("원본 자막 정보가 올바르지 않습니다.")
    if locked and (state["mode"] != "timeline" or source is None):
        raise ValueError("자막 전용 프로젝트 정보가 올바르지 않습니다.")
    for key in ("cursor", "audio_path", "voice"):
        if not isinstance(state.get(key), str):
            raise ValueError(f"{key} 설정이 올바르지 않습니다.")
    if not re.fullmatch(r"[1-9]\d*\.\d+", state["cursor"]):
        raise ValueError("커서 위치가 올바르지 않습니다.")
    for key in ("speed", "pause"):
        if type(state.get(key)) not in (int, float):
            raise ValueError(f"{key} 설정이 올바르지 않습니다.")
    if not 0.5 <= state["speed"] <= 2 or not 0 <= state["pause"] <= 2:
        raise ValueError("음성 속도 또는 문장 간격이 올바르지 않습니다.")
    if type(state.get("audio_sr")) is not int or state["audio_sr"] <= 0:
        raise ValueError("음성 샘플레이트가 올바르지 않습니다.")
    review_config = state.get("voice_review_config")
    if review_config is not None:
        if (
            not isinstance(review_config, dict)
            or not isinstance(review_config.get("voice"), str)
            or type(review_config.get("speed")) not in (int, float)
            or not 0.5 <= review_config["speed"] <= 2
        ):
            raise ValueError("음성 검수 설정이 올바르지 않습니다.")
        if (
            review_config["voice"] != state["voice"]
            or review_config["speed"] != state["speed"]
        ):
            raise ValueError("음성 검수 설정이 현재 설정과 다릅니다.")
    elif any(
        entry.get("voice_previewed", False)
        or entry.get("voice_approved", False)
        for rows in (entries, before_entries or [])
        for entry in rows
    ):
        raise ValueError("음성 검수 상태에 설정 정보가 없습니다.")
    if type(state.get("timeline_selected")) is not int:
        raise ValueError("타임라인 선택 위치가 올바르지 않습니다.")
    draft = state.get("timeline_draft")
    if not isinstance(draft, list) or len(draft) != 3:
        raise ValueError("타임라인 입력 내용이 올바르지 않습니다.")
    if not all(isinstance(value, str) for value in draft):
        raise ValueError("타임라인 입력 내용이 올바르지 않습니다.")


def _validate_timeline_entries(entries: list, label: str) -> None:
    for entry in entries:
        if not isinstance(entry, dict) or not isinstance(
            entry.get("text"), str
        ):
            raise ValueError(f"{label} 문장이 올바르지 않습니다.")
        if any(
            type(entry.get(key)) is not int or entry[key] < 0
            for key in ("start_ms", "end_ms")
        ):
            raise ValueError(f"{label} 시간이 올바르지 않습니다.")
        previewed = entry.get("voice_previewed", False)
        approved = entry.get("voice_approved", False)
        if type(previewed) is not bool or type(approved) is not bool:
            raise ValueError(f"{label} 음성 검수 상태가 올바르지 않습니다.")
        if approved and not previewed:
            raise ValueError(f"{label} 승인 전에 미리듣기가 필요합니다.")


def _safe_asset_name(name: object, suffix: str | None = None) -> bool:
    if (
        not isinstance(name, str)
        or not name
        or Path(name).name != name
        or "/" in name
        or "\\" in name
        or name in (".", "..")
    ):
        return False
    return suffix is None or name.lower().endswith(suffix)
