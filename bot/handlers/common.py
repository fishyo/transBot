import logging

from telegram import Update
from telegram.ext import ContextTypes

import bot.config as config
from bot.storage import Storage
from bot.transmission import TransmissionWrapper

logger = logging.getLogger(__name__)

# Conversation states for directory browser
WAITING_FOR_DIR = 1
WAITING_FOR_NEW_DIR_NAME = 2
WAITING_FOR_RENAME = 3

DIR_PAGE_SIZE = 10
MANAGE_PAGE_SIZE = 8

# Initialize wrappers
transmission = TransmissionWrapper()
storage = Storage()


def check_user(func):
    """Decorator to restrict access to allowed users only."""
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE, *args, **kwargs):
        user_id = update.effective_user.id if update.effective_user else None
        # Enforce strict default-deny: if ALLOWED_USER_IDS is empty, deny everyone
        if not config.ALLOWED_USER_IDS or user_id not in config.ALLOWED_USER_IDS:
            logger.warning(f"Unauthorized access attempt by user_id: {user_id}")
            if update.message:
                await update.message.reply_text("⛔️ You are not authorized to use this bot.")
            elif update.callback_query:
                await update.callback_query.answer("⛔️ Unauthorized.", show_alert=True)
            return
        return await func(update, context, *args, **kwargs)
    return wrapper
