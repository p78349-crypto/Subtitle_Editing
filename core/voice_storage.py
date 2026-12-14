from __future__ import annotations

import os
from pathlib import Path


_LOCAL_APP_DATA = Path(
    os.environ.get("LOCALAPPDATA")
    or Path.home() / "AppData" / "Local"
)
_APP_DATA_DIR = _LOCAL_APP_DATA / "Subtitle Editing"

VOICE_PROFILE_DIR = _APP_DATA_DIR / "voices"
OPENVOICE_CHECKPOINT_DIR = (
    _APP_DATA_DIR / "models" / "OpenVoiceV2" / "checkpoints_v2"
)
WHISPER_MODEL_ROOT = _APP_DATA_DIR / "models"
OPENVOICE_DOWNLOAD_URL = (
    "https://myshell-public-repo-hosting.s3.amazonaws.com/"
    "openvoice/checkpoints_v2_0417.zip"
)
