from __future__ import annotations

from pathlib import Path
import tempfile
import tkinter as tk
import unittest
from unittest.mock import patch

from core.models import TimelineEntry, VoiceInfo
from core.project_store import load_project
from ui.main_window import MainWindow


class FakeTTS:
    def list_voices(self, lang="ko"):
        return [VoiceInfo("edge", "ko-KR-SunHiNeural", "한국어", "ko")]

    def close(self):
        pass


class SubtitleWorkflowTest(unittest.TestCase):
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

    def test_import_locks_timeline_and_saves_source_with_project(self):
        source_text = (
            "1\n00:00:01,000 --> 00:00:02,000\n첫 줄\n\n"
            "2\n00:00:03,000 --> 00:00:04,000\n둘째\n"
        )
        with tempfile.TemporaryDirectory() as directory:
            subtitle_path = Path(directory) / "원본.srt"
            subtitle_path.write_bytes(source_text.encode("utf-8"))
            with patch(
                "ui.document_actions.choose_document_file",
                return_value=subtitle_path,
            ):
                self.window._open_file()

            window = self.window
            panel = window._timeline_panel
            self.assertTrue(window._subtitle_locked)
            self.assertEqual(window._mode, "timeline")
            self.assertEqual(str(window._timeline_btn["state"]), "disabled")
            with patch("ui.main_window.messagebox.showinfo"):
                window._toggle_mode()
            self.assertEqual(window._mode, "timeline")
            self.assertEqual(
                [(entry.start_ms, entry.end_ms) for entry in panel.entries],
                [(1000, 2000), (3000, 4000)],
            )
            self.assertEqual(
                panel._subtitle_source["source_text"], source_text
            )

            project_path = Path(directory) / "locked.sep"
            window._projects.path = str(project_path)
            self.assertTrue(window._projects.save())
            state, audio = load_project(str(project_path))
            window._projects._restore(state, audio)
            self.assertTrue(window._subtitle_locked)
            self.assertEqual(window._mode, "timeline")
            self.assertEqual(panel._subtitle_source["format"], "srt")
            self.assertEqual(panel.entries[1].start_ms, 3000)

    def test_lrc_import_keeps_inferred_end_time_in_project(self):
        source = "[00:01.00]First\n[00:03.00]Last\n"
        with tempfile.TemporaryDirectory() as directory:
            subtitle_path = Path(directory) / "lyrics.lrc"
            subtitle_path.write_text(source, encoding="utf-8")
            with patch(
                "ui.document_actions.choose_document_file",
                return_value=subtitle_path,
            ):
                self.window._open_file()
            panel = self.window._timeline_panel
            self.assertTrue(self.window._subtitle_locked)
            self.assertEqual(
                [(entry.start_ms, entry.end_ms) for entry in panel.entries],
                [(1000, 3000), (3000, 6000)],
            )
            path = Path(directory) / "lyrics.sep"
            self.window._projects.path = str(path)
            self.assertTrue(self.window._projects.save())
            state, _ = load_project(str(path))
            self.assertEqual(state["subtitle_source"]["format"], "lrc")

    def test_text_move_undo_and_redo_never_change_timeline_times(self):
        panel = self.window._timeline_panel
        panel.set_entries([
            TimelineEntry(0, "오늘은 맑습니다.", 100, 1200),
            TimelineEntry(1, "산책을 갑니다.", 1400, 2500),
        ])
        panel.set_subtitle_source(
            {"format": "srt", "source_name": "sample.srt", "source_text": ""}
        )
        panel._text_entry.selection_range(0, 2)

        panel._move_text(1)
        self.assertEqual(
            [entry.text for entry in panel.entries],
            ["은 맑습니다.", "산책을 갑니다. 오늘"],
        )
        expected_times = [(100, 1200), (1400, 2500)]
        self.assertEqual(
            [(entry.start_ms, entry.end_ms) for entry in panel.entries],
            expected_times,
        )

        panel._undo_text_move()
        self.assertEqual(
            [entry.text for entry in panel.entries],
            ["오늘은 맑습니다.", "산책을 갑니다."],
        )
        panel._redo_text_move()
        self.assertEqual(
            [entry.text for entry in panel.entries],
            ["은 맑습니다.", "산책을 갑니다. 오늘"],
        )
        self.assertEqual(
            [(entry.start_ms, entry.end_ms) for entry in panel.entries],
            expected_times,
        )

    def test_tts_regeneration_requires_confirmation_for_existing_times(self):
        panel = self.window._timeline_panel
        panel.set_entries([TimelineEntry(0, "기존 시간", 100, 1200)])
        with patch(
            "ui.timeline_actions.messagebox.askyesno",
            return_value=False,
        ), patch("ui.timeline_actions.run_tts_auto_async") as run:
            panel._start_auto()
        run.assert_not_called()
        self.assertFalse(panel._gen_busy)


if __name__ == "__main__":
    unittest.main()
