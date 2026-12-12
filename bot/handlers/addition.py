import html
import os
import re

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    ConversationHandler,
    MessageHandler,
    filters,
)

from .common import (
    DIR_PAGE_SIZE,
    WAITING_FOR_DIR,
    WAITING_FOR_NEW_DIR_NAME,
    WAITING_FOR_RENAME,
    check_user,
    logger,
    storage,
    transmission,
)
from .formatting import (
    build_directory_pagination_row,
    extract_torrents_from_text,
    get_directory_page_slice,
    get_subdirs,
    validate_new_dir_path,
)
from .manage import handle_rename_input


async def show_directory_browser(update: Update, context: ContextTypes.DEFAULT_TYPE, query=None):
    """Renders the directory browser inline keyboard with pagination."""
    current_path = context.user_data.get("current_browse_path", "/downloads")

    # Get subdirectories
    subdirs = get_subdirs(current_path)
    # Store subdirs in context for lookup
    context.user_data["browse_subdirs"] = subdirs

    raw_page = context.user_data.get("browse_page", 0)
    current_page, total_pages, start_idx, end_idx = get_directory_page_slice(len(subdirs), raw_page, DIR_PAGE_SIZE)
    context.user_data["browse_page"] = current_page

    pending_torrents = context.user_data.get("pending_torrents", [])
    if not pending_torrents and "pending_torrent" in context.user_data:
        pending_torrents = [context.user_data["pending_torrent"]]

    has_pending = len(pending_torrents) > 0
    pending_count = len(pending_torrents)

    # Header text
    escaped_path = html.escape(current_path)
    msg_lines = [
        "📂 <b>Directory Browser</b>\n",
        f"📍 <b>Current Path:</b> <code>{escaped_path}</code>"
    ]
    if has_pending:
        msg_lines.append(f"🔗 <b>Pending Downloads:</b> <code>{pending_count}</code> item(s)")

    if total_pages > 1:
        msg_lines.append(f"📁 <b>Folders:</b> <code>{len(subdirs)}</code> (Page {current_page + 1}/{total_pages})")
    elif subdirs:
        msg_lines.append(f"📁 <b>Folders:</b> <code>{len(subdirs)}</code>")
    else:
        msg_lines.append("📁 <i>No subdirectories in this folder.</i>")

    msg_lines.append("\nSelect a folder below to navigate inside it, or choose one of the options:")
    msg = "\n".join(msg_lines)

    keyboard = []

    # List subdirectories for current page
    for idx in range(start_idx, end_idx):
        path = subdirs[idx]
        name = os.path.basename(path)
        keyboard.append([InlineKeyboardButton(f"📁 {name}", callback_data=f"nav_sub:{idx}")])

    # Pagination controls
    pagination_row = build_directory_pagination_row(current_page, total_pages)
    if pagination_row:
        keyboard.append(pagination_row)

    # Confirmation and creation buttons
    confirm_text = f"✅ Download ({pending_count}) to Here" if (has_pending and pending_count > 1) else ("✅ Select for Download" if has_pending else "📌 Set as Default Path")
    keyboard.append([
        InlineKeyboardButton(confirm_text, callback_data="nav_confirm")
    ])
    keyboard.append([
        InlineKeyboardButton("🆕 Create Folder Here", callback_data="nav_create_dir")
    ])

    # Recent Directories section
    recent_dirs = storage.get_recent_dirs()
    if recent_dirs:
        for idx, rdir in enumerate(recent_dirs[:5]):
            rdir_display = rdir if len(rdir) <= 30 else f".../{os.path.basename(rdir)}"
            keyboard.append([InlineKeyboardButton(f"🕒 {rdir_display}", callback_data=f"nav_recent:{idx}")])
        keyboard.append([InlineKeyboardButton("🗑 Clear Recent History", callback_data="clear_recent")])

    # Navigation buttons (Back / Cancel)
    nav_row = []
    if current_path.strip("/").lower() != "downloads":
        nav_row.append(InlineKeyboardButton("↩️ Back", callback_data="nav_parent"))
    nav_row.append(InlineKeyboardButton("❌ Cancel", callback_data="dir_cancel"))
    keyboard.append(nav_row)

    reply_markup = InlineKeyboardMarkup(keyboard)

    if query:
        try:
            await query.edit_message_text(msg, parse_mode="HTML", reply_markup=reply_markup)
        except Exception as e:
            if "Message is not modified" not in str(e):
                logger.error(f"Error updating directory browser: {e}")
    else:
        await update.message.reply_text(msg, parse_mode="HTML", reply_markup=reply_markup)


