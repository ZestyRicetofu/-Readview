"""Central version and release feed metadata for WeReview."""

from __future__ import annotations

import os

APP_NAME = "书问 Readview"
APP_VERSION = "0.2.0"
DEFAULT_UPDATE_FEED_URL = (
    os.environ.get("WEREVIEW_UPDATE_URL")
    or "https://api.github.com/repos/nevergonna-github/-Readview/releases/latest"
).strip()
