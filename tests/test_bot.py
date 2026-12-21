import ast
from datetime import timedelta
from pathlib import Path

from bot.handlers import (
    DIR_PAGE_SIZE,
    build_directory_pagination_row,
    format_eta,
    format_size,
    format_speed,
    get_directory_page_slice,
    validate_new_dir_path,
)


def test_format_size():
    assert format_size(0) == "0 B"
    assert format_size(512) == "512.0 B"
    assert format_size(1024) == "1.0 KB"
    assert format_size(1048576) == "1.0 MB"
    assert format_size(1073741824) == "1.0 GB"
    assert format_size(1099511627776) == "1.0 TB"

def test_format_speed():
    assert format_speed(0) == "0 B/s"
    assert format_speed(1024) == "1.0 KB/s"
    assert format_speed(1572864) == "1.5 MB/s"

def test_format_eta():
    assert format_eta(None) == "Unknown"
    assert format_eta(-1) == "Unknown"
    assert format_eta(86400 * 8) == "Inf"
    assert format_eta(30) == "30s"
    assert format_eta(120) == "2m"
    assert format_eta(3665) == "1h 1m 5s"
    assert format_eta(90065) == "1d 1h 1m 5s"
    assert format_eta(timedelta(seconds=120)) == "2m"

def test_validate_new_dir_path():
    # Valid subdirectory creation
    valid, path = validate_new_dir_path("/downloads", "movies")
    assert valid is True
    assert path == "/downloads/movies"

    # Deep valid subdirectory
    valid, path = validate_new_dir_path("/downloads/movies/action", "scifi")
    assert valid is True
    assert path == "/downloads/movies/action/scifi"

    # Empty folder name
    valid, path = validate_new_dir_path("/downloads", "")
    assert valid is False

    # Path traversal with double dots
    valid, path = validate_new_dir_path("/downloads/movies", "..")
    assert valid is False

    # Path traversal going outside /downloads is prevented because slashes are stripped,
    # converting "../outside" to "..outside" which is a valid subdirectory name.
    valid, path = validate_new_dir_path("/downloads", "../outside")
    assert valid is True
    assert path == "/downloads/..outside"

    # Dot directory
    valid, path = validate_new_dir_path("/downloads/movies", ".")
    assert valid is False

    # Invalid characters are sanitized and then validated
    valid, path = validate_new_dir_path("/downloads/movies", "action/comedy")
    # Slash is stripped, name becomes "actioncomedy"
    assert valid is True
    assert path == "/downloads/movies/actioncomedy"

    # Unauthorized root path traversal (current_path outside /downloads defaults to /downloads)
    valid, path = validate_new_dir_path("/etc", "movies")
    assert valid is True
    assert path == "/downloads/movies"

class MockTorrent:
    def __init__(self, **kwargs):
        for k, v in kwargs.items():
            setattr(self, k, v)

def test_is_torrent_completed():
    from bot.poller import CompletionPoller
    poller = CompletionPoller()

    # Case 1: Magnet link downloading metadata (total_size=0, progress=0.0, left_until_done=0, metadata_percent_complete=0.0)
    t1 = MockTorrent(
        metadata_percent_complete=0.0,
        total_size=0,
        left_until_done=0,
        progress=0.0
    )
    assert poller.is_torrent_completed(t1) is False

    # Case 2: Torrent downloading files (metadata_percent_complete=1.0, total_size=1000, left_until_done=500, progress=50.0)
    t2 = MockTorrent(
        metadata_percent_complete=1.0,
        total_size=1000,
        left_until_done=500,
        progress=50.0
    )
    assert poller.is_torrent_completed(t2) is False

    # Case 3: Torrent completed (metadata_percent_complete=1.0, total_size=1000, left_until_done=0, progress=100.0)
    t3 = MockTorrent(
        metadata_percent_complete=1.0,
        total_size=1000,
        left_until_done=0,
        progress=100.0
    )
    assert poller.is_torrent_completed(t3) is True

    # Case 4: Normal torrent file (without metadata_percent_complete attribute) but completed
    t4 = MockTorrent(
        total_size=1000,
        left_until_done=0,
        progress=100.0
    )
    assert poller.is_torrent_completed(t4) is True

    # Case 5: Normal torrent file downloading (without metadata_percent_complete attribute, progress < 1.0)
    t5 = MockTorrent(
        total_size=1000,
        left_until_done=995,
        progress=0.5
    )
    assert poller.is_torrent_completed(t5) is False

    # Case 6: Normal torrent file downloading (progress > 1.0, e.g. 18.94%)
    t6 = MockTorrent(
        total_size=1000,
        left_until_done=810,
        progress=18.94
    )
    assert poller.is_torrent_completed(t6) is False


