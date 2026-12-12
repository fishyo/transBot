import html

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes, ConversationHandler

from .common import (
    MANAGE_PAGE_SIZE,
    WAITING_FOR_RENAME,
    check_user,
    logger,
    transmission,
)
from .formatting import (
    filter_manage_torrents,
    format_eta,
    format_size,
    format_speed,
    get_manage_page_slice,
    get_progress_bar,
)


async def display_manage_list(update: Update, context: ContextTypes.DEFAULT_TYPE, is_callback=False):
    """Displays paginated and filtered list of torrents as buttons for management."""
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
        msg = "📭 Transmission 中暂无任何种子任务。"
        keyboard = [
            [
                InlineKeyboardButton("🔄 刷新", callback_data="m_refresh_list"),
                InlineKeyboardButton("📊 运行状态", callback_data="status_refresh")
            ],
            [InlineKeyboardButton("❌ 关闭", callback_data="m_close")]
        ]
        if is_callback:
            await update.callback_query.edit_message_text(msg, reply_markup=InlineKeyboardMarkup(keyboard))
        else:
            await update.message.reply_text(msg, reply_markup=InlineKeyboardMarkup(keyboard))
        return

    # Filter and sort torrents
    filter_mode = context.user_data.get("manage_filter", "all")
    filtered_torrents = filter_manage_torrents(torrents, filter_mode)

    active_statuses = ["downloading", "seeding", "verifying", "checking"]
    sorted_torrents = sorted(
        filtered_torrents,
        key=lambda x: (x.status in active_statuses, getattr(x, 'added_date', 0)),
        reverse=True
    )

    # Pagination calculation
    raw_page = context.user_data.get("manage_page", 0)
    page, total_pages, start_idx, end_idx = get_manage_page_slice(len(sorted_torrents), raw_page, MANAGE_PAGE_SIZE)
    context.user_data["manage_page"] = page
    page_torrents = sorted_torrents[start_idx:end_idx]

    filter_name_map = {"all": "全部", "active": "活跃", "paused": "暂停", "complete": "完成"}
    filter_desc = filter_name_map.get(filter_mode, "全部")

    msg_lines = [
        "🎛️ <b>Transmission 任务管理中心</b>\n",
        f"📌 分类：<b>{filter_desc}</b> ({len(sorted_torrents)} 个任务)" + (f" | <b>{page + 1}/{total_pages} 页</b>" if total_pages > 1 else ""),
        "点击下方任务卡片进行控制或改名："
    ]
    if not page_torrents:
        msg_lines.append("\n<i>该分类下暂无匹配任务。</i>")

    msg = "\n".join(msg_lines)
    keyboard = []

    # 1. Filter tabs row
    filter_row = [
        InlineKeyboardButton(f"{'✅ ' if filter_mode == 'all' else ''}全部", callback_data="m_filter:all"),
        InlineKeyboardButton(f"{'✅ ' if filter_mode == 'active' else ''}活跃", callback_data="m_filter:active"),
        InlineKeyboardButton(f"{'✅ ' if filter_mode == 'paused' else ''}暂停", callback_data="m_filter:paused"),
        InlineKeyboardButton(f"{'✅ ' if filter_mode == 'complete' else ''}完成", callback_data="m_filter:complete"),
    ]
    keyboard.append(filter_row)

    # 2. Torrent items for current page
    for t in page_torrents:
        status_emoji = "⏳"
        if t.status == "downloading":
            status_emoji = "📥"
        elif t.status == "seeding":
            status_emoji = "📤"
        elif t.status in ["stopped", "paused"]:
            status_emoji = "⏸"
        elif t.status in ["checking", "verifying"]:
            status_emoji = "🔍"

        short_name = t.name
        if len(short_name) > 28:
            short_name = short_name[:25] + "..."

        btn_text = f"{status_emoji} {short_name} ({t.progress:.0f}%)"
        keyboard.append([InlineKeyboardButton(btn_text, callback_data=f"m_select:{t.id}")])

    # 3. Pagination controls row
    if total_pages > 1:
        page_nav = []
        if page > 0:
            page_nav.append(InlineKeyboardButton("◀️ 上一页", callback_data=f"m_page:{page - 1}"))
        page_nav.append(InlineKeyboardButton(f"📄 {page + 1}/{total_pages}", callback_data="m_page_info"))
        if page < total_pages - 1:
            page_nav.append(InlineKeyboardButton("下一页 ▶️", callback_data=f"m_page:{page + 1}"))
        keyboard.append(page_nav)

    # 4. Actions row
    keyboard.append([
        InlineKeyboardButton("🔄 刷新", callback_data="m_refresh_list"),
        InlineKeyboardButton("📊 状态", callback_data="status_refresh"),
        InlineKeyboardButton("❌ 关闭", callback_data="m_close")
    ])

    reply_markup = InlineKeyboardMarkup(keyboard)

    if is_callback:
        try:
            await update.callback_query.edit_message_text(
                msg,
                parse_mode="HTML",
                reply_markup=reply_markup
            )
        except Exception as e:
            if "Message is not modified" not in str(e):
                logger.error(f"Error updating manage list: {e}")
    else:
        await update.message.reply_text(
            msg,
            parse_mode="HTML",
            reply_markup=reply_markup
        )


