from __future__ import annotations

import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

from core.final_output import FinalOutputPlan, write_final_output
from core.models import TimelineEntry
from core.project_store import load_project, load_project_assets


class FinalOutputTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.directory = Path(self.temp.name)
        self.plan = FinalOutputPlan(
            self.directory / "finished.sep",
            self.directory / "finished.wav",
            self.directory / "finished.srt",
            None,
        )
        self.entries = [TimelineEntry(0, "안녕하세요.", 0, 1000)]
        self.audio = np.array([0.25, -0.5], dtype=np.float32)
        self.previous = [TimelineEntry(0, "초기 문장", 100, 800)]
        self.state = {
            "version": 1,
            "text": "안녕하세요.",
            "reviewed": [False],
            "timeline": [
                {
                    "index": 0,
                    "text": "안녕하세요.",
                    "start_ms": 0,
                    "end_ms": 1000,
                }
            ],
            "timeline_selected": 0,
            "timeline_draft": ["00:00:00,000", "00:00:01,000", "안녕하세요."],
            "cursor": "1.0",
            "mode": "timeline",
            "subtitle_locked": False,
            "subtitle_source": None,
            "voice": "edge:voice",
            "speed": 1.0,
            "pause": 0.0,
            "audio_path": "",
            "audio_sr": 24000,
        }

    def tearDown(self) -> None:
        self.temp.cleanup()

    def _write(self, plan: FinalOutputPlan | None = None) -> str:
        return write_final_output(
            plan or self.plan,
            self.state,
            self.entries,
            self.audio,
            24000,
            self.previous,
            self.audio,
            24000,
            "",
            "edge:voice",
            1.0,
            0.0,
        )

    def test_packages_wav_subtitle_and_restore_snapshot(self) -> None:
        digest = self._write()
        self.assertEqual(
            digest,
            hashlib.sha256(self.plan.project_path.read_bytes()).hexdigest(),
        )
        assets = load_project_assets(str(self.plan.project_path))
        self.assertEqual(set(assets), {
            "finished.wav",
            "finished.srt",
            "timeline_before_final_audio.npy",
        })
        self.assertIn(b"00:00:00,000 --> 00:00:01,000", assets["finished.srt"])
        state, audio = load_project(str(self.plan.project_path))
        self.assertEqual(state["final_output"]["audio_asset"], "finished.wav")
        self.assertEqual(state["timeline_before_final"][0]["text"], "초기 문장")
        np.testing.assert_array_equal(
            state["_runtime_timeline_before_audio"], self.audio
        )
        self.assertIsNotNone(audio)
        np.testing.assert_allclose(audio, self.audio, atol=1 / 32767)

    def test_existing_result_file_is_never_overwritten(self) -> None:
        self.plan.subtitle_path.write_bytes(b"keep")
        with self.assertRaises(FileExistsError):
            self._write()
        self.assertEqual(self.plan.subtitle_path.read_bytes(), b"keep")
        self.assertFalse(self.plan.audio_path.exists())
        self.assertFalse(self.plan.project_path.exists())

    def test_failed_publish_removes_already_published_audio(self) -> None:
        import core.final_output as final_output

        original_rename = final_output.os.rename

        def fail_on_subtitle(source, target):
            if Path(target) == self.plan.subtitle_path:
                raise OSError("simulated publish failure")
            return original_rename(source, target)

        with patch(
            "core.final_output.os.rename", side_effect=fail_on_subtitle
        ):
            with self.assertRaisesRegex(OSError, "simulated"):
                self._write()
        self.assertFalse(self.plan.audio_path.exists())
        self.assertFalse(self.plan.subtitle_path.exists())
        self.assertFalse(self.plan.project_path.exists())

    def test_existing_project_requires_matching_hash(self) -> None:
        self.plan.project_path.write_bytes(b"changed")
        plan = FinalOutputPlan(
            self.plan.project_path,
            self.plan.audio_path,
            self.plan.subtitle_path,
            None,
            "not-the-current-hash",
        )
        with self.assertRaisesRegex(RuntimeError, "외부에서 변경"):
            self._write(plan)
        self.assertEqual(self.plan.project_path.read_bytes(), b"changed")
        self.assertFalse(self.plan.audio_path.exists())


if __name__ == "__main__":
    unittest.main()
