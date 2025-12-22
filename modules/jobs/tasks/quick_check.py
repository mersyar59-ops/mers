# FILE: modules/jobs/tasks/quick_check.py

import datetime
import logging
from typing import Dict, Any, Optional
from telegram import InlineKeyboardMarkup, InlineKeyboardButton
from telegram.constants import ParseMode

from ..base import BaseJob
from ..config import QuickCheckConfig
from ..utils.cache import get_alert_cache
from ..utils.retry import retry_async
from shared import panel_utils
from shared.panel_utils import safe_timestamp_to_datetime
from database.crud import panel_credential as crud_panel
from database.crud import marzban_link as crud_marzban_link
from database.crud import user_note as crud_user_note
from modules.marzban.actions.constants import GB_IN_BYTES

LOGGER = logging.getLogger(__name__)


class QuickCheckTask(BaseJob):
    """چک سریع کاربران در خطر - هر ۵ دقیقه"""
    
    name = "quick_check"
    
    def __init__(self, application, config: QuickCheckConfig):
        super().__init__(application)
        self.config = config
        self.cache = get_alert_cache()
    
    # پنل‌هایی که Webhook دارند و نیازی به Polling ندارند
    WEBHOOK_ENABLED_PANELS = ['marzban', 'pasarguard']
    
    async def run(self) -> Dict[str, Any]:
        stats = {'panels_checked': 0, 'users_checked': 0, 'alerts_sent': 0, 'errors': 0, 'skipped_webhook': 0}
        
        all_panels = await crud_panel.get_all_panels()
        if not all_panels:
            return stats
        
        # فیلتر کردن پنل‌هایی که Webhook دارند
        panels_to_check = []
        for panel in all_panels:  # ✅ درست
            panel_type = getattr(panel, 'panel_type', '')
            if hasattr(panel_type, 'value'):
                panel_type = panel_type.value.lower()
            else:
                panel_type = str(panel_type).lower()

            if panel_type in self.WEBHOOK_ENABLED_PANELS:
                self.logger.debug(f"Skipping {panel.name} (webhook enabled)")
                stats['skipped_webhook'] += 1
            else:
                panels_to_check.append(panel)
        
        # اگر همه پنل‌ها Webhook دارند، خروج
        if not panels_to_check:
            self.logger.info("All panels have webhook enabled. Skipping quick check.")
            return stats
        
        all_links = await crud_marzban_link.get_all_marzban_links_with_panel()
        username_to_link = {link.marzban_username: link for link in all_links}
        
        for panel in panels_to_check:  # ✅ درست
            try:
                panel_stats = await self._check_panel(panel, username_to_link)
                stats['panels_checked'] += 1
                stats['users_checked'] += panel_stats.get('users_checked', 0)
                stats['alerts_sent'] += panel_stats.get('alerts_sent', 0)
            except Exception as e:
                self.logger.error(f"Error checking panel {panel.name}: {e}")
                stats['errors'] += 1
        
        return stats
    
    @retry_async(max_retries=2, backoff=2)
    async def _check_panel(self, panel, username_to_link: dict) -> Dict[str, Any]:
        stats = {'users_checked': 0, 'alerts_sent': 0}
        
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
            
            note = await crud_user_note.get_user_note(username)
            if note and note.is_test_account:
                continue
            
            stats['users_checked'] += 1
            
            alert_type = await self._check_user_status(user)
            if alert_type:
                sent = await self._send_alert(link.telegram_user_id, username, alert_type, user)
                if sent:
                    stats['alerts_sent'] += 1
        
        return stats
    
    async def _check_user_status(self, user: dict) -> Optional[str]:
        data_limit = user.get('data_limit', 0)
        used_traffic = user.get('used_traffic', 0)
        
        if data_limit > 0:
            remaining_bytes = data_limit - used_traffic
            remaining_gb = remaining_bytes / GB_IN_BYTES
            
            if remaining_bytes <= 0:
                return 'data_finished'
            if remaining_gb < self.config.data_warning_gb:
                return 'low_data'
        
        expire_ts = user.get('expire')
        if expire_ts and expire_ts > 0:
            expire_date = safe_timestamp_to_datetime(expire_ts)
            if expire_date:
                hours_left = (expire_date - datetime.datetime.now()).total_seconds() / 3600
                if 0 < hours_left < self.config.time_warning_hours:
                    return 'expiring'
        
        return None
    
    async def _send_alert(self, telegram_user_id: int, username: str, alert_type: str, user_data: dict) -> bool:
        from shared.translator import _
        
        cache_key = f"{alert_type}_{username}"
        if self.cache.was_recently_sent(cache_key, self.config.cache_ttl_minutes):
            return False
        
        try:
            if alert_type == 'low_data':
                remaining_gb = (user_data.get('data_limit', 0) - user_data.get('used_traffic', 0)) / GB_IN_BYTES
                message = _("quick_check.low_data_alert", username=f"`{username}`", remaining=f"{remaining_gb:.2f}")
                keyboard = InlineKeyboardMarkup([[
                    InlineKeyboardButton(_("quick_check.button_buy_data"), callback_data=f"purchase_data_{username}")
                ]])
            
            elif alert_type == 'data_finished':
                message = _("quick_check.data_finished_alert", username=f"`{username}`")
                keyboard = InlineKeyboardMarkup([[
                    InlineKeyboardButton(_("quick_check.button_buy_data"), callback_data=f"purchase_data_{username}"),
                    InlineKeyboardButton(_("quick_check.button_renew"), callback_data=f"customer_renew_request_{username}")
                ]])
            
            elif alert_type == 'expiring':
                expire_ts = user_data.get('expire')
                expire_date = safe_timestamp_to_datetime(expire_ts)
                hours_left = int((expire_date - datetime.datetime.now()).total_seconds() / 3600) if expire_date else 0
                message = _("quick_check.expiring_alert", username=f"`{username}`", hours=hours_left)
                keyboard = InlineKeyboardMarkup([[
                    InlineKeyboardButton(_("quick_check.button_renew"), callback_data=f"customer_renew_request_{username}")
                ]])
            else:
                return False
            
            await self.bot.send_message(chat_id=telegram_user_id, text=message, parse_mode=ParseMode.MARKDOWN, reply_markup=keyboard)
            self.cache.mark_as_sent(cache_key)
            return True
        except Exception as e:
            self.logger.warning(f"Failed to send alert: {e}")
            return False
