from __future__ import annotations

import tempfile
import unittest
import zipfile
from pathlib import Path

from core.document_io import (
    load_sentences_from_file,
    parse_raw_text,
    save_sentences_to_file,
)


class TestDocumentIO(unittest.TestCase):
    def test_parse_and_save_txt(self) -> None:
        items = parse_raw_text("첫 번째 문장입니다. 두 번째 문장입니다.")
        self.assertEqual(len(items), 2)
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out.txt"
            save_sentences_to_file(items, out)
            loaded = load_sentences_from_file(out)
            self.assertEqual([i.text for i in loaded], [i.text for i in items])

    def test_load_automatically_adjust_zip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            zp = Path(tmp) / "proj.zip"
            with zipfile.ZipFile(zp, "w") as zf:
                zf.writestr("content.txt", "문장 하나입니다.\n문장 둘입니다.")
            loaded = load_sentences_from_file(zp)
            self.assertEqual(len(loaded), 2)
            self.assertEqual(loaded[1].text, "문장 둘입니다.")


if __name__ == "__main__":
    unittest.main()
