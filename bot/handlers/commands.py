import html
import os

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes

import bot.config as config

from .common import WAITING_FOR_DIR, check_user, logger, storage, transmission
from .formatting import (
    format_speed,
    get_disk_space_info,
)
from .manage import display_manage_list


@check_user
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Sends start dashboard message with quick navigation buttons."""
    welcome_text = (
        "👋 <b>Welcome to Transmission Bot!</b>\n\n"
        "Send me a magnet link, a torrent URL, or upload a <code>.torrent</code> file, "
        "and I will help you download it directly to your Transmission client.\n\n"
        "⚡️ <b>Quick Controls / 快捷功能入口：</b>"
    )
    keyboard = [
        [
            InlineKeyboardButton("📊 运行状态", callback_data="status_refresh"),
            InlineKeyboardButton("🎛️ 任务管理", callback_data="m_refresh_list")
        ],
        [
            InlineKeyboardButton("🐢 海龟限速", callback_data="quick_toggle_turtle"),
            InlineKeyboardButton("📂 目录设置", callback_data="nav_start")
        ],
        [
            InlineKeyboardButton("❓ 使用指南", callback_data="quick_help")
        ]
    ]
    await update.message.reply_text(
        welcome_text,
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


@check_user
async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Sends help instructions."""
    help_text = (
        "💡 <b>How to Download:</b>\n"
        "1. Send or paste a magnet link (starts with <code>magnet:?</code>)\n"
        "2. Send a link to a <code>.torrent</code> file\n"
        "3. Upload a <code>.torrent</code> file as a Document\n\n"
        "After receiving the link/file, the bot will open a directory browser. "
        "You can click directories to navigate, download directly, or create subfolders on the fly!\n\n"
        "🛠️ <b>Command Guide:</b>\n"
        "• <b>/status</b> - Show read-only real-time download status, speeds, active seeds/peers, Turtle Mode status, and OMV Passport drive space.\n"
        "• <b>/manage</b> - The interactive control center. Click on any torrent to open its details card, allowing you to:\n"
        "  - ⏸ Pause or ▶️ Resume a download\n"
        "  - 🗑 Delete a torrent (with option to keep or delete data files)\n"
        "  - ✏️ <b>Rename</b> the torrent folder/file name directly\n"
        "• <b>/dirs</b> - View default download folder and recently used directories. You can click to set default paths or browse the download storage folders.\n"
        "• <b>/turtle</b> - Instantly toggle Transmission's Alternative Speed Limits (Turtle Mode) ON or OFF.\n"
        "• <b>/cancel</b> - Abort directory browsing, new folder creation, or torrent renaming at any point.\n\n"
        "🔔 <b>Notifications:</b>\n"
        "The bot will automatically notify you in chat when a torrent completes downloading."
    )
    await update.message.reply_text(help_text, parse_mode="HTML")


async def display_status(update: Update, context: ContextTypes.DEFAULT_TYPE, is_callback=False):
    """Displays active and recent torrent status."""
    try:
        torrents = transmission.get_torrents()
    except Exception as e:
        logger.error(f"Error fetching torrents: {e}")
        msg = "❌ Cannot connect to Transmission RPC server."
        if is_callback:
            await update.callback_query.edit_message_text(msg)
        else:
            await update.message.reply_text(msg)
        return
    if not torrents:
        msg = "📭 No torrents in Transmission."
        keyboard = [
            [
                InlineKeyboardButton("🔄 刷新状态", callback_data="status_refresh"),
                InlineKeyboardButton("🎛️ 任务管理", callback_data="m_refresh_list")
            ],
            [
                InlineKeyboardButton("🐢 海龟限速", callback_data="quick_toggle_turtle"),
                InlineKeyboardButton("📂 目录浏览", callback_data="nav_start")
            ]
        ]
        if is_callback:
            await update.callback_query.edit_message_text(msg, reply_markup=InlineKeyboardMarkup(keyboard))
        else:
            await update.message.reply_text(msg, reply_markup=InlineKeyboardMarkup(keyboard))
        return

    active_statuses = ["downloading", "seeding", "verifying", "checking"]
    sorted_torrents = sorted(
        torrents,
        key=lambda x: (x.status in active_statuses, x.added_date),
        reverse=True
    )

    disk_info = get_disk_space_info()
    msg_lines = ["📊 <b>Transmission Status:</b>\n", disk_info + "\n"]
    keyboard = []

    display_limit = 10
    for idx, t in enumerate(sorted_torrents[:display_limit]):
        # transmission-rpc v7+ progress property is already in 0-100% scale
        progress = t.progress

        status_emoji = "⏳"
        if t.status == "downloading":
            status_emoji = "📥"
        elif t.status == "seeding":
            status_emoji = "📤"
        elif t.status == "stopped" or t.status == "paused":
            status_emoji = "⏸"
        elif t.status == "check pending" or t.status == "checking":
            status_emoji = "🔍"

        # Shorten torrent name for conciseness
        short_name = t.name
        if len(short_name) > 35:
            short_name = short_name[:32] + "..."

        escaped_name = html.escape(short_name)
        t_msg = f"{status_emoji} <b>{escaped_name}</b> | <code>{progress:.1f}%</code>"

        # Details row
        details = []
        if t.status == "downloading":
            details.append(f"↓ {format_speed(t.rate_download)}")
            details.append(f"👥 {t.peers_connected}(↓{t.peers_sending_to_us})")
        elif t.status == "seeding":
            details.append(f"↑ {format_speed(t.rate_upload)}")
            details.append(f"👥 {t.peers_connected}(↑{t.peers_getting_from_us})")

        folder = os.path.basename(t.download_dir) or t.download_dir
        escaped_folder = html.escape(folder)
        details.append(f"📁 {escaped_folder}")

        t_msg += "\n  " + " | ".join(details) + "\n"
        msg_lines.append(t_msg)

    if len(sorted_torrents) > display_limit:
        msg_lines.append(f"\n<i>... and {len(sorted_torrents) - display_limit} more torrents.</i>")

    keyboard.append([
        InlineKeyboardButton("🔄 刷新状态", callback_data="status_refresh"),
        InlineKeyboardButton("🎛️ 任务管理", callback_data="m_refresh_list")
    ])
    keyboard.append([
        InlineKeyboardButton("🐢 海龟限速", callback_data="quick_toggle_turtle"),
        InlineKeyboardButton("📂 目录浏览", callback_data="nav_start")
    ])

    full_msg = "\n".join(msg_lines)
    reply_markup = InlineKeyboardMarkup(keyboard)

    if is_callback:
        try:
            await update.callback_query.edit_message_text(
                full_msg,
                parse_mode="HTML",
                reply_markup=reply_markup
            )
        except Exception as e:
            if "Message is not modified" not in str(e):
                logger.error(f"Error updating status: {e}")
    else:
        await update.message.reply_text(
            full_msg,
            parse_mode="HTML",
            reply_markup=reply_markup
        )


