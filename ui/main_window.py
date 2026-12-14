from __future__ import annotations

import tkinter as tk
from tkinter import messagebox

from core.audio_player import AudioPlayer
from core.models import SentenceItem
from core.timeline_service import sync_entries_with_sentences
from core.word_editor import WordEditorState
from i18n.loader import I18n
from tts import TTSManager
from ui.theme_actions import ThemeActions
from ui.player_bar import PlayerBar
from ui.document_actions import DocumentActions
from ui.final_output_actions import FinalOutputActions
from ui.project_actions import ProjectActions
from ui.sentence_list import SentenceListPanel
from ui.timeline_panel import TimelinePanel
from ui.token_editor import TokenEditorPanel
from ui.voice_profile_actions import VoiceProfileActions

class MainWindow(
    VoiceProfileActions, FinalOutputActions, ThemeActions, DocumentActions
):
    """1단계: 문장 어감 교정 & AI 읽기 전용 Tkinter 메인 창."""

    def __init__(self, root: tk.Tk) -> None:
        self._root = root
        self._i18n = I18n("ko")
        self._editor = WordEditorState("ko")
        self._tts = TTSManager()
        self._active_idx = -1
        self._mode = "edit"
        self._subtitle_locked = False
        self._init_theme()

        self._root.title(self._i18n.t("app_title"))
        self._root.geometry("960x620")
        self._root.minsize(780, 480)

        self._player = AudioPlayer(
            self._tts,
            on_position=self._on_audio_pos,
            on_status=self._set_status_async,
            on_finished=self._on_audio_done,
        )

        self._build_toolbar()
        self._build_bottom()
        self._build_main_panes()
        self._projects = ProjectActions(self)
        self._bind_shortcuts()
        self._sync_player_config()
        self._apply_theme()

        self._root.protocol("WM_DELETE_WINDOW", self._on_close)

    def _build_main_panes(self) -> None:
        self._content_frame = tk.Frame(self._root)
        self._content_frame.pack(fill=tk.BOTH, expand=True)
        pane = tk.PanedWindow(
            self._content_frame, orient=tk.HORIZONTAL, sashwidth=5
        )
        pane.pack(fill=tk.BOTH, expand=True)
        self._edit_pane = pane
        self._list_panel = SentenceListPanel(
            pane, self._i18n.t("lbl_sentences"), self._select_sentence
        )
        pane.add(self._list_panel, width=320)
        cb = {"sync": self._sync_from_text, "reviewed": self._toggle_reviewed}
        self._tok_panel = TokenEditorPanel(pane, self._i18n, cb)
        pane.add(self._tok_panel)
        self._timeline_panel = TimelinePanel(
            self._content_frame, self._i18n, self._tts,
            get_audio_cfg=lambda: self._player_bar.current_config(),
            on_play_text=self._play_specific,
            on_play_slice=self._player.play_pcm_slice,
            on_status=self._set_status_async,
            on_prepare_final_output=self._prepare_final_output,
            on_commit_final_output=self._commit_final_output,
            on_preview_voice=self._player.play_single,
        )

    def _build_bottom(self) -> None:
        voices = self._tts.list_voices(lang="ko")
        warning = getattr(self._tts, "openvoice_error", "")
        if warning:
            messagebox.showwarning("OpenVoice 설정", warning)
        self._player_bar = PlayerBar(
            self._root,
            self._i18n,
            voices,
            on_prev=lambda: self._step_sentence(-1),
            on_next=lambda: self._step_sentence(1),
            on_play_one=self._play_current,
            on_play_all=self._play_all,
            on_pause=self._toggle_pause,
            on_stop=self._stop_audio,
            on_config_change=self._on_player_config_changed,
        )
        self._player_bar.pack(fill=tk.X)

        self._status_var = tk.StringVar(value=self._i18n.t("status_ready"))
        self._status_label = tk.Label(
            self._root, textvariable=self._status_var, anchor=tk.W,
            padx=8, pady=3, fg="#333333",
        )
        self._status_label.pack(fill=tk.X)

    def _bind_shortcuts(self) -> None:
        binds = [
            ("<Alt-Left>", lambda _e: self._move_key(-1)),
            ("<Alt-Right>", lambda _e: self._move_key(1)),
            ("<F5>", lambda _e: self._play_current()),
            ("<F6>", lambda _e: self._play_all()),
            ("<F9>", lambda _e: self._toggle_mode()),
            ("<Escape>", lambda _e: self._stop_audio()),
        ]
        for seq, fn in binds:
            self._root.bind(seq, fn)
        targets = (
            self._root,
            self._list_panel._listbox,
            self._tok_panel.text_widget,
        )
        for widget in targets:
            widget.bind("<Prior>", lambda _e: self._step_key(-1))
            widget.bind("<Next>", lambda _e: self._step_key(1))
        self._tok_panel.text_widget.bind(
            "<Alt-Left>", lambda _e: self._move_key(-1)
        )
        self._tok_panel.text_widget.bind(
            "<Alt-Right>", lambda _e: self._move_key(1)
        )

    def _move_key(self, delta: int) -> str:
        self._tok_panel.move_word_at_cursor(delta)
        return "break"

    def _step_key(self, delta: int) -> str:
        self._step_sentence(delta)
        return "break"

    def _step_sentence(self, delta: int) -> None:
        items = self._editor.items
        if not items:
            return
        cur = 0 if self._active_idx < 0 else self._active_idx + delta
        target = max(0, min(len(items) - 1, cur))
        if target != self._active_idx:
            self._select_sentence(target)

    def _sync_player_config(self) -> None:
        v, s, p = self._player_bar.current_config()
        self._on_player_config_changed(v, s, p)

    def _on_player_config_changed(
        self, voice: str, speed: float, pause: float
    ) -> None:
        self._player.configure(voice, speed, pause)
        if hasattr(self, "_timeline_panel"):
            self._timeline_panel._on_voice_config_changed(voice, speed)

    def _refresh_all(self, _tok_idx: int = 0) -> None:
        items = self._editor.items
        if not items:
            self._active_idx = -1
            self._list_panel.refresh([], -1)
            self._tok_panel.set_lines([], 0)
            return
        if not (0 <= self._active_idx < len(items)):
            self._active_idx = 0
        self._list_panel.refresh(items, self._active_idx)
        self._tok_panel.set_lines(
            [it.text for it in items], self._active_idx
        )

    def _sync_from_text(self, line_idx: int) -> None:
        lines = self._tok_panel.get_lines()
        old = self._editor.items
        new_items = [
            SentenceItem(
                index=i,
                text=ln,
                reviewed=(old[i].reviewed if i < len(old) else False),
            )
            for i, ln in enumerate(lines)
        ]
        self._editor.load(new_items)
        self._active_idx = line_idx if new_items else -1
        self._list_panel.refresh(self._editor.items, self._active_idx)

    def _select_sentence(self, idx: int) -> None:
        items = self._editor.items
        if not (0 <= idx < len(items)):
            return
        self._active_idx = idx
        self._list_panel.refresh(items, idx)
        self._tok_panel.focus_line(idx, focus_widget=True)

    def _toggle_reviewed(self) -> None:
        if self._editor.toggle_reviewed(self._active_idx):
            self._list_panel.refresh(self._editor.items, self._active_idx)

    def _play_current(self) -> None:
        if not (0 <= self._active_idx < len(self._editor.items)):
            return
        self._sync_player_config()
        txt = self._editor.items[self._active_idx].text
        self._player.play_single(self._active_idx, txt)

    def _play_all(self) -> None:
        if not self._editor.items:
            return
        start = max(0, self._active_idx)
        self._sync_player_config()
        self._player.play_sequence(start, lambda: self._editor.items)

    def _toggle_pause(self) -> None:
        paused = self._player.toggle_pause()
        self._status_var.set("일시정지" if paused else "재생 재개")

    def _stop_audio(self) -> None:
        self._player.stop()
        self._status_var.set("정지됨")

    def _on_audio_pos(self, idx: int) -> None:
        self._root.after(0, lambda: self._select_sentence(idx))
    def _set_status_async(self, msg: str) -> None:
        self._root.after(0, lambda: self._status_var.set(msg))
    def _on_audio_done(self) -> None:
        self._root.after(0, lambda: self._status_var.set("재생 완료"))

    def _toggle_mode(self) -> None:
        if self._projects._busy():
            return
        if self._subtitle_locked:
            messagebox.showinfo(
                "자막 전용 편집",
                "불러온 자막은 타임라인에서 편집해야 합니다.",
            )
            return
        if (
            self._mode == "timeline"
            and not self._timeline_panel.confirm_draft()
        ):
            return
        self._player.stop()
        if self._mode == "edit":
            old_entries = self._timeline_panel.entries
            entries = sync_entries_with_sentences(
                self._editor.items, old_entries
            )
            if not entries:
                messagebox.showinfo("안내", "먼저 문장을 입력해 주세요.")
                return
            self._timeline_panel.set_entries(
                entries, preserve_voice_review=True
            )
            self._edit_pane.pack_forget()
            self._timeline_panel.pack(fill=tk.BOTH, expand=True)
            self._mode = "timeline"
            self._timeline_btn.config(text=self._i18n.t("btn_timeline_back"))
            status = "자막 타임라인 모드"
            if old_entries and [e.text for e in old_entries] != [
                e.text for e in entries
            ]:
                status += " — 문장이 바뀌었습니다. 시간과 음성을 확인하세요."
            self._status_var.set(status)
            return
        self._timeline_panel.cancel_auto()
        old = self._editor.items
        if self._timeline_panel.entries:
            self._editor.load([
                SentenceItem(
                    e.index, e.text,
                    old[e.index].reviewed if e.index < len(old) else False,
                )
                for e in self._timeline_panel.entries
            ])
            self._refresh_all()
        self._timeline_panel.pack_forget()
        self._edit_pane.pack(fill=tk.BOTH, expand=True)
        self._mode = "edit"
        self._timeline_btn.config(text=self._i18n.t("btn_timeline_to"))
        self._status_var.set("문장 교정 모드")

    def _play_specific(self, idx: int, text: str) -> None:
        self._sync_player_config()
        self._player.play_single(idx, text)

    def _on_close(self) -> None:
        if not self._projects.confirm_discard():
            return
        self._timeline_panel.cancel_auto()
        self._player.stop()
        self._tts.close()
        self._root.destroy()
