from __future__ import annotations

from datetime import datetime
import logging
import sys
import tkinter as tk
from pathlib import Path

_APP_DIR = Path(__file__).resolve().parent
_DATA_DIR = (
    Path(sys.executable).resolve().parent
    if getattr(sys, "frozen", False)
    else _APP_DIR
)
if str(_APP_DIR) not in sys.path:
    sys.path.insert(0, str(_APP_DIR))


def _setup_logging() -> Path:
    log_dir = _DATA_DIR / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / f"app_{datetime.now():%Y%m%d}.log"
    fmt = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
    handlers: list[logging.Handler] = [
        logging.FileHandler(log_file, encoding="utf-8"),
    ]
    if sys.stderr is not None:
        handlers.append(logging.StreamHandler(sys.stderr))
    logging.basicConfig(level=logging.INFO, format=fmt, handlers=handlers)
    return log_file


def _selftest() -> int:
    import edge_tts  # noqa: F401
    import faster_whisper  # noqa: F401
    import pyttsx3  # noqa: F401

    from core.subtitle_io import parse_subtitle_text
    from i18n.loader import I18n
    from ui.main_window import MainWindow

    if not I18n().t("app_title"):
        raise RuntimeError("i18n load failed")
    doc = parse_subtitle_text("1\n00:00:00,000 --> 00:00:01,000\n테스트\n", "subtitle.srt")
    if len(doc.entries) != 1:
        raise RuntimeError("SRT parse failed")

    from tkinter import messagebox

    root = tk.Tk()
    orig_warn = messagebox.showwarning
    messagebox.showwarning = lambda *_a, **_kw: "ok"
    try:
        root.withdraw()
        MainWindow(root)
        root.update_idletasks()
    finally:
        messagebox.showwarning = orig_warn
        root.destroy()
    print("SELFTEST OK")
    return 0


def main() -> None:
    log_file = _setup_logging()
    log = logging.getLogger("SubtitleEditing")
    if "--selftest" in sys.argv:
        log.info("자가진단 시작")
        try:
            sys.exit(_selftest())
        except Exception:
            log.exception("자가진단 실패")
            sys.exit(1)
    log.info("앱 시작 (로그: %s)", log_file)
    try:
        from ui.main_window import MainWindow

        root = tk.Tk()
        MainWindow(root)
        root.mainloop()
    except Exception:
        log.exception("예기치 않은 오류로 종료되었습니다.")
        raise


if __name__ == "__main__":
    main()
