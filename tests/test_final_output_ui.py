from __future__ import annotations

from pathlib import Path
import tempfile
import tkinter as tk
import unittest
from unittest.mock import patch

import numpy as np

from core.final_output import FinalOutputPlan, write_final_output
from core.models import SentenceItem, TimelineEntry, VoiceInfo
from core.project_store import (
    load_project,
    load_project_assets,
    save_project,
)
from ui.main_window import MainWindow


class FakeTTS:
    def list_voices(self, lang="ko"):
        if lang != "ko":
            raise ValueError(f"unsupported test language: {lang}")
        return [VoiceInfo("edge", "ko-KR-SunHiNeural", "한국어", "ko")]

    def close(self):
        pass


class FinalOutputUITest(unittest.TestCase):
    def setUp(self):
        self.patcher = patch("ui.main_window.TTSManager", FakeTTS)
        self.patcher.start()
        self.root = tk.Tk()
        self.root.withdraw()
        self.window = MainWindow(self.root)

    def tearDown(self):
        if self.root.winfo_exists():
            self.root.update()
            self.root.destroy()
        self.patcher.stop()

    def test_resume_and_restore_previous_snapshot(self):
        window = self.window
        window._editor.load([SentenceItem(0, "완성 문장")])
        window._active_idx = 0
        window._refresh_all()
        panel = window._timeline_panel
        panel.set_entries([TimelineEntry(0, "완성 문장", 0, 900)])
        previous_audio = np.array([0.1, -0.2], dtype=np.float32)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            plan = FinalOutputPlan(
                root / "완성.sep",
                root / "완성.wav",
                root / "완성.srt",
                None,
            )
            write_final_output(
                plan,
                window._projects._snapshot(),
                [TimelineEntry(0, "완성 문장", 0, 1000)],
                np.array([0.5, -0.5], dtype=np.float32),
                24000,
                panel.entries,
                previous_audio,
                16000,
                "",
                "edge:voice",
                1.0,
                0.0,
            )
            state, audio = load_project(str(plan.project_path))
            window._projects._restore(state, audio)
            self.assertEqual(panel._final_output["audio_asset"], "완성.wav")
            self.assertEqual(panel._previous_final_entries[0].end_ms, 900)
            window._projects.path = str(plan.project_path)
            window._projects.saved_hash = window._projects._file_hash(
                str(plan.project_path)
            )
            self.assertTrue(window._projects.save())
            self.assertEqual(
                set(load_project_assets(str(plan.project_path))),
                {
                    "완성.wav",
                    "완성.srt",
                    "timeline_before_final_audio.npy",
                },
            )
            with patch(
                "ui.timeline_final_actions.messagebox.askyesno",
                return_value=True,
            ):
                panel._restore_final_snapshot()
            self.assertEqual(panel.entries[0].end_ms, 900)
            np.testing.assert_array_equal(panel._audio_pcm, previous_audio)
            self.assertIsNone(panel._final_output)

    def test_partial_or_cancelled_generation_does_not_commit(self):
        panel = self.window._timeline_panel
        panel._final_generation_entries = [
            TimelineEntry(0, "하나"),
            TimelineEntry(1, "둘"),
        ]
        plan = FinalOutputPlan(
            Path("output.sep"),
            Path("output.wav"),
            Path("output.srt"),
            None,
        )
        with patch.object(panel, "_commit_final_output") as commit, patch(
            "ui.timeline_final_actions.messagebox.showerror"
        ) as showerror:
            panel._gen_stop.set()
            panel._finish_final_output(
                plan,
                panel._final_generation_entries,
                np.ones(10, dtype=np.float32),
                24000,
                ("edge:voice", 1.0, 0.0),
                panel._final_generation_entries,
                None,
                16000,
                "",
            )
            panel._gen_stop.clear()
            panel._finish_final_output(
                plan,
                panel._final_generation_entries[:1],
                np.ones(10, dtype=np.float32),
                24000,
                ("edge:voice", 1.0, 0.0),
                panel._final_generation_entries,
                None,
                16000,
                "",
            )
        commit.assert_not_called()
        self.assertEqual(showerror.call_count, 2)

    def test_completed_generation_commits_pcm_and_snapshot(self):
        panel = self.window._timeline_panel
        panel.set_entries([TimelineEntry(0, "완성 문장", 0, 900)])
        panel.entries[0].voice_previewed = True
        panel.entries[0].voice_approved = True
        plan = FinalOutputPlan(
            Path("output.sep"),
            Path("output.wav"),
            Path("output.srt"),
            None,
        )
        panel._prepare_final_output = lambda: plan
        generated = [TimelineEntry(0, "완성 문장", 0, 400)]
        audio = np.ones(9600, dtype=np.float32)
        def finish_generation(*args, **kwargs):
            self.assertEqual(args[0], panel.entries)
            kwargs["on_done"](generated, audio, 24000)

        with patch(
            "ui.timeline_final_actions.messagebox.askyesno", return_value=True
        ), patch(
            "ui.timeline_final_actions.run_tts_auto_async",
            side_effect=finish_generation,
        ), patch.object(panel, "_commit_final_output") as commit:
            panel._start_final_output()
            self.root.update()
        self.assertEqual(commit.call_args.args[0], plan)
        self.assertEqual(commit.call_args.args[1], generated)
        np.testing.assert_array_equal(commit.call_args.args[2], audio)
        self.assertEqual(commit.call_args.args[3], 24000)
        self.assertEqual(commit.call_args.args[5][0].end_ms, 900)
        self.assertTrue(generated[0].voice_approved)
        panel._set_busy(False)

    def test_voice_review_gate_and_text_invalidation(self):
        panel = self.window._timeline_panel
        panel.set_entries([
            TimelineEntry(0, "확인할 문장", 0, 900),
            TimelineEntry(1, "유지할 문장", 900, 1800, True, True),
        ])
        panel._on_preview_voice = (
            lambda index, _text, completed: completed(index)
        )
        with patch(
            "ui.timeline_final_actions.messagebox.showwarning"
        ) as warning:
            panel._start_final_output()
        warning.assert_called_once()
        self.assertFalse(panel._voice_review_complete())

        panel._preview_selected_voice()
        self.root.update()
        self.assertTrue(panel.entries[0].voice_previewed)
        self.assertFalse(panel.entries[0].voice_approved)
        panel._approve_selected_voice()
        self.assertTrue(panel._voice_review_complete())
        self.assertEqual(str(panel._final_btn["state"]), "normal")

        panel._txt_var.set("바뀐 문장")
        self.assertTrue(panel._apply_row())
        self.assertTrue(panel.entries[1].voice_approved)
        self.assertFalse(panel.entries[0].voice_previewed)
        self.assertFalse(panel.entries[0].voice_approved)
        self.assertFalse(panel._voice_review_complete())

    def test_voice_config_change_invalidates_all_approvals(self):
        panel = self.window._timeline_panel
        panel.set_entries([
            TimelineEntry(0, "하나", 0, 500, True, True),
            TimelineEntry(1, "둘", 500, 1000, True, True),
        ])
        panel._previous_final_entries = [
            TimelineEntry(0, "이전 상태", 0, 500, True, True)
        ]
        voice, speed = panel._voice_config()
        panel._voice_review_config = (voice, speed)
        pause = panel._get_cfg()[2]
        self.window._player_bar._speed_var.set("1.2x")
        self.window._on_player_config_changed(voice, 1.2, pause)
        self.assertTrue(
            all(
                not entry.voice_previewed and not entry.voice_approved
                for entry in panel.entries
            )
        )
        self.assertFalse(panel._previous_final_entries[0].voice_approved)
        self.assertFalse(panel._voice_review_complete())

    def test_voice_review_state_survives_project_resume(self):
        panel = self.window._timeline_panel
        panel.set_entries([TimelineEntry(0, "검수된 문장", 0, 900)])
        panel.entries[0].voice_previewed = True
        panel.entries[0].voice_approved = True
        with tempfile.TemporaryDirectory() as directory:
            path = str(Path(directory) / "검수.sep")
            self.window._projects.path = path
            self.assertTrue(self.window._projects.save())
            state, audio = load_project(path)
            self.window._projects._restore(state, audio)
        self.assertTrue(panel.entries[0].voice_previewed)
        self.assertTrue(panel.entries[0].voice_approved)
        self.assertTrue(panel._voice_review_complete())

    def test_legacy_project_loads_with_unapproved_voice_state(self):
        panel = self.window._timeline_panel
        panel.set_entries([TimelineEntry(0, "기존 프로젝트", 0, 900)])
        state = self.window._projects._snapshot()
        state.pop("voice_review_config")
        for entry in state["timeline"]:
            entry.pop("voice_previewed")
            entry.pop("voice_approved")
        with tempfile.TemporaryDirectory() as directory:
            path = str(Path(directory) / "old.sep")
            save_project(path, state, None)
            restored, audio = load_project(path)
        self.window._projects._restore(restored, audio)
        self.assertFalse(panel.entries[0].voice_previewed)
        self.assertFalse(panel.entries[0].voice_approved)
        self.assertFalse(panel._voice_review_complete())

    def test_time_edit_invalidates_final_output(self):
        panel = self.window._timeline_panel
        panel.set_entries([TimelineEntry(0, "수정할 문장", 0, 900)])
        panel.entries[0].voice_previewed = True
        panel.entries[0].voice_approved = True
        panel._final_output = {
            "audio_asset": "done.wav",
            "subtitle_asset": "done.srt",
            "audio_name": "done.wav",
            "subtitle_name": "done.srt",
        }
        panel._previous_final_entries = [TimelineEntry(0, "이전", 0, 800)]
        panel._audio_pcm = np.ones(10, dtype=np.float32)
        panel._selected_idx = 0
        panel._load_row_fields(0)
        panel._nudge_end(100)
        self.assertEqual(panel.entries[0].end_ms, 1000)
        self.assertTrue(panel.entries[0].voice_approved)
        self.assertIsNone(panel._final_output)
        self.assertIsNone(panel._audio_pcm)


if __name__ == "__main__":
    unittest.main()
