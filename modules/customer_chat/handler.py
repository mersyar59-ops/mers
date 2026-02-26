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
    show_support_contact, receive_customer_message,
    start_admin_reply, send_admin_reply,
    start_customer_reply, send_customer_reply_to_admin, cancel_chat,
    close_conversation
)

LOGGER = logging.getLogger(__name__)

WAITING_FOR_CUSTOMER_REPLY = 102


def register(application: Application) -> None:
    support_btn = translator.get("keyboards.customer_main_menu.support")
    back_btn = translator.get("keyboards.general.back_to_main_menu")

    # -------------------------------------------------------------------------
    # 📨 CUSTOMER → ADMIN (دکمه پشتیبانی از منو)
    # -------------------------------------------------------------------------
    customer_chat_conv = ConversationHandler(

        name="customer_chat_customer_chat_conv", persistent=True,
        entry_points=[
            MessageHandler(filters.Regex(f"^{re.escape(support_btn)}$"), show_support_contact),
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
    # 🔁 CUSTOMER REPLY (دکمه پاسخ inline)
    # -------------------------------------------------------------------------
    customer_reply_conv = ConversationHandler(

        name="customer_chat_customer_reply_conv", persistent=True,
        entry_points=[
            CallbackQueryHandler(start_customer_reply, pattern="^customer_reply_")
        ],
        states={
            WAITING_FOR_MESSAGE: [
                MessageHandler(filters.Regex(f"^{re.escape(back_btn)}$"), cancel_chat),
                MessageHandler(filters.TEXT & ~filters.COMMAND, send_customer_reply_to_admin)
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
    # 📝 ADMIN REPLY (دکمه پاسخ ادمین)
    # -------------------------------------------------------------------------
    admin_reply_conv = ConversationHandler(

        name="customer_chat_admin_reply_conv", persistent=True,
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
    # 🔚 CLOSE CONVERSATION
    # -------------------------------------------------------------------------
    application.add_handler(
        CallbackQueryHandler(close_conversation, pattern="^support_close_")
    )

    # -------------------------------------------------------------------------
    # REGISTER ALL
    # -------------------------------------------------------------------------
    application.add_handler(customer_chat_conv)
    application.add_handler(customer_reply_conv)
    application.add_handler(admin_reply_conv)

    LOGGER.info("Customer Chat handlers registered.")