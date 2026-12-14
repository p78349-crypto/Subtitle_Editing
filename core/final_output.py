from __future__ import annotations

from dataclasses import asdict, dataclass
from hashlib import sha256
from io import BytesIO
import logging
import os
from pathlib import Path
import tempfile

import numpy as np

from core.models import TimelineEntry
from core.project_store import PREVIOUS_AUDIO_ASSET, save_project
from core.subtitle_io import serialize_subtitle
from core.timeline_service import encode_wav, format_srt, format_tc


_LOG = logging.getLogger("SubtitleEditing.final_output")


@dataclass(frozen=True)
class FinalOutputPlan:
    project_path: Path
    audio_path: Path
    subtitle_path: Path
    source: dict[str, str] | None
    expected_project_hash: str | None = None


def write_final_output(
    plan: FinalOutputPlan,
    state: dict,
    entries: list[TimelineEntry],
    audio: np.ndarray,
    sample_rate: int,
    previous_entries: list[TimelineEntry],
    previous_audio: np.ndarray | None,
    previous_audio_sr: int,
    previous_audio_path: str,
    voice: str,
    speed: float,
    pause: float,
) -> str:
    """자막·WAV·SEP를 스테이징 후 덮어쓰기 없이 함께 확정한다."""
    _validate_plan(plan)
    if not entries or any(not entry.text.strip() for entry in entries):
        raise ValueError("최종 생성에는 비어 있지 않은 자막이 필요합니다.")
    if len(previous_entries) == 0:
        raise ValueError("생성 전 타임라인 스냅샷이 없습니다.")

    audio_data = encode_wav(audio, sample_rate)
    subtitle_data = _subtitle_bytes(plan.source, entries)
    output_state = dict(state)
    output_state["timeline"] = [asdict(entry) for entry in entries]
    output_state["timeline_before_final"] = [
        asdict(entry) for entry in previous_entries
    ]
    output_state["timeline_before_final_audio_asset"] = (
        PREVIOUS_AUDIO_ASSET if previous_audio is not None else None
    )
    output_state["timeline_before_final_audio_path"] = previous_audio_path
    output_state["timeline_before_final_audio_sr"] = previous_audio_sr
    output_state["timeline_selected"] = 0
    output_state["timeline_draft"] = [
        format_tc(entries[0].start_ms),
        format_tc(entries[0].end_ms),
        entries[0].text,
    ]
    output_state["audio_path"] = str(plan.audio_path)
    output_state["audio_sr"] = sample_rate
    output_state["voice"] = voice
    output_state["speed"] = speed
    output_state["pause"] = pause
    expected_review_config = {"voice": voice, "speed": speed}
    if output_state.get("voice_review_config") != expected_review_config:
        output_state["voice_review_config"] = expected_review_config
        for key in ("timeline", "timeline_before_final"):
            for entry in output_state.get(key, []):
                entry["voice_previewed"] = False
                entry["voice_approved"] = False
    output_state["final_output"] = {
        "audio_asset": plan.audio_path.name,
        "subtitle_asset": plan.subtitle_path.name,
        "audio_name": plan.audio_path.name,
        "subtitle_name": plan.subtitle_path.name,
    }

    assets = {
        plan.audio_path.name: audio_data,
        plan.subtitle_path.name: subtitle_data,
    }
    if previous_audio is not None:
        buffer = BytesIO()
        np.save(buffer, previous_audio, allow_pickle=False)
        assets[PREVIOUS_AUDIO_ASSET] = buffer.getvalue()

    return _publish(plan, output_state, assets)


def _validate_plan(plan: FinalOutputPlan) -> None:
    paths = (plan.project_path, plan.audio_path, plan.subtitle_path)
    parents = {path.resolve().parent for path in paths}
    if len(parents) != 1:
        raise ValueError("최종 출력 파일은 같은 폴더에 저장해야 합니다.")
    if (
        plan.project_path.suffix.lower() != ".sep"
        or plan.audio_path.suffix.lower() != ".wav"
        or not plan.subtitle_path.suffix
    ):
        raise ValueError("최종 출력 파일 이름 또는 형식이 올바르지 않습니다.")
    resolved_paths = {
        os.path.normcase(str(path.resolve())) for path in paths
    }
    if len(resolved_paths) != len(paths):
        raise ValueError("최종 출력 파일의 저장 경로가 겹칩니다.")
    if not plan.project_path.parent.is_dir():
        raise FileNotFoundError("최종 결과를 저장할 폴더가 없습니다.")


def _subtitle_bytes(
    source: dict[str, str] | None, entries: list[TimelineEntry]
) -> bytes:
    if source is None:
        return format_srt(entries).encode("utf-8")
    text = serialize_subtitle(source, entries)
    encoding = source.get("source_encoding", "utf-8")
    return text.encode(encoding)


def _project_hash(path: Path) -> str:
    digest = sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _publish(
    plan: FinalOutputPlan, state: dict, assets: dict[str, bytes]
) -> str:
    project_path = plan.project_path
    project_exists = project_path.exists()
    if project_exists:
        if plan.expected_project_hash is None:
            raise FileExistsError(
                f"프로젝트 파일이 이미 있습니다: {project_path.name}"
            )
        if _project_hash(project_path) != plan.expected_project_hash:
            raise RuntimeError("프로젝트 파일이 작업 중 외부에서 변경되었습니다.")
    elif plan.expected_project_hash is not None:
        raise FileNotFoundError("기존 프로젝트 파일이 사라졌습니다.")

    for path in (plan.audio_path, plan.subtitle_path):
        if path.exists():
            raise FileExistsError(
                f"기존 결과 파일은 덮어쓰지 않습니다: {path.name}"
            )

    parent = plan.project_path.parent
    published: list[Path] = []
    with tempfile.TemporaryDirectory(
        dir=parent, prefix=".subtitle-final-"
    ) as temp_dir:
        staging = Path(temp_dir)
        staged_audio = staging / plan.audio_path.name
        staged_subtitle = staging / plan.subtitle_path.name
        staged_project = staging / plan.project_path.name
        staged_audio.write_bytes(assets[plan.audio_path.name])
        staged_subtitle.write_bytes(assets[plan.subtitle_path.name])
        save_project(str(staged_project), state, None, assets=assets)
        staged_hash = _project_hash(staged_project)
        try:
            os.rename(staged_audio, plan.audio_path)
            published.append(plan.audio_path)
            os.rename(staged_subtitle, plan.subtitle_path)
            published.append(plan.subtitle_path)
            if plan.expected_project_hash is None:
                os.rename(staged_project, plan.project_path)
            else:
                if (
                    _project_hash(plan.project_path)
                    != plan.expected_project_hash
                ):
                    raise RuntimeError(
                        "프로젝트 파일이 작업 중 외부에서 변경되었습니다."
                    )
                os.replace(staged_project, plan.project_path)
        except Exception:
            for path in published:
                try:
                    path.unlink()
                except OSError:
                    _LOG.exception("미완성 최종 결과 정리 실패: %s", path)
            raise

    _LOG.info(
        "최종 TTS 출력 저장 완료: %s, %s, %s",
        plan.audio_path.name,
        plan.subtitle_path.name,
        plan.project_path.name,
    )
    return staged_hash