def test_email_notifier_disabled():
    import bot.config as config
    from bot.email_notifier import _send_email_sync
    config.ENABLE_EMAIL_NOTIFICATION = False
    assert _send_email_sync("Test.mkv", "/downloads", "1.0 GB") is False

def test_email_notifier_enabled_mock(monkeypatch):
    from unittest.mock import MagicMock

    import bot.config as config
    from bot.email_notifier import _send_email_sync

    config.ENABLE_EMAIL_NOTIFICATION = True
    config.SMTP_SERVER = "smtp.test.com"
    config.SMTP_PORT = 465
    config.SMTP_USER = "test@example.com"
    config.SMTP_PASSWORD = "secretpassword"
    config.SMTP_USE_SSL = True
    config.EMAIL_TO = ["recipient@example.com"]

    mock_smtp = MagicMock()
    monkeypatch.setattr("smtplib.SMTP_SSL", lambda host, port, timeout: mock_smtp)
    mock_smtp.__enter__.return_value = mock_smtp

    res = _send_email_sync("Silo.S03E04.mkv", "/downloads", "2.5 GB")
    assert res is True
    mock_smtp.login.assert_called_once_with("test@example.com", "secretpassword")
    assert mock_smtp.sendmail.called


def test_extract_torrents_from_text():
    from bot.handlers import extract_torrents_from_text

    # Case 1: Empty or invalid text
    assert extract_torrents_from_text("") == []
    assert extract_torrents_from_text("Hello world, this is a test.") == []

    # Case 2: Single magnet link
    mag1 = "magnet:?xt=urn:btih:1111111111111111111111111111111111111111&dn=Movie1"
    assert extract_torrents_from_text(mag1) == [mag1]

    # Case 3: Multiple magnet links separated by newlines
    mag2 = "magnet:?xt=urn:btih:2222222222222222222222222222222222222222&dn=Movie2"
    mag3 = "magnet:?xt=urn:btih:3333333333333333333333333333333333333333&dn=Movie3"
    text_multi = f"{mag1}\n{mag2}\n{mag3}"
    assert extract_torrents_from_text(text_multi) == [mag1, mag2, mag3]

    # Case 4: Multiple magnet links embedded in conversational text with trailing punctuation
    text_convo = f"Hey! Download these:\n1. {mag1}.\n2. {mag2},\n3. {mag3})"
    assert extract_torrents_from_text(text_convo) == [mag1, mag2, mag3]

    # Case 5: HTTP/HTTPS torrent links
    url1 = "https://example.com/test1.torrent"
    url2 = "http://example.com/test2.torrent"
    assert extract_torrents_from_text(f"{url1} and {url2}") == [url1, url2]

    # Case 6: Duplicate links in same message
    assert extract_torrents_from_text(f"{mag1}\n{mag1}\n{mag2}") == [mag1, mag2]


def test_storage_recent_dirs(tmp_path):
    from bot.storage import Storage

    test_json = str(tmp_path / "test_storage.json")
    st = Storage(filepath=test_json)

    # Initial state
    assert st.get_recent_dirs() == []

    # Add directories
    st.add_recent_dir("/downloads/movies")
    st.add_recent_dir("/downloads/anime")
    st.add_recent_dir("/downloads/tv")
    assert st.get_recent_dirs() == ["/downloads/tv", "/downloads/anime", "/downloads/movies"]

    # Remove single directory
    st.remove_recent_dir("/downloads/anime")
    assert st.get_recent_dirs() == ["/downloads/tv", "/downloads/movies"]

    # Clear all recent directories
    st.clear_recent_dirs()
    assert st.get_recent_dirs() == []

    # Reload from disk to verify persistence
    st_reloaded = Storage(filepath=test_json)
    assert st_reloaded.get_recent_dirs() == []


