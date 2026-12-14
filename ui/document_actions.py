from __future__ import annotations

import logging
import tkinter as tk
from tkinter import messagebox, simpledialog
import zipfile

from core.document_io import load_sentences_from_file
from core.models import SentenceItem
from core.subtitles.common import FrameRateRequiredError
from core.subtitle_io import is_subtitle_file, load_subtitle_file
from ui.file_actions import (
    copy_sentences_to_clipboard,
    choose_document_file,
    paste_sentences_from_clipboard,
    save_sentences_dialog,
)

_LOG = logging.getLogger("SubtitleEditing.project_ui")


class DocumentActions:
    def _open_file(self) -> None:
        if not self._projects.confirm_discard():
            return
        path = choose_document_file()
        if path is None:
            return
        try:
            if is_subtitle_file(path):
                try:
                    document = load_subtitle_file(path)
                except FrameRateRequiredError:
                    frame_rate = simpledialog.askfloat(
                        "MicroDVD 프레임 속도",
                        "이 .sub 파일의 FPS를 입력하세요.",
                        minvalue=1,
                        maxvalue=240,
                    )
                    if frame_rate is None:
                        return
                    document = load_subtitle_file(path, frame_rate)
                self._reset_project()
                items = [
                    SentenceItem(i, entry.text)
                    for i, entry in enumerate(document.entries)
                ]
                self._editor.load(items)
                self._active_idx = 0 if items else -1
                self._refresh_all(0)
                panel = self._timeline_panel
                panel.set_entries(document.entries)
                panel.set_subtitle_source(document.to_project_data())
                self._subtitle_locked = True
                self._mode = "timeline"
                self._edit_pane.pack_forget()
                panel.pack(fill=tk.BOTH, expand=True)
                self._timeline_btn.config(
                    text=self._i18n.t("btn_timeline_back"),
                    state=tk.DISABLED,
                )
                self._status_var.set(
                    f"{document.format.upper()} 자막 {len(items)}개 로드 완료"
                )
                return
            items = load_sentences_from_file(path, self._editor.profile)
        except (OSError, ValueError, zipfile.BadZipFile) as exc:
            _LOG.exception("파일 열기 실패: %s", path.name)
            messagebox.showerror("열기 오류", str(exc))
            return
        self._reset_project()
        self._editor.load(items)
        self._active_idx = 0 if items else -1
        self._refresh_all(0)
        self._status_var.set(f"{len(items)}개 문장 로드 완료")

    def _paste_text(self) -> None:
        if not self._projects.confirm_discard():
            return
        ok, msg = paste_sentences_from_clipboard(self._root, self._editor)
        if ok:
            self._reset_project()
            self._active_idx = 0
            self._refresh_all(0)
        self._status_var.set(msg)

    def _reset_project(self) -> None:
        self._projects.path = ""
        self._projects.saved_hash = ""
        panel = self._timeline_panel
        panel.set_entries([])
        panel.set_subtitle_source(None)
        panel._audio_pcm = None
        panel._audio_path = ""
        panel._audio_lbl.config(text="(외부 음성 없음)")
        panel._final_output = None
        panel._previous_final_entries = None
        panel._previous_final_audio = None
        panel._previous_final_audio_path = ""
        panel._restore_final_btn.config(state=tk.DISABLED)
        self._subtitle_locked = False
        self._timeline_btn.config(state=tk.NORMAL)
        if self._mode == "timeline":
            panel.pack_forget()
            self._edit_pane.pack(fill=tk.BOTH, expand=True)
            self._mode = "edit"
            self._timeline_btn.config(text=self._i18n.t("btn_timeline_to"))

    def _save_file(self) -> None:
        if msg := save_sentences_dialog(self._editor):
            self._status_var.set(msg)

    def _copy_all(self) -> None:
        if msg := copy_sentences_to_clipboard(self._root, self._editor):
            self._status_var.set(msg)
