from __future__ import annotations

from collections.abc import Callable
import logging
import tkinter as tk
from tkinter import messagebox, simpledialog

from core.models import VoiceInfo
from tts import TTSManager
from ui.themes import Theme, apply_widget_theme

_LOG = logging.getLogger("SubtitleEditing.ui")


class VoiceProfileManagerDialog(tk.Toplevel):
    """Rename or delete only profiles owned by this application."""

    def __init__(
        self,
        parent: tk.Misc,
        tts: TTSManager,
        theme: Theme,
        on_changed: Callable[[str | None], None],
    ) -> None:
        super().__init__(parent)
        self.title("앱 전용 목소리 관리")
        self.geometry("420x280")
        self.transient(parent)
        self.grab_set()
        self._tts = tts
        self._theme = theme
        self._on_changed = on_changed
        self._voices: list[VoiceInfo] = []
        self.configure(bg=theme.bg, padx=12, pady=12)

        self._list = tk.Listbox(self, height=8, exportselection=False)
        self._list.pack(fill=tk.BOTH, expand=True)
        buttons = tk.Frame(self, bg=theme.bg)
        buttons.pack(fill=tk.X, pady=(10, 0))
        self._rename_button = tk.Button(
            buttons, text="이름 변경", command=self._rename
        )
        self._rename_button.pack(side=tk.LEFT)
        self._delete_button = tk.Button(
            buttons, text="선택 프로필 삭제", command=self._delete
        )
        self._delete_button.pack(side=tk.LEFT, padx=6)
        tk.Button(buttons, text="닫기", command=self.destroy).pack(
            side=tk.RIGHT
        )
        self._list.bind("<<ListboxSelect>>", self._update_buttons)
        apply_widget_theme(self, theme, theme.bg)
        apply_widget_theme(self._list, theme, theme.surface)
        self._refresh()

    def _selected_voice(self) -> VoiceInfo | None:
        selection = self._list.curselection()
        if not selection:
            return None
        return self._voices[selection[0]]

    def _update_buttons(self, _event: tk.Event | None = None) -> None:
        state = tk.NORMAL if self._selected_voice() else tk.DISABLED
        self._rename_button.configure(state=state)
        self._delete_button.configure(state=state)

    def _refresh(self, selected: str | None = None) -> None:
        self._voices = [
            voice for voice in self._tts.list_voices("ko")
            if voice.engine == "clone"
        ]
        self._list.delete(0, tk.END)
        selected_index = 0
        for index, voice in enumerate(self._voices):
            self._list.insert(tk.END, voice.label)
            if voice.key == selected:
                selected_index = index
        if self._voices:
            self._list.selection_set(selected_index)
            self._list.activate(selected_index)
        self._update_buttons()

    def _rename(self) -> None:
        voice = self._selected_voice()
        if voice is None:
            return
        initial = voice.label.partition(" · ")[2] or voice.label
        name = simpledialog.askstring(
            "목소리 이름 변경",
            "새 목소리 이름을 입력하세요.",
            initialvalue=initial,
            parent=self,
        )
        if name is None:
            return
        try:
            self._tts.rename_voice_profile(voice.key, name)
        except (OSError, ValueError, RuntimeError) as exc:
            _LOG.exception("앱 목소리 이름 변경 실패: %s", voice.key)
            messagebox.showerror("목소리 이름 변경 실패", str(exc), parent=self)
            return
        self._refresh(voice.key)
        self._on_changed(voice.key)

    def _delete(self) -> None:
        voice = self._selected_voice()
        if voice is None:
            return
        if not messagebox.askyesno(
            "목소리 프로필 삭제",
            f"{voice.label} 프로필을 앱 전용 저장소에서 삭제할까요?\n"
            "이 작업은 되돌릴 수 없습니다.",
            parent=self,
        ):
            return
        try:
            self._tts.delete_voice_profile(voice.key)
        except (OSError, ValueError, RuntimeError) as exc:
            _LOG.exception("앱 목소리 프로필 삭제 실패: %s", voice.key)
            messagebox.showerror("목소리 삭제 실패", str(exc), parent=self)
            return
        self._refresh()
        self._on_changed(None)
