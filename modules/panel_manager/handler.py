# FILE: modules/panel_manager/handler.py (COMPLETE FIX)

from telegram import Update
from telegram.ext import (
    Application, ConversationHandler, CommandHandler, CallbackQueryHandler,
    MessageHandler, filters, ContextTypes
)
from shared.keyboards import get_panel_management_keyboard
from modules.general.actions import end_conversation_and_show_menu
from shared.translator import translator
from shared.auth import admin_only_conv, admin_only
from modules.bot_settings.actions import end_conv_and_show_settings_menu
from shared.callbacks import cancel_and_remove_message

from . import actions as panel_actions
from modules.marzban.actions import template
from shared.callbacks import cancel_to_panel_management 

SET_SUB_PORT = 200
SET_SUB_BASE_URL = 202
MANAGE_PANEL_MENU = 100

async def end_conv_and_go_to_main_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Ends the conversation and returns to settings menu."""
    context.user_data.clear()
    
    from modules.bot_settings.actions import end_conv_and_show_settings_menu
    await end_conv_and_show_settings_menu(update, context)
    
    return ConversationHandler.END

def register(application: Application) -> None:
    """Registers all handlers for the Panel Manager module."""

    PANEL_MANAGEMENT_TEXT = translator.get("keyboards.settings_and_tools.panel_management")
    ADD_PANEL_TEXT = translator.get("keyboards.panel_management.add_panel")
    BACK_TO_SETTINGS_TEXT = translator.get("keyboards.panel_management.back_to_settings")
    BACK_TO_SETTINGS_REGEX = r'.*بازگشت به تنظیمات.*'
    
    BACK_TO_MAIN_REGEX = r'.*بازگشت به منوی اصلی.*'

    add_panel_conv = ConversationHandler(


        name="panel_manager_add_panel_conv", persistent=True,
        entry_points=[MessageHandler(filters.Regex(f'^{ADD_PANEL_TEXT}$'), admin_only_conv(panel_actions.start_add_panel_conv))],
        states={
            panel_actions.SELECT_PANEL_TYPE: [
                CallbackQueryHandler(panel_actions.select_panel_type, pattern=r'^add_panel_type_'),
                MessageHandler(filters.Regex(BACK_TO_MAIN_REGEX), end_conv_and_go_to_main_menu),
            ],
            panel_actions.GET_PANEL_NAME: [
                MessageHandler(filters.Regex(BACK_TO_MAIN_REGEX), end_conv_and_go_to_main_menu),
                MessageHandler(filters.TEXT & ~filters.COMMAND, panel_actions.get_panel_name),
            ],
            panel_actions.GET_API_URL: [
                MessageHandler(filters.Regex(BACK_TO_MAIN_REGEX), end_conv_and_go_to_main_menu),
                MessageHandler(filters.TEXT & ~filters.COMMAND, panel_actions.get_api_url),
            ],
            panel_actions.GET_USERNAME: [
                MessageHandler(filters.Regex(BACK_TO_MAIN_REGEX), end_conv_and_go_to_main_menu),
                MessageHandler(filters.TEXT & ~filters.COMMAND, panel_actions.get_username),
            ],
            panel_actions.GET_PASSWORD: [
                MessageHandler(filters.Regex(BACK_TO_MAIN_REGEX), end_conv_and_go_to_main_menu),
                MessageHandler(filters.TEXT & ~filters.COMMAND, panel_actions.get_password_and_save),
            ],
        },
        fallbacks=[
            MessageHandler(filters.Regex(BACK_TO_MAIN_REGEX), end_conv_and_go_to_main_menu),
            CallbackQueryHandler(panel_actions.cancel_add_panel, pattern=r'^cancel_add_panel$'),
            CommandHandler('cancel', panel_actions.cancel_add_panel),
        ],
        map_to_parent={ ConversationHandler.END: MANAGE_PANEL_MENU },
        conversation_timeout=600
    )

    template_conv = ConversationHandler(


        name="panel_manager_template_conv", persistent=True,
        entry_points=[CallbackQueryHandler(admin_only_conv(template.set_template_user_start), pattern=r'^set_template_')],
        states={
            template.SET_TEMPLATE_USER_PROMPT: [
                MessageHandler(filters.Regex(BACK_TO_MAIN_REGEX), end_conv_and_go_to_main_menu),
                MessageHandler(filters.TEXT & ~filters.COMMAND, template.set_template_user_process),
            ]
        },
        fallbacks=[
            MessageHandler(filters.Regex(BACK_TO_MAIN_REGEX), end_conv_and_go_to_main_menu),
            CommandHandler('cancel', cancel_to_panel_management),
        ],
        conversation_timeout=300
    )

    # ✅ اضافه شده: ConversationHandler برای تنظیم پورت ساب
    sub_port_conv = ConversationHandler(

        name="panel_manager_sub_port_conv", persistent=True,
        entry_points=[CallbackQueryHandler(admin_only(panel_actions.prompt_set_sub_port), pattern=r'^set_sub_port_')],
        states={
            SET_SUB_PORT: [
                MessageHandler(filters.Regex(BACK_TO_MAIN_REGEX), end_conv_and_go_to_main_menu),
                MessageHandler(filters.TEXT & ~filters.COMMAND, panel_actions.save_sub_port),
            ],
        },
        fallbacks=[
            MessageHandler(filters.Regex(BACK_TO_MAIN_REGEX), end_conv_and_go_to_main_menu),
            CommandHandler('cancel', end_conv_and_go_to_main_menu),
        ],
        map_to_parent={ ConversationHandler.END: MANAGE_PANEL_MENU },
        conversation_timeout=300
    )
    sub_base_url_conv = ConversationHandler(

        name="panel_manager_sub_base_url_conv", persistent=True,
        entry_points=[
            CallbackQueryHandler(
                admin_only(panel_actions.prompt_set_sub_base_url),
                pattern=r'^set_sub_base_url_'
            )
        ],
        states={
            SET_SUB_BASE_URL: [
                MessageHandler(filters.Regex(BACK_TO_MAIN_REGEX), end_conv_and_go_to_main_menu),
                MessageHandler(filters.Regex(BACK_TO_SETTINGS_REGEX), end_conv_and_go_to_main_menu),
                MessageHandler(filters.TEXT & ~filters.COMMAND, panel_actions.save_sub_base_url),
            ],
        },
        fallbacks=[
            MessageHandler(filters.Regex(BACK_TO_MAIN_REGEX), end_conv_and_go_to_main_menu),
            MessageHandler(filters.Regex(BACK_TO_SETTINGS_REGEX), end_conv_and_go_to_main_menu),
            CommandHandler('cancel', end_conv_and_go_to_main_menu),
        ],
        conversation_timeout=300
    )

    sub_domain_conv = ConversationHandler(


        name="panel_manager_sub_domain_conv", persistent=True,
        entry_points=[CallbackQueryHandler(admin_only(panel_actions.prompt_set_subscription), pattern=r'^set_subscription_')],
        states={
            201: [MessageHandler(filters.TEXT & ~filters.COMMAND, panel_actions.save_sub_domain)],
        },
        fallbacks=[CommandHandler('cancel', end_conv_and_go_to_main_menu)],
        map_to_parent={ ConversationHandler.END: MANAGE_PANEL_MENU },
        conversation_timeout=300
    )


    manage_panel_conv = ConversationHandler(



        name="panel_manager_manage_panel_conv", persistent=True,
        entry_points=[MessageHandler(filters.Regex(f'^{PANEL_MANAGEMENT_TEXT}$'), admin_only_conv(panel_actions.show_panel_management_menu))],
        states={
            MANAGE_PANEL_MENU: [
                MessageHandler(filters.Regex(BACK_TO_MAIN_REGEX), end_conv_and_go_to_main_menu),
                template_conv,
                add_panel_conv,
                sub_port_conv,
                sub_base_url_conv,
                sub_domain_conv,
                CallbackQueryHandler(admin_only(panel_actions.edit_panel_url_start), pattern=r'^edit_panel_url_'),
                CallbackQueryHandler(admin_only(panel_actions.cancel_edit_url), pattern=r'^cancel_edit_url$'),
                MessageHandler(
                    filters.TEXT & ~filters.COMMAND &
                    ~filters.Regex(f'^{ADD_PANEL_TEXT}$') &
                    ~filters.Regex(f'^{BACK_TO_SETTINGS_TEXT}$') &
                    ~filters.Regex(BACK_TO_MAIN_REGEX),
                    panel_actions.select_panel_from_reply
                ),
                CallbackQueryHandler(admin_only(panel_actions.check_panel_connection), pattern=r'^panel_status_'),
                CallbackQueryHandler(admin_only(panel_actions.confirm_delete_panel), pattern=r'^confirm_delete_panel_'),
                CallbackQueryHandler(admin_only(panel_actions.do_delete_panel), pattern=r'^do_delete_panel_'),
                CallbackQueryHandler(cancel_and_remove_message, pattern=r'^cancel_generic$'),
                CallbackQueryHandler(admin_only(panel_actions.toggle_test_panel_status), pattern=r'^toggle_test_panel_'),
                CallbackQueryHandler(admin_only(panel_actions.toggle_panel_visibility), pattern=r'^toggle_visibility_'),
                CallbackQueryHandler(admin_only(panel_actions.start_transfer_users), pattern=r'^transfer_users_'),
                CallbackQueryHandler(admin_only(panel_actions.confirm_transfer_users), pattern=r'^transfer_to_'),
                CallbackQueryHandler(admin_only(panel_actions.do_transfer_users), pattern=r'^do_transfer_users$'),
                CallbackQueryHandler(admin_only(template.delete_template_user), pattern=r'^delete_template_'),

            ],

        },
        fallbacks=[
            MessageHandler(filters.Regex(BACK_TO_MAIN_REGEX), end_conv_and_go_to_main_menu),
            MessageHandler(filters.Regex(f'^{BACK_TO_SETTINGS_TEXT}$'), end_conv_and_show_settings_menu),
            CommandHandler('cancel', end_conv_and_show_settings_menu),
        ],
        allow_reentry=True
    )

    application.add_handler(manage_panel_conv)