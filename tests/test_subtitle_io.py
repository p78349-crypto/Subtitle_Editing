from __future__ import annotations

import unittest
from pathlib import Path
import tempfile

from core.models import TimelineEntry
from core.subtitle_io import (
    is_subtitle_file,
    load_subtitle_file,
    parse_subtitle_text,
    save_subtitle_document,
    serialize_subtitle,
)


class SubtitleIOTest(unittest.TestCase):
    def test_new_formats_are_recognized_as_subtitles(self):
        for extension in (".lrc", ".scc", ".stl"):
            with self.subTest(extension=extension):
                self.assertTrue(is_subtitle_file("sample" + extension))

    def test_srt_roundtrip_preserves_markup_and_timestamps(self):
        source = (
            "1\r\n00:00:01,200 --> 00:00:02,300\r\n"
            "<i>첫 문장</i>\r\n\r\n"
            "2\r\n00:00:03,000 --> 00:00:04,000\r\n둘째 문장\r\n"
        )
        document = parse_subtitle_text(source, "sample.srt")

        self.assertEqual(
            [(entry.text, entry.start_ms, entry.end_ms)
             for entry in document.entries],
            [("첫 문장", 1200, 2300), ("둘째 문장", 3000, 4000)],
        )
        self.assertEqual(
            serialize_subtitle(document.to_project_data(), document.entries),
            source,
        )

    def test_srt_edit_keeps_cue_number_and_wrapped_style(self):
        source = "7\n00:00:01,000 --> 00:00:02,000\n<i>안녕</i>\n"
        document = parse_subtitle_text(source, "sample.srt")
        document.entries[0].text = "반갑습니다"
        document.entries[0].end_ms = 2500

        result = serialize_subtitle(
            document.to_project_data(), document.entries
        )
        self.assertEqual(
            result,
            "7\n00:00:01,000 --> 00:00:02,500\n<i>반갑습니다</i>\n",
        )

    def test_vtt_edit_preserves_header_identifier_and_cue_settings(self):
        source = (
            "WEBVTT - sample\r\n\r\n"
            "intro\r\n00:00:01.000 --> 00:00:02.000 align:start\r\n"
            "Hello\r\n\r\n"
        )
        document = parse_subtitle_text(source, "sample.vtt")
        self.assertEqual(document.entries[0].text, "Hello")
        document.entries[0].text = "Welcome"

        result = serialize_subtitle(
            document.to_project_data(), document.entries
        )
        self.assertEqual(
            result,
            source.replace("Hello", "Welcome"),
        )

    def test_partial_inline_style_edit_fails_instead_of_dropping_style(self):
        source = "1\n00:00:01,000 --> 00:00:02,000\n<i>기울임</i> 일반\n"
        document = parse_subtitle_text(source, "sample.srt")
        document.entries[0].text = "수정 문장"

        with self.assertRaisesRegex(ValueError, "서식 손실"):
            serialize_subtitle(
                document.to_project_data(), document.entries
            )

    def test_invalid_subtitle_without_cues_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "큐를 찾을 수"):
            parse_subtitle_text("not a subtitle", "bad.srt")

    def test_saving_never_overwrites_existing_or_source_file(self):
        source = "1\n00:00:01,000 --> 00:00:02,000\nHello\n"
        document = parse_subtitle_text(source, "sample.srt")
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "existing.srt"
            output.write_text("keep", encoding="utf-8")
            with self.assertRaises(FileExistsError):
                save_subtitle_document(
                    document.to_project_data(), document.entries, output
                )
            self.assertEqual(output.read_text(encoding="utf-8"), "keep")

    def test_file_roundtrip_preserves_crlf_and_source_is_not_overwritten(self):
        source = (
            "1\r\n00:00:01,000 --> 00:00:02,000\r\nHello\r\n"
        )
        with tempfile.TemporaryDirectory() as directory:
            original = Path(directory) / "source.srt"
            original.write_bytes(source.encode("utf-8"))
            document = load_subtitle_file(original)
            output = Path(directory) / "copy.srt"
            save_subtitle_document(
                document.to_project_data(),
                document.entries,
                output,
            )
            self.assertEqual(output.read_bytes(), source.encode("utf-8"))
            with self.assertRaises(ValueError):
                save_subtitle_document(
                    document.to_project_data(),
                    [TimelineEntry(0, "edit", 1000, 2000)],
                    original,
                )
            self.assertEqual(original.read_bytes(), source.encode("utf-8"))

    def test_stl_binary_file_roundtrip_preserves_original_bytes(self):
        data = bytearray(b" " * 1024)
        data[3:11] = b"STL25.01"
        data[12:14] = b"00"
        block = bytearray(b"\x8f" * 128)
        block[1:3] = (1).to_bytes(2, "big")
        block[3] = 0xFF
        block[5:9] = bytes((0, 0, 1, 0))
        block[9:13] = bytes((0, 0, 2, 0))
        block[16:21] = b"Hello"
        data.extend(block)

        with tempfile.TemporaryDirectory() as directory:
            original = Path(directory) / "source.stl"
            original.write_bytes(data)
            document = load_subtitle_file(original)
            output = Path(directory) / "copy.stl"
            save_subtitle_document(
                document.to_project_data(), document.entries, output
            )
            self.assertEqual(output.read_bytes(), bytes(data))


if __name__ == "__main__":
    unittest.main()
