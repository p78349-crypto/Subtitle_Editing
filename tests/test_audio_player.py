from __future__ import annotations

import threading
import time
import unittest
from unittest.mock import patch

import numpy as np

from core.audio_player import AudioPlayer, _play_pcm


class TestAudioPlayer(unittest.TestCase):
    def test_synthesis_error_does_not_report_completion(self):
        class FailedTTS:
            def synthesize(self, *_args, **_kwargs):
                raise RuntimeError("synthesis failed")

        statuses = []
        completed = []
        player = AudioPlayer(
            FailedTTS(), lambda _: None, statuses.append,
            lambda: completed.append(True),
        )
        with self.assertLogs("SubtitleEditing.player", level="ERROR"):
            player._run_single(
                0,
                "text",
                threading.Event(),
                threading.Event(),
                lambda index: completed.append(index),
            )
        self.assertIn("synthesis failed", statuses[-1])
        self.assertEqual(completed, [])

    def test_single_play_completion_callback_requires_full_playback(self):
        class FakeTTS:
            def synthesize(self, *_args, **_kwargs):
                return np.ones(10, dtype=np.float32), 16000

        finished = []
        completed = []
        player = AudioPlayer(
            FakeTTS(), lambda _: None, lambda _: None,
            lambda: finished.append(True),
        )
        with patch(
            "core.audio_player._play_pcm", return_value=True
        ):
            player._run_single(
                3,
                "text",
                threading.Event(),
                threading.Event(),
                completed.append,
            )
        self.assertEqual(finished, [True])
        self.assertEqual(completed, [3])

        finished.clear()
        completed.clear()
        with patch(
            "core.audio_player._play_pcm", return_value=False
        ):
            player._run_single(
                3,
                "text",
                threading.Event(),
                threading.Event(),
                completed.append,
            )
        self.assertEqual(finished, [])
        self.assertEqual(completed, [])

    def test_stopped_synthesis_cannot_play_after_new_request(self):
        started = threading.Event()
        release = threading.Event()
        new_played = threading.Event()
        played = []

        class FakeTTS:
            def synthesize(self, _voice, text, speed=1.0):
                if text == "old":
                    started.set()
                    release.wait(5)
                return np.array([1 if text == "old" else 2]), 1000

        player = AudioPlayer(FakeTTS(), lambda _: None, lambda _: None,
                             lambda: None)

        def play(audio, *_args):
            played.append(int(audio[0]))
            new_played.set()
            return True

        try:
            with patch("sounddevice.stop"), patch(
                "core.audio_player._play_pcm", side_effect=play,
            ):
                player.play_single(0, "old")
                self.assertTrue(started.wait(2))
                old_thread = player._thread
                assert old_thread is not None
                player.play_single(1, "new")
                self.assertTrue(new_played.wait(2))
                release.set()
                old_thread.join(2)
                self.assertFalse(old_thread.is_alive())
                player.stop()
            self.assertEqual(played, [2])
        finally:
            release.set()

    def test_pause_resume_continues_remaining_audio(self):
        paused = threading.Event()
        stop = threading.Event()
        written = []
        first_write = threading.Event()

        class FakeStream:
            def __init__(self, **_kwargs):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                pass

            def write(self, data):
                written.extend(data.reshape(-1).tolist())
                if not first_write.is_set():
                    paused.set()
                    first_write.set()

        audio = np.arange(120, dtype=np.float32)
        with patch("sounddevice.OutputStream", FakeStream):
            thread = threading.Thread(
                target=_play_pcm, args=(audio, 1000, stop, paused)
            )
            thread.start()
            self.assertTrue(first_write.wait(2))
            time.sleep(0.1)
            self.assertTrue(thread.is_alive())
            paused.clear()
            thread.join(2)
            self.assertFalse(thread.is_alive())
        self.assertEqual(written, audio.tolist())


if __name__ == "__main__":
    unittest.main()
