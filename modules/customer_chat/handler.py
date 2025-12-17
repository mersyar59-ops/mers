# FILE: modules/customer_chat/handler.py

import re
import logging
from telegram import Update
from telegram.ext import (
    Application, MessageHandler, filters,
    CallbackQueryHandler, ConversationHandler, CommandHandler, ContextTypes
)
from shared.translator import translator
from . import actions
from .actions import (
    WAITING_FOR_MESSAGE, WAITING_FOR_REPLY,
    show_support_contact, prompt_customer_message, receive_customer_message,
    start_admin_reply, send_admin_reply,
    start_customer_reply, send_customer_reply_to_admin, cancel_chat,
    close_conversation
)

LOGGER = logging.getLogger(__name__)


def register(application: Application) -> None:
    send_message_btn = translator.get("customer_chat.btn_send_message")
    back_btn = translator.get("keyboards.general.back_to_main_menu")

    # -------------------------------------------------------------------------
    # 📨 CUSTOMER CHAT CONVERSATION
    # -------------------------------------------------------------------------
    customer_chat_conv = ConversationHandler(
        entry_points=[
            MessageHandler(filters.Regex(f"^{re.escape(send_message_btn)}$"), prompt_customer_message),
            CallbackQueryHandler(start_customer_reply, pattern="^customer_reply_")
        ],
        states={
            WAITING_FOR_MESSAGE: [
                MessageHandler(filters.Regex(f"^{re.escape(back_btn)}$"), cancel_chat),
                MessageHandler(filters.TEXT & ~filters.COMMAND, receive_customer_message)
            ]
        },
        fallbacks=[
            CommandHandler("cancel", cancel_chat),
            MessageHandler(filters.Regex(f"^{re.escape(back_btn)}$"), cancel_chat)
        ],
        conversation_timeout=300,
        per_user=True,
        per_chat=True
    )

    # -------------------------------------------------------------------------
    # 📝 ADMIN REPLY CONVERSATION
    # -------------------------------------------------------------------------
    admin_reply_conv = ConversationHandler(
        entry_points=[
            CallbackQueryHandler(start_admin_reply, pattern="^support_reply_")
        ],
        states={
            WAITING_FOR_REPLY: [
                MessageHandler((filters.TEXT | filters.PHOTO) & ~filters.COMMAND, send_admin_reply)
            ]
        },
        fallbacks=[
            CommandHandler("cancel", cancel_chat)
        ],
        conversation_timeout=300,
        per_user=True,
        per_chat=True
    )

    # -------------------------------------------------------------------------
    # 🔚 CLOSE CONVERSATION HANDLER
    # -------------------------------------------------------------------------
    application.add_handler(
        CallbackQueryHandler(close_conversation, pattern="^support_close_")
    )

    # -------------------------------------------------------------------------
    # REGISTER ALL HANDLERS
    # -------------------------------------------------------------------------
    application.add_handler(customer_chat_conv)
    application.add_handler(admin_reply_conv)

    LOGGER.info("Customer Chat handlers registered.")