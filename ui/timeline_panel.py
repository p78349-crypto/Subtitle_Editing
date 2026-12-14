from __future__ import annotations

from pathlib import Path
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import Callable

import numpy as np

from core.final_output import FinalOutputPlan
from core.models import TimelineEntry
from core.timeline_service import format_tc, parse_tc
from i18n.loader import I18n
from tts import TTSManager
from ui.timeline_actions import TimelineGenerationActions
from ui.timeline_final_actions import FinalOutputCommit, TimelineFinalActions
from ui.timeline_voice_review_actions import (
    TimelineVoiceReviewActions,
    VoicePreview,
)
from ui.themes import Theme, apply_widget_theme
from ui.timeline_text_actions import TimelineTextActions

class TimelinePanel(TimelineTextActions, TimelineGenerationActions,
                    TimelineFinalActions, TimelineVoiceReviewActions,
                    tk.Frame):
    """2단계: 자막 타임라인 생성·수동 입력·SRT/VTT 내보내기 패널."""

    def __init__(
        self,
        master: tk.Misc,
        i18n: I18n,
        tts: TTSManager,
        get_audio_cfg: Callable[[], tuple[str, float, float]],
        on_play_text: Callable[[int, str], None],
        on_play_slice: Callable[[int, np.ndarray, int, int, int], None],
        on_status: Callable[[str], None],
        on_prepare_final_output: Callable[[], FinalOutputPlan | None],
        on_commit_final_output: FinalOutputCommit,
        on_preview_voice: VoicePreview,
    ) -> None:
        super().__init__(master, padx=8, pady=6)
        self._i18n = i18n
        self._tts = tts
        self._get_cfg = get_audio_cfg
        self._on_play = on_play_text
        self._on_play_slice = on_play_slice
        self._on_status = on_status
        self._entries: list[TimelineEntry] = []
        self._selected_idx = -1
        self._gen_stop = threading.Event()
        self._gen_busy = False
        self._audio_path = ""
        self._audio_pcm: np.ndarray | None = None
        self._audio_sr = 16000
        self._init_text_actions()
        self._init_final_output_actions(
            on_prepare_final_output, on_commit_final_output
        )
        self._init_voice_review(on_preview_voice)

        self._build_top_bar()
        self._build_whisper_bar()
        self._build_voice_review_bar()
        self._build_final_bar()
        self._refresh_voice_review_status()
        self._build_table()
        self._build_edit_bar()
        self._build_text_move_bar()

    def _build_top_bar(self) -> None:
        bar = tk.Frame(self)
        bar.pack(fill=tk.X, pady=(0, 6))
        self._auto_btn = tk.Button(
            bar, text=self._i18n.t("btn_tl_auto"), command=self._start_auto
        )
        self._auto_btn.pack(side=tk.LEFT, padx=(0, 6))
        for k, fn in (
            ("btn_tl_play", self._play_selected),
            ("btn_tl_check", self._check_issues),
        ):
            tk.Button(bar, text=self._i18n.t(k), command=fn).pack(
                side=tk.LEFT, padx=4
            )
        tk.Button(
            bar, text=self._i18n.t("btn_tl_wav"), command=self._save_wav
        ).pack(side=tk.RIGHT, padx=4)
        self._converted_export_buttons = []
        for k, fmt in (("btn_tl_vtt", "vtt"), ("btn_tl_srt", "srt")):
            button = tk.Button(
                bar,
                text=self._i18n.t(k),
                command=lambda x=fmt: self._export(x),
            )
            button.pack(side=tk.RIGHT, padx=4)
            self._converted_export_buttons.append(button)
        self._build_source_export_button(bar)

    def _build_whisper_bar(self) -> None:
        bar = tk.Frame(self, pady=2)
        bar.pack(fill=tk.X, pady=(0, 6))
        self._audio_btn = tk.Button(
            bar, text=self._i18n.t("btn_tl_audio"), command=self._pick_audio
        )
        self._audio_btn.pack(side=tk.LEFT, padx=(0, 6))
        self._audio_lbl = tk.Label(bar, text="(외부 음성 없음)", fg="#555555")
        self._audio_lbl.pack(side=tk.LEFT, padx=(0, 8))
        self._ws_btn = tk.Button(
            bar, text=self._i18n.t("btn_tl_whisper"),
            command=self._start_whisper,
        )
        self._ws_btn.pack(side=tk.LEFT)

    def _build_table(self) -> None:
        wrap = tk.Frame(self)
        wrap.pack(fill=tk.BOTH, expand=True)
        cols = ("no", "start", "end", "dur", "text")
        self._tree = ttk.Treeview(
            wrap,
            columns=cols,
            show="headings",
            selectmode="browse",
            style="Subtitle.Treeview",
        )
        for key, title, width in [
            ("no", "번호", 48), ("start", "시작", 105), ("end", "종료", 105),
            ("dur", "길이(초)", 70), ("text", "자막 문장", 520),
        ]:
            self._tree.heading(key, text=title)
            anc = tk.W if key == "text" else tk.CENTER
            self._tree.column(key, width=width, anchor=anc)
        scroll = tk.Scrollbar(
            wrap, orient=tk.VERTICAL, command=self._tree.yview
        )
        self._tree.configure(yscrollcommand=scroll.set)
        self._tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self._tree.bind("<<TreeviewSelect>>", self._on_select)

    def apply_theme(self, theme: Theme) -> None:
        apply_widget_theme(self, theme, theme.bg)
        self._tree.configure(style="Subtitle.Treeview")
        self._audio_lbl.configure(fg=theme.muted_fg)

    def _build_edit_bar(self) -> None:
        box = tk.Frame(self, pady=6)
        box.pack(fill=tk.X)
        self._edit_box = box
        self._start_var, self._end_var = tk.StringVar(), tk.StringVar()
        self._txt_var = tk.StringVar()
        for key, var in (
            ("lbl_tl_start", self._start_var), ("lbl_tl_end", self._end_var)
        ):
            tk.Label(box, text=self._i18n.t(key)).pack(side=tk.LEFT)
            tk.Entry(box, textvariable=var, width=13).pack(
                side=tk.LEFT, padx=(4, 6)
            )
        for lbl, ms in (("-0.1s", -100), ("+0.1s", 100)):
            tk.Button(
                box, text=lbl, command=lambda d=ms: self._nudge_end(d)
            ).pack(side=tk.LEFT, padx=2)
        tk.Label(box, text=self._i18n.t("lbl_tl_text")).pack(
            side=tk.LEFT, padx=(6, 0)
        )
        self._text_entry = tk.Entry(box, textvariable=self._txt_var)
        self._text_entry.pack(
            side=tk.LEFT, fill=tk.X, expand=True, padx=4
        )
        tk.Button(
            box, text=self._i18n.t("btn_tl_apply"), command=self._apply_row
        ).pack(side=tk.RIGHT)

    @property
    def entries(self) -> list[TimelineEntry]:
        return self._entries

    def set_entries(
        self,
        entries: list[TimelineEntry],
        invalidate_final: bool = True,
        preserve_voice_review: bool = False,
    ) -> None:
        if invalidate_final:
            self._invalidate_final_output()
        if preserve_voice_review:
            for old, new in zip(self._entries, entries):
                if old.text == new.text:
                    new.voice_previewed = old.voice_previewed
                    new.voice_approved = old.voice_approved
        self._entries = entries
        self._text_undo.clear()
        self._text_redo.clear()
        self._refresh_tree(0 if entries else -1)

    def cancel_auto(self) -> None:
        self._gen_stop.set()

    def _refresh_tree(self, sel_idx: int) -> None:
        self._tree.delete(*self._tree.get_children())
        for e in self._entries:
            dur = f"{e.duration_ms / 1000.0:.2f}"
            vals = (
                e.index + 1, format_tc(e.start_ms, ","),
                format_tc(e.end_ms, ","), dur, e.text,
            )
            self._tree.insert("", tk.END, iid=str(e.index), values=vals)
        if 0 <= sel_idx < len(self._entries):
            iid = str(sel_idx)
            self._tree.selection_set(iid)
            self._tree.see(iid)
            self._load_row_fields(sel_idx)
        else:
            self._selected_idx = -1
            self._start_var.set("")
            self._end_var.set("")
            self._txt_var.set("")
        self._update_text_action_states()
        self._refresh_voice_review_status()

    def _load_row_fields(self, idx: int) -> None:
        self._selected_idx = idx
        e = self._entries[idx]
        self._start_var.set(format_tc(e.start_ms, ","))
        self._end_var.set(format_tc(e.end_ms, ","))
        self._txt_var.set(e.text)
        self._refresh_voice_review_status()

    def _nudge_end(self, delta_ms: int) -> None:
        if self._gen_busy or not (
            0 <= self._selected_idx < len(self._entries)
        ) or not self.confirm_draft():
            return
        e = self._entries[self._selected_idx]
        self._invalidate_final_output()
        e.end_ms = max(e.start_ms + 100, e.end_ms + delta_ms)
        self._refresh_tree(self._selected_idx)

    def confirm_draft(self) -> bool:
        if not (0 <= self._selected_idx < len(self._entries)):
            return True
        entry = self._entries[self._selected_idx]
        current = (self._start_var.get(), self._end_var.get(),
                   self._txt_var.get())
        original = (format_tc(entry.start_ms, ","),
                    format_tc(entry.end_ms, ","), entry.text)
        if current == original:
            return True
        choice = messagebox.askyesnocancel(
            "미적용 자막",
            "입력한 자막을 적용하시겠습니까?\n"
            "예: 적용 / 아니요: 폐기 / 취소: 현재 화면 유지",
        )
        if choice is None:
            return False
        if choice:
            return self._apply_row()
        self._load_row_fields(self._selected_idx)
        return True

    def _apply_row(self) -> bool:
        if self._gen_busy or not (
            0 <= self._selected_idx < len(self._entries)
        ):
            return False
        try:
            s_ms = parse_tc(self._start_var.get())
            e_ms = parse_tc(self._end_var.get())
        except ValueError as exc:
            messagebox.showerror("타임코드 오류", str(exc))
            return False
        txt = self._txt_var.get().strip()
        if not txt:
            messagebox.showwarning("입력 오류", "자막 문장이 비어 있습니다.")
            return False
        cur = self._entries[self._selected_idx]
        if txt != cur.text:
            self._invalidate_voice_reviews([self._selected_idx])
        self._invalidate_final_output()
        cur.start_ms, cur.end_ms, cur.text = s_ms, e_ms, txt
        self._refresh_tree(self._selected_idx)
        self._on_status(f"{self._selected_idx + 1}번 타임라인 적용 완료")
        return True

    def _pick_audio(self) -> None:
        if self._gen_busy:
            return
        ft = [("오디오/영상", "*.wav *.mp3 *.m4a *.flac *.ogg *.mp4")]
        path = filedialog.askopenfilename(title="외부 음성 선택", filetypes=ft)
        if not path:
            return
        self._invalidate_final_output()
        self._audio_path = path
        self._audio_pcm = None
        self._audio_lbl.config(text=Path(path).name)
        self._on_status(f"외부 음성 선택: {Path(path).name}")

