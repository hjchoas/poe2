from __future__ import annotations

import logging
import sys
from pathlib import Path

import platformdirs
import sys
import os
from pathlib import Path

def resource_path(relative_path: str) -> Path:
    """Get absolute path to resource, works for dev and for PyInstaller."""
    try:
        # PyInstaller creates a temp folder and stores path in _MEIPASS
        base_path = Path(sys._MEIPASS)  # type: ignore
    except Exception:
        base_path = Path(__file__).parent
    return base_path / relative_path
# --------------------------------------------------------------------------- #
# App identity
# --------------------------------------------------------------------------- #
APP_NAME = "poe2_evaluator"
APP_DISPLAY_NAME = "PoE 2 Smart Item Evaluator"
APP_VERSION = "1.0.1"
GITHUB_REPO = "hjchoas/poe2"
# --------------------------------------------------------------------------- #
# OS paths (platformdirs — never hardcode relative paths)
# --------------------------------------------------------------------------- #
DATA_DIR: Path = Path(platformdirs.user_data_dir(APP_NAME))
LOG_DIR: Path = Path(platformdirs.user_log_dir(APP_NAME))
DB_PATH: Path = DATA_DIR / "poe2_evaluator.sqlite3"
LOG_PATH: Path = LOG_DIR / "poe2_evaluator.log"


def ensure_dirs() -> None:
    """Create OS data/log directories if they don't exist yet."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    LOG_DIR.mkdir(parents=True, exist_ok=True)


# --------------------------------------------------------------------------- #
# Overlay geometry / lifetime
# --------------------------------------------------------------------------- #
AUTO_HIDE_SECONDS: int = 8
OVERLAY_OFFSET_PX: tuple[int, int] = (16, 16)

# --------------------------------------------------------------------------- #
# Global hotkeys (pynput syntax)
# --------------------------------------------------------------------------- #
HOTKEY_TOGGLE_PIN: str = "<ctrl>+<shift>+p"

# --------------------------------------------------------------------------- #
# Clipboard debounce & retry
# --------------------------------------------------------------------------- #
CLIPBOARD_DEBOUNCE_MS: int = 500
CLIPBOARD_RETRY_COUNT: int = 5
CLIPBOARD_RETRY_DELAY_MS: int = 30

# --------------------------------------------------------------------------- #
# Tier polarity & helpers
# --------------------------------------------------------------------------- #
#: When True, "Tier: 1" is the strongest tier (PoE current convention).
TIER_1_IS_BEST: bool = True

HIGH_TIER_CUTOFF: int = 2   # Tier ≤ 2  → High Tier
GOOD_TIER_CUTOFF: int = 3   # Tier ≤ 3  → Good Tier

#: Reference max tier used only when ``TIER_1_IS_BEST`` is flipped.
MAX_TIER_REFERENCE: int = 10


def is_high_tier(tier: int | None) -> bool:
    """Return True if ``tier`` counts as High Tier (T1–T2 in PoE)."""
    if tier is None:
        return False
    if TIER_1_IS_BEST:
        return tier <= HIGH_TIER_CUTOFF
    return tier >= (MAX_TIER_REFERENCE - HIGH_TIER_CUTOFF + 1)


def is_good_tier(tier: int | None) -> bool:
    """Return True if ``tier`` counts as Good Tier (T1–T3 in PoE)."""
    if tier is None:
        return False
    if TIER_1_IS_BEST:
        return tier <= GOOD_TIER_CUTOFF
    return tier >= (MAX_TIER_REFERENCE - GOOD_TIER_CUTOFF + 1)


# --------------------------------------------------------------------------- #
# Meta / trend engine
# --------------------------------------------------------------------------- #
#: None → MetaProvider factory falls back to ``MockMetaProvider``.
META_ENDPOINT_URL: str | None = "https://raw.githubusercontent.com/hjchoas/poe2/main/JsonEndpointMetaProvider.json"

META_POLL_INTERVAL_SECONDS: int = 30 * 60        # 30 minutes
TREND_LOOKBACK_HOURS: int = 6
TREND_GROWTH_THRESHOLD: float = 1.0              # 100 % relative growth
TREND_MIN_USAGE_PCT: float = 3.0

# --------------------------------------------------------------------------- #
# Evaluator thresholds
# --------------------------------------------------------------------------- #
META_BIS_COOCCURRENCE_THRESHOLD: float = 25.0
JACKPOT_MIN_ILVL: int = 82

# --------------------------------------------------------------------------- #
# Logging
# --------------------------------------------------------------------------- #
LOG_FORMAT = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
LOG_ROTATE_BYTES: int = 2_000_000
LOG_BACKUP_COUNT: int = 3


def setup_logging(level: int = logging.INFO) -> None:
    """Configure rotating file + console logging. Idempotent."""
    ensure_dirs()
    root = logging.getLogger()
    if root.handlers:
        return

    root.setLevel(level)
    fmt = logging.Formatter(LOG_FORMAT)

    from logging.handlers import RotatingFileHandler

    fh = RotatingFileHandler(
        LOG_PATH, maxBytes=LOG_ROTATE_BYTES, backupCount=LOG_BACKUP_COUNT,
        encoding="utf-8",
    )
    fh.setFormatter(fmt)
    fh.setLevel(level)

    ch = logging.StreamHandler(sys.stderr)
    ch.setFormatter(fmt)
    ch.setLevel(level)

    root.addHandler(fh)
    root.addHandler(ch)