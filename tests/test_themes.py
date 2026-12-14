from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from ui.themes import (
    DEFAULT_THEME,
    THEMES,
    load_theme_name,
    save_theme_name,
)


class TestThemeSettings(unittest.TestCase):
    def test_missing_settings_use_default_theme(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            self.assertEqual(load_theme_name(path), DEFAULT_THEME)

    def test_saved_theme_is_restored(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config" / "settings.json"
            save_theme_name("다크", path)
            self.assertEqual(load_theme_name(path), "다크")
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")), {
                "theme": "다크"
            })

    def test_invalid_theme_setting_uses_default(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            path.write_text('{"theme": "custom"}', encoding="utf-8")
            self.assertEqual(load_theme_name(path), DEFAULT_THEME)

    def test_save_rejects_unknown_theme(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            with self.assertRaises(ValueError):
                save_theme_name("custom", path)
            self.assertFalse(path.exists())

    def test_theme_palette_names_are_supported(self) -> None:
        self.assertEqual(set(THEMES), {"세피아", "다크", "라이트", "노드 오로라", "웜 차콜"})


if __name__ == "__main__":
    unittest.main()
