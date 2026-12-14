from __future__ import annotations

from tkinter import messagebox

from core.models import VoiceInfo
from ui.voice_profile_dialog import VoiceProfileDialog
from ui.voice_profile_manager import VoiceProfileManagerDialog


class VoiceProfileActions:
    """메인 창에서 음성 프로필 등록과 선택 갱신을 처리한다."""

    def _open_voice_profile(self) -> None:
        self._player.stop()
        VoiceProfileDialog(
            self._root,
            self._tts,
            self._theme,
            self._on_voice_registered,
            self._player.stop,
        )

    def _manage_voice_profiles(self) -> None:
        self._player.stop()
        VoiceProfileManagerDialog(
            self._root,
            self._tts,
            self._theme,
            self._on_voice_profiles_changed,
        )

    def _on_voice_profiles_changed(self, selected: str | None) -> None:
        voices = self._tts.list_voices(lang="ko")
        self._player_bar.set_voices(voices, selected)
        self._status_var.set("앱 전용 목소리 목록을 갱신했습니다.")

    def _on_voice_registered(
        self, voice_key: str, voices: list[VoiceInfo]
    ) -> None:
        if voice_key not in {voice.key for voice in voices}:
            messagebox.showerror(
                "목소리 등록 확인",
                "등록은 완료했지만 음성 목록을 새로 읽지 못했습니다.",
            )
            return
        self._player_bar.set_voices(voices, voice_key)
        self._status_var.set("새 목소리를 등록하고 선택했습니다.")
