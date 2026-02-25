"""
Quick Check Task - بررسی وضعیت کاربران و ارسال هشدار
هر ۵ دقیقه اجرا می‌شود - از دیتابیس برای جلوگیری از تکرار استفاده می‌کند
"""

import datetime
import logging
from typing import Dict, Any, Optional
from telegram import InlineKeyboardMarkup, InlineKeyboardButton
from telegram.constants import ParseMode

from ..base import BaseJob
from ..config import QuickCheckConfig
from ..utils.retry import retry_async
from shared import panel_utils
from shared.panel_utils import safe_timestamp_to_datetime
from database.crud import panel_credential as crud_panel
from database.crud import marzban_link as crud_marzban_link
from database.crud import user_note as crud_user_note
from database.crud import user_alert as crud_alert
from database.models.user_alert import AlertType
from modules.marzban.actions.constants import GB_IN_BYTES

LOGGER = logging.getLogger(__name__)


class Thresholds:
    # VOLUME_LOW_GB از config خوانده می‌شود
    VOLUME_CRITICAL_GB = 0.2
    TIME_LOW_HOURS = 48
    TIME_CRITICAL_HOURS = 12
    
    NO_REPEAT = {
        AlertType.VOLUME_LOW: 9999,       # فقط یکبار
        AlertType.VOLUME_CRITICAL: 9999,  # فقط یکبار
        AlertType.VOLUME_FINISHED: 9999,  # فقط یکبار
        AlertType.TIME_LOW: 24,
        AlertType.TIME_CRITICAL: 12,
        AlertType.TIME_EXPIRED: 6,
    }


