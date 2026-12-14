from __future__ import annotations

from dataclasses import replace

from core.lang_profile import LangProfile, get_lang_profile
from core.models import SentenceItem


def _clone_items(items: list[SentenceItem]) -> list[SentenceItem]:
    return [replace(it) for it in items]


def _reindex(items: list[SentenceItem]) -> None:
    for idx, it in enumerate(items):
        it.index = idx


class WordEditorState:
    """문장 목록과 어절 이동·분리·병합·Undo/Redo를 관리."""

    def __init__(self, lang_code: str = "ko") -> None:
        self._profile: LangProfile = get_lang_profile(lang_code)
        self._items: list[SentenceItem] = []
        self._undo: list[list[SentenceItem]] = []
        self._redo: list[list[SentenceItem]] = []

    @property
    def items(self) -> list[SentenceItem]:
        return self._items

    @property
    def profile(self) -> LangProfile:
        return self._profile

    def set_language(self, lang_code: str) -> None:
        self._profile = get_lang_profile(lang_code)

    def load(self, items: list[SentenceItem]) -> None:
        self._items = _clone_items(items)
        _reindex(self._items)
        self._undo.clear()
        self._redo.clear()

    def _snapshot(self) -> None:
        self._undo.append(_clone_items(self._items))
        if len(self._undo) > 100:
            self._undo.pop(0)
        self._redo.clear()

    def can_undo(self) -> bool:
        return bool(self._undo)

    def can_redo(self) -> bool:
        return bool(self._redo)

    def undo(self) -> bool:
        if not self._undo:
            return False
        self._redo.append(_clone_items(self._items))
        self._items = self._undo.pop()
        return True

    def redo(self) -> bool:
        if not self._redo:
            return False
        self._undo.append(_clone_items(self._items))
        self._items = self._redo.pop()
        return True

    def tokens_of(self, sent_idx: int) -> list[str]:
        if not (0 <= sent_idx < len(self._items)):
            return []
        return self._profile.tokenize(self._items[sent_idx].text)

    def move_token(
        self, sent_idx: int, tok_idx: int, delta: int
    ) -> int | None:
        """어절을 좌(-1)/우(+1)로 이동하고 새 어절 인덱스를 반환."""
        tokens = self.tokens_of(sent_idx)
        target = tok_idx + delta
        if not (0 <= tok_idx < len(tokens)) or not (0 <= target < len(tokens)):
            return None
        self._snapshot()
        tokens[tok_idx], tokens[target] = tokens[target], tokens[tok_idx]
        self._items[sent_idx].text = self._profile.join_tokens(tokens)
        return target

    def toggle_comma(self, sent_idx: int, tok_idx: int) -> bool:
        """선택 어절 끝에 쉼표(,)를 추가하거나 제거."""
        tokens = self.tokens_of(sent_idx)
        if not (0 <= tok_idx < len(tokens)):
            return False
        self._snapshot()
        tok = tokens[tok_idx]
        if tok.endswith(","):
            tokens[tok_idx] = tok[:-1]
        elif tok[-1:] not in (".", "!", "?", "。", "！", "？"):
            tokens[tok_idx] = tok + ","
        else:
            self._undo.pop()
            return False
        self._items[sent_idx].text = self._profile.join_tokens(tokens)
        return True

    def update_text(self, sent_idx: int, new_text: str) -> bool:
        """문장 텍스트 직접 수정."""
        if not (0 <= sent_idx < len(self._items)):
            return False
        cleaned = " ".join(new_text.strip().split())
        if not cleaned or cleaned == self._items[sent_idx].text:
            return False
        self._snapshot()
        self._items[sent_idx].text = cleaned
        return True

    def split_sentence(self, sent_idx: int, tok_idx: int) -> bool:
        """선택 어절 앞(tok_idx > 0)을 기준으로 문장을 둘로 나눔."""
        tokens = self.tokens_of(sent_idx)
        if not (0 < tok_idx < len(tokens)):
            return False
        self._snapshot()
        left = self._profile.join_tokens(tokens[:tok_idx])
        right = self._profile.join_tokens(tokens[tok_idx:])
        self._items[sent_idx].text = left
        self._items.insert(
            sent_idx + 1, SentenceItem(index=sent_idx + 1, text=right)
        )
        _reindex(self._items)
        return True

    def merge_with_next(self, sent_idx: int) -> bool:
        """현재 문장과 다음 문장을 하나로 병합."""
        if not (0 <= sent_idx < len(self._items) - 1):
            return False
        self._snapshot()
        merged = self._profile.join_tokens(
            [self._items[sent_idx].text, self._items[sent_idx + 1].text]
        )
        self._items[sent_idx].text = merged
        self._items.pop(sent_idx + 1)
        _reindex(self._items)
        return True

    def toggle_reviewed(self, sent_idx: int) -> bool:
        """문장 교정 완료 체크 상태를 반전."""
        if not (0 <= sent_idx < len(self._items)):
            return False
        self._snapshot()
        cur = self._items[sent_idx].reviewed
        self._items[sent_idx].reviewed = not cur
        return True

    def all_reviewed(self) -> bool:
        """모든 문장이 교정 완료되었는지 여부."""
        return bool(self._items) and all(it.reviewed for it in self._items)
