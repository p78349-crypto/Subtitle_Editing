from __future__ import annotations

from dataclasses import replace
import logging
from pathlib import Path
import threading
import tkinter as tk
from tkinter import filedialog, messagebox
from typing import Callable

import numpy as np

from core.models import TimelineEntry
from core.timeline_service import (
    build_tts_timeline_with_audio,
    save_subtitle_file,
    save_wav_file,
    validate_timeline,
)
from core.subtitle_io import save_subtitle_document
from core.whisper_sync import run_whisper_sync
from tts import TTSManager

_LOG = logging.getLogger("SubtitleEditing.tl_act")


def run_tts_auto_async(
    entries: list[TimelineEntry],
    tts: TTSManager,
    cfg: tuple[str, float, float],
    stop_evt: threading.Event,
    on_progress: Callable[[str], None],
    on_done: Callable[[list[TimelineEntry], np.ndarray, int], None],
    on_err: Callable[[str], None],
) -> None:
    """백그라운드 스레드에서 TTS 타임라인 + 합성 음성 동시 생성."""
    v_key, spd, pause = cfg
    snap = [replace(entry) for entry in entries]

    def _worker() -> None:
        try:
            res, pcm, sr = build_tts_timeline_with_audio(
                snap,
                tts,
                v_key,
                spd,
                pause,
                on_progress=lambda c, t: on_progress(
                    f"음성+타임라인 생성 중 ({c}/{t})"
                ),
                should_stop=stop_evt.is_set,
            )
            on_done(res, pcm, sr)
        except Exception as exc:
            _LOG.error("타임라인 생성 오류: %s", exc)
            on_err(str(exc))

    threading.Thread(target=_worker, daemon=True).start()


def run_whisper_async(
    audio_path: str,
    entries: list[TimelineEntry],
    on_progress: Callable[[str], None],
    on_done: Callable[[list[TimelineEntry], np.ndarray, int], None],
    on_err: Callable[[str], None],
) -> None:
    """백그라운드 스레드에서 Whisper 강제 싱크 정렬 실행."""
    snap = [replace(entry) for entry in entries]

    def _worker() -> None:
        try:
            res, pcm, sr = run_whisper_sync(
                audio_path, snap, lang="ko", on_status=on_progress
            )
            on_done(res, pcm, sr)
        except Exception as exc:
            _LOG.error("Whisper 싱크 오류: %s", exc)
            on_err(str(exc))

    threading.Thread(target=_worker, daemon=True).start()


def export_timeline_dialog(
    entries: list[TimelineEntry], fmt: str
) -> str | None:
    """겹침 검사 후 SRT/VTT 저장 다이얼로그 실행."""
    if not entries:
        return None
    issues = validate_timeline(entries)
    if issues:
        ok = messagebox.askyesno(
            "시간 확인", f"{issues[0]}\n그대로 저장하시겠습니까?"
        )
        if not ok:
            return None
    ext = f".{fmt}"
    path = filedialog.asksaveasfilename(
        title=f"{fmt.upper()} 자막 저장",
        defaultextension=ext,
        filetypes=[(f"{fmt.upper()} 파일", f"*{ext}")],
    )
    if not path:
        return None
    save_subtitle_file(entries, path, fmt=fmt)
    return f"{fmt.upper()} 저장 완료: {path}"


def export_preserved_subtitle_dialog(
    source: dict[str, str], entries: list[TimelineEntry]
) -> str | None:
    fmt = source.get("format", "")
    source_name = source.get("source_name", "")
    if not fmt or not source_name or not entries:
        return None
    original = Path(source.get("source_path", ""))
    stem = Path(source_name).stem
    extension = Path(source_name).suffix or f".{fmt}"
    initial_name = f"{stem}_완성{extension}"
    path = filedialog.asksaveasfilename(
        title=f"원본 형식 {fmt.upper()} 저장",
        initialdir=str(original.parent) if original.parent.exists() else None,
        initialfile=initial_name,
        defaultextension=extension,
        filetypes=[(f"{fmt.upper()} 파일", f"*{extension}")],
    )
    if not path:
        return None
    if Path(path).exists():
        raise FileExistsError(
            "기존 파일은 덮어쓰지 않습니다. 다른 파일명을 선택하세요."
        )
    save_subtitle_document(source, entries, path)
    return f"{fmt.upper()} 저장 완료: {path}"


