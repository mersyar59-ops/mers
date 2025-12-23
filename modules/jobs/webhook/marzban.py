# FILE: modules/jobs/webhook/marzban.py

import logging
import hmac
import hashlib
from typing import Optional, Dict, Any
from telegram.constants import ParseMode
from telegram import InlineKeyboardMarkup, InlineKeyboardButton
from modules.jobs.config import load_jobs_config
from database.crud import marzban_link as crud_marzban_link
from database.crud import user_note as crud_user_note
from database.crud import panel_credential as crud_panel

LOGGER = logging.getLogger(__name__)


def verify_marzban_signature(payload: bytes, signature: str, secret: str) -> bool:
    """تأیید امضای webhook مرزبان"""
    if not secret:
        return True
    
    expected = hmac.new(
        secret.encode(),
        payload,
        hashlib.sha256
    ).hexdigest()
    
    return hmac.compare_digest(expected, signature)


async def process_marzban_webhook(
    data: Dict[str, Any],
    application,
    panel_id: Optional[str] = None,
    signature: str = ""
):
    """پردازش webhook از مرزبان"""
    from shared.translator import _
    # اگر داده لیست است، اولین آیتم را بگیر
    if isinstance(data, list):
        if len(data) == 0:
            LOGGER.warning("Empty webhook data received")
            return
        data = data[0]
    
    # استخراج اطلاعات
    action = data.get('action')
    username = data.get('username')
    
    if not action or not username:
        LOGGER.warning(f"Invalid Marzban webhook data: {data}")
        return
    
    LOGGER.info(f"🔔 Marzban event: {action} for {username}")
    
    # چک کردن اکانت تست - نادیده گرفته شود
    note = await crud_user_note.get_user_note(username)
    if note and note.is_test_account:
        LOGGER.debug(f"Skipping test account: {username}")
        return
    
    # پیدا کردن کاربر تلگرام متصل
    link = await crud_marzban_link.get_link_with_panel_by_username(username)
    if not link:
        LOGGER.debug(f"No telegram link found for: {username}")
        return
    
    telegram_user_id = link.telegram_user_id
    bot = application.bot
    
    # پردازش بر اساس نوع رویداد
    try:
        if action == 'user_limited':
            await _handle_user_limited(bot, telegram_user_id, username, _)
            
        elif action == 'user_expired':
            await _handle_user_expired(bot, telegram_user_id, username, _)
            
        elif action == 'user_created':
            await _handle_user_created(bot, telegram_user_id, username, data, _)
            
        elif action == 'user_updated':
            await _handle_user_updated(bot, telegram_user_id, username, data, _)
            
        elif action == 'user_deleted':
            await _handle_user_deleted(bot, telegram_user_id, username, _)
            
        else:
            LOGGER.debug(f"Unhandled Marzban action: {action}")
            
    except Exception as e:
        LOGGER.error(f"Error processing Marzban event {action}: {e}")


async def _handle_user_limited(bot, telegram_user_id: int, username: str, _):
    """حجم کاربر تمام شد"""
    message = _("webhook.marzban.data_finished", username=f"`{username}`")
    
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
    message = _("webhook.marzban.expired", username=f"`{username}`")
    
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
    LOGGER.info(f"📝 User created via Marzban: {username}")
    # می‌توانید پیام خوش‌آمدگویی بفرستید
    # فعلاً فقط لاگ می‌کنیم


async def _handle_user_updated(bot, telegram_user_id: int, username: str, data: dict, _):
    """اطلاعات کاربر تغییر کرد - چک حجم و زمان"""
    from modules.marzban.actions.constants import GB_IN_BYTES
    import datetime
    from shared.panel_utils import safe_timestamp_to_datetime
    
    user_data = data.get('user', data)
    
    # دریافت تنظیمات
    try:
        config = await load_jobs_config()
        data_threshold_gb = config.quick_check.data_warning_gb
        time_threshold_hours = config.quick_check.time_warning_hours
    except:
        data_threshold_gb = 1
        time_threshold_hours = 24
    
    # چک حجم
    data_limit = user_data.get('data_limit') or 0
    used_traffic = user_data.get('used_traffic') or 0
    
    if data_limit > 0:
        remaining_bytes = data_limit - used_traffic
        remaining_gb = remaining_bytes / GB_IN_BYTES
        
        # حجم تمام شده
        if remaining_bytes <= 0:
            message = _("webhook.marzban.data_finished", username=f"`{username}`")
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
            return
        
        # حجم کم
        if remaining_gb < data_threshold_gb:
            message = _("webhook.marzban.low_data", username=f"`{username}`", remaining=f"{remaining_gb:.2f}")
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
            return
    
    # چک زمان
    expire_ts = user_data.get('expire')
    if expire_ts and expire_ts > 0:
        expire_date = safe_timestamp_to_datetime(expire_ts)
        if expire_date:
            now = datetime.datetime.now()
            hours_left = (expire_date - now).total_seconds() / 3600
            
            # منقضی شده
            if hours_left <= 0:
                message = _("webhook.marzban.expired", username=f"`{username}`")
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
                return
            
            # زمان کم
            if hours_left < time_threshold_hours:
                days_left = int(hours_left / 24) + 1
                message = _("webhook.marzban.expiring_soon", username=f"`{username}`", days=days_left)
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
                return
    
    LOGGER.debug(f"📝 User updated via Marzban: {username} (no alert needed)")


async def _handle_user_deleted(bot, telegram_user_id: int, username: str, _):
    """کاربر حذف شد"""
    message = _("webhook.marzban.deleted", username=f"`{username}`")
    
    try:
        await bot.send_message(
            chat_id=telegram_user_id,
            text=message,
            parse_mode=ParseMode.MARKDOWN
        )
        LOGGER.info(f"✅ Sent deleted notification to {telegram_user_id} for {username}")
    except Exception as e:
        LOGGER.warning(f"Could not send deleted notification: {e}")