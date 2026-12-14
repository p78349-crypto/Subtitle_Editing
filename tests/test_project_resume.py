from __future__ import annotations

from pathlib import Path
import tempfile
import tkinter as tk
import unittest
from unittest.mock import patch

import numpy as np

from core.models import SentenceItem, TimelineEntry, VoiceInfo
from core.project_store import load_project
from ui.main_window import MainWindow


class FakeTTS:
    def list_voices(self, lang="ko"):
        return [VoiceInfo("edge", "ko-KR-SunHiNeural", "한국어", "ko")]

    def close(self):
        pass


class ProjectResumeTest(unittest.TestCase):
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

    def test_controls_visible_in_default_and_minimum_window(self):
        root = self.root
        root.attributes("-alpha", 0.0)
        root.deiconify()
        w = self.window
        w._editor.load([SentenceItem(0, "first")])
        w._refresh_all()

        def widgets(parent):
            for child in parent.winfo_children():
                yield child
                yield from widgets(child)

        for geometry in ("960x620", "780x480"):
            root.geometry(geometry)
            root.update()
            controls = [
                widget for widget in widgets(w._player_bar)
                if widget.winfo_class() in ("Button", "TCombobox")
            ]
            controls += [
                widget for widget in widgets(w._tok_panel)
                if widget.winfo_class() == "Button"
            ]
            for widget in controls:
                self.assertTrue(widget.winfo_ismapped(), str(widget))
                self.assertGreaterEqual(
                    widget.winfo_width(), widget.winfo_reqwidth(), str(widget)
                )
                right = widget.winfo_rootx() + widget.winfo_width()
                bottom = widget.winfo_rooty() + widget.winfo_height()
                self.assertLessEqual(right, root.winfo_rootx()
                                     + root.winfo_width(), str(widget))
                self.assertLessEqual(bottom, root.winfo_rooty()
                                     + root.winfo_height(), str(widget))

            buttons = [
                widget for widget in controls
                if widget.winfo_class() == "Button"
                and widget.cget("text") == w._i18n.t("btn_play_one")
            ]
            self.assertEqual(len(buttons), 1)
            with patch.object(w._player, "play_single") as play:
                buttons[0].invoke()
                play.assert_called_once_with(0, "first")
            buttons = [
                widget for widget in controls
                if widget.winfo_class() == "Button"
                and widget.cget("text") == w._i18n.t("btn_play_all")
            ]
            self.assertEqual(len(buttons), 1)
            with patch.object(w._player, "play_sequence") as play:
                buttons[0].invoke()
                self.assertEqual(play.call_args.args[0], 0)

        w._toggle_mode()
        root.update()
        for widget in widgets(w._player_bar):
            if widget.winfo_class() in ("Button", "TCombobox"):
                self.assertTrue(widget.winfo_ismapped(), str(widget))

    def test_roundtrip_text_timeline_audio_and_draft(self):
        w = self.window
        w._editor.load([SentenceItem(0, "첫 줄"), SentenceItem(1, "둘째")])
        w._active_idx = 0
        w._refresh_all()
        w._tok_panel.text_widget.mark_set("insert", "2.1")
        w._sync_from_text(1)
        w._toggle_mode()
        p = w._timeline_panel
        p.set_entries([
            TimelineEntry(0, "첫 줄", 0, 900),
            TimelineEntry(1, "둘째", 900, 1800),
        ])
        p._txt_var.set("적용 전 문장")
        p._audio_pcm = np.array([0.25, -0.5], dtype=np.float32)
        p._audio_sr = 24000
        with tempfile.TemporaryDirectory() as directory:
            path = str(Path(directory) / "작업.sep")
            w._projects.path = path
            self.assertTrue(w._projects.save())
            state, audio = load_project(path)
            w._projects._restore(state, audio)
            self.root.update()
            self.assertEqual(w._mode, "timeline")
            self.assertEqual(w._tok_panel.get_lines(), ["첫 줄", "둘째"])
            self.assertEqual(w._tok_panel.text_widget.index("insert"), "2.1")
            self.assertEqual(p.entries[0].end_ms, 900)
            self.assertEqual(p._txt_var.get(), "적용 전 문장")
            np.testing.assert_array_equal(p._audio_pcm, [0.25, -0.5])
            self.assertEqual(p._audio_sr, 24000)
            with patch(
                "ui.timeline_panel.messagebox.askyesnocancel",
                return_value=False,
            ):
                p._tree.selection_set("1")
                self.root.update()
            self.assertEqual(p._txt_var.get(), "둘째")

    def test_close_empty_and_cancel_nonempty(self):
        w = self.window
        with patch("ui.project_actions.messagebox.askyesnocancel") as ask:
            self.assertTrue(w._projects.confirm_discard())
            ask.assert_not_called()
            w._tok_panel.text_widget.insert("1.0", "작업")
            ask.return_value = None
            self.assertFalse(w._projects.confirm_discard())
            ask.assert_called_once()

    def test_removed_voice_project_warns_and_preserves_text(self):
        w = self.window
        w._tok_panel.text_widget.insert("1.0", "보존할 문장")
        state = w._projects._snapshot()
        state["voice"] = "clone:sample"
        with patch("tkinter.messagebox.showwarning") as warning:
            w._projects._restore(state, None)
        warning.assert_called_once()
        self.assertEqual(w._tok_panel.get_lines(), ["보존할 문장"])
        self.assertEqual(
            w._player_bar.current_config()[0], "edge:ko-KR-SunHiNeural"
        )

    def test_external_change_is_not_overwritten(self):
        w = self.window
        w._tok_panel.text_widget.insert("1.0", "원본 작업")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "작업.sep"
            w._projects.path = str(path)
            self.assertTrue(w._projects.save())
            path.write_bytes("외부 변경".encode("utf-8"))
            with patch("ui.project_actions.messagebox.showwarning"):
                self.assertFalse(w._projects.save())
            self.assertEqual(path.read_bytes(), "외부 변경".encode("utf-8"))

    def test_save_cancellation_prevents_closing(self):
        w = self.window
        w._tok_panel.text_widget.insert("1.0", "작성 내용")
        with patch(
            "ui.project_actions.messagebox.askyesnocancel", return_value=True
        ), patch(
            "ui.project_actions.filedialog.asksaveasfilename", return_value=""
        ):
            w._on_close()
            self.assertTrue(self.root.winfo_exists())

    def test_project_open_restores_audio_and_active_text(self):
        w = self.window
        w._tok_panel.text_widget.insert("1.0", "저장된 문장")
        w._sync_from_text(0)
        with tempfile.TemporaryDirectory() as directory:
            path = str(Path(directory) / "작업.sep")
            w._projects.path = path
            self.assertTrue(w._projects.save())
            w._tok_panel.text_widget.insert("end-1c", " 변경")
            with patch(
                "ui.project_actions.filedialog.askopenfilename",
                return_value=path,
            ), patch(
                "ui.project_actions.messagebox.askyesnocancel",
                return_value=False,
            ):
                w._projects.open()
            self.assertEqual(w._tok_panel.get_lines(), ["저장된 문장"])

    def test_undo_redo_and_mode_switch_preserve_history(self):
        w = self.window
        text = w._tok_panel.text_widget
        text.insert("1.0", "문장")
        text.edit_separator()
        text.insert("end-1c", " 추가")
        w._sync_from_text(0)
        w._toggle_mode()
        w._toggle_mode()
        w._tok_panel.undo()
        self.assertEqual(text.get("1.0", "end-1c"), "문장")
        w._tok_panel.redo()
        self.assertEqual(text.get("1.0", "end-1c"), "문장 추가")

    def test_pending_timeline_input_requires_decision_before_switch(self):
        w = self.window
        w._editor.load([SentenceItem(0, "first")])
        w._refresh_all()
        w._toggle_mode()
        panel = w._timeline_panel
        panel._txt_var.set("pending")
        with patch(
            "ui.timeline_panel.messagebox.askyesnocancel", return_value=None
        ):
            w._toggle_mode()
        self.assertEqual(w._mode, "timeline")
        self.assertEqual(panel._txt_var.get(), "pending")
        with patch(
            "ui.timeline_panel.messagebox.askyesnocancel", return_value=True
        ):
            w._toggle_mode()
        self.assertEqual(w._mode, "edit")
        self.assertEqual(w._tok_panel.get_lines(), ["pending"])

    def test_generation_blocks_timeline_edits_and_audio_reselection(self):
        w = self.window
        w._editor.load([SentenceItem(0, "first")])
        w._refresh_all()
        w._toggle_mode()
        panel = w._timeline_panel
        with patch("ui.timeline_actions.run_tts_auto_async"):
            panel._start_auto()
            self.assertTrue(panel._gen_busy)
            self.assertTrue(panel._tree.instate(["disabled"]))
            self.assertEqual(str(panel._audio_btn["state"]), "disabled")
            panel._txt_var.set("changed")
            panel._apply_row()
            panel._pick_audio()
            self.assertEqual(panel.entries[0].text, "first")
            self.assertEqual(panel._audio_path, "")
            panel._finish_auto(
                [TimelineEntry(0, "first", 0, 1000)],
                np.ones(100, dtype=np.float32),
                100,
            )
            self.assertFalse(panel._gen_busy)
            self.assertFalse(panel._tree.instate(["disabled"]))
            self.assertEqual(str(panel._audio_btn["state"]), "normal")

    def test_cancel_row_change_preserves_pending_input(self):
        w = self.window
        w._editor.load([SentenceItem(0, "first"), SentenceItem(1, "second")])
        w._refresh_all()
        w._toggle_mode()
        panel = w._timeline_panel
        self.root.update()
        panel._txt_var.set("pending")
        with patch(
            "ui.timeline_panel.messagebox.askyesnocancel", return_value=None
        ):
            panel._tree.selection_set("1")
            self.root.update()
        self.assertEqual(panel._selected_idx, 0)
        self.assertEqual(panel._txt_var.get(), "pending")
        self.assertEqual(panel._tree.selection(), ("0",))

    def test_saving_before_reopening_same_project_loads_saved_content(self):
        w = self.window
        text = w._tok_panel.text_widget
        text.insert("1.0", "처음")
        with tempfile.TemporaryDirectory() as directory:
            path = str(Path(directory) / "작업.sep")
            w._projects.path = path
            self.assertTrue(w._projects.save())
            text.insert("end-1c", " 변경")
            with patch(
                "ui.project_actions.filedialog.askopenfilename",
                return_value=path,
            ), patch(
                "ui.project_actions.messagebox.askyesnocancel",
                return_value=True,
            ):
                w._projects.open()
            self.assertEqual(text.get("1.0", "end-1c"), "처음 변경")


if __name__ == "__main__":
    unittest.main()
