from __future__ import annotations

import base64
import io
import json
import logging
import os
import subprocess
import threading
import wave

import numpy as np

from core.models import VoiceInfo
from tts.base import TTSEngine

_LOG = logging.getLogger("SubtitleEditing.win_tts")

_PS_WORKER = r"""
[Console]::InputEncoding = [System.Text.Encoding]::UTF8
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Add-Type -AssemblyName System.Speech
$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
while (($line = [Console]::In.ReadLine()) -ne $null) {
    if ($line -eq 'QUIT') { break }
    try {
        $req = $line | ConvertFrom-Json
        if ($req.cmd -eq 'list') {
            $arr = @()
            foreach ($v in $synth.GetInstalledVoices()) {
                if ($v.Enabled) {
                    $vi = $v.VoiceInfo
                    $arr += @{
                        name = $vi.Name
                        lang = $vi.Culture.Name
                    }
                }
            }
            Write-Output (@{ ok = $true; voices = $arr } |
                ConvertTo-Json -Compress)
        } elseif ($req.cmd -eq 'speak') {
            $synth.SelectVoice([string]$req.voice)
            $synth.Rate = [int]$req.rate
            $ms = New-Object System.IO.MemoryStream
            $synth.SetOutputToWaveStream($ms)
            $synth.Speak([string]$req.text)
            $synth.SetOutputToNull()
            $b64 = [Convert]::ToBase64String($ms.ToArray())
            $ms.Dispose()
            Write-Output (@{ ok = $true; wav = $b64 } |
                ConvertTo-Json -Compress)
        }
    } catch {
        Write-Output (@{ ok = $false; err = $_.Exception.Message } |
            ConvertTo-Json -Compress)
    }
}
$synth.Dispose()
"""


def _speed_to_rate(speed: float) -> int:
    val = int(round((speed - 1.0) * 8.0))
    return max(-6, min(10, val))


def _decode_wav_bytes(wav_bytes: bytes) -> tuple[np.ndarray, int]:
    with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
        sr = wf.getframerate()
        ch = wf.getnchannels()
        sw = wf.getsampwidth()
        raw = wf.readframes(wf.getnframes())
    if sw == 2:
        arr = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    elif sw == 1:
        arr = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128.0)
        arr /= 128.0
    else:
        arr = np.zeros(0, dtype=np.float32)
    if ch > 1 and len(arr) > 0:
        arr = arr.reshape(-1, ch).mean(axis=1)
    return arr.astype(np.float32, copy=False), sr


class WindowsTTSEngine(TTSEngine):
    """오프라인 Windows 내장 SAPI5 TTS 엔진."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._proc: subprocess.Popen[str] | None = None
        self._voices_cache: list[VoiceInfo] | None = None

    @property
    def name(self) -> str:
        return "Windows 기본 음성"

    @staticmethod
    def is_available() -> bool:
        return os.name == "nt"

    def _ensure_proc(self) -> subprocess.Popen[str]:
        if self._proc is not None and self._proc.poll() is None:
            return self._proc
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        self._proc = subprocess.Popen(
            [
                "powershell.exe",
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-Command",
                _PS_WORKER,
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            bufsize=1,
            creationflags=flags,
        )
        return self._proc

    def _kill_proc(self) -> None:
        if self._proc is None:
            return
        try:
            if self._proc.poll() is None and self._proc.stdin:
                self._proc.stdin.write("QUIT\n")
                self._proc.stdin.flush()
                self._proc.wait(timeout=1.0)
        except Exception as exc:
            _LOG.info("SAPI 프로세스 종료 중 알림: %s", exc)
            self._proc.kill()
        self._proc = None

    def _request(self, payload: dict[str, object]) -> dict[str, object]:
        line = json.dumps(payload, ensure_ascii=False) + "\n"
        for attempt in range(2):
            try:
                proc = self._ensure_proc()
                assert proc.stdin is not None and proc.stdout is not None
                proc.stdin.write(line)
                proc.stdin.flush()
                resp = proc.stdout.readline().strip()
                if resp:
                    return json.loads(resp)
            except (OSError, ValueError):
                if attempt == 1:
                    raise
            self._kill_proc()
        raise RuntimeError("Windows TTS 응답이 비어 있습니다.")

    def list_voices(self) -> list[VoiceInfo]:
        if not self.is_available():
            return []
        if self._voices_cache is not None:
            return list(self._voices_cache)
        out: list[VoiceInfo] = []
        with self._lock:
            try:
                res = self._request({"cmd": "list"})
                for item in res.get("voices", []):
                    if not isinstance(item, dict):
                        continue
                    vn = str(item.get("name") or "").strip()
                    vl = str(item.get("lang") or "ko-KR").strip()
                    if not vn:
                        continue
                    lang_short = vl.split("-", 1)[0].lower()
                    vid = f"{vl}|{vn}"
                    lbl = f"윈도우: {vn} ({vl})"
                    out.append(VoiceInfo("win", vid, lbl, lang_short))
            except Exception as exc:
                _LOG.info("Windows 내장 음성 조회 실패: %s", exc)
            self._voices_cache = out
        return list(out)

    def synthesize(
        self,
        text: str,
        voice_id: str,
        speed: float = 1.0,
        pitch: str = "+0Hz",
    ) -> tuple[np.ndarray, int]:
        del pitch
        clean = text.strip()
        if not clean or not self.is_available():
            return np.zeros(0, dtype=np.float32), 22050
        v_name = voice_id.split("|", 1)[1] if "|" in voice_id else voice_id
        rate = _speed_to_rate(speed)
        with self._lock:
            res = self._request(
                {"cmd": "speak", "voice": v_name, "rate": rate, "text": clean}
            )
        if not res.get("ok"):
            raise RuntimeError(f"Windows TTS 오류: {res.get('err')}")
        b64 = str(res.get("wav") or "")
        if not b64:
            return np.zeros(0, dtype=np.float32), 22050
        return _decode_wav_bytes(base64.b64decode(b64))

    def close(self) -> None:
        with self._lock:
            self._kill_proc()
