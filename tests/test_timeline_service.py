from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
import wave

import numpy as np

from core.models import SentenceItem, TimelineEntry
from core.text_transfer import move_text_between_rows
from core.timeline_service import (
    build_tts_timeline_with_audio,
    format_srt,
    format_tc,
    format_vtt,
    parse_tc,
    save_wav_file,
    sync_entries_with_sentences,
    validate_timeline,
)


class TestTimelineService(unittest.TestCase):
    def test_tc_roundtrip(self) -> None:
        self.assertEqual(format_tc(3723456, ","), "01:02:03,456")
        self.assertEqual(parse_tc("01:02:03,456"), 3723456)
        self.assertEqual(parse_tc("01:05.5"), 65500)
        self.assertEqual(parse_tc("2.5"), 2500)

    def test_sync_preserves_times_on_roundtrip(self) -> None:
        existing = [
            TimelineEntry(0, "첫 문장입니다.", 0, 1500),
            TimelineEntry(1, "둘째 문장입니다.", 1700, 3200),
        ]
        edited = [
            SentenceItem(0, "첫 문장입니다."),
            SentenceItem(1, "둘째 문장 수정됨."),
        ]
        synced = sync_entries_with_sentences(edited, existing)
        self.assertEqual(synced[0].start_ms, 0)
        self.assertEqual(synced[1].end_ms, 3200)
        self.assertEqual(synced[1].text, "둘째 문장 수정됨.")

    def test_insert_and_delete_preserve_matching_sentence_times(self) -> None:
        existing = [
            TimelineEntry(0, "first", 0, 1000),
            TimelineEntry(1, "second", 1200, 2200),
        ]
        inserted = [SentenceItem(i, t) for i, t in enumerate(
            ["new", "first", "second"]
        )]
        result = sync_entries_with_sentences(inserted, existing)
        self.assertEqual(
            [(e.start_ms, e.end_ms) for e in result],
            [(0, 0), (0, 1000), (1200, 2200)],
        )
        remaining = sync_entries_with_sentences(
            [SentenceItem(0, "second")], existing
        )
        self.assertEqual((remaining[0].start_ms, remaining[0].end_ms),
                         (1200, 2200))

    def test_short_tts_audio_and_timeline_have_same_boundaries(self) -> None:
        class FakeTTS:
            def synthesize(self, _voice, text, speed=1.0):
                length = 100 if text == "short" else 500
                return np.ones(length, dtype=np.float32), 1000

        entries = [TimelineEntry(0, "short"), TimelineEntry(1, "long")]
        timeline, audio, sr = build_tts_timeline_with_audio(
            entries, FakeTTS(), "voice", 1.0, 0
        )
        self.assertEqual(timeline[1].start_ms, 400)
        self.assertEqual(len(audio), 900)
        self.assertTrue(np.all(audio[100:400] == 0))
        self.assertEqual(int(timeline[-1].end_ms * sr / 1000), len(audio))

    def test_validate_and_export(self) -> None:
        entries = [
            TimelineEntry(0, "하나", 0, 1000),
            TimelineEntry(1, "둘", 900, 2000),
        ]
        issues = validate_timeline(entries)
        self.assertEqual(len(issues), 1)

        entries[1].start_ms = 1200
        self.assertEqual(validate_timeline(entries), [])
        srt = format_srt(entries)
        self.assertIn("00:00:00,000 --> 00:00:01,000", srt)
        vtt = format_vtt(entries)
        self.assertTrue(vtt.startswith("WEBVTT"))

    def test_move_text_between_adjacent_rows_changes_text_only(self):
        entries = [
            TimelineEntry(0, "오늘은 맑습니다.", 100, 1200),
            TimelineEntry(1, "산책을 갑니다.", 1400, 2500),
        ]
        result = move_text_between_rows(entries, 0, 1, (0, 2))

        self.assertEqual(
            [entry.text for entry in result],
            ["은 맑습니다.", "산책을 갑니다. 오늘"],
        )
        self.assertEqual(
            [(entry.start_ms, entry.end_ms) for entry in result],
            [(100, 1200), (1400, 2500)],
        )
        self.assertEqual(
            [(entry.start_ms, entry.end_ms) for entry in entries],
            [(100, 1200), (1400, 2500)],
        )

    def test_whole_row_move_leaves_source_row_and_time_in_place(self):
        entries = [
            TimelineEntry(0, "이동할 문장", 0, 900),
            TimelineEntry(1, "기존 문장", 1000, 1900),
        ]
        result = move_text_between_rows(entries, 0, 1)

        self.assertEqual(
            [entry.text for entry in result],
            ["", "기존 문장 이동할 문장"],
        )
        self.assertEqual(
            [(entry.start_ms, entry.end_ms) for entry in result],
            [(0, 900), (1000, 1900)],
        )

    def test_save_wav_file(self) -> None:
        pcm = np.zeros(2400, dtype=np.float32)
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "tts.wav"
            save_wav_file(pcm, 24000, out)
            with wave.open(str(out), "rb") as wf:
                self.assertEqual(wf.getnchannels(), 1)
                self.assertEqual(wf.getframerate(), 24000)
                self.assertEqual(wf.getnframes(), 2400)


if __name__ == "__main__":
    unittest.main()