class QuickCheckTask(BaseJob):
    """چک سریع کاربران در خطر - هر ۵ دقیقه"""

    name = "quick_check"

    def __init__(self, application, config: QuickCheckConfig):
        super().__init__(application)
        self.config = config

    async def run(self) -> Dict[str, Any]:
        stats = {
            'panels_checked': 0,
            'users_checked': 0,
            'alerts_sent': 0,
            'skipped': 0,
            'errors': 0
        }

        all_panels = await crud_panel.get_all_panels()
        if not all_panels:
            return stats

        all_links = await crud_marzban_link.get_all_marzban_links_with_panel()
        username_to_link = {link.marzban_username: link for link in all_links}

        for panel in all_panels:
            try:
                panel_stats = await self._check_panel(panel, username_to_link)
                stats['panels_checked'] += 1
                stats['users_checked'] += panel_stats.get('users_checked', 0)
                stats['alerts_sent'] += panel_stats.get('alerts_sent', 0)
                stats['skipped'] += panel_stats.get('skipped', 0)
            except Exception as e:
                self.logger.error(f"Error checking panel {panel.name}: {e}")
                stats['errors'] += 1

        self.logger.info(f"Quick check completed: {stats}")
        return stats

    @retry_async(max_retries=2, backoff=2)
    async def _check_panel(self, panel, username_to_link: dict) -> Dict[str, Any]:
        stats = {'users_checked': 0, 'alerts_sent': 0, 'skipped': 0}

        api = await panel_utils._get_api_for_panel(panel)
        if not api:
            return stats

        users = await api.get_all_users()
        if users is None:
            return stats

        for user in users:
            username = user.get('username')
            if not username:
                continue

            status = user.get('status', '')
            if status not in ['active', 'limited']:
                continue

            link = username_to_link.get(username)
            if not link:
                continue

            if link.panel_id != panel.id:
                continue

            note = await crud_user_note.get_user_note(username)
            if note and note.is_test_account:
                continue

            stats['users_checked'] += 1

            result = await self._check_and_alert(
                telegram_id=link.telegram_user_id,
                username=username,
                panel_id=panel.id,
                user_data=user
            )
            
            stats['alerts_sent'] += result.get('sent', 0)
            stats['skipped'] += result.get('skipped', 0)

        return stats

    async def _check_and_alert(
        self,
        telegram_id: int,
        username: str,
        panel_id: int,
        user_data: dict
    ) -> Dict[str, int]:
        """بررسی وضعیت و ارسال هشدار در صورت نیاز"""
        
        result = {'sent': 0, 'skipped': 0}
        
        volume_alert = self._get_volume_alert_type(user_data)
        if volume_alert:
            sent = await self._send_alert_if_needed(
                telegram_id, username, panel_id, volume_alert, user_data
            )
            if sent:
                result['sent'] += 1
            else:
                result['skipped'] += 1
        
        time_alert = self._get_time_alert_type(user_data)
        if time_alert:
            sent = await self._send_alert_if_needed(
                telegram_id, username, panel_id, time_alert, user_data
            )
            if sent:
                result['sent'] += 1
            else:
                result['skipped'] += 1
        
        return result

    def _get_volume_alert_type(self, user_data: dict) -> Optional[AlertType]:
        data_limit = user_data.get('data_limit') or 0
        used_traffic = user_data.get('used_traffic') or 0
        
        if data_limit <= 0:
            return None
        
        remaining_bytes = data_limit - used_traffic
        remaining_gb = remaining_bytes / GB_IN_BYTES
        
        # آستانه حجم کم از تنظیمات
        volume_low_threshold = self.config.data_warning_gb
        
        if remaining_bytes <= 0:
            return AlertType.VOLUME_FINISHED
        elif remaining_gb < Thresholds.VOLUME_CRITICAL_GB:
            return AlertType.VOLUME_CRITICAL
        elif remaining_gb < volume_low_threshold:
            return AlertType.VOLUME_LOW
        
        return None

    def _get_time_alert_type(self, user_data: dict) -> Optional[AlertType]:
        """تعیین نوع هشدار زمان"""
        
        expire_ts = user_data.get('expire')
        if not expire_ts or expire_ts <= 0:
            return None
        
        expire_date = safe_timestamp_to_datetime(expire_ts)
        if not expire_date:
            return None
        
        hours_left = (expire_date - datetime.datetime.now()).total_seconds() / 3600
        
        if hours_left <= 0:
            return AlertType.TIME_EXPIRED
        elif hours_left < Thresholds.TIME_CRITICAL_HOURS:
            return AlertType.TIME_CRITICAL
        elif hours_left < Thresholds.TIME_LOW_HOURS:
            return AlertType.TIME_LOW
        
        return None

    async def _send_alert_if_needed(
        self,
        telegram_id: int,
        username: str,
        panel_id: int,
        alert_type: AlertType,
        user_data: dict
    ) -> bool:
        """ارسال هشدار اگر قبلاً ارسال نشده"""
        
        no_repeat_hours = Thresholds.NO_REPEAT.get(alert_type, 24)
        
        already_sent = await crud_alert.was_alert_sent(
            telegram_id=telegram_id,
            panel_username=username,
            panel_id=panel_id,
            alert_type=alert_type,
            hours=no_repeat_hours
        )
        
        if already_sent:
            return False
        
        try:
            message, keyboard = self._build_alert_message(alert_type, username, user_data)
            
            await self.bot.send_message(
                chat_id=telegram_id,
                text=message,
                parse_mode=ParseMode.MARKDOWN,
                reply_markup=keyboard
            )
            
            value = self._get_alert_value(alert_type, user_data)
            await crud_alert.record_alert(
                telegram_id=telegram_id,
                panel_username=username,
                panel_id=panel_id,
                alert_type=alert_type,
                value=value
            )
            
            self.logger.info(f"Alert sent: {telegram_id} - {alert_type.value} - {username}")
            return True
            
        except Exception as e:
            self.logger.warning(f"Failed to send alert to {telegram_id}: {e}")
            return False

    def _build_alert_message(
        self,
        alert_type: AlertType,
        username: str,
        user_data: dict
    ) -> tuple:
        """ساخت متن و کیبورد هشدار"""
        from shared.translator import _
        
        keyboard = None
        
        if alert_type == AlertType.VOLUME_LOW:
            remaining_gb = self._calc_remaining_gb(user_data)
            message = _("jobs.quick_check.low_data_alert", 
                       username=f"`{username}`", 
                       remaining=f"{remaining_gb:.2f}")
            keyboard = self._make_keyboard_buy_data(username)
            
        elif alert_type == AlertType.VOLUME_CRITICAL:
            remaining_gb = self._calc_remaining_gb(user_data)
            message = _("jobs.quick_check.critical_data_alert",
                       username=f"`{username}`",
                       remaining=f"{remaining_gb:.2f}")
            keyboard = self._make_keyboard_buy_data(username)
            
        elif alert_type == AlertType.VOLUME_FINISHED:
            message = _("jobs.quick_check.data_finished_alert", 
                       username=f"`{username}`")
            keyboard = self._make_keyboard_both(username)
            
        elif alert_type == AlertType.TIME_LOW:
            hours = self._calc_remaining_hours(user_data)
            message = _("jobs.quick_check.expiring_alert",
                       username=f"`{username}`",
                       hours=int(hours))
            keyboard = self._make_keyboard_renew(username)
            
        elif alert_type == AlertType.TIME_CRITICAL:
            hours = self._calc_remaining_hours(user_data)
            message = _("jobs.quick_check.critical_time_alert",
                       username=f"`{username}`",
                       hours=int(hours))
            keyboard = self._make_keyboard_renew(username)
            
        elif alert_type == AlertType.TIME_EXPIRED:
            message = _("jobs.quick_check.expired_alert", 
                       username=f"`{username}`")
            keyboard = self._make_keyboard_renew(username)
        else:
            message = "⚠️"
            
        return message, keyboard

    def _make_keyboard_buy_data(self, username: str) -> InlineKeyboardMarkup:
        """کیبورد خرید حجم"""
        from shared.translator import _
        return InlineKeyboardMarkup([[
            InlineKeyboardButton(
                _("jobs.quick_check.button_buy_data"),
                callback_data=f"purchase_data_{username}"
            )
        ]])

    def _make_keyboard_renew(self, username: str) -> InlineKeyboardMarkup:
        """کیبورد تمدید"""
        from shared.translator import _
        return InlineKeyboardMarkup([[
            InlineKeyboardButton(
                _("jobs.quick_check.button_renew"),
                callback_data=f"customer_renew_request_{username}"
            )
        ]])

    def _make_keyboard_both(self, username: str) -> InlineKeyboardMarkup:
        """کیبورد خرید حجم و تمدید"""
        from shared.translator import _
        return InlineKeyboardMarkup([[
            InlineKeyboardButton(
                _("jobs.quick_check.button_buy_data"),
                callback_data=f"purchase_data_{username}"
            ),
            InlineKeyboardButton(
                _("jobs.quick_check.button_renew"),
                callback_data=f"customer_renew_request_{username}"
            )
        ]])

    def _calc_remaining_gb(self, user_data: dict) -> float:
        """محاسبه حجم باقیمانده به گیگابایت"""
        data_limit = user_data.get('data_limit') or 0
        used_traffic = user_data.get('used_traffic') or 0
        return (data_limit - used_traffic) / GB_IN_BYTES

    def _calc_remaining_hours(self, user_data: dict) -> float:
        """محاسبه ساعات باقیمانده"""
        expire_ts = user_data.get('expire')
        if not expire_ts:
            return 0
        expire_date = safe_timestamp_to_datetime(expire_ts)
        if not expire_date:
            return 0
        return (expire_date - datetime.datetime.now()).total_seconds() / 3600

    def _get_alert_value(self, alert_type: AlertType, user_data: dict) -> str:
        """مقدار برای ثبت در دیتابیس"""
        if alert_type in [AlertType.VOLUME_LOW, AlertType.VOLUME_CRITICAL, AlertType.VOLUME_FINISHED]:
            return f"{self._calc_remaining_gb(user_data):.2f} GB"
        else:
            return f"{self._calc_remaining_hours(user_data):.1f} hours"