@check_user
async def handle_torrent_input(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Invoked when user sends a text message that could contain magnet link(s)/URL(s) or uploads a document.
    """
    torrents = []
    file_name = ""

    if update.message.document:
        doc = update.message.document
        if doc.file_name.endswith(".torrent") or doc.mime_type == "application/x-bittorrent":
            file_name = doc.file_name
            telegram_file = await doc.get_file()
            torrent_bytes = await telegram_file.download_as_bytearray()
            torrents.append(bytes(torrent_bytes))
        else:
            await update.message.reply_text("❌ Provided file is not a torrent file.")
            return ConversationHandler.END
    elif update.message.text:
        text = update.message.text.strip()
        torrents = extract_torrents_from_text(text)
        if not torrents:
            await update.message.reply_text(
                "❌ Please send valid magnet link(s), HTTP/HTTPS torrent URL(s), or upload a `.torrent` file."
            )
            return ConversationHandler.END

    if not torrents:
        return ConversationHandler.END

    # Store the input in user data
    context.user_data["pending_torrents"] = torrents
    context.user_data["pending_filename"] = file_name

    # Initialize the browse path to /downloads and page to 0
    context.user_data["current_browse_path"] = "/downloads"
    context.user_data["browse_page"] = 0

    # Start directory browsing
    await show_directory_browser(update, context)
    return WAITING_FOR_DIR


async def process_torrent_addition(update: Update, context: ContextTypes.DEFAULT_TYPE, download_dir: str):
    """Helper function to add torrent(s) to Transmission and reply."""
    pending_torrents = context.user_data.get("pending_torrents", [])
    if not pending_torrents and "pending_torrent" in context.user_data:
        pending_torrents = [context.user_data["pending_torrent"]]

    if not pending_torrents:
        await update.effective_message.reply_text("❌ No pending torrent found. Please try again.")
        return

    success_items = []
    failed_items = []

    for idx, item in enumerate(pending_torrents, start=1):
        try:
            torrent = transmission.add_torrent(item, download_dir=download_dir)
            success_items.append((idx, torrent))
        except Exception as e:
            logger.error(f"Error adding torrent item {idx}: {e}")
            failed_items.append((idx, str(e)))

    # Save directory to recent directories if at least one download succeeded or directory was specified
    if download_dir and (success_items or not failed_items):
        storage.add_recent_dir(download_dir)

    # Clear pending state
    context.user_data.pop("pending_torrents", None)
    context.user_data.pop("pending_torrent", None)
    context.user_data.pop("pending_filename", None)
    context.user_data.pop("current_browse_path", None)
    context.user_data.pop("browse_page", None)
    context.user_data.pop("browse_subdirs", None)

    escaped_dir = html.escape(download_dir)

    if len(pending_torrents) == 1:
        if success_items:
            _, torrent = success_items[0]
            escaped_name = html.escape(torrent.name)
            msg = (
                f"✅ <b>Torrent Added Successfully!</b>\n\n"
                f"📛 <b>Name:</b> {escaped_name}\n"
                f"📂 <b>Directory:</b> <code>{escaped_dir}</code>\n"
                f"🆔 <b>ID:</b> <code>{torrent.id}</code>"
            )
        else:
            _, err_msg = failed_items[0]
            msg = f"❌ Error adding torrent: {html.escape(err_msg)}"
    else:
        if len(success_items) == len(pending_torrents):
            msg_lines = [
                f"✅ <b>All {len(success_items)} Torrents Added Successfully!</b>\n",
                f"📂 <b>Directory:</b> <code>{escaped_dir}</code>\n"
            ]
            for idx, torrent in success_items:
                escaped_name = html.escape(torrent.name)
                msg_lines.append(f"{idx}. 📛 <b>{escaped_name}</b> (ID: <code>{torrent.id}</code>)")
            msg = "\n".join(msg_lines)
        elif success_items:
            msg_lines = [
                f"⚠️ <b>{len(success_items)} of {len(pending_torrents)} Torrents Added</b>\n",
                f"📂 <b>Directory:</b> <code>{escaped_dir}</code>\n",
                "<b>Added:</b>"
            ]
            for idx, torrent in success_items:
                escaped_name = html.escape(torrent.name)
                msg_lines.append(f"✅ {idx}. 📛 <b>{escaped_name}</b> (ID: <code>{torrent.id}</code>)")
            msg_lines.append("\n<b>Failed:</b>")
            for idx, err_msg in failed_items:
                msg_lines.append(f"❌ {idx}. {html.escape(err_msg)}")
            msg = "\n".join(msg_lines)
        else:
            msg_lines = [f"❌ <b>Failed to add all {len(pending_torrents)} torrents:</b>\n"]
            for idx, err_msg in failed_items:
                msg_lines.append(f"❌ {idx}. {html.escape(err_msg)}")
            msg = "\n".join(msg_lines)

    keyboard = [[InlineKeyboardButton("📊 Check Status", callback_data="status_refresh")]]
    reply_markup = InlineKeyboardMarkup(keyboard)

    await update.effective_message.reply_text(msg, parse_mode="HTML", reply_markup=reply_markup)


@check_user
async def handle_new_dir_name(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Receives folder name, creates it on host (via container mount), and adds the torrent."""
    folder_name = update.message.text.strip()
    current_path = context.user_data.get("current_browse_path", "/downloads")

    is_valid, new_dir_path = validate_new_dir_path(current_path, folder_name)
    if not is_valid:
        await update.message.reply_text("❌ Invalid folder name. Path traversal or invalid folder structure detected.")
        return WAITING_FOR_NEW_DIR_NAME

    try:
        # Create directory on the host (since host drive is mounted to /downloads)
        os.makedirs(new_dir_path, exist_ok=True)

        has_pending = ("pending_torrents" in context.user_data and len(context.user_data["pending_torrents"]) > 0) or ("pending_torrent" in context.user_data)
        if has_pending:
            await update.message.reply_text(f"📁 Created folder: `{new_dir_path}`\n⏳ Adding torrent(s)...")
            await process_torrent_addition(update, context, new_dir_path)
        else:
            client = transmission.get_client()
            client.set_session(download_dir=new_dir_path)
            storage.add_recent_dir(new_dir_path)
            await update.message.reply_text(
                f"📁 Created folder: `{new_dir_path}`\n"
                f"✅ **Transmission Default Path Updated!**",
                parse_mode="Markdown"
            )
        return ConversationHandler.END
    except Exception as e:
        has_pending = ("pending_torrents" in context.user_data and len(context.user_data["pending_torrents"]) > 0) or ("pending_torrent" in context.user_data)
        if has_pending:
            await update.message.reply_text(
                f"⚠️ Failed to create folder ({e}).\n"
                f"Attempting to add torrent(s) anyway (Transmission daemon might create it)..."
            )
            await process_torrent_addition(update, context, new_dir_path)
        else:
            await update.message.reply_text(f"❌ Failed to create folder or set default: {e}")
        return ConversationHandler.END


@check_user
async def cancel_conversation(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Cancels custom directory input dialog."""
    context.user_data.pop("pending_torrents", None)
    context.user_data.pop("pending_torrent", None)
    context.user_data.pop("pending_filename", None)
    context.user_data.pop("current_browse_path", None)
    context.user_data.pop("browse_page", None)
    context.user_data.pop("browse_subdirs", None)
    await update.message.reply_text("❌ Canceled.", reply_markup=None)
    return ConversationHandler.END


def get_conversation_handler():
    """Returns the ConversationHandler for handling torrent files and custom directories."""
    from .callbacks import handle_callback_query
    from .commands import dirs_command, manage_command
    return ConversationHandler(
        entry_points=[
            MessageHandler(
                (filters.TEXT & (filters.Regex(re.compile(r'magnet:\?', re.IGNORECASE)) | filters.Regex(re.compile(r'https?://', re.IGNORECASE)))) |
                filters.Document.ALL,
                handle_torrent_input
            ),
            CommandHandler("dirs", dirs_command),
            CommandHandler("manage", manage_command)
        ],
        states={
            WAITING_FOR_DIR: [
                CallbackQueryHandler(handle_callback_query)
            ],
            WAITING_FOR_NEW_DIR_NAME: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, handle_new_dir_name),
                CallbackQueryHandler(handle_callback_query)
            ],
            WAITING_FOR_RENAME: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, handle_rename_input),
                CallbackQueryHandler(handle_callback_query)
            ]
        },
        fallbacks=[
            CommandHandler("cancel", cancel_conversation),
            CallbackQueryHandler(handle_callback_query)
        ],
        per_message=False
    )
