from __future__ import annotations

import logging
import tkinter as tk
from tkinter import filedialog, messagebox
from pathlib import Path

from core.document_io import (
    format_export_text,
    load_sentences_from_file,
    parse_raw_text,
    save_sentences_to_file,
)
from core.models import SentenceItem
from core.word_editor import WordEditorState

_LOG = logging.getLogger("SubtitleEditing.file_ui")


def choose_document_file() -> Path | None:
    file_path = filedialog.askopenfilename(
        title="문장 또는 자막 파일 열기",
        filetypes=[
            (
                "지원 파일",
                "*.txt *.zip *.srt *.vtt *.sbv *.ass *.ssa "
                "*.smi *.sami *.ttml *.dfxp *.xml *.sub *.lrc *.scc *.stl",
            ),
            ("텍스트", "*.txt"),
            ("ZIP", "*.zip"),
            ("자막 파일", "*.srt *.vtt *.sbv *.ass *.ssa *.smi "
             "*.sami *.ttml *.dfxp *.xml *.sub *.lrc *.scc *.stl"),
        ],
    )
    return Path(file_path) if file_path else None


def open_sentences_dialog(
    editor: WordEditorState,
) -> list[SentenceItem] | None:
    ft = [("지원 파일", "*.txt *.zip"), ("텍스트", "*.txt"), ("ZIP", "*.zip")]
    path = filedialog.askopenfilename(title="문장 파일 열기", filetypes=ft)
    if not path:
        return None
    try:
        items = load_sentences_from_file(path, editor.profile)
        editor.load(items)
        return items
    except Exception as exc:
        _LOG.error("파일 열기 실패: %s", exc)
        messagebox.showerror("열기 오류", str(exc))
        return None


def paste_sentences_from_clipboard(
    root: tk.Tk, editor: WordEditorState
) -> tuple[bool, str]:
    try:
        raw = root.clipboard_get()
    except tk.TclError:
        return False, "클립보드에 텍스트가 없습니다."
    items = parse_raw_text(raw, editor.profile)
    if not items:
        return False, "붙여넣을 문장이 없습니다."
    editor.load(items)
    return True, f"클립보드에서 {len(items)}개 문장 로드"


def save_sentences_dialog(editor: WordEditorState) -> str | None:
    if not editor.items:
        return None
    path = filedialog.asksaveasfilename(
        title="교정 문장 저장",
        defaultextension=".txt",
        filetypes=[("텍스트 파일", "*.txt")],
    )
    if not path:
        return None
    save_sentences_to_file(editor.items, path)
    return f"저장 완료: {path}"


def copy_sentences_to_clipboard(
    root: tk.Tk, editor: WordEditorState
) -> str | None:
    txt = format_export_text(editor.items)
    if not txt:
        return None
    root.clipboard_clear()
    root.clipboard_append(txt)
    return "전체 교정 문장을 클립보드에 복사했습니다."