def test_directory_page_slice():
    # 0 items
    page, total, start, end = get_directory_page_slice(0, 0, DIR_PAGE_SIZE)
    assert (page, total, start, end) == (0, 1, 0, 0)

    # 5 items (less than 1 page)
    page, total, start, end = get_directory_page_slice(5, 0, 10)
    assert (page, total, start, end) == (0, 1, 0, 5)

    # Exact 10 items (exactly 1 page)
    page, total, start, end = get_directory_page_slice(10, 0, 10)
    assert (page, total, start, end) == (0, 1, 0, 10)

    # 15 items: page 0 and page 1
    page, total, start, end = get_directory_page_slice(15, 0, 10)
    assert (page, total, start, end) == (0, 2, 0, 10)

    page, total, start, end = get_directory_page_slice(15, 1, 10)
    assert (page, total, start, end) == (1, 2, 10, 15)

    # Clamping out-of-bounds page numbers
    page, total, start, end = get_directory_page_slice(15, 5, 10)
    assert (page, total, start, end) == (1, 2, 10, 15)

    page, total, start, end = get_directory_page_slice(15, -2, 10)
    assert (page, total, start, end) == (0, 2, 0, 10)

    # 35 items (4 pages)
    page, total, start, end = get_directory_page_slice(35, 2, 10)
    assert (page, total, start, end) == (2, 4, 20, 30)

    page, total, start, end = get_directory_page_slice(35, 3, 10)
    assert (page, total, start, end) == (3, 4, 30, 35)


def test_build_directory_pagination_row():
    # Single page: no pagination row needed
    assert build_directory_pagination_row(0, 1) == []

    # 2 pages: first page
    row_2_0 = build_directory_pagination_row(0, 2)
    assert len(row_2_0) == 2
    assert row_2_0[0].callback_data == "nav_page_info"
    assert row_2_0[1].callback_data == "nav_page:1"

    # 2 pages: second page
    row_2_1 = build_directory_pagination_row(1, 2)
    assert len(row_2_1) == 2
    assert row_2_1[0].callback_data == "nav_page:0"
    assert row_2_1[1].callback_data == "nav_page_info"

    # 3 pages: middle page
    row_3_1 = build_directory_pagination_row(1, 3)
    assert len(row_3_1) == 3
    assert row_3_1[0].callback_data == "nav_page:0"
    assert row_3_1[1].callback_data == "nav_page_info"
    assert row_3_1[2].callback_data == "nav_page:2"

    # 5 pages: first page (includes fast-forward last page button)
    row_5_0 = build_directory_pagination_row(0, 5)
    assert len(row_5_0) == 3
    assert row_5_0[0].callback_data == "nav_page_info"
    assert row_5_0[1].callback_data == "nav_page:1"
    assert row_5_0[2].callback_data == "nav_page:4"

    # 5 pages: middle page (includes first, prev, info, next, last)
    row_5_2 = build_directory_pagination_row(2, 5)
    assert len(row_5_2) == 5
    assert row_5_2[0].callback_data == "nav_page:0"
    assert row_5_2[1].callback_data == "nav_page:1"
    assert row_5_2[2].callback_data == "nav_page_info"
    assert row_5_2[3].callback_data == "nav_page:3"
    assert row_5_2[4].callback_data == "nav_page:4"

    # 5 pages: last page
    row_5_4 = build_directory_pagination_row(4, 5)
    assert len(row_5_4) == 3
    assert row_5_4[0].callback_data == "nav_page:0"
    assert row_5_4[1].callback_data == "nav_page:3"
    assert row_5_4[2].callback_data == "nav_page_info"


def test_filter_manage_torrents():
    from bot.handlers import filter_manage_torrents
    t1 = MockTorrent(status="downloading", progress=50.0, left_until_done=500)
    t2 = MockTorrent(status="stopped", progress=20.0, left_until_done=800)
    t3 = MockTorrent(status="seeding", progress=100.0, left_until_done=0)
    t4 = MockTorrent(status="paused", progress=100.0, left_until_done=0)

    torrents = [t1, t2, t3, t4]

    assert filter_manage_torrents(torrents, "all") == [t1, t2, t3, t4]
    assert filter_manage_torrents(torrents, "active") == [t1, t3]
    assert filter_manage_torrents(torrents, "paused") == [t2, t4]
    assert filter_manage_torrents(torrents, "complete") == [t3, t4]


