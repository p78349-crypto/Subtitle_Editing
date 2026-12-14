from __future__ import annotations

import codecs
import logging
from pathlib import Path
from dataclasses import replace

from core.models import TimelineEntry
from core.subtitles import (
    ass,
    ebu_stl,
    lrc,
    microdvd,
    sami,
    scc,
    sbv,
    srt_vtt,
    ttml,
)
from core.subtitles.common import SubtitleDocument

_LOG = logging.getLogger("SubtitleEditing.subtitle_io")
SUBTITLE_EXTENSIONS = {
    ".srt", ".vtt", ".sbv", ".ass", ".ssa", ".smi", ".sami",
    ".ttml", ".dfxp", ".xml", ".sub", ".lrc", ".scc", ".stl",
}


def is_subtitle_file(file_path: str | Path) -> bool:
    return Path(file_path).suffix.lower() in SUBTITLE_EXTENSIONS


def _decode(raw: bytes) -> tuple[str, str]:
    if raw.startswith(codecs.BOM_UTF8):
        return raw.decode("utf-8-sig"), "utf-8-sig"
    if raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return raw.decode("utf-16"), "utf-16"
    for encoding in ("utf-8", "cp949", "euc-kr"):
        try:
            return raw.decode(encoding), encoding
        except UnicodeDecodeError:
            continue
    raise ValueError("자막 파일 문자 인코딩을 확인할 수 없습니다.")


def parse_subtitle_text(
    source: str,
    source_name: str = "subtitle.srt",
    frame_rate: float | None = None,
    source_encoding: str = "utf-8",
) -> SubtitleDocument:
    extension = Path(source_name).suffix.lower()
    if extension in (".srt", ".vtt"):
        fmt = extension[1:]
        return srt_vtt.parse(source, source_name, fmt, source_encoding)
    if extension == ".sbv":
        return sbv.parse(source, source_name, source_encoding)
    if extension in (".ass", ".ssa"):
        return ass.parse(source, source_name, source_encoding)
    if extension in (".smi", ".sami"):
        return sami.parse(source, source_name, source_encoding)
    if extension in (".ttml", ".dfxp", ".xml"):
        return ttml.parse(
            source, source_name, extension[1:], source_encoding
        )
    if extension == ".sub":
        return microdvd.parse(
            source, source_name, source_encoding, frame_rate
        )
    if extension == ".lrc":
        return lrc.parse(source, source_name, source_encoding)
    if extension == ".scc":
        return scc.parse(source, source_name, source_encoding)
    if extension == ".stl":
        return ebu_stl.parse(source, source_name, source_encoding)
    raise ValueError(f"지원하지 않는 자막 형식입니다: {extension}")


def load_subtitle_file(
    file_path: str | Path, frame_rate: float | None = None
) -> SubtitleDocument:
    path = Path(file_path)
    if not path.is_file():
        raise FileNotFoundError(f"파일을 찾을 수 없습니다: {path}")
    raw = path.read_bytes()
    if path.suffix.lower() == ".stl":
        text, encoding = raw.decode("latin-1"), "latin-1"
    else:
        text, encoding = _decode(raw)
    document = parse_subtitle_text(
        text, path.name, frame_rate, source_encoding=encoding
    )
    _LOG.info(
        "%s 자막 파일 로드 완료: %d개 큐",
        document.format.upper(),
        len(document.entries),
    )
    return replace(document, source_path=str(path.resolve()))


def serialize_subtitle(
    source_data: dict[str, str], entries: list[TimelineEntry]
) -> str:
    fmt = source_data.get("format", "")
    handlers = {
        "srt": srt_vtt.serialize,
        "vtt": srt_vtt.serialize,
        "sbv": sbv.serialize,
        "ass": ass.serialize,
        "ssa": ass.serialize,
        "smi": sami.serialize,
        "sami": sami.serialize,
        "ttml": ttml.serialize,
        "dfxp": ttml.serialize,
        "xml": ttml.serialize,
        "sub": microdvd.serialize,
        "lrc": lrc.serialize,
        "scc": scc.serialize,
        "stl": ebu_stl.serialize,
    }
    handler = handlers.get(fmt)
    if handler is None:
        raise ValueError(f"지원하지 않는 원본 자막 형식입니다: {fmt}")
    return handler(source_data, entries)


def save_subtitle_document(
    source_data: dict[str, str],
    entries: list[TimelineEntry],
    file_path: str | Path,
) -> Path:
    path = Path(file_path)
    source_path = source_data.get("source_path", "")
    if source_path and path.resolve() == Path(source_path).resolve():
        raise ValueError("원본 자막 파일에는 덮어쓸 수 없습니다.")
    if path.exists():
        raise FileExistsError("기존 자막 파일은 덮어쓰지 않습니다.")
    content = serialize_subtitle(source_data, entries)
    encoding = source_data.get("source_encoding", "utf-8")
    created = False
    try:
        with path.open("x", encoding=encoding, newline="") as output:
            created = True
            output.write(content)
    except (OSError, LookupError, UnicodeError):
        if created and path.exists():
            path.unlink()
        raise
    _LOG.info("원본 형식 자막 저장 완료: %s", path.name)
    return path
