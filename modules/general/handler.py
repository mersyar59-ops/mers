# FILE: modules/general/handler.py (FINAL CORRECTED VERSION)

from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    TypeHandler,
    filters,
    ApplicationHandlerStop,
    CallbackQueryHandler
)
from shared.translator import translator
from modules.bot_settings.data_manager import is_bot_active
from config import config

from .actions import (
    start,
    show_my_id,
    switch_to_admin_view,
    close_message,
    back_to_main_menu_simple
)

MAINTENANCE_MESSAGE = (
    "**🛠 ربات در حال تعمیر و به‌روزرسانی است**\n\n"
    "در حال حاضر امکان پاسخگویی وجود ندارد. لطفاً کمی بعد دوباره تلاش کنید.\n\n"
    "از شکیبایی شما سپاسگزاریم."
)

async def maintenance_gatekeeper(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """
    A powerful gatekeeper that runs before any other handler (group=-1).
    It checks if the bot is in maintenance mode and blocks all non-admin users.
    """
    if await is_bot_active():
        return

    user = update.effective_user
    if user and user.id in config.AUTHORIZED_USER_IDS:
        return

    if update.callback_query:
        await update.callback_query.answer(translator.get("errors.maintenance_mode_active"), show_alert=True)
    elif update.message:
        await update.message.reply_markdown(MAINTENANCE_MESSAGE)

    raise ApplicationHandlerStop
async def forced_join_gatekeeper(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """
    Gatekeeper that checks channel membership for ALL users including support admins.
    Only Super Admins (from .env) are exempt.
    Runs after maintenance check (group=0).
    """
    from database.crud import bot_setting as crud_bot_setting
    from telegram import error, InlineKeyboardButton, InlineKeyboardMarkup
    
    user = update.effective_user
    if not user:
        return
    
    if user.id in config.AUTHORIZED_USER_IDS:
        return
    
    settings = await crud_bot_setting.load_bot_settings()
    is_enabled = settings.get('is_forced_join_active', False)
    
    if not is_enabled:
        return
    
    channel_username = settings.get('forced_join_channel')
    if not channel_username:
        return
    
    try:
        member = await context.bot.get_chat_member(chat_id=f"@{channel_username}", user_id=user.id)
        if member.status in ['member', 'administrator', 'creator']:
            return  
    except (error.BadRequest, error.Forbidden) as e:
        return
    except Exception as e:
        return
    
    message_text = translator.get("general.forced_join_message", channel=f"@{channel_username}")
    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton(translator.get("keyboards.forced_join.join_channel_button"), url=f"https://t.me/{channel_username}")],
        [InlineKeyboardButton(translator.get("keyboards.forced_join.check_membership_button"), callback_data="check_join_status")]
    ])
    
    if update.callback_query:
        await update.callback_query.answer(translator.get("general.errors.not_joined_yet"), show_alert=True)
        try:
            await update.callback_query.message.edit_text(text=message_text, reply_markup=keyboard, parse_mode='HTML')
        except:
            pass
    elif update.message:
        await update.message.reply_html(text=message_text, reply_markup=keyboard)
    
    raise ApplicationHandlerStop

def register_gatekeeper(application: Application):
    """Registers gatekeepers that must run before everything."""
    application.add_handler(TypeHandler(Update, maintenance_gatekeeper), group=-2)
    application.add_handler(TypeHandler(Update, forced_join_gatekeeper), group=-1)

def register_commands(application: Application):
    """Registers general commands and message handlers that should have lower priority."""

    back_texts = [
        translator.get("keyboards.settings_and_tools.back_to_main_menu"),
        translator.get("keyboards.general.back_to_main_menu"),
        "🔙 بازگشت به منوی اصلی" 
    ]

    back_buttons = [t for t in back_texts if t]

    if back_buttons:
        application.add_handler(
            MessageHandler(
                filters.Text(back_buttons) & filters.User(user_id=config.AUTHORIZED_USER_IDS),
                back_to_main_menu_simple
            ),
            group=0  
        )
    # ------------------------------------------------------

    # --- CORE COMMANDS ---
    application.add_handler(CommandHandler("start", start), group=1)
    application.add_handler(CommandHandler("myid", show_my_id), group=1)

    # --- CALLBACK QUERY HANDLERS ---
    application.add_handler(CallbackQueryHandler(start, pattern=r'^check_join_status$'), group=1)
    application.add_handler(CallbackQueryHandler(close_message, pattern=r'^close_message$'), group=1)

    # --- ADMIN-SPECIFIC HANDLERS ---
    back_to_admin_text = translator.get("keyboards.general.back_to_admin_panel")
    if back_to_admin_text:
        application.add_handler(MessageHandler(
            filters.Text([back_to_admin_text]) & filters.User(user_id=config.AUTHORIZED_USER_IDS),
            switch_to_admin_view
        ), group=1)
