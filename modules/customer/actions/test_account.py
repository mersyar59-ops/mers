# FILE: modules/customer/actions/test_account.py
# REWRITTEN: Interactive config testing with 3 buttons (no timeout)

import random
import logging
import qrcode
import io
import html
import re
from telegram import InputMediaPhoto

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes, ConversationHandler
from telegram.constants import ParseMode
from typing import Optional
from database.models.panel_credential import PanelType

from database.crud import (
    bot_setting as crud_bot_setting,
    user as crud_user,
    user_note as crud_user_note,
    marzban_link as crud_marzban_link,
    bot_managed_user as crud_bot_managed_user,
    panel_credential as crud_panel
)
from modules.marzban.actions.add_user import add_user_to_panel_from_template
from shared.translator import translator
from shared.log_channel import send_log
from shared.auth import is_user_admin
from core.panel_api.base import PanelAPI
from core.panel_api.marzban import MarzbanPanel
from core.panel_api.sanaei import SanaeiPanel
from core.panel_api.pasarguard import PasarGuardPanel
from core.panel_api.xui import XUIPanel
from config import config

LOGGER = logging.getLogger(__name__)

# Conversation states
ASK_USERNAME = 0
SHOWING_CONFIGS = 1




def _detect_config_type(link: str) -> str:
    """Detect the type/name of a config link."""
    link_lower = link.lower()
    
    if link_lower.startswith("vless://"):
        if "reality" in link_lower:
            return "VLESS Reality"
        elif "ws" in link_lower or "websocket" in link_lower:
            return "VLESS WebSocket"
        elif "grpc" in link_lower:
            return "VLESS gRPC"
        else:
            return "VLESS TCP"
    elif link_lower.startswith("vmess://"):
        return "VMess"
    elif link_lower.startswith("trojan://"):
        return "Trojan"
    elif link_lower.startswith("ss://"):
        return "Shadowsocks"
    elif link_lower.startswith("ssr://"):
        return "ShadowsocksR"
    elif link_lower.startswith("hysteria://") or link_lower.startswith("hy://"):
        return "Hysteria"
    elif link_lower.startswith("hysteria2://") or link_lower.startswith("hy2://"):
        return "Hysteria2"
    elif link_lower.startswith("tuic://"):
        return "TUIC"
    elif link_lower.startswith("wireguard://") or link_lower.startswith("wg://"):
        return "WireGuard"
    else:
        return "Config"


def _generate_qr_image(data: str) -> Optional[io.BytesIO]:
    """Generate QR code image from string."""
    try:
        img = qrcode.make(data)
        buffer = io.BytesIO()
        img.save(buffer, 'PNG')
        buffer.seek(0)
        return buffer
    except Exception as e:
        LOGGER.error(f"Failed to generate QR code: {e}")
        return None


async def _get_api_for_panel(panel) -> Optional[PanelAPI]:
    """Factory function to create an API object for a given panel DB object."""
    try:
        credentials = {
            'api_url': panel.api_url,
            'username': panel.username,
            'password': panel.password,
            'sub_port': getattr(panel, "sub_port", None),
            'sub_path': getattr(panel, "sub_path", None),
        }

        if panel.panel_type == PanelType.MARZBAN:
            return MarzbanPanel(credentials)
        elif panel.panel_type == PanelType.PASARGUARD:
            return PasarGuardPanel(credentials)
        elif panel.panel_type == PanelType.ALIREZA:
            return XUIPanel(credentials)
        elif panel.panel_type == PanelType.SANAEI:
            return SanaeiPanel(credentials)
        else:
            LOGGER.warning(f"Unsupported panel type in test account: {panel.panel_type}")
            return None

    except Exception as e:
        LOGGER.error(f"Error creating API object for panel {panel.name}: {e}")
        return None