@check_user
async def status_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Wrapper for /status command."""
    await display_status(update, context, is_callback=False)


@check_user
async def dirs_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Displays recently used and default download directories with interactive options."""
    # Initialize browse path to DOWNLOAD_ROOT
    context.user_data["current_browse_path"] = config.DOWNLOAD_ROOT.resolve().as_posix()
    context.user_data["browse_page"] = 0
    # Ensure there's no pending torrent (since we started from /dirs)
    context.user_data.pop("pending_torrents", None)
    context.user_data.pop("pending_torrent", None)
    await display_dirs(update, context, is_callback=False)
    return WAITING_FOR_DIR


async def display_dirs(update: Update, context: ContextTypes.DEFAULT_TYPE, is_callback=False):
    recent_dirs = storage.get_recent_dirs()

    msg = ["📂 <b>Transmission Download Directories:</b>\n"]
    keyboard = []

    default_dir = ""
    try:
        client = transmission.get_client()
        session = client.get_session()
        default_dir = session.download_dir
        escaped_default = html.escape(default_dir)
        msg.append(f"🏠 <b>Default Session Path:</b>\n<code>{escaped_default}</code>\n")
    except Exception as e:
        msg.append(f"⚠️ Could not load default: {html.escape(str(e))}\n")


    msg.append("🕒 <b>Recently Used Folders:</b>")
    if recent_dirs:
        for idx, d in enumerate(recent_dirs):
            escaped_d = html.escape(d)
            msg.append(f"{idx+1}. <code>{escaped_d}</code>")
            # Create interactive controls for this directory
            keyboard.append([
                InlineKeyboardButton(f"📌 Set Default {idx+1}", callback_data=f"dirset_default:{idx}"),
                InlineKeyboardButton(f"🗑 Forget {idx+1}", callback_data=f"dirset_forget:{idx}")
            ])
        keyboard.append([
            InlineKeyboardButton("🗑 Clear All Recent History", callback_data="dirset_clear_all")
        ])
    else:
        msg.append("<i>No recently used folders yet.</i>")

    # Add buttons to start browsing all folders and cancel the conversation
    keyboard.append([
        InlineKeyboardButton("🔍 Browse Directories", callback_data="nav_start")
    ])
    keyboard.append([
        InlineKeyboardButton("❌ Cancel", callback_data="dir_cancel")
    ])

    full_msg = "\n".join(msg)
    reply_markup = InlineKeyboardMarkup(keyboard)

    if is_callback:
        try:
            await update.callback_query.edit_message_text(
                full_msg,
                parse_mode="HTML",
                reply_markup=reply_markup
            )
        except Exception as e:
            if "Message is not modified" not in str(e):
                logger.error(f"Error updating dirs: {e}")
    else:
        await update.message.reply_text(
            full_msg,
            parse_mode="HTML",
            reply_markup=reply_markup
        )


@check_user
async def manage_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Entry point for /manage command."""
    await display_manage_list(update, context, is_callback=False)


@check_user

async def turtle_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Toggles Transmission alternative speed limits (Turtle Mode)."""
    try:
        client = transmission.get_client()
        session = client.get_session()
        current = session.alt_speed_enabled
        new_state = not current
        client.set_session(alt_speed_enabled=new_state)

        alt_dl = session.alt_speed_down
        alt_ul = session.alt_speed_up

        if new_state:
            await update.message.reply_text(
                f"🐢 <b>Turtle Mode is now: ON</b>\n"
                f"Alternative Speed Limits active:\n"
                f"↓ {alt_dl} KB/s | ↑ {alt_ul} KB/s",
                parse_mode="HTML"
            )
        else:
            await update.message.reply_text(
                "⚡ <b>Turtle Mode is now: OFF</b>\n"
                "Standard speed limits restored.",
                parse_mode="HTML"
            )
    except Exception as e:
        await update.message.reply_text(f"❌ Failed to toggle Turtle Mode: {e}")
