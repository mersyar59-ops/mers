# --- START OF FILE modules/general/actions.py ---
import logging
import html
import re
from typing import Optional, List, Dict, Any
from decimal import Decimal

from telegram import Update, User
from telegram.ext import ContextTypes, ConversationHandler, ApplicationHandlerStop # <--- ایمپورت مهم
from telegram.constants import ParseMode
from database.crud.admin import is_support_admin
from database.crud import user as crud_user
from database.crud.user import is_user_blocked
from database.crud import bot_setting as crud_bot_setting
from database.crud import marzban_link as crud_marzban_link
from database.crud import panel_credential as crud_panel
from config import config
from shared.auth import is_admin, admin_only, ensure_channel_membership, block_check
from modules.bot_settings.data_manager import is_bot_active
from shared.log_channel import log_new_user_joined, notify_owner_new_user
from shared.translator import _
from shared.keyboards import (
    get_customer_main_menu_keyboard,
    get_admin_main_menu_keyboard,
    get_customer_view_for_admin_keyboard
)
from modules.marzban.actions.data_manager import normalize_username
from core.panel_api.marzban import MarzbanPanel

LOGGER = logging.getLogger(__name__)

# --- TEMPORARY FIX FOR MULTI-PANEL ARCHITECTURE ---
async def get_user_data(username: str):
    """Temporary stand-in function to get user data from the first available panel."""
    all_panels = await crud_panel.get_all_panels()
    if not all_panels:
        LOGGER.warning("ACTION FAILED: No panels are configured in the database.")
        return None
    
    # Try to find user in all panels
    for panel in all_panels:
        try:
            credentials = {'api_url': panel.api_url, 'username': panel.username, 'password': panel.password}
            api = MarzbanPanel(credentials)
            user_data = await api.get_user_data(username)
            if user_data:
                user_data['panel_id'] = panel.id
                return user_data
        except Exception as e:
            LOGGER.warning(f"Failed to check panel {panel.name} for user {username}: {e}")
            continue
            
    return None
# --- END OF TEMPORARY FIX ---
async def _build_customer_profile_card(user_id: int) -> str:
    """ساخت خط خلاصه و زیبای وضعیت حساب کاربر"""
    try:
        user_data = await crud_user.get_user_with_relations(user_id)
        if not user_data:
            return ""

        # دریافت تعداد سرویس‌ها
        links = await crud_marzban_link.get_links_by_telegram_id(user_id)
        service_count = len(links)

        # فرمت پول
        wallet_balance = int(user_data.wallet_balance) if user_data.wallet_balance else 0
        wallet_str = f"{wallet_balance:,} تومان"

        # طراحی یک خط زیبا با جداکننده
        summary_line = f"💰 موجودی: {wallet_str}  |  📦 سرویس‌ها: {service_count} عدد"
        separator = "—" * 20 # یک خط تزیینی برای زیبایی بیشتر

        return f"{summary_line}\n{separator}\n\n"
    except Exception as e:
        LOGGER.error(f"Error building profile card: {e}")
        return ""
