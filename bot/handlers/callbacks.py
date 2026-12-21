import html

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes, ConversationHandler

import bot.config as config

from .addition import process_torrent_addition, show_directory_browser
from .commands import display_dirs, display_status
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
    get_directory_page_slice,
)
from .manage import (
    display_delete_confirm,
    display_manage_list,
    display_torrent_detail,
)


@check_user
async def handle_callback_query(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handles directory selection button clicks."""
    query = update.callback_query
    logger.debug(f"handle_callback_query data={query.data}")
    await query.answer()

    data = query.data

    # 1. Directory Navigation Callbacks
    if data.startswith("nav_sub:"):
        idx = int(data.split(":")[1])
        subdirs = context.user_data.get("browse_subdirs", [])
        if 0 <= idx < len(subdirs):
            target = config.resolve_under_download_root(subdirs[idx])
            if target is not None:
                context.user_data["current_browse_path"] = target.as_posix()
                context.user_data["browse_page"] = 0
                await show_directory_browser(update, context, query=query)
        return WAITING_FOR_DIR

    elif data.startswith("nav_page:"):
        target_page = int(data.split(":")[1])
        subdirs = context.user_data.get("browse_subdirs", [])
        _, total_pages, _, _ = get_directory_page_slice(len(subdirs), 0, DIR_PAGE_SIZE)
        if 0 <= target_page < total_pages:
            context.user_data["browse_page"] = target_page
            await show_directory_browser(update, context, query=query)
        else:
            await query.answer("Page out of range.")
        return WAITING_FOR_DIR

    elif data == "nav_page_info":
        subdirs = context.user_data.get("browse_subdirs", [])
        raw_page = context.user_data.get("browse_page", 0)
        curr_page, total_pages, _, _ = get_directory_page_slice(len(subdirs), raw_page, DIR_PAGE_SIZE)
        await query.answer(f"Page {curr_page + 1} of {total_pages} ({len(subdirs)} folders total)")
        return WAITING_FOR_DIR

    elif data == "nav_parent":
        root = config.DOWNLOAD_ROOT.resolve()
        current_raw = context.user_data.get("current_browse_path", root.as_posix())
        current_resolved = config.resolve_under_download_root(current_raw, root=root)
        if current_resolved is None:
            target_path = root
        else:
            parent_resolved = config.resolve_under_download_root(current_resolved.parent, root=root)
            target_path = parent_resolved if parent_resolved is not None else root
        context.user_data["current_browse_path"] = target_path.as_posix()
        context.user_data["browse_page"] = 0
        await show_directory_browser(update, context, query=query)
        return WAITING_FOR_DIR

    elif data == "nav_confirm":
        root = config.DOWNLOAD_ROOT.resolve()
        selected_resolved = config.resolve_under_download_root(context.user_data.get("current_browse_path"), root=root)
        selected_dir = (selected_resolved or root).as_posix()
        has_pending = ("pending_torrents" in context.user_data and len(context.user_data["pending_torrents"]) > 0) or ("pending_torrent" in context.user_data)
        if has_pending:
            pending_count = len(context.user_data.get("pending_torrents", [])) or 1
            await query.edit_message_text(f"⏳ Adding {pending_count} torrent(s) to `{selected_dir}`...", parse_mode="Markdown")
            await process_torrent_addition(update, context, selected_dir)
        else:
            try:
                client = transmission.get_client()
                client.set_session(download_dir=selected_dir)
                storage.add_recent_dir(selected_dir)
                await query.edit_message_text(
                    f"✅ **Transmission Default Path Updated!**\n\n"
                    f"📍 New default: `{selected_dir}`",
                    parse_mode="Markdown"
                )
            except Exception as e:
                await query.edit_message_text(f"❌ Failed to set default directory: {e}")
        return ConversationHandler.END

    elif data.startswith("nav_recent:"):
        idx = int(data.split(":")[1])
        recent_dirs = storage.get_recent_dirs()
        if 0 <= idx < len(recent_dirs):
            selected_dir = recent_dirs[idx]
            has_pending = ("pending_torrents" in context.user_data and len(context.user_data["pending_torrents"]) > 0) or ("pending_torrent" in context.user_data)
            if has_pending:
                pending_count = len(context.user_data.get("pending_torrents", [])) or 1
                await query.edit_message_text(f"⏳ Adding {pending_count} torrent(s) to `{selected_dir}`...", parse_mode="Markdown")
                await process_torrent_addition(update, context, selected_dir)
                return ConversationHandler.END
            else:
                context.user_data["current_browse_path"] = selected_dir
                context.user_data["browse_page"] = 0
                await show_directory_browser(update, context, query=query)
                return WAITING_FOR_DIR

    elif data == "nav_toggle_recent":
        context.user_data["browse_show_recent"] = not context.user_data.get("browse_show_recent", False)
        await show_directory_browser(update, context, query=query)
        return WAITING_FOR_DIR

    elif data == "clear_recent" or data == "dirset_clear_all":
        storage.clear_recent_dirs()
        context.user_data.pop("browse_show_recent", None)
        await query.answer("🗑 Recent directory history cleared.", show_alert=True)
        if "pending_torrents" in context.user_data or "pending_torrent" in context.user_data or context.user_data.get("current_browse_path"):
            await show_directory_browser(update, context, query=query)
        else:
            await display_dirs(update, context, is_callback=True)
        return WAITING_FOR_DIR

    elif data == "nav_create_dir":
        root = config.DOWNLOAD_ROOT.resolve()
        current_resolved = config.resolve_under_download_root(context.user_data.get("current_browse_path"), root=root)
        current_path = (current_resolved or root).as_posix()
        await query.edit_message_text(
            f"📁 **Create Folder inside** `{current_path}`\n\n"
            f"Please type and send the name of the new folder.\n"
            f"Type `/cancel` to abort.",
            parse_mode="Markdown"
        )
        return WAITING_FOR_NEW_DIR_NAME

    elif data == "noop":
        subdirs = context.user_data.get("browse_subdirs", [])
        if len(subdirs) > DIR_PAGE_SIZE:
            current_page = context.user_data.get("browse_page", 0)
            next_page = current_page + 1
            if next_page * DIR_PAGE_SIZE < len(subdirs):
                context.user_data["browse_page"] = next_page
            else:
                context.user_data["browse_page"] = 0
            await show_directory_browser(update, context, query=query)
            return WAITING_FOR_DIR
        await query.answer("No additional folders.")
        return WAITING_FOR_DIR

    elif data == "dir_cancel":
        context.user_data.pop("pending_torrents", None)
        context.user_data.pop("pending_torrent", None)
        context.user_data.pop("pending_filename", None)
        context.user_data.pop("current_browse_path", None)
        context.user_data.pop("browse_page", None)
        context.user_data.pop("browse_subdirs", None)
        context.user_data.pop("browse_show_recent", None)
        await query.edit_message_text("❌ Download canceled.")
        return ConversationHandler.END

    # 2. Status & Controls Callbacks
    elif data == "status_refresh":
        await display_status(update, context, is_callback=True)

    elif data.startswith("t_"):
        parts = data.split("_")
        action = parts[1]
        torrent_id = int(parts[2])

        t = transmission.get_torrent(torrent_id)
        if not t:
            await query.answer("❌ Torrent not found.", show_alert=True)
            return

        if action == "pause":
            transmission.pause_torrent(torrent_id)
            await query.answer(f"⏸ Paused: {t.name[:20]}")
        elif action == "resume":
            transmission.resume_torrent(torrent_id)
            await query.answer(f"▶️ Resumed: {t.name[:20]}")
        elif action == "delete":
            escaped_name = html.escape(t.name)
            keyboard = [
                [
                    InlineKeyboardButton("🗑 Keep Data", callback_data=f"tdel_keep_{torrent_id}"),
                    InlineKeyboardButton("🔥 Delete Data", callback_data=f"tdel_all_{torrent_id}")
                ],
                [InlineKeyboardButton("↩️ Back", callback_data="status_refresh")]
            ]
            await query.edit_message_text(
                f"🗑 <b>Confirm Delete</b>\n\nAre you sure you want to remove:\n<code>{escaped_name}</code>?",
                parse_mode="HTML",
                reply_markup=InlineKeyboardMarkup(keyboard)
            )
            return

        await display_status(update, context, is_callback=True)

    elif data.startswith("tdel_"):
        parts = data.split("_")
        mode = parts[1]
        torrent_id = int(parts[2])

        t = transmission.get_torrent(torrent_id)
        name = t.name if t else "Torrent"

        if mode == "keep":
            transmission.remove_torrent(torrent_id, delete_data=False)
            await query.answer(f"Removed (kept files): {name[:20]}")
        elif mode == "all":
            transmission.remove_torrent(torrent_id, delete_data=True)
            await query.answer(f"Removed (deleted files): {name[:20]}")

        await display_status(update, context, is_callback=True)

    elif data == "quick_toggle_turtle":
        try:
            client = transmission.get_client()
            session = client.get_session()
            new_state = not session.alt_speed_enabled
            client.set_session(alt_speed_enabled=new_state)
            state_text = "ON 🐢 (已开启限速)" if new_state else "OFF ⚡ (全速下载)"
            await query.answer(f"🐢 海龟模式: {state_text}", show_alert=True)
            await display_status(update, context, is_callback=True)
        except Exception as e:
            await query.answer(f"❌ 切换失败: {e}", show_alert=True)
        return

    elif data == "quick_help":
        help_text = (
            "💡 <b>快速使用指南 / Quick Guide:</b>\n\n"
            "1. <b>直接发送种子</b>：在聊天窗口直接发送 <code>magnet:?</code> 磁力链、HTTP 种子链接或上传 <code>.torrent</code> 文件。\n"
            "2. <b>目录浏览与新建</b>：选定种子后可交互式点击浏览文件夹，或点击【🆕 Create Folder Here】即时新建子目录。\n"
            "3. <b>管理中心 (/manage)</b>：可根据【全部/活跃/暂停/完成】分类筛选任务并翻页，点击任务卡片可暂停、恢复、重命名或安全删除。\n"
            "4. <b>海龟限速 (/turtle)</b>：点击【🐢 海龟限速】一键切换 Transmission 的替代带宽限制。"
        )
        keyboard = [[InlineKeyboardButton("↩️ 返回状态", callback_data="status_refresh")]]
        await query.edit_message_text(help_text, parse_mode="HTML", reply_markup=InlineKeyboardMarkup(keyboard))
        return

    elif data == "m_refresh_list":
        await display_manage_list(update, context, is_callback=True)

    elif data.startswith("m_filter:"):
        filter_mode = data.split(":")[1]
        context.user_data["manage_filter"] = filter_mode
        context.user_data["manage_page"] = 0
        await display_manage_list(update, context, is_callback=True)
        return

    elif data.startswith("m_page:"):
        target_page = int(data.split(":")[1])
        context.user_data["manage_page"] = target_page
        await display_manage_list(update, context, is_callback=True)
        return

    elif data == "m_page_info":
        page = context.user_data.get("manage_page", 0)
        filter_mode = context.user_data.get("manage_filter", "all")
        await query.answer(f"当前第 {page + 1} 页 (分类: {filter_mode})")
        return

    elif data == "m_close":
        await query.edit_message_text("🎛️ Management center closed.")

    elif data.startswith("m_select:"):
        torrent_id = int(data.split(":")[1])
        await display_torrent_detail(update, context, torrent_id)

    elif data.startswith("m_action:"):
        parts = data.split(":")
        action = parts[1]
        torrent_id = int(parts[2])

        t = transmission.get_torrent(torrent_id)
        if not t:
            await query.answer("❌ Torrent not found.", show_alert=True)
            await display_manage_list(update, context, is_callback=True)
            return

        if action == "resume":
            transmission.resume_torrent(torrent_id)
            await query.answer(f"▶️ Resumed: {t.name[:20]}")
            await display_torrent_detail(update, context, torrent_id)
        elif action == "pause":
            transmission.pause_torrent(torrent_id)
            await query.answer(f"⏸ Paused: {t.name[:20]}")
            await display_torrent_detail(update, context, torrent_id)
        elif action == "delete_confirm":
            await display_delete_confirm(update, context, torrent_id)
        elif action == "rename_start":
            context.user_data["rename_torrent_id"] = torrent_id
            await query.edit_message_text(
                f"✏️ <b>Rename Torrent</b>\n\n"
                f"Current Name: <code>{html.escape(t.name)}</code>\n\n"
                f"Please type and send the new name for this torrent.\n"
                f"Type `/cancel` to abort.",
                parse_mode="HTML"
            )
            return WAITING_FOR_RENAME
        elif action == "del_keep":
            transmission.remove_torrent(torrent_id, delete_data=False)
            await query.answer(f"Removed (kept files): {t.name[:20]}")
            await display_manage_list(update, context, is_callback=True)
        elif action == "del_all":
            transmission.remove_torrent(torrent_id, delete_data=True)
            await query.answer(f"Removed (deleted files): {t.name[:20]}")
            await display_manage_list(update, context, is_callback=True)

    elif data == "nav_start":
        context.user_data["current_browse_path"] = config.DOWNLOAD_ROOT.resolve().as_posix()
        context.user_data["browse_page"] = 0
        context.user_data.pop("pending_torrents", None)
        context.user_data.pop("pending_torrent", None)  # Ensure not adding torrent
        await show_directory_browser(update, context, query=query)
        return WAITING_FOR_DIR

    elif data.startswith("dirset_"):
        parts = data.split(":")
        action_parts = parts[0].split("_")
        action = action_parts[1]  # "default" or "forget"
        idx = int(parts[1])
        recent_dirs = storage.get_recent_dirs()

        if 0 <= idx < len(recent_dirs):
            selected_dir = recent_dirs[idx]
            if action == "default":
                try:
                    client = transmission.get_client()
                    client.set_session(download_dir=selected_dir)
                    await query.answer(f"📌 Set default path to: {selected_dir}", show_alert=True)
                except Exception as e:
                    await query.answer(f"❌ Failed to set default: {e}", show_alert=True)
            elif action == "forget":
                storage.remove_recent_dir(selected_dir)
                await query.answer(f"🗑 Forgot path: {selected_dir}")

        await display_dirs(update, context, is_callback=True)
        return WAITING_FOR_DIR
