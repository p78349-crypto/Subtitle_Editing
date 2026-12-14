from __future__ import annotations

import logging
from pathlib import Path
import zipfile

from core.lang_profile import LangProfile, get_lang_profile
from core.models import SentenceItem

_LOG = logging.getLogger("SubtitleEditing.io")


def _read_text_auto(path: Path) -> str:
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "cp949", "euc-kr"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def parse_raw_text(
    raw_text: str, profile: LangProfile | None = None
) -> list[SentenceItem]:
    """입력 텍스트를 SentenceItem 목록으로 변환."""
    prof = profile or get_lang_profile("ko")
    lines = prof.split_sentences(raw_text)
    return [SentenceItem(index=i, text=txt) for i, txt in enumerate(lines)]


def load_sentences_from_file(
    file_path: str | Path, profile: LangProfile | None = None
) -> list[SentenceItem]:
    """TXT 또는 AutomaticallyAdjustText ZIP 프로젝트에서 문장 로드."""
    path = Path(file_path)
    if not path.is_file():
        raise FileNotFoundError(f"파일을 찾을 수 없습니다: {path}")

    if path.suffix.lower() == ".zip":
        with zipfile.ZipFile(path, "r") as zf:
            if "content.txt" not in zf.namelist():
                raise ValueError("ZIP 프로젝트에 content.txt가 없습니다.")
            raw = zf.read("content.txt").decode("utf-8", errors="replace")
        _LOG.info("ZIP 프로젝트 로드 완료: %s", path.name)
    else:
        raw = _read_text_auto(path)
        _LOG.info("텍스트 파일 로드 완료: %s", path.name)

    return parse_raw_text(raw, profile)


def format_export_text(items: list[SentenceItem]) -> str:
    """교정 완료된 문장 목록을 줄 단위 텍스트로 결합."""
    return "\n".join(it.text.strip() for it in items if it.text.strip())


def save_sentences_to_file(
    items: list[SentenceItem], file_path: str | Path
) -> Path:
    """교정된 문장 목록을 UTF-8 텍스트 파일로 저장."""
    path = Path(file_path)
    content = format_export_text(items)
    path.write_text(content + ("\n" if content else ""), encoding="utf-8")
    _LOG.info("문장 저장 완료: %s (%d문장)", path.name, len(items))
    return path