async def send_main_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """
    Sends the appropriate main menu and ends any conversation.
    Now includes a user profile card.
    """
    user = update.effective_user
    
    # تشخیص اینکه آیا این یک "بازگشت" است یا "شروع"
    message_text_content = update.message.text if update.message else ""
    back_button_text = _("keyboards.general.back_to_main_menu")
    
    is_returning = context.user_data.pop('is_rerouted_from_conv', False) or \
                   (message_text_content and back_button_text and back_button_text in message_text_content)

    if is_returning:
        message_text = _("general.returned_to_main_menu")
    else:
        # Check if user is admin
        is_admin_user = await is_admin(user.id)
        
        if is_admin_user and user.id in config.AUTHORIZED_USER_IDS:
            # پیام خوش‌آمدگویی فقط برای سوپر ادمین
            message_text = _("general.admin_welcome", first_name=html.escape(user.first_name))
        else:
            # Check for custom start text
            bot_settings = await crud_bot_setting.load_bot_settings()
            custom_start_text = bot_settings.get('start_text', '')

            # Build greeting with user name
            greeting = _("general.greeting", first_name=html.escape(user.first_name))

            if custom_start_text:
                # Replace placeholders
                message_text = greeting + custom_start_text

                # Replace {support} with support username link
                if '{support}' in message_text and config.SUPPORT_USERNAME:
                    support_link = f"@{config.SUPPORT_USERNAME}"
                    message_text = message_text.replace('{support}', support_link)
                elif '{support}' in message_text:
                    message_text = message_text.replace('{support}', '')
            else:
                message_text = _("general.welcome", first_name=html.escape(user.first_name))

    # --- ✨ ADDITION: Append Profile Card (only for customers) ✨ ---
    is_admin_user = await is_admin(user.id)
    if not is_admin_user:
        profile_card = await _build_customer_profile_card(user.id)
        if profile_card:
            message_text = profile_card + message_text
    # -----------------------------------------

    is_super_admin = user.id in config.AUTHORIZED_USER_IDS
    
    if is_super_admin and not context.user_data.get('is_admin_in_customer_view'):
        reply_markup = get_admin_main_menu_keyboard()
        if not is_returning:
            pass  # پیام اضافی حذف شد
    else:
        if context.user_data.get('is_admin_in_customer_view'):
            reply_markup = await get_customer_view_for_admin_keyboard()
        else:
            reply_markup = await get_customer_main_menu_keyboard(user.id)
        # خط اضافه شدن متن "برای شروع..." حذف شد

    target_message = update.effective_message
    if update.callback_query:
        try:
            await target_message.delete()
        except Exception: 
            pass
        await context.bot.send_message(chat_id=update.effective_chat.id, text=message_text, reply_markup=reply_markup)
    else:
        await target_message.reply_text(message_text, reply_markup=reply_markup)
        
    return ConversationHandler.END

async def _send_test_account_promo(context: ContextTypes.DEFAULT_TYPE) -> None:
    """Send promotional message for test account after 30 seconds."""
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup
    
    job_data = context.job.data
    user_id = job_data['user_id']
    
    text = _("general.test_account_promo")
    
    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton(
            _("keyboards.customer_main_menu.test_account"),
            callback_data="customer_test_account"
        )]
    ])
    
    try:
        await context.bot.send_message(
            chat_id=user_id,
            text=text,
            parse_mode=ParseMode.HTML,
            reply_markup=keyboard
        )
    except Exception as e:
        LOGGER.warning(f"Failed to send test promo to {user_id}: {e}")
@ensure_channel_membership