def save_wav_dialog(audio: np.ndarray | None, sr: int) -> str | None:
    """생성된 TTS 합성 음성을 WAV 파일로 저장."""
    if audio is None or len(audio) == 0:
        messagebox.showinfo(
            "안내", "먼저 'TTS 길이로 타임라인 자동 생성'을 실행하세요."
        )
        return None
    path = filedialog.asksaveasfilename(
        title="합성 음성 WAV 저장",
        defaultextension=".wav",
        filetypes=[("WAV 오디오", "*.wav")],
    )
    if not path:
        return None
    save_wav_file(audio, sr, path)
    return f"WAV 음성 저장 완료: {path}"


class TimelineGenerationActions:
    def _set_busy(self, busy: bool) -> None:
        self._gen_busy = busy
        state = tk.DISABLED if busy else tk.NORMAL
        for button in (
            self._auto_btn, self._ws_btn, self._audio_btn, self._final_btn
        ):
            button.config(state=state)
        self._restore_final_btn.config(
            state=(
                tk.NORMAL
                if not busy and self._previous_final_entries
                else tk.DISABLED
            )
        )
        for widget in self._edit_box.winfo_children():
            if isinstance(widget, (tk.Entry, tk.Button)):
                widget.config(state=state)
        self._tree.state(["disabled"] if busy else ["!disabled"])
        self._update_text_action_states()
        self._refresh_voice_review_status()

    def _start_whisper(self) -> None:
        if self._gen_busy or not self._entries:
            return
        if not self._audio_path:
            messagebox.showinfo("안내", "먼저 외부 음성 파일을 선택하세요.")
            return
        if not self.confirm_draft():
            return
        self._set_busy(True)
        run_whisper_async(
            self._audio_path, self._entries,
            on_progress=lambda m: self.after(0, lambda: self._on_status(m)),
            on_done=lambda r, p, s: self.after(
                0, lambda: self._finish_whisper(r, p, s)
            ),
            on_err=lambda m: self.after(0, lambda: self._fail_auto(m)),
        )

    def _finish_whisper(
        self, res: list[TimelineEntry], pcm: np.ndarray, sr: int
    ) -> None:
        self._set_busy(False)
        self._audio_pcm, self._audio_sr = pcm, sr
        self.set_entries(res, preserve_voice_review=True)
        self._on_status(f"Whisper 싱크 완료 ({len(res)}개 자막)")

    def _start_auto(self) -> None:
        if self._gen_busy or not self._entries or not self.confirm_draft():
            return
        if any(entry.end_ms > entry.start_ms for entry in self._entries):
            confirmed = messagebox.askyesno(
                "타임라인 재생성 확인",
                "TTS 길이로 타임라인을 다시 만들면 현재 자막 시간이 "
                "변경됩니다. 계속하시겠습니까?",
            )
            if not confirmed:
                return
        self._gen_stop.clear()
        self._set_busy(True)
        run_tts_auto_async(
            self._entries, self._tts, self._get_cfg(), self._gen_stop,
            on_progress=lambda m: self.after(0, lambda: self._on_status(m)),
            on_done=lambda r, p, s: self.after(
                0, lambda: self._finish_auto(r, p, s)
            ),
            on_err=lambda m: self.after(0, lambda: self._fail_auto(m)),
        )

    def _finish_auto(
        self, res: list[TimelineEntry], pcm: np.ndarray, sr: int
    ) -> None:
        self._set_busy(False)
        if not self._gen_stop.is_set() and res:
            self._audio_pcm, self._audio_sr = pcm, sr
            self.set_entries(res, preserve_voice_review=True)
            self._on_status(f"음성+타임라인 생성 완료 ({len(res)}개)")

    def _fail_auto(self, msg: str) -> None:
        self._set_busy(False)
        messagebox.showerror("타임라인 생성 오류", msg)

    def _check_issues(self) -> None:
        issues = validate_timeline(self._entries)
        msg = (
            "모든 자막 시간이 정상입니다."
            if not issues
            else "\n".join(issues[:15])
        )
        messagebox.showinfo("겹침 검사", msg)

    def _save_wav(self) -> None:
        if msg := save_wav_dialog(self._audio_pcm, self._audio_sr):
            self._on_status(msg)

    def _export(self, fmt: str) -> None:
        if msg := export_timeline_dialog(self._entries, fmt):
            self._on_status(msg)

    def _play_selected(self) -> None:
        if not (0 <= self._selected_idx < len(self._entries)):
            return
        entry = self._entries[self._selected_idx]
        if self._audio_pcm is not None and entry.end_ms > entry.start_ms:
            self._on_play_slice(
                entry.index,
                self._audio_pcm,
                self._audio_sr,
                entry.start_ms,
                entry.end_ms,
            )
            return
        self._on_play(entry.index, entry.text)
