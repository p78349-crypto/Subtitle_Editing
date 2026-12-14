from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

from core.models import VoiceInfo
from tts import TTSManager
from tts.openvoice_engine import OpenVoiceEngine


def _write_profile(
    directory: Path, suffix: str, name: str
) -> str:
    voice_id = f"voice_{suffix * 64}"
    directory.mkdir(parents=True, exist_ok=True)
    np.save(directory / f"{voice_id}.npy", np.ones((1, 256, 1)))
    (directory / f"{voice_id}.json").write_text(
        json.dumps(
            {"name": name, "base_voice": "edge:ko-KR-SunHiNeural"}
        ),
        encoding="utf-8",
    )
    return voice_id


class OpenVoiceStorageTest(unittest.TestCase):
    def test_lists_only_complete_profiles_from_injected_app_store(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            voices_dir = root / "app" / "voices"
            voice_id = _write_profile(voices_dir, "a", "내 목소리")
            (voices_dir / "voice_invalid.npy").write_bytes(b"invalid")
            engine = OpenVoiceEngine(voices_dir, root / "models")

            with self.assertLogs("SubtitleEditing.tts", level="WARNING"):
                voices = engine.list_voices()

            self.assertEqual(
                [(voice.key, voice.label) for voice in voices],
                [(f"clone:{voice_id}", "OpenVoice · 내 목소리")],
            )

    def test_rename_and_delete_stay_within_app_profile_store(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            voices_dir = root / "app" / "voices"
            first = _write_profile(voices_dir, "a", "첫 목소리")
            second = _write_profile(voices_dir, "b", "둘째 목소리")
            external = root / "other-project" / f"{first}.npy"
            external.parent.mkdir()
            external.write_bytes(b"untouched")
            engine = OpenVoiceEngine(voices_dir, root / "models")

            engine.rename_profile(first, "변경된 이름")

            self.assertEqual(
                engine.get_profile(first)["name"], "변경된 이름"
            )
            with self.assertRaisesRegex(ValueError, "이미 있습니다"):
                engine.rename_profile(first, "둘째 목소리")
            engine.delete_profile(first)

            self.assertFalse((voices_dir / f"{first}.npy").exists())
            self.assertFalse((voices_dir / f"{first}.json").exists())
            self.assertTrue((voices_dir / f"{second}.npy").exists())
            self.assertTrue(external.exists())

    def test_invalid_profile_ids_cannot_escape_store(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            engine = OpenVoiceEngine(root / "voices", root / "models")

            with self.assertRaises(ValueError):
                engine.delete_profile("..\\outside")
            with self.assertRaisesRegex(ValueError, "다시 등록"):
                engine.get_profile("legacy-shared-id")

    def test_missing_model_reports_exact_app_path_and_download(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            engine = OpenVoiceEngine(root / "voices", root / "models")
            with patch("importlib.util.find_spec", return_value=object()):
                message = engine.availability_error()

            self.assertIn(str(root / "models"), message)
            self.assertIn("checkpoints_v2_0417.zip", message)

    def test_registration_fails_with_download_guidance_without_model(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            sample = root / "sample.wav"
            sample.write_bytes(b"temporary wav")
            engine = OpenVoiceEngine(root / "voices", root / "models")

            with self.assertRaisesRegex(
                FileNotFoundError, "checkpoints_v2_0417.zip"
            ):
                engine.register_profile(
                    sample, "샘플", "edge:ko-KR-SunHiNeural"
                )


class TTSManagerOpenVoiceTest(unittest.TestCase):
    def test_clone_uses_profile_base_voice_and_no_shared_bridge(self):
        calls = []

        class FakeEdge:
            def list_voices(self):
                return [
                    VoiceInfo("edge", "ko-KR-SunHiNeural", "선희")
                ]

            def synthesize(self, text, voice_id, speed=1.0, pitch="+0Hz"):
                calls.append((text, voice_id, speed, pitch))
                return np.array([0.1, 0.2], dtype=np.float32), 24000

            def close(self):
                pass

        class FakeOpenVoice:
            def __init__(self):
                self.registered_base_voice = ""

            def availability_error(self):
                return ""

            def list_voices(self):
                return [VoiceInfo("clone", "a" * 64, "OpenVoice · 샘플")]

            def get_profile(self, _voice_id):
                return {"name": "샘플", "base_voice": "edge:ko-KR-SunHiNeural"}

            def synthesize(self, voice_id, audio, sample_rate):
                self.synthesized = (voice_id, audio.copy(), sample_rate)
                return audio * 2, sample_rate

            def register_profile(
                self, _path, _name, base_voice, _progress=None
            ):
                self.registered_base_voice = base_voice
                return "b" * 64

            def rename_profile(self, _voice_id, _name):
                pass

            def delete_profile(self, _voice_id):
                pass

        openvoice = FakeOpenVoice()
        with patch("tts.EdgeTTSEngine", FakeEdge), patch(
            "tts.OpenVoiceEngine", return_value=openvoice
        ), patch("tts.WindowsTTSEngine.is_available", return_value=False):
            manager = TTSManager()
            try:
                voices = manager.list_voices("ko")
                self.assertIn("clone:" + "a" * 64, [v.key for v in voices])
                audio, sample_rate = manager.synthesize(
                    "clone:" + "a" * 64, "hello", 1.2, "+2Hz"
                )
                self.assertEqual(calls, [
                    ("hello", "ko-KR-SunHiNeural", 1.2, "+2Hz")
                ])
                self.assertEqual(
                    openvoice.synthesized[0:1] + openvoice.synthesized[2:],
                    ("a" * 64, 24000),
                )
                np.testing.assert_allclose(audio, [0.2, 0.4])
                self.assertEqual(sample_rate, 24000)
                self.assertEqual(
                    manager.register_voice_profile(
                        "sample.wav", "새 목소리", "ko-KR-SunHiNeural"
                    ),
                    "clone:" + "b" * 64,
                )
                self.assertEqual(
                    openvoice.registered_base_voice,
                    "edge:ko-KR-SunHiNeural",
                )
                with self.assertRaisesRegex(RuntimeError, "Supertonic"):
                    manager.synthesize("supertonic:F1", "hello")
            finally:
                manager.close()


if __name__ == "__main__":
    unittest.main()