def _get_config_keyboard(username: str, current_index: int, total_configs: int) -> InlineKeyboardMarkup:
    """Generate keyboard for config display - 3 buttons."""
    buttons = [
        [
            InlineKeyboardButton(translator.get("customer.test_account.btn_connected"), callback_data=f"test_connected_{username}"),
            InlineKeyboardButton(translator.get("customer.test_account.btn_next"), callback_data=f"test_next_{username}_{current_index}")
        ],
        [
            InlineKeyboardButton(translator.get("customer.test_account.btn_get_sublink"), callback_data=f"test_sublink_{username}")
        ]
    ]
    return InlineKeyboardMarkup(buttons)


def _get_success_keyboard() -> InlineKeyboardMarkup:
    """Generate keyboard for success message."""
    buttons = [
        [InlineKeyboardButton(translator.get("customer.test_account.btn_guide"), callback_data="show_connection_guides")],
        [InlineKeyboardButton(translator.get("customer.test_account.btn_buy"), callback_data="customer_shop")]
    ]
    return InlineKeyboardMarkup(buttons)


def _get_failure_keyboard() -> InlineKeyboardMarkup:
    """Generate keyboard for failure message."""
    buttons = [
        [InlineKeyboardButton(translator.get("customer.test_account.btn_guide"), callback_data="show_connection_guides")]
    ]
    
    
    return InlineKeyboardMarkup(buttons)


