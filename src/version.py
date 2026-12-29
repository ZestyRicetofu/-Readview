"""Central version and release feed metadata for ReadView."""

from __future__ import annotations

import os

APP_NAME = "书问 Readview"
APP_VERSION = "0.4.0"
DEFAULT_UPDATE_FEED_URL = (
    os.environ.get("READVIEW_UPDATE_URL")
    or "https://api.github.com/repos/ZestyRicetofu/-Readview/releases/latest"
).strip()
