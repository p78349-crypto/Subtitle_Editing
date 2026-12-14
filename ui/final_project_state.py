from __future__ import annotations

from dataclasses import asdict
from io import BytesIO

import numpy as np

from core.models import TimelineEntry
from core.project_store import (
    PREVIOUS_AUDIO_ASSET,
    load_project_assets,
    save_project,
)


class FinalProjectState:
    @staticmethod
    def _restore_final_state(panel, state: dict) -> None:
        panel._final_output = state.get("final_output")
        before = state.get("timeline_before_final")
        if panel._final_output is None or before is None:
            panel._final_output = None
            panel._previous_final_entries = None
            panel._previous_final_audio = None
            panel._previous_final_audio_path = ""
            panel._restore_final_btn.config(state="disabled")
            return
        entries = [
            TimelineEntry(
                i,
                row["text"],
                row["start_ms"],
                row["end_ms"],
                row.get("voice_previewed", False),
                row.get("voice_approved", False),
            )
            for i, row in enumerate(before)
        ]
        panel._set_previous_final_snapshot(
            entries,
            state.get("_runtime_timeline_before_audio"),
            state["timeline_before_final_audio_sr"],
            state["timeline_before_final_audio_path"],
        )

    def _snapshot(self) -> dict:
        w = self.window
        panel = w._timeline_panel
        voice, speed, pause = w._player_bar.current_config()
        text = (
            "\n".join(entry.text for entry in panel.entries)
            if w._subtitle_locked
            else w._tok_panel.text_widget.get("1.0", "end-1c")
        )
        state = {
            "version": 1,
            "text": text,
            "reviewed": [item.reviewed for item in w._editor.items],
            "timeline": [asdict(item) for item in panel.entries],
            "timeline_selected": panel._selected_idx,
            "timeline_draft": [
                panel._start_var.get(), panel._end_var.get(),
                panel._txt_var.get(),
            ],
            "cursor": w._tok_panel.text_widget.index("insert"),
            "mode": w._mode,
            "subtitle_locked": w._subtitle_locked,
            "subtitle_source": panel._subtitle_source,
            "voice": voice,
            "speed": speed,
            "voice_review_config": {
                "voice": voice,
                "speed": speed,
            },
            "pause": pause,
            "audio_path": panel._audio_path,
            "audio_sr": panel._audio_sr,
        }
        if panel._final_output is not None:
            state["final_output"] = dict(panel._final_output)
            state["timeline_before_final"] = [
                asdict(item) for item in panel._previous_final_entries or []
            ]
            state["timeline_before_final_audio_asset"] = (
                PREVIOUS_AUDIO_ASSET
                if panel._previous_final_audio is not None
                else None
            )
            state["timeline_before_final_audio_path"] = (
                panel._previous_final_audio_path
            )
            state["timeline_before_final_audio_sr"] = (
                panel._previous_final_audio_sr
            )
        return state

    def _save_project(self, path: str, state: dict, audio) -> None:
        assets = None
        if state.get("final_output"):
            if not self.path:
                raise ValueError("최종 출력이 포함된 원본 프로젝트가 없습니다.")
            assets = load_project_assets(self.path)
            output = state["final_output"]
            required = {
                output["audio_asset"],
                output["subtitle_asset"],
            }
            if not required.issubset(assets):
                raise ValueError("프로젝트 최종 결과 파일이 없습니다.")
            if self.window._timeline_panel._previous_final_audio is not None:
                buffer = BytesIO()
                np.save(
                    buffer,
                    self.window._timeline_panel._previous_final_audio,
                    allow_pickle=False,
                )
                assets[PREVIOUS_AUDIO_ASSET] = buffer.getvalue()
        save_project(path, state, audio, assets=assets)
