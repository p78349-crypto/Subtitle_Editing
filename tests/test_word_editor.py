from __future__ import annotations

import unittest

from core.models import SentenceItem
from core.word_editor import WordEditorState


class TestWordEditorState(unittest.TestCase):
    def setUp(self) -> None:
        self.ed = WordEditorState("ko")
        self.ed.load([
            SentenceItem(0, "오늘 날씨가 참 좋습니다."),
            SentenceItem(1, "산책을 나가 볼까요."),
        ])

    def test_move_token_and_undo_redo(self) -> None:
        new_pos = self.ed.move_token(0, 1, 1)
        self.assertEqual(new_pos, 2)
        self.assertEqual(self.ed.items[0].text, "오늘 참 날씨가 좋습니다.")
        self.assertTrue(self.ed.undo())
        self.assertEqual(self.ed.items[0].text, "오늘 날씨가 참 좋습니다.")
        self.assertTrue(self.ed.redo())
        self.assertEqual(self.ed.items[0].text, "오늘 참 날씨가 좋습니다.")

    def test_toggle_comma(self) -> None:
        self.assertTrue(self.ed.toggle_comma(0, 0))
        self.assertEqual(self.ed.items[0].text, "오늘, 날씨가 참 좋습니다.")
        self.assertTrue(self.ed.toggle_comma(0, 0))
        self.assertEqual(self.ed.items[0].text, "오늘 날씨가 참 좋습니다.")

    def test_split_and_merge(self) -> None:
        self.assertTrue(self.ed.split_sentence(0, 2))
        self.assertEqual(len(self.ed.items), 3)
        self.assertEqual(self.ed.items[0].text, "오늘 날씨가")
        self.assertEqual(self.ed.items[1].text, "참 좋습니다.")
        self.assertTrue(self.ed.merge_with_next(0))
        self.assertEqual(len(self.ed.items), 2)
        self.assertEqual(self.ed.items[0].text, "오늘 날씨가 참 좋습니다.")


if __name__ == "__main__":
    unittest.main()
