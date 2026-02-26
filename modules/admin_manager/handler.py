# FILE: modules/admin_manager/handler.py

from telegram.ext import (
    Application, MessageHandler, filters,
    CallbackQueryHandler, ConversationHandler, CommandHandler
)
from . import actions
import re
from shared.translator import translator


def register(application: Application) -> None:
    manage_admins_text = translator.get("keyboards.helper_tools.manage_admins")

    application.add_handler(
        MessageHandler(
            filters.Regex(f"^{re.escape(manage_admins_text)}$"),
            actions.show_admin_management_menu
        )
    )

    application.add_handler(CallbackQueryHandler(actions.show_admin_management_menu, pattern="^admin_manage_list$"))
    application.add_handler(CallbackQueryHandler(actions.show_admin_detail, pattern="^admin_manage_detail_"))
    application.add_handler(CallbackQueryHandler(actions.delete_admin, pattern="^admin_manage_delete_"))
    application.add_handler(CallbackQueryHandler(actions.show_admin_services, pattern="^admin_services_list_"))
    application.add_handler(CallbackQueryHandler(actions.show_admin_services, pattern="^admin_services_page_"))



    add_admin_conv = ConversationHandler(




        name="admin_manager_add_admin_conv", persistent=True,
        entry_points=[
            CallbackQueryHandler(actions.start_add_admin, pattern="^admin_manage_add$")
        ],
        states={
            actions.GET_ADMIN_ID: [
                MessageHandler(filters.FORWARDED, actions.process_add_admin_input),
                MessageHandler(filters.TEXT & ~filters.COMMAND & filters.Regex(r"^\d+$"), actions.process_add_admin_input),
            ]
        },
        fallbacks=[
            CommandHandler("cancel", actions.cancel_add_admin),
            MessageHandler(
                filters.Regex(r"^🔙 بازگشت به منو اصلی$"),
                actions.cancel_add_admin
            ),
            MessageHandler(
                filters.TEXT & ~filters.COMMAND,
                actions.invalid_input_during_add_admin
            ),
        ],
        conversation_timeout=120,
        allow_reentry=True,
    )

    # --- Commission Settings Conversation ---
    commission_conv = ConversationHandler(
        name="admin_manager_commission_conv", persistent=True,
        entry_points=[
            CallbackQueryHandler(actions.prompt_commission_rate, pattern="^admin_set_commission_")
        ],
        states={
            actions.EDITING_ADMIN_COMMISSION: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, actions.save_admin_commission)
            ]
        },
        fallbacks=[
            CommandHandler("cancel", actions.cancel_add_admin),
        ],
        conversation_timeout=120,
        allow_reentry=True
    )

    application.add_handler(add_admin_conv)
    application.add_handler(commission_conv)