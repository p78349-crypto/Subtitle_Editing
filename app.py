from __future__ import annotations

from datetime import datetime
import logging
import sys
import tkinter as tk
from pathlib import Path

_APP_DIR = Path(__file__).resolve().parent
if str(_APP_DIR) not in sys.path:
    sys.path.insert(0, str(_APP_DIR))

from ui.main_window import MainWindow


def _setup_logging() -> Path:
    log_dir = _APP_DIR / "logs"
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


def main() -> None:
    log_file = _setup_logging()
    log = logging.getLogger("SubtitleEditing")
    log.info("앱 시작 (로그: %s)", log_file)
    try:
        root = tk.Tk()
        MainWindow(root)
        root.mainloop()
    except Exception:
        log.exception("예기치 않은 오류로 종료되었습니다.")
        raise


if __name__ == "__main__":
    main()