def test_get_manage_page_slice():
    from bot.handlers import get_manage_page_slice
    # 0 items
    assert get_manage_page_slice(0, 0, 8) == (0, 1, 0, 0)
    # 8 items
    assert get_manage_page_slice(8, 0, 8) == (0, 1, 0, 8)
    # 9 items (2 pages)
    assert get_manage_page_slice(9, 0, 8) == (0, 2, 0, 8)
    assert get_manage_page_slice(9, 1, 8) == (1, 2, 8, 9)
    # Clamp out of bound
    assert get_manage_page_slice(9, 5, 8) == (1, 2, 8, 9)
    assert get_manage_page_slice(9, -1, 8) == (0, 2, 0, 8)


def test_check_user_strict_security():
    import asyncio
    from unittest.mock import AsyncMock, MagicMock

    import bot.config as config
    from bot.handlers import check_user

    async def _async_test():
        called = False

        @check_user
        async def sample_handler(update, context):
            nonlocal called
            called = True
            return "success"

        mock_update = MagicMock()
        mock_update.effective_user.id = 12345
        mock_update.message = AsyncMock()
        mock_update.callback_query = None
        mock_context = MagicMock()

        # Case 1: Empty ALLOWED_USER_IDS -> Must strictly deny access!
        config.ALLOWED_USER_IDS = []
        called = False
        res = await sample_handler(mock_update, mock_context)
        assert called is False
        assert res is None
        mock_update.message.reply_text.assert_called_with("⛔️ You are not authorized to use this bot.")

        # Case 2: User not in allowed list -> Deny access
        config.ALLOWED_USER_IDS = [99999]
        called = False
        res = await sample_handler(mock_update, mock_context)
        assert called is False
        assert res is None

        # Case 3: User in allowed list -> Allow access
        config.ALLOWED_USER_IDS = [12345, 99999]
        called = False
        res = await sample_handler(mock_update, mock_context)
        assert called is True
        assert res == "success"

    asyncio.run(_async_test())


def test_pack_buttons_and_recent_label():
    from telegram import InlineKeyboardButton

    from bot.handlers import format_recent_dir_label, pack_buttons

    buttons = [
        InlineKeyboardButton("📁 complete", callback_data="nav_sub:0"),
        InlineKeyboardButton("📁 immich-library", callback_data="nav_sub:1"),
        InlineKeyboardButton("📁 very-long-directory-name-exceeding-threshold", callback_data="nav_sub:2"),
        InlineKeyboardButton("📁 movie", callback_data="nav_sub:3"),
        InlineKeyboardButton("📁 tv", callback_data="nav_sub:4"),
    ]
    rows = pack_buttons(buttons, max_cols=2, solo_threshold=22)
    assert len(rows) == 3
    assert [b.callback_data for b in rows[0]] == ["nav_sub:0", "nav_sub:1"]
    assert [b.callback_data for b in rows[1]] == ["nav_sub:2"]
    assert [b.callback_data for b in rows[2]] == ["nav_sub:3", "nav_sub:4"]

    assert format_recent_dir_label("/downloads") == "/downloads"
    assert format_recent_dir_label("/downloads/tv/silo") == "tv/silo"
    assert format_recent_dir_label("/downloads/very/deep/nested/folder_name_here", max_len=20) == "…/folder_name_here"


