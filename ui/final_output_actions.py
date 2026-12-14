from __future__ import annotations

from hashlib import sha256
import logging
import os
from pathlib import Path
import threading
from tkinter import filedialog, messagebox

import numpy as np

from core.final_output import FinalOutputPlan, write_final_output
from core.models import TimelineEntry

_LOG = logging.getLogger("SubtitleEditing.final_output_ui")


def choose_final_output_plan(
    parent,
    source: dict[str, str] | None,
    current_project: str,
    saved_hash: str,
) -> FinalOutputPlan | None:
    initial_dir = None
    initial_name = "SubtitleEditing.sep"
    if source and source.get("source_path"):
        source_path = Path(source["source_path"])
        initial_dir = str(source_path.parent)
        initial_name = f"{Path(source['source_name']).stem}_완성.sep"
    elif current_project:
        current = Path(current_project)
        initial_dir, initial_name = str(current.parent), current.name

    selected = filedialog.asksaveasfilename(
        parent=parent,
        title="최종 결과 프로젝트 저장",
        initialdir=initial_dir,
        initialfile=initial_name,
        defaultextension=".sep",
        filetypes=[("Subtitle Editing 프로젝트", "*.sep")],
    )
    if not selected:
        return None
    project_path = Path(selected).resolve()
    if project_path.suffix.lower() != ".sep":
        messagebox.showerror(
            "저장 이름 오류", "프로젝트 파일은 .sep 확장자를 사용하세요.",
            parent=parent,
        )
        return None

    expected_hash = None
    if project_path.exists():
        same_project = bool(current_project) and (
            os.path.normcase(str(project_path))
            == os.path.normcase(str(Path(current_project).resolve()))
        )
        if not same_project or not saved_hash:
            messagebox.showerror(
                "프로젝트 파일 충돌",
                "기존 프로젝트는 덮어쓰지 않습니다. 다른 파일명을 선택하세요.",
                parent=parent,
            )
            return None
        if _file_hash(project_path) != saved_hash:
            messagebox.showerror(
                "프로젝트 변경",
                "프로젝트 파일이 외부에서 변경되었습니다. 다른 이름을 "
                "선택하세요.",
                parent=parent,
            )
            return None
        expected_hash = saved_hash

    subtitle_extension = ".srt"
    if source:
        subtitle_extension = (
            Path(source.get("source_name", "")).suffix
            or f".{source.get('format', 'srt')}"
        )
    audio_path = project_path.with_suffix(".wav")
    subtitle_path = project_path.with_suffix(subtitle_extension)
    if audio_path.exists() or subtitle_path.exists():
        messagebox.showerror(
            "결과 파일 충돌",
            "같은 이름의 WAV 또는 자막 파일이 이미 있습니다. "
            "다른 프로젝트 파일명을 선택하세요.",
            parent=parent,
        )
        return None
    return FinalOutputPlan(
        project_path,
        audio_path,
        subtitle_path,
        dict(source) if source else None,
        expected_hash,
    )


def _file_hash(path: Path) -> str:
    digest = sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


class FinalOutputActions:
    """최종 오디오·자막·프로젝트 파일 생성 동작."""

    def _prepare_final_output(self) -> FinalOutputPlan | None:
        return choose_final_output_plan(
            self._root,
            self._timeline_panel._subtitle_source,
            self._projects.path,
            self._projects.saved_hash,
        )

    def _commit_final_output(
        self,
        plan: FinalOutputPlan,
        entries: list[TimelineEntry],
        audio: np.ndarray,
        sample_rate: int,
        config: tuple[str, float, float],
        previous_entries: list[TimelineEntry],
        previous_audio: np.ndarray | None,
        previous_audio_sr: int,
        previous_audio_path: str,
    ) -> None:
        state = self._projects._snapshot()
        voice, speed, pause = config
        self._status_var.set("최종 WAV·자막·프로젝트를 저장합니다...")

        def worker() -> None:
            try:
                project_hash = write_final_output(
                    plan,
                    state,
                    entries,
                    audio,
                    sample_rate,
                    previous_entries,
                    previous_audio,
                    previous_audio_sr,
                    previous_audio_path,
                    voice,
                    speed,
                    pause,
                )
            except Exception as exc:
                _LOG.exception("최종 결과 저장 실패")
                self._root.after(
                    0, lambda error=str(exc): self._final_output_failed(error)
                )
                return
            self._root.after(
                0,
                lambda: self._final_output_succeeded(
                    plan,
                    entries,
                    audio,
                    sample_rate,
                    previous_entries,
                    previous_audio,
                    previous_audio_sr,
                    previous_audio_path,
                    project_hash,
                ),
            )

        threading.Thread(target=worker, daemon=True).start()

    def _final_output_failed(self, error: str) -> None:
        self._timeline_panel._set_busy(False)
        messagebox.showerror("최종 결과 저장 오류", error)

    def _final_output_succeeded(
        self,
        plan: FinalOutputPlan,
        entries: list[TimelineEntry],
        audio: np.ndarray,
        sample_rate: int,
        previous_entries: list[TimelineEntry],
        previous_audio: np.ndarray | None,
        previous_audio_sr: int,
        previous_audio_path: str,
        project_hash: str,
    ) -> None:
        panel = self._timeline_panel
        panel.set_entries(entries, invalidate_final=False)
        panel._audio_pcm = audio
        panel._audio_sr = sample_rate
        panel._audio_path = str(plan.audio_path)
        panel._audio_lbl.config(text=plan.audio_path.name)
        panel._set_previous_final_snapshot(
            previous_entries,
            previous_audio,
            previous_audio_sr,
            previous_audio_path,
        )
        panel._final_output = {
            "audio_asset": plan.audio_path.name,
            "subtitle_asset": plan.subtitle_path.name,
            "audio_name": plan.audio_path.name,
            "subtitle_name": plan.subtitle_path.name,
        }
        self._projects.path = str(plan.project_path)
        self._projects.saved_hash = project_hash
        panel._set_busy(False)
        self._status_var.set(
            "최종 출력 완료: "
            f"{plan.audio_path.name}, {plan.subtitle_path.name}, "
            f"{plan.project_path.name}"
        )
