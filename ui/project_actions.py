from __future__ import annotations

import hashlib
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox
import zipfile

from core.models import SentenceItem, TimelineEntry
from core.project_store import load_project
from ui.final_project_state import FinalProjectState

class ProjectActions(FinalProjectState):
    def __init__(self, window) -> None:
        self.window = window
        self.path = ""
        self.saved_hash = ""

    @staticmethod
    def _file_hash(path: str) -> str:
        digest = hashlib.sha256()
        with open(path, "rb") as source:
            for block in iter(lambda: source.read(1024 * 1024), b""):
                digest.update(block)
        return digest.hexdigest()

    def _busy(self) -> bool:
        if self.window._timeline_panel._gen_busy:
            messagebox.showwarning(
                "작업 중", "음성 생성 또는 싱크 작업이 끝난 후 진행하세요."
            )
            return True
        return False

    def save(self) -> bool:
        if self._busy():
            return False
        path = self.path or filedialog.asksaveasfilename(
            title="프로젝트 저장", defaultextension=".sep",
            filetypes=[("Subtitle Editing 프로젝트", "*.sep")],
        )
        if not path:
            return False
        try:
            if self.path and self.saved_hash:
                if self._file_hash(path) != self.saved_hash:
                    messagebox.showwarning(
                        "프로젝트 변경",
                        "프로젝트 파일이 외부에서 변경되었습니다. "
                        "다른 이름으로 저장한 뒤 확인하세요.",
                    )
                    self.path = ""
                    self.saved_hash = ""
                    return False
            self._save_project(
                path, self._snapshot(), self.window._timeline_panel._audio_pcm
            )
            saved_hash = self._file_hash(path)
        except (OSError, ValueError, zipfile.BadZipFile) as exc:
            messagebox.showerror("프로젝트 저장 오류", str(exc))
            return False
        self.path = path
        self.saved_hash = saved_hash
        self.window._status_var.set(f"프로젝트 저장 완료: {path}")
        return True

    def confirm_discard(self) -> bool:
        w = self.window
        if self._busy():
            return False
        text = w._tok_panel.text_widget.get("1.0", "end-1c")
        draft = w._timeline_panel._txt_var.get()
        if not text.strip() and not draft.strip() and not any(
            item.text.strip() for item in w._timeline_panel.entries
        ):
            return True
        choice = messagebox.askyesnocancel(
            "프로젝트 저장", "작업 내용을 프로젝트로 저장하시겠습니까?"
        )
        if choice is None:
            return False
        return self.save() if choice else True

    def open(self) -> None:
        if self._busy():
            return
        path = filedialog.askopenfilename(
            title="프로젝트 불러오기",
            filetypes=[("Subtitle Editing 프로젝트", "*.sep")],
        )
        if not path:
            return
        if not self.confirm_discard():
            return
        try:
            state, audio = load_project(path)
            saved_hash = self._file_hash(path)
        except (
            OSError, ValueError, KeyError, EOFError, zipfile.BadZipFile
        ) as exc:
            messagebox.showerror("프로젝트 불러오기 오류", str(exc))
            return
        self._restore(state, audio)
        self.path = path
        self.saved_hash = saved_hash
        self.window._status_var.set(f"프로젝트 불러오기 완료: {path}")

    def _restore(self, state: dict, audio) -> None:
        w = self.window
        panel = w._timeline_panel
        w._player.stop()
        lines = state["text"].split("\n") if state["text"] else []
        flags = state["reviewed"]
        w._editor.load([
            SentenceItem(i, line, flags[i] if i < len(flags) else False)
            for i, line in enumerate(lines)
        ])
        w._active_idx = 0 if lines else -1
        w._refresh_all()
        w._tok_panel.text_widget.mark_set("insert", state["cursor"])
        w._tok_panel._highlight_active_line()
        w._sync_from_text(w._tok_panel.current_line_index())
        entries = [
            TimelineEntry(
                i,
                e["text"],
                e["start_ms"],
                e["end_ms"],
                e.get("voice_previewed", False),
                e.get("voice_approved", False),
            )
            for i, e in enumerate(state["timeline"])
        ]
        review_config = state.get(
            "voice_review_config",
            {"voice": state["voice"], "speed": state["speed"]},
        )
        panel._voice_review_config = (
            review_config["voice"],
            review_config["speed"],
        )
        panel.set_entries(entries, invalidate_final=False)
        panel.set_subtitle_source(state.get("subtitle_source"))
        panel._refresh_tree(state["timeline_selected"])
        for variable, value in zip(
            (panel._start_var, panel._end_var, panel._txt_var),
            state["timeline_draft"],
        ):
            variable.set(value)
        panel._audio_path = state["audio_path"]
        panel._audio_pcm, panel._audio_sr = audio, state["audio_sr"]
        panel._audio_lbl.config(
            text=Path(panel._audio_path).name or "(외부 음성 없음)"
        )
        self._restore_final_state(panel, state)
        w._player_bar.restore_config(
            state["voice"], state["speed"], state["pause"]
        )
        w._edit_pane.pack_forget()
        panel.pack_forget()
        w._subtitle_locked = state.get("subtitle_locked", False)
        mode = "timeline" if w._subtitle_locked else state["mode"]
        if mode == "timeline":
            panel.pack(fill=tk.BOTH, expand=True)
            key = "btn_timeline_back"
        else:
            w._edit_pane.pack(fill=tk.BOTH, expand=True)
            key = "btn_timeline_to"
        w._mode = mode
        w._timeline_btn.config(text=w._i18n.t(key))
        w._timeline_btn.config(
            state=tk.DISABLED if w._subtitle_locked else tk.NORMAL
        )
        if (
            panel._final_output is None
            and panel._audio_path
            and not Path(panel._audio_path).is_file()
        ):
            messagebox.showwarning(
                "음성 파일 확인",
                "원본 음성 파일을 찾을 수 없습니다. "
                "다시 싱크하려면 음성 파일을 선택하세요.",
            )