def test_build_directory_browser_keyboard_compact_and_expanded():
    from bot.handlers import build_directory_browser_keyboard

    subdirs = [
        "/downloads/complete",
        "/downloads/immich-library",
        "/downloads/incomplete",
        "/downloads/movie",
        "/downloads/tv",
    ]
    recent = [
        "/downloads/movie",
        "/downloads/tv/12 12 12",
        "/downloads/tv/tantara",
        "/downloads/tv/lucky",
        "/downloads/tv/silo",
    ]

    # Default collapsed recent: 14 rows -> 6 rows
    rows_collapsed = build_directory_browser_keyboard(
        current_path="/downloads",
        subdirs=subdirs,
        start_idx=0,
        end_idx=5,
        current_page=0,
        total_pages=1,
        has_pending=True,
        pending_count=9,
        recent_dirs=recent,
        show_recent=False,
    )
    assert len(rows_collapsed) == 6
    assert [b.callback_data for b in rows_collapsed[0]] == ["nav_sub:0", "nav_sub:1"]
    assert [b.callback_data for b in rows_collapsed[1]] == ["nav_sub:2", "nav_sub:3"]
    assert [b.callback_data for b in rows_collapsed[2]] == ["nav_sub:4"]
    assert [b.callback_data for b in rows_collapsed[3]] == ["nav_confirm", "nav_create_dir"]
    assert rows_collapsed[3][0].text == "✅ Download (9) to Here"
    assert [b.callback_data for b in rows_collapsed[4]] == ["nav_toggle_recent", "clear_recent"]
    assert [b.callback_data for b in rows_collapsed[5]] == ["dir_cancel"]

    # Expanded recent + pagination + non-root Back button
    rows_expanded = build_directory_browser_keyboard(
        current_path="/downloads/tv",
        subdirs=subdirs,
        start_idx=0,
        end_idx=5,
        current_page=1,
        total_pages=3,
        has_pending=False,
        pending_count=0,
        recent_dirs=recent,
        show_recent=True,
    )
    flat_callbacks = [btn.callback_data for row in rows_expanded for btn in row]
    assert "nav_page:0" in flat_callbacks
    assert "nav_page:2" in flat_callbacks
    assert "nav_recent:0" in flat_callbacks
    assert "nav_recent:4" in flat_callbacks
    assert "nav_parent" in flat_callbacks
    assert "dir_cancel" in flat_callbacks
    assert len(rows_expanded) == 10  # 3 subdirs + 1 page + 1 action + 1 toggle/clear + 3 recent + 1 back/cancel


def test_toggle_and_clear_recent_callbacks():
    import asyncio
    from unittest.mock import AsyncMock, MagicMock, patch

    import bot.config as config
    from bot.handlers import WAITING_FOR_DIR, handle_callback_query

    async def _async_test():
        config.ALLOWED_USER_IDS = [12345]
        mock_update = MagicMock()
        mock_update.effective_user.id = 12345
        query = AsyncMock()
        mock_update.callback_query = query
        mock_context = MagicMock()
        mock_context.user_data = {"current_browse_path": "/downloads", "browse_show_recent": False}

        with patch("bot.handlers.callbacks.show_directory_browser", new_callable=AsyncMock) as mock_show:
            query.data = "nav_toggle_recent"
            state = await handle_callback_query(mock_update, mock_context)
            assert state == WAITING_FOR_DIR
            assert mock_context.user_data["browse_show_recent"] is True
            mock_show.assert_awaited_once()

            query.data = "clear_recent"
            with patch("bot.handlers.callbacks.storage.clear_recent_dirs") as mock_clear:
                state2 = await handle_callback_query(mock_update, mock_context)
                assert state2 == WAITING_FOR_DIR
                mock_clear.assert_called_once()
                assert "browse_show_recent" not in mock_context.user_data

    asyncio.run(_async_test())


def test_path_traversal_prefix_and_parent_escape_blocked():
    import asyncio
    from unittest.mock import AsyncMock, MagicMock, patch

    import bot.config as config
    from bot.handlers import WAITING_FOR_DIR, format_recent_dir_label, handle_callback_query

    assert validate_new_dir_path("/downloads_other", "movies") == (True, "/downloads/movies")
    assert validate_new_dir_path("/downloads/../etc", "movies") == (True, "/downloads/movies")
    assert format_recent_dir_label("/downloads/../etc") == "/downloads/../etc"

    async def _async_test():
        config.ALLOWED_USER_IDS = [12345]
        mock_update = MagicMock()
        mock_update.effective_user.id = 12345
        query = AsyncMock()
        query.data = "nav_parent"
        mock_update.callback_query = query
        mock_context = MagicMock()

        with patch("bot.handlers.callbacks.show_directory_browser", new_callable=AsyncMock):
            for bad_path in ("/downloads_other/sub", "/downloads/../etc", "/etc/my_downloads/sub"):
                mock_context.user_data = {"current_browse_path": bad_path, "browse_page": 2}
                state = await handle_callback_query(mock_update, mock_context)
                assert state == WAITING_FOR_DIR
                assert mock_context.user_data["current_browse_path"] == "/downloads"

            mock_context.user_data = {"current_browse_path": "/downloads/tv/silo", "browse_page": 1}
            state = await handle_callback_query(mock_update, mock_context)
            assert state == WAITING_FOR_DIR
            assert mock_context.user_data["current_browse_path"] == "/downloads/tv"

            mock_context.user_data = {"current_browse_path": "/downloads", "browse_page": 1}
            state = await handle_callback_query(mock_update, mock_context)
            assert state == WAITING_FOR_DIR
            assert mock_context.user_data["current_browse_path"] == "/downloads"

    asyncio.run(_async_test())


