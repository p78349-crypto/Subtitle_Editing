from __future__ import annotations

import unittest

from core.subtitle_io import (
    parse_subtitle_text,
    serialize_subtitle,
)
from core.subtitles.common import FrameRateRequiredError


class SubtitleFormatsTest(unittest.TestCase):
    def test_lrc_roundtrip_uses_next_start_and_three_second_final(self):
        source = (
            "[ar:Artist]\r\n"
            "[offset:+100]\r\n"
            "[00:00.00]First line\r\n"
            "[00:04.25]Last line\r\n"
        )
        document = parse_subtitle_text(source, "sample.lrc")

        self.assertEqual(
            [
                (entry.start_ms, entry.end_ms)
                for entry in document.entries
            ],
            [(100, 4350), (4350, 7350)],
        )
        document.entries[0].text = "First verse"
        result = serialize_subtitle(
            document.to_project_data(), document.entries
        )
        self.assertEqual(
            result,
            source.replace("First line", "First verse"),
        )

    def test_lrc_updates_timestamp_and_rejects_unrepresentable_end(self):
        document = parse_subtitle_text(
            "[00:01.00]One\n[00:03.00]Two\n", "sample.lrc"
        )
        document.entries[0].start_ms = 1500
        result = serialize_subtitle(
            document.to_project_data(), document.entries
        )
        self.assertIn("[00:01.50]One", result)

        document.entries[0].end_ms += 100
        with self.assertRaisesRegex(ValueError, "종료 시각"):
            serialize_subtitle(
                document.to_project_data(), document.entries
            )

    def test_lrc_rejects_multiple_timestamps_on_one_line(self):
        with self.assertRaisesRegex(ValueError, "여러 타임스탬프"):
            parse_subtitle_text(
                "[00:01.00][00:02.00]Words\n", "sample.lrc"
            )
        with self.assertRaisesRegex(ValueError, "잘못된 LRC 타임스탬프"):
            parse_subtitle_text("[00:01.0]Words\n", "sample.lrc")

    def test_sbv_roundtrip_keeps_cue_times_and_text(self):
        source = "00:00:01.000,00:00:02.500\nHello\n\n"
        document = parse_subtitle_text(source, "sample.sbv")

        self.assertEqual(
            (document.entries[0].start_ms, document.entries[0].end_ms),
            (1000, 2500),
        )
        self.assertEqual(
            serialize_subtitle(document.to_project_data(), document.entries),
            source,
        )

    def test_ass_edit_preserves_script_styles_and_updates_dialogue(self):
        source = (
            "[Script Info]\nTitle: Keep me\n"
            "[V4+ Styles]\nStyle: Default\n"
            "[Events]\n"
            "Format: Layer, Start, End, Style, Name, MarginL, "
            "MarginR, MarginV, Effect, Text\n"
            "Dialogue: 0,0:00:01.00,0:00:02.00,Default,,0,0,0,,Hello\n"
        )
        document = parse_subtitle_text(source, "sample.ass")
        document.entries[0].text = "Welcome"
        document.entries[0].end_ms = 2500

        result = serialize_subtitle(
            document.to_project_data(), document.entries
        )
        self.assertIn("Title: Keep me", result)
        self.assertIn("Style: Default", result)
        self.assertIn(
            "Dialogue: 0,0:00:01.00,0:00:02.50,Default,,0,0,0,,Welcome",
            result,
        )

    def test_sami_edit_preserves_markup_and_sync_timing(self):
        source = (
            "<SAMI><BODY>\n"
            "<SYNC Start=1000><P Class=KRCC>Hello</P></SYNC>\n"
            "<SYNC Start=2000><P Class=KRCC>&nbsp;</P></SYNC>\n"
            "</BODY></SAMI>"
        )
        document = parse_subtitle_text(source, "sample.smi")
        self.assertEqual(
            (document.entries[0].start_ms, document.entries[0].end_ms),
            (1000, 2000),
        )
        document.entries[0].text = "안녕하세요"

        result = serialize_subtitle(
            document.to_project_data(), document.entries
        )
        self.assertIn("<P Class=KRCC>안녕하세요</P>", result)
        self.assertIn("<SYNC Start=2000>", result)

    def test_sami_rejects_multiple_language_classes(self):
        source = (
            "<SAMI><BODY>"
            "<SYNC Start=1000><P Class=ENCC>Hello</P>"
            "<P Class=KRCC>안녕</P></SYNC>"
            "<SYNC Start=2000><P Class=ENCC>&nbsp;</P>"
            "<P Class=KRCC>&nbsp;</P></SYNC>"
            "</BODY></SAMI>"
        )
        with self.assertRaisesRegex(ValueError, "여러 언어"):
            parse_subtitle_text(source, "sample.smi")

    def test_ttml_edit_keeps_namespace_and_escapes_text(self):
        source = (
            '<tt xmlns="http://www.w3.org/ns/ttml">'
            '<body><div><p begin="00:00:01.000" '
            'end="00:00:02.000">Hello</p></div></body></tt>'
        )
        document = parse_subtitle_text(source, "sample.ttml")
        document.entries[0].text = "Hello & welcome"
        document.entries[0].end_ms = 2500

        result = serialize_subtitle(
            document.to_project_data(), document.entries
        )
        self.assertIn('xmlns="http://www.w3.org/ns/ttml"', result)
        self.assertIn('end="00:00:02.500"', result)
        self.assertIn("Hello &amp; welcome", result)

    def test_ttml_wrapped_style_and_entities_survive_edit(self):
        source = (
            '<tt xmlns="http://www.w3.org/ns/ttml">'
            '<body><div><p begin="1s" end="2s">'
            "<b>old</b></p></div></body></tt>"
        )
        document = parse_subtitle_text(source, "sample.ttml")
        document.entries[0].text = "new & improved"

        result = serialize_subtitle(
            document.to_project_data(), document.entries
        )
        self.assertIn("<b>new &amp; improved</b>", result)

    def test_plain_xml_is_not_accepted_as_ttml(self):
        with self.assertRaisesRegex(ValueError, "일반 XML"):
            parse_subtitle_text(
                '<tt xmlns="urn:example"><p begin="1s" end="2s">Hi</p></tt>',
                "sample.xml",
            )

    def test_microdvd_rate_header_and_explicit_rate_are_supported(self):
        source = "{1}{1}25.000\n{25}{50}Hello\n"
        document = parse_subtitle_text(source, "sample.sub")
        self.assertEqual(document.frame_rate, "25")
        self.assertEqual(
            (document.entries[0].start_ms, document.entries[0].end_ms),
            (1000, 2000),
        )
        document.entries[0].start_ms = 1200
        result = serialize_subtitle(
            document.to_project_data(), document.entries
        )
        self.assertIn("{30}{50}Hello", result)

        with self.assertRaises(FrameRateRequiredError):
            parse_subtitle_text("{25}{50}Hello\n", "sample.sub")
        explicit = parse_subtitle_text(
            "{25}{50}Hello\n", "sample.sub", frame_rate=25
        )
        self.assertEqual(explicit.entries[0].start_ms, 1000)

    def test_ebu_stl_roundtrip_preserves_binary_header_and_timing(self):
        data = bytearray(b" " * 1024)
        data[3:11] = b"STL25.01"
        data[12:14] = b"  "
        block = bytearray(b"\x8f" * 128)
        block[0] = 1
        block[1:3] = (1).to_bytes(2, "big")
        block[3] = 0xFF
        block[5:9] = bytes((0, 0, 1, 0))
        block[9:13] = bytes((0, 0, 2, 0))
        block[16:21] = b"Hello"
        data.extend(block)
        source = bytes(data).decode("latin-1")

        document = parse_subtitle_text(
            source, "sample.stl", source_encoding="latin-1"
        )
        self.assertEqual(document.entries[0].text, "Hello")
        document.entries[0].text = "Welcome"
        result = serialize_subtitle(
            document.to_project_data(), document.entries
        )
        self.assertEqual(result[:1024], source[:1024])
        parsed = parse_subtitle_text(
            result, "sample.stl", source_encoding="latin-1"
        )
        self.assertEqual(parsed.entries[0].text, "Welcome")

    def test_ebu_stl_rejects_non_ascii_text_without_loss(self):
        data = bytearray(b" " * 1024)
        data[3:11] = b"STL25.01"
        data[12:14] = b"00"
        block = bytearray(b"\x8f" * 128)
        block[3] = 0xFF
        block[5:9] = bytes((0, 0, 1, 0))
        block[9:13] = bytes((0, 0, 2, 0))
        block[16:18] = b"Hi"
        data.extend(block)
        document = parse_subtitle_text(
            bytes(data).decode("latin-1"),
            "sample.stl",
            source_encoding="latin-1",
        )
        document.entries[0].text = "안녕"

        with self.assertRaisesRegex(ValueError, "ASCII"):
            serialize_subtitle(
                document.to_project_data(), document.entries
            )

    def test_scc_roundtrip_parses_basic_pop_on_ascii(self):
        source = (
            "Scenarist_SCC V1.0\n\n"
            "00:00:01:00\t94ae 94ae 9420 9420 9470 9470 "
            "9723 9723 c8e9 942f 942f\n"
            "00:00:04:00\t942c 942c\n"
        )
        document = parse_subtitle_text(source, "sample.scc")
        self.assertEqual(document.entries[0].text, "Hi")
        self.assertEqual(
            (document.entries[0].start_ms, document.entries[0].end_ms),
            (1001, 4004),
        )
        document.entries[0].text = "OK"
        result = serialize_subtitle(
            document.to_project_data(), document.entries
        )
        parsed = parse_subtitle_text(result, "sample.scc")
        self.assertEqual(parsed.entries[0].text, "OK")
        self.assertEqual(
            (parsed.entries[0].start_ms, parsed.entries[0].end_ms),
            (1001, 4004),
        )

    def test_scc_rejects_korean_and_unsupported_controls(self):
        source = (
            "Scenarist_SCC V1.0\n\n"
            "00:00:01:00\t94ae 94ae 9420 9420 9470 9470 "
            "c8e9 942f 942f\n"
            "00:00:04:00\t942c 942c\n"
        )
        document = parse_subtitle_text(source, "sample.scc")
        document.entries[0].text = "안녕"
        with self.assertRaisesRegex(ValueError, "ASCII"):
            serialize_subtitle(
                document.to_project_data(), document.entries
            )
        with self.assertRaisesRegex(ValueError, "제어 코드"):
            parse_subtitle_text(
                "Scenarist_SCC V1.0\n00:00:01:00 94ab\n",
                "sample.scc",
            )

    def test_scc_drop_frame_timecode_roundtrip(self):
        source = (
            "Scenarist_SCC V1.0\n"
            "00:01:00;02 9420 9420 9470 9470 c8e9 942f 942f\n"
            "00:01:03;00 942c 942c\n"
        )
        document = parse_subtitle_text(source, "sample.scc")
        self.assertEqual(document.entries[0].start_ms, 60_060)
        result = serialize_subtitle(
            document.to_project_data(), document.entries
        )
        parsed = parse_subtitle_text(result, "sample.scc")
        self.assertEqual(parsed.entries[0].start_ms, 60_060)


if __name__ == "__main__":
    unittest.main()
