import os
from pathlib import Path

from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
if not TELEGRAM_TOKEN:
    raise ValueError("TELEGRAM_TOKEN is not set in environment variables.")

# Allowed Telegram user IDs for security
allowed_users_str = os.getenv("ALLOWED_USER_IDS", "")
ALLOWED_USER_IDS = []
if allowed_users_str.strip():
    try:
        ALLOWED_USER_IDS = [int(uid.strip()) for uid in allowed_users_str.split(",") if uid.strip()]
    except ValueError:
        raise ValueError("ALLOWED_USER_IDS must be a comma-separated list of integers.")

# Transmission Config
TRANSMISSION_HOST = os.getenv("TRANSMISSION_HOST", "127.0.0.1")
try:
    TRANSMISSION_PORT = int(os.getenv("TRANSMISSION_PORT", "9091"))
except ValueError:
    TRANSMISSION_PORT = 9091

TRANSMISSION_USER = os.getenv("TRANSMISSION_USER", "") or None
TRANSMISSION_PASSWORD = os.getenv("TRANSMISSION_PASSWORD", "") or None
TRANSMISSION_PATH = os.getenv("TRANSMISSION_PATH", "/transmission/rpc")

DEFAULT_DOWNLOAD_DIR = os.getenv("DEFAULT_DOWNLOAD_DIR", "").strip() or None
DOWNLOAD_ROOT = Path(DEFAULT_DOWNLOAD_DIR or "/downloads").resolve()


def resolve_under_download_root(
    path: str | os.PathLike[str] | None,
    *,
    root: Path | None = None,
) -> Path | None:
    """Resolve path and verify it stays within DOWNLOAD_ROOT; return None otherwise."""
    if path is None:
        return None
    raw = os.fspath(path)
    if isinstance(raw, bytes):
        raw = raw.decode()
    normalized = raw.strip().replace("\\", "/")
    if not normalized:
        return None
    base = (root if root is not None else DOWNLOAD_ROOT).resolve()
    candidate_path = Path(normalized)
    if not candidate_path.is_absolute():
        return None
    try:
        resolved = candidate_path.resolve()
    except (OSError, ValueError):
        return None
    if not resolved.is_relative_to(base):
        return None
    return resolved
try:
    POLL_INTERVAL = int(os.getenv("POLL_INTERVAL", "10"))
except ValueError:
    POLL_INTERVAL = 10

# Email Notification Config (Optional)
ENABLE_EMAIL_NOTIFICATION = os.getenv("ENABLE_EMAIL_NOTIFICATION", "false").strip().lower() in ("true", "1", "yes")
SMTP_SERVER = os.getenv("SMTP_SERVER", "")
try:
    SMTP_PORT = int(os.getenv("SMTP_PORT", "465"))
except ValueError:
    SMTP_PORT = 465
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
SMTP_USE_SSL = os.getenv("SMTP_USE_SSL", "true").strip().lower() in ("true", "1", "yes")

email_to_str = os.getenv("EMAIL_TO", "")
EMAIL_TO = [e.strip() for e in email_to_str.split(",") if e.strip()] if email_to_str else []

# Custom terminal prompt host header (e.g. root@omv, nas@synology)
TERMINAL_PROMPT_HOST = os.getenv("TERMINAL_PROMPT_HOST", "root@omv").strip()


