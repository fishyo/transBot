import math
import os
import re
import shutil

from telegram import InlineKeyboardButton

from .common import DIR_PAGE_SIZE, MANAGE_PAGE_SIZE, logger, transmission


def filter_manage_torrents(torrents: list, filter_mode: str) -> list:
    """Filters torrent list according to manage category."""
    if filter_mode == "active":
        return [t for t in torrents if t.status in ["downloading", "seeding", "verifying", "checking"]]
    elif filter_mode == "paused":
        return [t for t in torrents if t.status in ["stopped", "paused"]]
    elif filter_mode == "complete":
        return [t for t in torrents if getattr(t, 'progress', 0.0) >= 100.0 or getattr(t, 'left_until_done', 1) == 0]
    return torrents


def get_manage_page_slice(total_items: int, current_page: int, page_size: int = MANAGE_PAGE_SIZE) -> tuple[int, int, int, int]:
    """Returns (clamped_page, total_pages, start_idx, end_idx) for manage pagination."""
    total_pages = max(1, math.ceil(total_items / page_size))
    page = max(0, min(current_page, total_pages - 1))
    start_idx = page * page_size
    end_idx = min(total_items, start_idx + page_size)
    return page, total_pages, start_idx, end_idx


def get_progress_bar(percent: float) -> str:
    """Generates a visual progress bar. 0.0 <= percent <= 100.0"""
    bar_length = 10
    # Clip percent to [0.0, 100.0] defensively to prevent formatting overflow
    percent = max(0.0, min(100.0, percent))
    filled_length = int(round(bar_length * percent / 100))
    bar = "█" * filled_length + "░" * (bar_length - filled_length)
    return bar


def format_size(bytes_size: int) -> str:
    """Formats bytes into human readable format."""
    if not bytes_size:
        return "0 B"
    size_name = ("B", "KB", "MB", "GB", "TB")
    i = int(math.floor(math.log(bytes_size, 1024)))
    p = math.pow(1024, i)
    s = round(bytes_size / p, 2)
    return f"{s} {size_name[i]}"


def format_speed(bytes_per_sec: int) -> str:
    """Formats speed in bytes/sec into human readable format."""
    if not bytes_per_sec:
        return "0 B/s"
    return f"{format_size(bytes_per_sec)}/s"


def format_eta(eta) -> str:
    """Formats ETA in seconds or timedelta into a friendly format."""
    if not eta:
        return "Unknown"

    if hasattr(eta, "total_seconds"):
        seconds = int(eta.total_seconds())
    elif isinstance(eta, (int, float)):
        seconds = int(eta)
    else:
        return str(eta)

    if seconds < 0:
        return "Unknown"
    if seconds > 86400 * 7:
        return "Inf"

    parts = []
    days, remain = divmod(seconds, 86400)
    if days > 0:
        parts.append(f"{days}d")
    hours, remain = divmod(remain, 3600)
    if hours > 0:
        parts.append(f"{hours}h")
    minutes, remain = divmod(remain, 60)
    if minutes > 0:
        parts.append(f"{minutes}m")
    seconds = remain
    if seconds > 0 or not parts:
        parts.append(f"{int(seconds)}s")

    return " ".join(parts)


def get_subdirs(parent_dir: str) -> list:
    """Lists subdirectories inside parent_dir, ignoring hidden ones."""
    try:
        if not os.path.exists(parent_dir):
            return []
        subdirs = []
        for name in os.listdir(parent_dir):
            full_path = os.path.join(parent_dir, name).replace("\\", "/")
            if os.path.isdir(full_path):
                # Ignore hidden folders and system folders like lost+found
                if not name.startswith('.') and name != "lost+found":
                    subdirs.append(full_path)
        return sorted(subdirs)
    except Exception as e:
        logger.error(f"Error listing subdirectories of {parent_dir}: {e}")
        return []


def extract_torrents_from_text(text: str) -> list:
    """Extracts all magnet links and HTTP/HTTPS URLs from text."""
    if not text:
        return []
    pattern = r'(?:magnet:\?[^\s<>"\'`]+|https?://[^\s<>"\'`]+)'
    matches = re.findall(pattern, text, re.IGNORECASE)

    results = []
    seen = set()
    for item in matches:
        item_clean = item.strip().rstrip('.,);:')
        if item_clean and item_clean not in seen:
            seen.add(item_clean)
            results.append(item_clean)
    return results