def test_no_hardcoded_downloads_literal_in_handlers():
    repo_root = Path(__file__).resolve().parent.parent
    handlers_dir = repo_root / "bot" / "handlers"
    violations = []

    for py_file in sorted(handlers_dir.rglob("*.py")):
        source = py_file.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and "/downloads" in node.value.lower():
                rel = py_file.relative_to(repo_root).as_posix()
                violations.append(f"{rel}:{node.lineno}: {node.value!r}")

    assert not violations, (
        "Hardcoded '/downloads' literal found in bot/handlers/; "
        "use bot.config.DOWNLOAD_ROOT and bot.config.resolve_under_download_root instead:\n"
        + "\n".join(violations)
    )


def test_resolve_under_download_root(tmp_path, monkeypatch):
    import bot.config as config
    from bot.handlers import build_directory_browser_keyboard, format_recent_dir_label

    assert config.resolve_under_download_root("/downloads") == Path("/downloads").resolve()
    assert config.resolve_under_download_root("/downloads/") == Path("/downloads").resolve()
    assert config.resolve_under_download_root("/downloads/tv/silo") == Path("/downloads/tv/silo").resolve()
    assert config.resolve_under_download_root("/downloads/tv/..") == Path("/downloads").resolve()

    for rejected in (
        "/downloads_other",
        "/downloads_other/movies",
        "/downloads/../etc",
        "/downloads/tv/../../etc",
        "/etc",
        "/",
        "",
        None,
        "downloads/tv",
        "/downloads/\x00bad",
    ):
        assert config.resolve_under_download_root(rejected) is None, rejected

    custom_root = tmp_path / "dl"
    sibling_prefix = tmp_path / "dl_other"
    outside = tmp_path / "outside"
    custom_root.mkdir()
    sibling_prefix.mkdir()
    outside.mkdir()
    symlink_escape = custom_root / "escape"
    symlink_escape.symlink_to(outside)

    monkeypatch.setattr(config, "DOWNLOAD_ROOT", custom_root)

    assert config.resolve_under_download_root(custom_root) == custom_root.resolve()
    assert config.resolve_under_download_root(custom_root / "movies") == (custom_root / "movies").resolve()
    assert config.resolve_under_download_root(sibling_prefix) is None
    assert config.resolve_under_download_root(custom_root / ".." / "etc") is None
    assert config.resolve_under_download_root(symlink_escape) is None

    assert validate_new_dir_path(str(custom_root), "movies") == (True, (custom_root / "movies").resolve().as_posix())
    assert validate_new_dir_path(str(sibling_prefix), "movies") == (True, (custom_root / "movies").resolve().as_posix())
    assert validate_new_dir_path(str(custom_root), "escape") == (False, "")

    assert format_recent_dir_label(str(custom_root)) == f"…/{custom_root.name}"
    assert format_recent_dir_label(str(custom_root), max_len=len(custom_root.resolve().as_posix())) == custom_root.resolve().as_posix()
    assert format_recent_dir_label(str(custom_root / "tv" / "silo")) == "tv/silo"

    root_kb = build_directory_browser_keyboard(
        current_path=str(custom_root),
        subdirs=[],
        start_idx=0,
        end_idx=0,
        current_page=0,
        total_pages=1,
        has_pending=False,
        pending_count=0,
        recent_dirs=[],
    )
    assert "nav_parent" not in [b.callback_data for row in root_kb for b in row]

    child_kb = build_directory_browser_keyboard(
        current_path=str(custom_root / "tv"),
        subdirs=[],
        start_idx=0,
        end_idx=0,
        current_page=0,
        total_pages=1,
        has_pending=False,
        pending_count=0,
        recent_dirs=[],
    )
    assert "nav_parent" in [b.callback_data for row in child_kb for b in row]





