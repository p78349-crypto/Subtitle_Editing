from __future__ import annotations

import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch
import wave

import numpy as np

from core.models import TimelineEntry
from core.whisper_sync import (
    WordStamp,
    align_sentences_to_words,
    find_whisper_model,
    run_whisper_sync,
    transcribe_words,
)


class TestWhisperSync(unittest.TestCase):
    def test_model_discovery_and_download_cache_are_app_local(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch("core.whisper_sync.WHISPER_MODEL_ROOT", root):
                self.assertEqual(find_whisper_model(), "large-v3-turbo")
                external = root / "other-whisper-model"
                external.mkdir()
                (external / "model.bin").touch()
                self.assertEqual(find_whisper_model(), "large-v3-turbo")
                local_model = root / "faster-whisper-large-v3-turbo"
                local_model.mkdir()
                (local_model / "model.bin").touch()
                self.assertEqual(find_whisper_model(), str(local_model))

    def test_model_download_uses_app_local_cache(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            calls = []

            class FakeWhisperModel:
                def __init__(self, _model, **kwargs):
                    calls.append(kwargs)

                def transcribe(self, *_args, **_kwargs):
                    return [], None

            with patch("core.whisper_sync.WHISPER_MODEL_ROOT", root), patch(
                "faster_whisper.WhisperModel", FakeWhisperModel
            ):
                self.assertEqual(
                    transcribe_words(np.zeros(16, dtype=np.float32)), []
                )

            self.assertEqual(calls[0]["download_root"], str(root))

    def test_no_recognized_words_is_an_error(self) -> None:
        entries = [TimelineEntry(0, "첫 문장")]
        with self.assertRaisesRegex(ValueError, "인식"):
            align_sentences_to_words(entries, [], 100)

    def test_alignment_past_audio_end_is_an_error(self) -> None:
        entries = [TimelineEntry(0, "first"), TimelineEntry(1, "other")]
        stamps = [WordStamp("first", 0, 100)]
        with self.assertRaisesRegex(ValueError, "길이"):
            align_sentences_to_words(entries, stamps, 100)

    def test_silent_wav_does_not_create_fabricated_timing(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "silent.wav"
            with wave.open(str(path), "wb") as stream:
                stream.setnchannels(1)
                stream.setsampwidth(2)
                stream.setframerate(16000)
                stream.writeframes(b"\0\0" * 16000)
            with patch("core.whisper_sync.transcribe_words", return_value=[]):
                with self.assertRaisesRegex(ValueError, "인식"):
                    run_whisper_sync(path, [TimelineEntry(0, "text")])

    def test_exact_and_typo_alignment(self) -> None:
        entries = [
            TimelineEntry(0, "오늘 날씨가 참 좋습니다."),
            TimelineEntry(1, "산책을 나가 볼까요."),
        ]
        stamps = [
            WordStamp("오늘", 100, 450),
            WordStamp("날씨가", 480, 900),
            WordStamp("참", 920, 1100),
            WordStamp("좋습니다", 1120, 1700),
            WordStamp("산책은", 2100, 2600),  # minor ASR typo
            WordStamp("나가", 2620, 2900),
            WordStamp("볼까요", 2920, 3400),
        ]
        aligned = align_sentences_to_words(entries, stamps, 3600)
        self.assertEqual(aligned[0].start_ms, 100)
        self.assertEqual(aligned[0].end_ms, 1700)
        self.assertEqual(aligned[1].start_ms, 2100)
        self.assertEqual(aligned[1].end_ms, 3400)
        self.assertEqual(aligned[1].text, "산책을 나가 볼까요.")

    def test_missing_middle_sentence_interpolated(self) -> None:
        entries = [
            TimelineEntry(0, "첫 문장."),
            TimelineEntry(1, "짧은 추임새."),
            TimelineEntry(2, "마지막 문장."),
        ]
        stamps = [
            WordStamp("첫", 0, 300),
            WordStamp("문장", 320, 700),
            WordStamp("마지막", 2000, 2500),
            WordStamp("문장", 2520, 3000),
        ]
        aligned = align_sentences_to_words(entries, stamps, 3200)
        self.assertEqual(aligned[0].end_ms, 700)
        self.assertGreaterEqual(aligned[1].start_ms, 700)
        self.assertLessEqual(aligned[1].end_ms, 2000)
        self.assertEqual(aligned[2].start_ms, 2000)


if __name__ == "__main__":
    unittest.main()
