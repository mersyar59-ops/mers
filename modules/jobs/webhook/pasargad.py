# FILE: modules/jobs/webhook/pasargad.py

import logging
import hmac
import hashlib
from typing import Optional, Dict, Any
from telegram.constants import ParseMode
from telegram import InlineKeyboardMarkup, InlineKeyboardButton

from database.crud import marzban_link as crud_marzban_link
from database.crud import user_note as crud_user_note
from database.crud import panel_credential as crud_panel

LOGGER = logging.getLogger(__name__)


def verify_pasargad_signature(payload: bytes, signature: str, secret: str) -> bool:
    """تأیید امضای webhook پاسارگاد"""
    if not secret:
        return True
    
    expected = hmac.new(
        secret.encode(),
        payload,
        hashlib.sha256
    ).hexdigest()
    
    return hmac.compare_digest(expected, signature)


async def process_pasargad_webhook(
    data: Dict[str, Any],
    application,
    panel_id: Optional[str] = None,
    signature: str = ""
):
    """پردازش webhook از پاسارگاد"""
    from shared.translator import _
    
    # استخراج اطلاعات - فرمت پاسارگاد
    # توجه: فرمت دقیق باید از مستندات پاسارگاد بررسی شود
    action = data.get('action') or data.get('event') or data.get('type')
    username = data.get('username') or data.get('user', {}).get('username')
    
    if not action or not username:
        LOGGER.warning(f"Invalid Pasargad webhook data: {data}")
        return
    
    LOGGER.info(f"🔔 Pasargad event: {action} for {username}")
    
    # چک کردن اکانت تست - نادیده گرفته شود
    note = await crud_user_note.get_user_note(username)
    if note and note.is_test_account:
        LOGGER.debug(f"Skipping test account: {username}")
        return
    
    # پیدا کردن کاربر تلگرام متصل
    link = await crud_marzban_link.get_link_by_username(username)
    if not link:
        LOGGER.debug(f"No telegram link found for: {username}")
        return
    
    telegram_user_id = link.telegram_user_id
    bot = application.bot
    
    # پردازش بر اساس نوع رویداد
    try:
        # رویدادهای پاسارگاد
        if action in ['user_limited', 'limited', 'data_finished']:
            await _handle_user_limited(bot, telegram_user_id, username, _)
            
        elif action in ['user_expired', 'expired', 'status_change']:
            status = data.get('status') or data.get('user', {}).get('status')
            if status in ['expired', 'disabled']:
                await _handle_user_expired(bot, telegram_user_id, username, _)
            
        elif action in ['user_created', 'created', 'create']:
            await _handle_user_created(bot, telegram_user_id, username, data, _)
            
        elif action in ['user_deleted', 'deleted', 'delete']:
            await _handle_user_deleted(bot, telegram_user_id, username, _)
            
        elif action in ['days_left', 'expiring_soon']:
            days = data.get('days_left') or data.get('days', 0)
            await _handle_expiring_soon(bot, telegram_user_id, username, days, _)
            
        elif action in ['percentage_reached', 'low_data']:
            percentage = data.get('percentage') or data.get('usage_percent', 0)
            await _handle_low_data(bot, telegram_user_id, username, percentage, _)
            
        else:
            LOGGER.debug(f"Unhandled Pasargad action: {action}")
            
    except Exception as e:
        LOGGER.error(f"Error processing Pasargad event {action}: {e}")


async def _handle_user_limited(bot, telegram_user_id: int, username: str, _):
    """حجم کاربر تمام شد"""
    message = _("webhook.pasargad.data_finished", username=f"`{username}`")
    
    keyboard = InlineKeyboardMarkup([[
        InlineKeyboardButton(
            _("webhook.buttons.buy_data"),
            callback_data=f"purchase_data_{username}"
        ),
        InlineKeyboardButton(
            _("webhook.buttons.renew"),
            callback_data=f"customer_renew_request_{username}"
        )
    ]])
    
    await bot.send_message(
        chat_id=telegram_user_id,
        text=message,
        parse_mode=ParseMode.MARKDOWN,
        reply_markup=keyboard
    )
    LOGGER.info(f"✅ Sent data_finished alert to {telegram_user_id} for {username}")


async def _handle_user_expired(bot, telegram_user_id: int, username: str, _):
    """سرویس کاربر منقضی شد"""
    message = _("webhook.pasargad.expired", username=f"`{username}`")
    
    keyboard = InlineKeyboardMarkup([[
        InlineKeyboardButton(
            _("webhook.buttons.renew"),
            callback_data=f"customer_renew_request_{username}"
        )
    ]])
    
    await bot.send_message(
        chat_id=telegram_user_id,
        text=message,
        parse_mode=ParseMode.MARKDOWN,
        reply_markup=keyboard
    )
    LOGGER.info(f"✅ Sent expired alert to {telegram_user_id} for {username}")


async def _handle_user_created(bot, telegram_user_id: int, username: str, data: dict, _):
    """کاربر جدید ساخته شد"""
    LOGGER.info(f"📝 User created via Pasargad: {username}")


async def _handle_user_deleted(bot, telegram_user_id: int, username: str, _):
    """کاربر حذف شد"""
    message = _("webhook.pasargad.deleted", username=f"`{username}`")
    
    try:
        await bot.send_message(
            chat_id=telegram_user_id,
            text=message,
            parse_mode=ParseMode.MARKDOWN
        )
        LOGGER.info(f"✅ Sent deleted notification to {telegram_user_id} for {username}")
    except Exception as e:
        LOGGER.warning(f"Could not send deleted notification: {e}")


async def _handle_expiring_soon(bot, telegram_user_id: int, username: str, days: int, _):
    """سرویس در حال انقضاست"""
    message = _("webhook.pasargad.expiring_soon", username=f"`{username}`", days=days)
    
    keyboard = InlineKeyboardMarkup([[
        InlineKeyboardButton(
            _("webhook.buttons.renew"),
            callback_data=f"customer_renew_request_{username}"
        )
    ]])
    
    await bot.send_message(
        chat_id=telegram_user_id,
        text=message,
        parse_mode=ParseMode.MARKDOWN,
        reply_markup=keyboard
    )
    LOGGER.info(f"✅ Sent expiring_soon alert to {telegram_user_id} for {username}")


async def _handle_low_data(bot, telegram_user_id: int, username: str, percentage: int, _):
    """حجم کم است"""
    message = _("webhook.pasargad.low_data", username=f"`{username}`", percentage=percentage)
    
    keyboard = InlineKeyboardMarkup([[
        InlineKeyboardButton(
            _("webhook.buttons.buy_data"),
            callback_data=f"purchase_data_{username}"
        )
    ]])
    
    await bot.send_message(
        chat_id=telegram_user_id,
        text=message,
        parse_mode=ParseMode.MARKDOWN,
        reply_markup=keyboard
    )
    LOGGER.info(f"✅ Sent low_data alert to {telegram_user_id} for {username}")