@block_check
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    
    # --- CHECK FOR BACK BUTTON (Emergency Stop) ---
    # اگر متن پیام "بازگشت" بود، فوراً متوقف شو و به back_to_main_menu_simple برو
    text = update.message.text if update.message else ""
    back_text = _("keyboards.general.back_to_main_menu")
    if text and (text == back_text or "بازگشت به منوی اصلی" in text):
        await back_to_main_menu_simple(update, context)
        return # اینجا ریترن میکنیم چون back_to_main_menu_simple خودش raise میکند
    # ----------------------------------------------

    is_return_from_conv = context.user_data.pop('is_rerouted_from_conv', False)

    if not is_return_from_conv:
        LOGGER.critical(f"!!!!!! [CRITICAL LOG] Fresh 'start' CALLED for user {user.id}. !!!!!!")
        if not await is_bot_active() and not await is_admin(user.id):
            await update.message.reply_markdown(_("general.bot_under_maintenance"))
            return

        try:
            is_new_user = await crud_user.add_or_update_user(user)
            if is_new_user:
                await log_new_user_joined(context.bot, user)
                await notify_owner_new_user(context.bot, user)
                
                # Schedule test account promo after 30 seconds
                context.job_queue.run_once(
                    _send_test_account_promo,
                    when=30,
                    data={'user_id': user.id},
                    name=f"test_promo_{user.id}"
                )
                
                bot_settings = await crud_bot_setting.load_bot_settings()
                welcome_gift = bot_settings.get('welcome_gift_amount', 0)
                if welcome_gift > 0:
                    await crud_user.increase_wallet_balance(user.id, Decimal(welcome_gift))
                    await crud_user.increment_welcome_gifts(user.id)
                    context.application.create_task(
                        _send_gift_message_delayed(context, user.id, welcome_gift)
                    )
        except Exception as e:
            LOGGER.error(_("errors.db_user_save_failed", user_id=user.id, error=e))

        if context.args and len(context.args) > 0:
            arg = context.args[0]
            if arg.startswith("link-"):
                parts = arg.split('-')
                # Format: link-{username}-{panel_id} or legacy link-{username}
                if len(parts) >= 3:
                    marzban_username_raw = parts[1]
                    try:
                        panel_id_to_link = int(parts[-1])
                    except ValueError:
                        panel_id_to_link = None
                        marzban_username_raw = arg.split('-', 1)[1]
                else:
                    marzban_username_raw = arg.split('-', 1)[1]
                    panel_id_to_link = None

                marzban_username_normalized = normalize_username(marzban_username_raw)
                user_panel_data = await get_user_data(marzban_username_normalized)

                if not user_panel_data:
                    await update.message.reply_text(_("marzban.linking.user_not_found"))
                else:
                    if not panel_id_to_link:
                        panel_id_to_link = user_panel_data.get('panel_id')
                    if not panel_id_to_link:
                        all_panels = await crud_panel.get_all_panels()
                        if all_panels: panel_id_to_link = all_panels[0].id
                    
                    if panel_id_to_link:
                        # Check if already linked to another user
                        existing_owner = await crud_marzban_link.get_telegram_id_by_marzban_username(marzban_username_normalized)
                        if existing_owner and existing_owner != user.id:
                            await update.message.reply_text(_("marzban.linking.already_linked"))
                            context.args.clear()
                            return

                        success = await crud_marzban_link.create_or_update_link(marzban_username_normalized, user.id, panel_id_to_link)
                        if success:
                            safe_username = html.escape(marzban_username_raw)
                            await update.message.reply_text(
                                _("marzban.linking.link_successful", username=safe_username),
                                parse_mode=ParseMode.HTML,
                                reply_markup=await get_customer_main_menu_keyboard(user.id)
                            )
                            await notify_admins_on_link(context, user, marzban_username_raw)
                        else:
                            await update.message.reply_text(_("marzban.linking.link_error"))
                context.args.clear()
                return

            elif arg.startswith("details_"):
                from modules.marzban.actions import display
                if await is_admin(user.id):
                    await display.handle_deep_link_details(update, context)
                    return 

    await send_main_menu(update, context)


