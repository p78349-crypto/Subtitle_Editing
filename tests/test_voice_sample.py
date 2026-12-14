from __future__ import annotations

import unittest

import numpy as np

from core.voice_sample import (
    SAMPLE_RATE,
    choose_speech_window,
    extract_sample,
)


class VoiceSampleTest(unittest.TestCase):
    def test_auto_range_chooses_one_contiguous_speech_window(self):
        segments = [
            {"start": 0, "end": 5 * SAMPLE_RATE},
            {"start": 20 * SAMPLE_RATE, "end": 30 * SAMPLE_RATE},
        ]
        start, end = choose_speech_window(
            40 * SAMPLE_RATE, SAMPLE_RATE, segments
        )

        self.assertEqual((start, end), (15.0, 30.0))

    def test_auto_range_rejects_short_or_speechless_audio(self):
        with self.assertRaisesRegex(ValueError, "최소 10초"):
            choose_speech_window(9 * SAMPLE_RATE, SAMPLE_RATE, [])
        with self.assertRaisesRegex(ValueError, "말소리"):
            choose_speech_window(15 * SAMPLE_RATE, SAMPLE_RATE, [])

    def test_manual_sample_requires_ten_to_twenty_seconds(self):
        audio = np.arange(25 * SAMPLE_RATE, dtype=np.float32)
        sample = extract_sample(audio, SAMPLE_RATE, 3.0, 13.0)
        self.assertEqual(len(sample), 10 * SAMPLE_RATE)
        np.testing.assert_array_equal(
            sample[:3], audio[3 * SAMPLE_RATE:3 * SAMPLE_RATE + 3]
        )
        with self.assertRaisesRegex(ValueError, "10초 이상 20초 이하"):
            extract_sample(audio, SAMPLE_RATE, 0.0, 9.9)
        with self.assertRaisesRegex(ValueError, "범위를 벗어났습니다"):
            extract_sample(audio, SAMPLE_RATE, 20.0, 30.0)
        with self.assertRaisesRegex(ValueError, "형식이 올바르지 않습니다"):
            extract_sample(audio, 22050, 0.0, 10.0)


if __name__ == "__main__":
    unittest.main()