async def display_torrent_detail(update: Update, context: ContextTypes.DEFAULT_TYPE, torrent_id: int):
    """Displays detailed controls for a single selected torrent."""
    query = update.callback_query
    t = transmission.get_torrent(torrent_id)
    if not t:
        await query.answer("❌ Torrent not found.", show_alert=True)
        await display_manage_list(update, context, is_callback=True)
        return

    progress = t.progress
    pbar = get_progress_bar(progress)

    status_emoji = "⏳"
    if t.status == "downloading":
        status_emoji = "📥"
    elif t.status == "seeding":
        status_emoji = "📤"
    elif t.status == "stopped" or t.status == "paused":
        status_emoji = "⏸"
    elif t.status == "checking" or t.status == "verifying":
        status_emoji = "🔍"

    escaped_name = html.escape(t.name)
    escaped_dir = html.escape(t.download_dir)

    msg = (
        f"📛 <b>Name:</b> {escaped_name}\n"
        f"🚦 <b>Status:</b> {status_emoji} {t.status.capitalize()}\n"
        f"📊 <b>Progress:</b> {pbar} <code>{progress:.1f}%</code>\n"
        f"💾 <b>Size:</b> {format_size(t.have_valid)} / {format_size(t.have_valid + t.left_until_done)}\n"
        f"📁 <b>Save Dir:</b> <code>{escaped_dir}</code>\n"
    )

    if t.status == "downloading":
        msg += f"🚀 <b>Speed:</b> ↓ {format_speed(t.rate_download)} | <b>ETA:</b> {format_eta(t.eta)}\n"
        msg += f"👥 <b>Peers:</b> {t.peers_connected} connected (↓ {t.peers_sending_to_us})\n"
    elif t.status == "seeding":
        msg += f"🚀 <b>Speed:</b> ↑ {format_speed(t.rate_upload)}\n"
        msg += f"👥 <b>Peers:</b> {t.peers_connected} connected (↑ {t.peers_getting_from_us})\n"

    keyboard = []
    control_row = []
    if t.status in ["stopped", "paused"]:
        control_row.append(InlineKeyboardButton("▶️ Resume", callback_data=f"m_action:resume:{torrent_id}"))
    else:
        control_row.append(InlineKeyboardButton("⏸ Pause", callback_data=f"m_action:pause:{torrent_id}"))

    control_row.append(InlineKeyboardButton("🗑 Delete", callback_data=f"m_action:delete_confirm:{torrent_id}"))
    keyboard.append(control_row)

    # Add Rename and Back buttons
    keyboard.append([
        InlineKeyboardButton("✏️ Rename", callback_data=f"m_action:rename_start:{torrent_id}"),
        InlineKeyboardButton("↩️ Back to List", callback_data="m_refresh_list")
    ])

    await query.edit_message_text(
        msg,
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


async def display_delete_confirm(update: Update, context: ContextTypes.DEFAULT_TYPE, torrent_id: int):
    """Displays deletion options (keep data vs delete files) for a torrent."""
    query = update.callback_query
    t = transmission.get_torrent(torrent_id)
    if not t:
        await query.answer("❌ Torrent not found.", show_alert=True)
        await display_manage_list(update, context, is_callback=True)
        return

    escaped_name = html.escape(t.name)
    msg = (
        f"🗑 <b>Confirm Delete</b>\n\n"
        f"Are you sure you want to delete:\n"
        f"<code>{escaped_name}</code>?"
    )

    keyboard = [
        [
            InlineKeyboardButton("🗑 Keep Data", callback_data=f"m_action:del_keep:{torrent_id}"),
            InlineKeyboardButton("🔥 Delete Data", callback_data=f"m_action:del_all:{torrent_id}")
        ],
        [InlineKeyboardButton("↩️ Back", callback_data=f"m_select:{torrent_id}")]
    ]

    await query.edit_message_text(
        msg,
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


@check_user
async def handle_rename_input(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Receives new name text, renames the torrent in Transmission, and ends the sub-dialog."""
    new_name = update.message.text.strip()
    torrent_id = context.user_data.get("rename_torrent_id")

    if not new_name:
        await update.message.reply_text("❌ Name cannot be empty. Please send a valid name.")
        return WAITING_FOR_RENAME

    if not torrent_id:
        await update.message.reply_text("❌ Session lost. Please restart management.")
        return ConversationHandler.END

    try:
        client = transmission.get_client()
        t = client.get_torrent(torrent_id)
        if not t:
            await update.message.reply_text("❌ Torrent not found in Transmission.")
            return ConversationHandler.END

        # Execute rename
        client.rename_torrent_path(torrent_id, t.name, new_name)

        escaped_new_name = html.escape(new_name)
        await update.message.reply_text(
            f"✅ <b>Torrent Renamed Successfully!</b>\n\n"
            f"🆕 New Name: <code>{escaped_new_name}</code>",
            parse_mode="HTML"
        )

        # Clean session
        context.user_data.pop("rename_torrent_id", None)
        return ConversationHandler.END
    except Exception as e:
        await update.message.reply_text(f"❌ Failed to rename: {e}")
        return ConversationHandler.END
