from __future__ import annotations

from dataclasses import dataclass
import re


@dataclass(frozen=True)
class LangProfile:
    """언어별 문장 분리 및 어절 토큰화 규칙."""

    code: str
    label: str
    default_voice_key: str
    space_joined: bool = True

    def split_sentences(self, text: str) -> list[str]:
        """줄바꿈과 구두점 기준으로 문장 목록을 추출."""
        raw_lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        out: list[str] = []
        for line in raw_lines:
            parts = re.split(r"(?<=[.!?。！？])\s+", line)
            for p in parts:
                cleaned = re.sub(r"\s+", " ", p).strip()
                if cleaned:
                    out.append(cleaned)
        return out

    def tokenize(self, sentence: str) -> list[str]:
        """문장을 어절(단어) 목록으로 분리."""
        cleaned = re.sub(r"\s+", " ", sentence).strip()
        if not cleaned:
            return []
        return cleaned.split(" ")

    def join_tokens(self, tokens: list[str]) -> str:
        """어절 목록을 자연스러운 문장으로 재결합."""
        sep = " " if self.space_joined else ""
        text = sep.join(t for t in tokens if t)
        return re.sub(r"\s+", " ", text).strip()


_PROFILES: dict[str, LangProfile] = {
    "ko": LangProfile("ko", "한국어", "edge:ko-KR-SunHiNeural", True),
}

# 2단계 이후 15개국어 확장 시 아래 코드 목록에 프로필을 추가한다.
PLANNED_LANGUAGES: tuple[str, ...] = (
    "ko", "en", "ja", "zh", "es", "fr", "de", "it",
    "pt", "ru", "vi", "th", "id", "ar", "hi",
)


def get_lang_profile(code: str = "ko") -> LangProfile:
    """등록된 언어 프로필 반환 (미등록 시 한국어 기본)."""
    return _PROFILES.get(code, _PROFILES["ko"])


def list_active_languages() -> list[LangProfile]:
    """현재 활성화된 언어 프로필 목록."""
    return list(_PROFILES.values())