@admin_only
async def switch_to_customer_view(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    context.user_data['is_admin_in_customer_view'] = True
    await update.message.reply_text(
        _("general.views.switched_to_customer"),
        reply_markup=await get_customer_view_for_admin_keyboard(),
        parse_mode=ParseMode.MARKDOWN
    )

@admin_only
async def switch_to_admin_view(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    context.user_data.pop('is_admin_in_customer_view', 'None')
    await update.message.reply_text(
        _("general.views.switched_to_admin"),
        reply_markup=get_admin_main_menu_keyboard(), parse_mode=ParseMode.MARKDOWN
    )
    
async def show_my_id(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user_id = update.effective_user.id
    message_text = _("general.your_telegram_id", user_id=user_id)
    await update.message.reply_text(message_text, parse_mode=ParseMode.MARKDOWN)


async def end_conv_and_reroute(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """
    Central hub for handling text buttons when a user is stuck or navigating.
    """
    from modules.customer.actions import panel, service, guide
    text = update.message.text
    LOGGER.info(f"--- Reroute triggered by: '{text}' ---")

    # Delete wallet inline panel if exists
    wallet_msg = context.user_data.pop('wallet_panel_message', None)
    if wallet_msg:
        try:
            await wallet_msg.delete()
        except Exception:
            pass

    # Delete active inline menu (service list, etc.) if exists
    from shared.keyboards import delete_active_inline_menu
    await delete_active_inline_menu(context, update.effective_user.id)

    shop_button_text = _("keyboards.customer_main_menu.shop")
    services_button_text = _("keyboards.customer_main_menu.my_services")
    guide_button_text = _("keyboards.customer_main_menu.connection_guide")
    back_button_text = _("keyboards.general.back_to_main_menu")

    if text == back_button_text or "بازگشت به منوی اصلی" in str(text):
        await back_to_main_menu_simple(update, context)
        return ConversationHandler.END

    # برای shop و guide که conversation ندارن
    if text == shop_button_text:
        await panel.show_customer_panel(update, context)
        return ConversationHandler.END


async def notify_admins_on_link(context: ContextTypes.DEFAULT_TYPE, customer: User, marzban_username: str):
    message = _(
        "general.linking_admin_notification", 
        customer_name=html.escape(customer.full_name), 
        customer_id=customer.id, 
        username=html.escape(marzban_username)
    )
    for admin_id in config.AUTHORIZED_USER_IDS:
        try:
            await context.bot.send_message(chat_id=admin_id, text=message, parse_mode=ParseMode.HTML)
        except Exception as e:
            LOGGER.error(f"Failed to send linking notification to admin {admin_id}: {e}")


async def handle_deep_link(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    args = context.args
    if args and len(args) > 0 and args[0].startswith("link-"):
        # ... (Deep link logic remains same) ...
        pass
    await start(update, context)


# --- COMPATIBILITY FUNCTIONS ---

async def end_conversation_and_show_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data['is_rerouted_from_conv'] = True
    await send_main_menu(update, context)
    return ConversationHandler.END

async def end_conversation_and_show_main_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    return await end_conversation_and_show_menu(update, context)


async def close_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    try:
        await query.message.delete()
    except Exception:
        pass


async def back_to_main_menu_simple(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """
    Handles the main menu button click.
    Super Admin -> Admin Panel.
    Everyone else (including Support Admin) -> Customer Menu.
    """
    user = update.effective_user
    
    # ذخیره حالت نمای مشتری برای سوپر ادمین
    was_in_customer_view = context.user_data.get('is_admin_in_customer_view', False)
    
    context.user_data.clear()

        # Clear persistent session from database
    try:
        from database.crud import user_session as crud_session
        await crud_session.clear_session(user.id)
    except Exception:
        pass
    
    is_super_admin = user.id in config.AUTHORIZED_USER_IDS
    
    if is_super_admin:
        if was_in_customer_view:
            # سوپر ادمین در حال تست -> منوی مشتری
            context.user_data['is_admin_in_customer_view'] = True
            reply_markup = await get_customer_view_for_admin_keyboard()
        else:
            # سوپر ادمین عادی -> منوی مدیریت
            reply_markup = get_admin_main_menu_keyboard()
    else:
        # *** تغییر مهم اینجاست ***
        # همه افراد دیگر (کاربر عادی + ادمین پشتیبان) به منوی مشتری می‌روند.
        # ادمین پشتیبان دکمه ورود به پنلش را در همین منو خواهد دید.
        reply_markup = await get_customer_main_menu_keyboard(user.id)

    await update.message.reply_text(
        _("general.returned_to_main_menu"),
        reply_markup=reply_markup
    )

    raise ApplicationHandlerStop
async def _send_gift_message_delayed(context: ContextTypes.DEFAULT_TYPE, user_id: int, amount: int):
    """Send welcome gift message with delay and big formatting."""
    import asyncio
    await asyncio.sleep(3)
    
    # Get custom gift text from settings
    bot_settings = await crud_bot_setting.load_bot_settings()
    custom_gift_text = bot_settings.get('gift_text', '')
    
    if custom_gift_text:
        gift_message = custom_gift_text.replace('{amount}', f"{amount:,}")
    else:
        gift_message = _("general.welcome_gift_message", amount=f"{amount:,}")
    try:
        await context.bot.send_message(chat_id=user_id, text=gift_message, parse_mode=ParseMode.MARKDOWN)
    except Exception as e:
        LOGGER.warning(f"Failed to send welcome gift message to {user_id}: {e}")

        