def get_directory_page_slice(total_items: int, current_page: int, page_size: int = DIR_PAGE_SIZE) -> tuple[int, int, int, int]:
    """
    Returns (clamped_page, total_pages, start_idx, end_idx) for directory pagination.
    """
    total_pages = max(1, math.ceil(total_items / page_size))
    page = max(0, min(current_page, total_pages - 1))
    start_idx = page * page_size
    end_idx = min(total_items, start_idx + page_size)
    return page, total_pages, start_idx, end_idx


def build_directory_pagination_row(current_page: int, total_pages: int) -> list:
    """
    Builds inline keyboard pagination buttons row.
    """
    if total_pages <= 1:
        return []

    page_nav = []
    if total_pages <= 3:
        if current_page > 0:
            page_nav.append(InlineKeyboardButton("◀️ Prev", callback_data=f"nav_page:{current_page - 1}"))
        page_nav.append(InlineKeyboardButton(f"📄 {current_page + 1}/{total_pages}", callback_data="nav_page_info"))
        if current_page < total_pages - 1:
            page_nav.append(InlineKeyboardButton("Next ▶️", callback_data=f"nav_page:{current_page + 1}"))
    else:
        if current_page > 0:
            page_nav.append(InlineKeyboardButton("⏮ 1", callback_data="nav_page:0"))
            page_nav.append(InlineKeyboardButton("◀️", callback_data=f"nav_page:{current_page - 1}"))
        page_nav.append(InlineKeyboardButton(f"📄 {current_page + 1}/{total_pages}", callback_data="nav_page_info"))
        if current_page < total_pages - 1:
            page_nav.append(InlineKeyboardButton("▶️", callback_data=f"nav_page:{current_page + 1}"))
            page_nav.append(InlineKeyboardButton(f"{total_pages} ⏭", callback_data=f"nav_page:{total_pages - 1}"))
    return page_nav


def validate_new_dir_path(current_path: str, folder_name: str) -> tuple[bool, str]:
    """
    Validates and constructs the new directory path.
    Prevents path traversal attacks and checks constraints.
    Returns (is_valid, resolved_path).
    """
    if not folder_name:
        return False, ""

    sanitized_name = re.sub(r'[\\/*?:"<>|]', "", folder_name)
    if not sanitized_name:
        return False, ""

    # Path traversal check: ensure current_path itself starts with /downloads
    current_path = os.path.normpath(current_path).replace("\\", "/")
    if not current_path.startswith("/downloads"):
        current_path = "/downloads"

    new_dir_path = os.path.normpath(os.path.join(current_path, sanitized_name)).replace("\\", "/")

    # Ensure the new path is strictly a subfolder of current_path and still starts with /downloads
    try:
        common_path = os.path.commonpath([current_path, new_dir_path]).replace("\\", "/")
    except ValueError:
        common_path = ""

    if common_path != current_path or new_dir_path == current_path or not new_dir_path.startswith("/downloads"):
        return False, ""

    return True, new_dir_path


def get_disk_space_info():
    """Reads OMV host /downloads directory disk usage and alt speed (turtle) status."""
    try:
        # Check alternative speeds status (Turtle Mode)
        client = transmission.get_client()
        session = client.get_session()
        turtle_status = "ON 🐢" if session.alt_speed_enabled else "OFF ⚡"

        # Read mounted downloads directory usage
        total, used, free = shutil.disk_usage("/downloads")
        total_gb = total / (1024 ** 3)
        free_gb = free / (1024 ** 3)
        used_gb = used / (1024 ** 3)
        percent = (used / total) * 100

        if total_gb >= 1000:
            disk_str = f"💾 <b>Disk Space:</b> {used_gb/1024:.2f} TB / {total_gb/1024:.2f} TB ({percent:.1f}% used, {free_gb/1024:.2f} TB free)"
        else:
            disk_str = f"💾 <b>Disk Space:</b> {used_gb:.1f} GB / {total_gb:.1f} GB ({percent:.1f}% used, {free_gb:.1f} GB free)"

        return f"{disk_str}\n🐢 <b>Turtle Mode:</b> {turtle_status}"
    except Exception as e:
        return f"⚠️ <b>Disk Space:</b> Error reading ({e})"