async def handle_test_account_request(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Entry point for test account request."""
    user = update.effective_user
    chat_id = update.effective_chat.id
    query = update.callback_query

    async def reply(text):
        if query:
            await query.answer()
            await context.bot.send_message(chat_id, text)
        else:
            await update.message.reply_text(text)

    bot_settings = await crud_bot_setting.load_bot_settings()
    is_enabled = bot_settings.get('is_test_account_enabled', False)
    
    if not is_enabled:
        await reply(translator.get("customer.test_account.not_available"))
        return ConversationHandler.END

    if query and query.message:
        try:
            await query.message.delete()
        except:
            pass

    if not await is_user_admin(user.id):
        limit = bot_settings.get('test_account_limit', 1)
        received_count = await crud_user.get_user_test_account_count(user.id)
        if received_count >= limit:
            await reply(translator.get("customer.test_account.limit_reached", limit=limit))
            return ConversationHandler.END

    from shared.keyboards import get_back_to_main_menu_keyboard

    msg = translator.get("customer.test_account.prompt_for_username")
    
    if query:
        await context.bot.send_message(
            chat_id, msg,
            reply_markup=get_back_to_main_menu_keyboard()
        )
    else:
        await update.message.reply_text(
            msg,
            reply_markup=get_back_to_main_menu_keyboard()
        )
    
    return ASK_USERNAME


async def get_username_and_create_account(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Get username from user and create test account."""
    user = update.effective_user
    base_username = update.message.text.strip()
    
    # Validate username
    if not base_username or ' ' in base_username or not re.match(r"^[a-zA-Z0-9_]+$", base_username):
        from shared.keyboards import get_back_to_main_menu_keyboard
        await update.message.reply_text(
            translator.get("customer.test_account.invalid_username"),
            reply_markup=get_back_to_main_menu_keyboard()
        )
        return ASK_USERNAME

    final_username = f"{base_username}test"

    # Get active test panels
    active_test_panels = await crud_panel.get_active_test_panels()
    if not active_test_panels:
        await update.message.reply_text(translator.get("customer.test_account.not_available_now"))
        return ConversationHandler.END

    # Random panel selection
    panel_for_test = random.choice(active_test_panels)
    panel_name_for_log = panel_for_test.name
    
    # Create API object
    api = await _get_api_for_panel(panel_for_test)
    if not api:
        await update.message.reply_text(translator.get('marzban.marzban_add_user.error_generic'))
        LOGGER.error(f"Failed to create API for panel {panel_for_test.name} (Type: {panel_for_test.panel_type})")
        return ConversationHandler.END

    # Check if username exists
    try:
        existing_user = await api.get_user_data(final_username)
        if existing_user:
            await update.message.reply_text(
                translator.get("customer.test_account.username_taken", final_username=final_username),
                parse_mode=ParseMode.MARKDOWN
            )
            return ASK_USERNAME
    except Exception as e:
        LOGGER.warning(f"Error checking existing user on panel {panel_for_test.name}: {e}")

    processing_message = await update.message.reply_text(
        translator.get("customer.test_account.processing")
    )

    bot_settings = await crud_bot_setting.load_bot_settings()
    max_configs = int(bot_settings.get('test_account_max_configs', 4))
    
    try:
        hours = float(bot_settings.get('test_account_hours', 3.0))
        gb = float(bot_settings.get('test_account_gb', 1.0))
        if hours <= 0 or gb <= 0:
            raise ValueError
    except (ValueError, TypeError):
        LOGGER.warning("Invalid test account settings in DB. Using defaults (3 hours, 1 GB).")
        hours = 3.0
        gb = 1.0
        
    days_from_hours = hours / 24

    # Create user on panel
    try:
        new_user_data = await add_user_to_panel_from_template(
            api=api, 
            panel_id=panel_for_test.id,
            data_limit_gb=gb, 
            expire_days=days_from_hours, 
            username=final_username
        )
    except Exception as e:
        LOGGER.error(f"Failed to create user from template on panel {panel_for_test.name}: {e}", exc_info=True)
        new_user_data = None

    if not new_user_data:
        await processing_message.edit_text(translator.get("customer.test_account.api_failed"))
        await send_log(
            bot=context.bot, 
            text=f"🔴 API Error for Test Account\nUser: {user.id}\nUsername: `{final_username}`\nPanel: {panel_name_for_log}"
        )
        return ConversationHandler.END

    # Extract data
    marzban_username = new_user_data.get('username', final_username)
    sub_link = new_user_data.get("subscription_url", "")
    all_links = new_user_data.get("links", [])

    # Check if we have links
    if not all_links:
        await processing_message.edit_text(
            translator.get("customer.test_account.no_configs_error")
        )
        await send_log(
            bot=context.bot, 
            text=f"🔴 No configs returned for Test Account\nUser: {user.id}\nUsername: `{marzban_username}`\nPanel: {panel_name_for_log}"
        )
        return ConversationHandler.END

    # Save to database
    await crud_user.increment_user_test_account_count(user.id)
    await crud_marzban_link.create_or_update_link(marzban_username, user.id, panel_for_test.id)
    await crud_bot_managed_user.add_to_managed_list(marzban_username)
    await crud_user_note.create_or_update_user_note(
        marzban_username=marzban_username, 
        duration=round(days_from_hours, 2),
        data_limit_gb=gb, 
        price=0, 
        is_test_account=True
    )
    
    LOGGER.info(f"Test account '{marzban_username}' created. Starting interactive config flow.")

    # Store test account data in context
    context.user_data['test_account'] = {
        'username': marzban_username,
        'links': all_links[:max_configs],
        'sub_link': sub_link,
        'current_index': 0,
        'panel_name': panel_name_for_log,
        'hours': hours,
        'gb': gb,
        'chat_id': update.effective_chat.id,
        'user_id': user.id
    }

    # Delete processing message
    await processing_message.delete()

    # Send first config
    await _send_config_message(update, context, is_first=True)

    # Log to admin
    user_is_admin = await is_user_admin(user.id)
    admin_flag = " (Admin)" if user_is_admin else ""
    log_message = (
        f"🧪 *Test Account Created*{admin_flag}\n\n"
        f"👤 **User:** {user.mention_html()}\n"
        f"🆔 **ID:** `{user.id}`\n"
        f"🤖 **Account:** `{marzban_username}`\n"
        f"🖥️ **Panel:** `{panel_name_for_log}`\n"
        f"📊 **Configs:** {len(all_links)} total, showing {len(context.user_data.get('test_account', {}).get('links', []))}"

    )
    await send_log(bot=context.bot, text=log_message, parse_mode=ParseMode.HTML)
    LOGGER.info(f">>> RETURNING SHOWING_CONFIGS, user_data: {context.user_data.get('test_account', {}).keys()} <<<")

    return SHOWING_CONFIGS


async def _send_config_message(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    is_first: bool = False,
    edit_message_id: int = None
) -> None:
    """Send or edit config message (no flicker)."""
    test_data = context.user_data.get('test_account', {})
    if not test_data:
        return

    links = test_data.get('links', [])
    current_index = test_data.get('current_index', 0)
    username = test_data.get('username', '')
    total_configs = len(links)

    if current_index >= total_configs:
        return

    current_link = links[current_index]
    config_type = _detect_config_type(current_link)

    header = translator.get("customer.test_account.interactive_header") if is_first else ""
    message_text = translator.get(
        "customer.test_account.config_display",
        header=header,
        current=current_index + 1,
        total=total_configs,
        config_type=config_type,
        config_link=html.escape(current_link)
    )

    inline_keyboard = _get_config_keyboard(username, current_index, total_configs)
    qr_image = _generate_qr_image(current_link)

    chat_id = test_data.get('chat_id', update.effective_chat.id)
    last_message_id = test_data.get('last_message_id')

    # Send reply keyboard only on first config
    if is_first:
        from shared.keyboards import get_back_to_main_menu_keyboard
        await context.bot.send_message(
            chat_id=chat_id,
            text=translator.get("customer.test_account.testing_hint"),
            reply_markup=get_back_to_main_menu_keyboard()
        )

    # Edit existing message to avoid flicker
    if last_message_id:
        try:
            if qr_image:
                qr_image.seek(0)
                media = InputMediaPhoto(
                    media=qr_image,
                    caption=message_text,
                    parse_mode=ParseMode.HTML
                )
                await context.bot.edit_message_media(
                    chat_id=chat_id,
                    message_id=last_message_id,
                    media=media,
                    reply_markup=inline_keyboard
                )
            else:
                await context.bot.edit_message_caption(
                    chat_id=chat_id,
                    message_id=last_message_id,
                    caption=message_text,
                    parse_mode=ParseMode.HTML,
                    reply_markup=inline_keyboard
                )
            return
        except Exception:
            pass

    # First time (or fallback): send new
    if qr_image:
        sent_msg = await context.bot.send_photo(
            chat_id=chat_id,
            photo=qr_image,
            caption=message_text,
            parse_mode=ParseMode.HTML,
            reply_markup=inline_keyboard
        )
    else:
        sent_msg = await context.bot.send_message(
            chat_id=chat_id,
            text=message_text,
            parse_mode=ParseMode.HTML,
            reply_markup=inline_keyboard,
            disable_web_page_preview=True
        )

    context.user_data['test_account']['last_message_id'] = sent_msg.message_id


async def handle_test_connected(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Handle when user clicks 'Connected' button."""
    LOGGER.info(">>> handle_test_connected CALLED <<<")
    query = update.callback_query
    await query.answer("🎉 عالی!")
    
    test_data = context.user_data.get('test_account', {})
    
    if not test_data:
        await query.edit_message_caption(
            caption="❌ اطلاعات اکانت تست یافت نشد.",
            reply_markup=None
        )
        return ConversationHandler.END
    
    # Send success message with sub link
    await _send_sub_link_message(update, context, success=True)
    
    # Cleanup
    context.user_data.pop('test_account', None)
    
    # Return to main menu
    from shared.keyboards import get_customer_main_menu_keyboard
    user_id = update.effective_user.id
    keyboard = await get_customer_main_menu_keyboard(user_id=user_id)

    
    return ConversationHandler.END


async def handle_test_next_config(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Handle when user clicks 'Next' button."""
    LOGGER.info(">>> handle_test_connected CALLED <<<") 
    query = update.callback_query
    await query.answer()
    
    test_data = context.user_data.get('test_account', {})
    
    if not test_data:
        await query.edit_message_caption(
            caption="❌ اطلاعات اکانت تست یافت نشد.",
            reply_markup=None
        )
        return ConversationHandler.END
    
    # Increment index
    current_index = test_data.get('current_index', 0)
    links = test_data.get('links', [])
    
    next_index = current_index + 1
    
    if next_index >= len(links):
        # All configs tried, show failure message
        await _send_sub_link_message(update, context, success=False)
        
        # Cleanup
        context.user_data.pop('test_account', None)
        
        # Return to main menu
        from shared.keyboards import get_customer_main_menu_keyboard
        user_id = update.effective_user.id
        keyboard = await get_customer_main_menu_keyboard(user_id=user_id)
        await context.bot.send_message(
            chat_id=update.effective_chat.id,
            text=translator.get("general.returned_to_main_menu"),
            reply_markup=keyboard
        )
        
        return ConversationHandler.END
    
    # Update index and send next config
    context.user_data['test_account']['current_index'] = next_index
    
    last_message_id = test_data.get('last_message_id')
    await _send_config_message(update, context, is_first=False, edit_message_id=last_message_id)
    
    return SHOWING_CONFIGS


async def handle_test_get_sublink(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Handle when user clicks 'Get Sub Link' button."""
    LOGGER.info(">>> handle_test_connected CALLED <<<")
    query = update.callback_query
    await query.answer("📥 در حال ارسال لینک اشتراک...")
    
    test_data = context.user_data.get('test_account', {})
    
    if not test_data:
        await query.edit_message_caption(
            caption="❌ اطلاعات اکانت تست یافت نشد.",
            reply_markup=None
        )
        return ConversationHandler.END
    
    # Send sub link directly
    await _send_sub_link_message(update, context, success=True, direct_request=True)
    
    # Cleanup
    context.user_data.pop('test_account', None)
    
    # Return to main menu
    from shared.keyboards import get_customer_main_menu_keyboard
    user_id = update.effective_user.id
    keyboard = await get_customer_main_menu_keyboard(user_id=user_id)

    
    return ConversationHandler.END


async def _send_sub_link_message(
    update: Update, 
    context: ContextTypes.DEFAULT_TYPE, 
    success: bool,
    direct_request: bool = False
) -> None:
    """Send subscription link message."""
    test_data = context.user_data.get('test_account', {})
    
    sub_link = test_data.get('sub_link', '')
    hours = test_data.get('hours', 3)
    gb = test_data.get('gb', 1)
    chat_id = test_data.get('chat_id', update.effective_chat.id)
    last_message_id = test_data.get('last_message_id')
    
    # Delete last config message
    if last_message_id:
        try:
            await context.bot.delete_message(chat_id=chat_id, message_id=last_message_id)
        except:
            pass
    
    if success:
        if direct_request:
            message_text = translator.get(
                "customer.test_account.direct_sublink",
                hours=hours,
                gb=gb,
                sub_link=html.escape(sub_link)
            )
        else:
            message_text = translator.get(
                "customer.test_account.connection_success",
                hours=hours,
                gb=gb,
                sub_link=html.escape(sub_link)
            )
        keyboard = _get_success_keyboard()
    else:
        message_text = translator.get(
            "customer.test_account.all_configs_failed",
            sub_link=html.escape(sub_link)
        )
        keyboard = _get_failure_keyboard()
    
    # Generate QR for sub link
    qr_image = _generate_qr_image(sub_link)
    
    if qr_image:
        await context.bot.send_photo(
            chat_id=chat_id,
            photo=qr_image,
            caption=message_text,
            parse_mode=ParseMode.HTML,
            reply_markup=keyboard
        )
    else:
        await context.bot.send_message(
            chat_id=chat_id,
            text=message_text,
            parse_mode=ParseMode.HTML,
            reply_markup=keyboard,
            disable_web_page_preview=True
        )