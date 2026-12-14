from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Callable

from core.models import VoiceInfo
from i18n.loader import I18n
from ui.themes import Theme, apply_widget_theme


class PlayerBar(tk.Frame):
    """하단 AI 읽기 컨트롤 바."""

    def __init__(
        self,
        master: tk.Misc,
        i18n: I18n,
        voices: list[VoiceInfo],
        on_prev: Callable[[], None],
        on_next: Callable[[], None],
        on_play_one: Callable[[], None],
        on_play_all: Callable[[], None],
        on_pause: Callable[[], None],
        on_stop: Callable[[], None],
        on_config_change: Callable[[str, float, float], None],
    ) -> None:
        super().__init__(master, padx=8, pady=6, bd=1, relief=tk.GROOVE)
        self._voices = voices
        self._on_config = on_config_change
        self._primary_buttons: list[tk.Button] = []

        controls = tk.Frame(self)
        controls.pack(fill=tk.X)
        settings = tk.Frame(self)
        settings.pack(fill=tk.X, pady=(4, 0))

        self._prev_button = tk.Button(
            controls, text=i18n.t("btn_prev_sent"), command=on_prev
        )
        self._prev_button.pack(side=tk.LEFT, padx=(0, 4))
        self._next_button = tk.Button(
            controls, text=i18n.t("btn_next_sent"), command=on_next
        )
        self._next_button.pack(side=tk.LEFT, padx=(0, 8))
        self._play_one_button = tk.Button(
            controls, text=i18n.t("btn_play_one"), command=on_play_one
        )
        self._play_one_button.pack(side=tk.LEFT, padx=4)
        self._play_all_button = tk.Button(
            controls, text=i18n.t("btn_play_all"), command=on_play_all
        )
        self._play_all_button.pack(side=tk.LEFT, padx=4)
        self._primary_buttons = [
            self._play_one_button, self._play_all_button
        ]
        self._pause_button = tk.Button(
            controls, text=i18n.t("btn_pause"), command=on_pause
        )
        self._pause_button.pack(side=tk.LEFT, padx=4)
        self._stop_button = tk.Button(
            controls, text=i18n.t("btn_stop"), command=on_stop
        )
        self._stop_button.pack(side=tk.LEFT, padx=(4, 12))

        tk.Label(settings, text=i18n.t("lbl_voice")).pack(side=tk.LEFT)
        self._voice_var = tk.StringVar()
        labels = [v.label for v in voices]
        self._voice_box = ttk.Combobox(
            settings,
            textvariable=self._voice_var,
            values=labels,
            state="readonly",
            width=26,
        )
        if labels:
            self._voice_box.current(0)
        self._voice_box.pack(side=tk.LEFT, padx=(4, 10))
        self._voice_box.bind("<<ComboboxSelected>>", self._emit_config)

        tk.Label(settings, text=i18n.t("lbl_speed")).pack(side=tk.LEFT)
        self._speed_var = tk.StringVar(value="1.0x")
        speed_box = ttk.Combobox(
            settings,
            textvariable=self._speed_var,
            values=["0.8x", "0.9x", "1.0x", "1.1x", "1.2x", "1.5x"],
            state="readonly",
            width=6,
        )
        speed_box.pack(side=tk.LEFT, padx=(4, 10))
        speed_box.bind("<<ComboboxSelected>>", self._emit_config)

        tk.Label(settings, text=i18n.t("lbl_pause")).pack(side=tk.LEFT)
        self._pause_var = tk.StringVar(value="0.2")
        pause_box = ttk.Combobox(
            settings,
            textvariable=self._pause_var,
            values=["0.0", "0.2", "0.4", "0.6", "1.0"],
            state="readonly",
            width=5,
        )
        pause_box.pack(side=tk.LEFT, padx=(4, 0))
        pause_box.bind("<<ComboboxSelected>>", self._emit_config)

    def apply_theme(self, theme: Theme) -> None:
        apply_widget_theme(self, theme, theme.player_bg)
        for button in self._primary_buttons:
            button.configure(
                bg=theme.accent,
                fg=theme.accent_fg,
                activebackground=theme.accent,
                activeforeground=theme.accent_fg,
            )
        for combo in self.winfo_children():
            for child in combo.winfo_children():
                if isinstance(child, ttk.Combobox):
                    child.configure(style="Subtitle.TCombobox")

    def current_config(self) -> tuple[str, float, float]:
        idx = self._voice_box.current()
        v_key = (
            self._voices[idx].key
            if 0 <= idx < len(self._voices)
            else "edge:ko-KR-SunHiNeural"
        )
        spd = float(self._speed_var.get().rstrip("x"))
        pause = float(self._pause_var.get())
        return v_key, spd, pause

    def set_voices(
        self, voices: list[VoiceInfo], selected: str | None = None
    ) -> None:
        current, _, _ = self.current_config()
        target = selected or current
        self._voices = voices
        self._voice_box.configure(values=[voice.label for voice in voices])
        for index, voice in enumerate(voices):
            if voice.key == target:
                self._voice_box.current(index)
                break
        else:
            if voices:
                self._voice_box.current(0)
            else:
                self._voice_var.set("")
        self._emit_config()

    def restore_config(self, voice: str, speed: float, pause: float) -> None:
        for index, option in enumerate(self._voices):
            if option.key == voice:
                self._voice_box.current(index)
                break
        else:
            from tkinter import messagebox

            messagebox.showwarning(
                "음성 확인", f"저장된 음성을 사용할 수 없습니다: {voice}"
            )
        self._speed_var.set(f"{speed:g}x")
        self._pause_var.set(f"{pause:g}")
        self._emit_config()

    def _emit_config(self, _event: tk.Event | None = None) -> None:
        v_key, spd, pause = self.current_config()
        self._on_config(v_key, spd, pause)
