from __future__ import annotations

import json
import logging
from pathlib import Path

from i18n.lang_packs import LANG_PACKS, SUPPORTED_LANGUAGES

_LOG = logging.getLogger("SubtitleEditing.i18n")
_DIR = Path(__file__).resolve().parent


class I18n:
    """언어 코드별 UI 문자열 사전."""

    def __init__(self, lang: str = "ko") -> None:
        self._lang = lang
        self._base: dict[str, str] = {}
        self._data: dict[str, str] = {}
        self._load_base()
        self.load(lang)

    def _load_base(self) -> None:
        ko_file = _DIR / "ko.json"
        if ko_file.is_file():
            try:
                self._base = json.loads(ko_file.read_text(encoding="utf-8"))
            except Exception:
                self._base = {}

    def load(self, lang: str) -> None:
        target = _DIR / f"{lang}.json"
        if target.is_file():
            try:
                raw = target.read_text(encoding="utf-8")
                self._data = json.loads(raw)
                self._lang = lang
                return
            except Exception as exc:
                _LOG.error("언어 파일 로드 실패(%s): %s", target.name, exc)
        if lang in LANG_PACKS:
            merged = dict(LANG_PACKS.get("en", {}))
            merged.update(LANG_PACKS[lang])
            self._data = merged
            self._lang = lang
        else:
            self._data = dict(self._base)
            self._lang = "ko"

    @property
    def lang(self) -> str:
        return self._lang

    def t(self, key: str, default: str | None = None) -> str:
        if key in self._data:
            return self._data[key]
        if key in self._base:
            return self._base[key]
        return default or key
