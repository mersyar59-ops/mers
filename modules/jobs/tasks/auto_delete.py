# FILE: modules/jobs/tasks/auto_delete.py

import datetime
import logging
from typing import Dict, Any, List, Tuple
from telegram.constants import ParseMode

from ..base import BaseJob
from ..config import AutoDeleteConfig
from ..utils.retry import retry_async
from shared import panel_utils
from shared.panel_utils import safe_timestamp_to_datetime
from shared.log_channel import send_log
from shared.translator import _
from database.crud import panel_credential as crud_panel
from database.crud import marzban_link as crud_marzban_link
from database.crud import user_note as crud_user_note

LOGGER = logging.getLogger(__name__)


class AutoDeleteTask(BaseJob):
    """حذف خودکار کاربران منقضی - روزی یکبار"""

    name = "auto_delete"

    def __init__(self, application, config: AutoDeleteConfig):
        super().__init__(application)
        self.config = config

    async def run(self) -> Dict[str, Any]:
        stats = {
            'checked': 0,
            'deleted': 0,
            'errors': 0
        }

        if not self.config.enabled:
            self.logger.info("Auto-delete is disabled")
            return stats

        grace_days = self.config.grace_days
        self.logger.info(f"Auto-delete starting with grace_days={grace_days}")

        # دریافت همه لینک‌های کاربران
        all_links = await crud_marzban_link.get_all_marzban_links_with_panel()
        
        if not all_links:
            self.logger.info("No linked users found")
            return stats

        # دریافت همه پنل‌ها
        all_panels = await crud_panel.get_all_panels()
        panel_map = {p.id: p for p in all_panels}

        deleted_users: List[Tuple[str, str]] = []  # (username, panel_name)

        for link in all_links:
            stats['checked'] += 1
            
            try:
                result = await self._process_user(link, panel_map, grace_days)
                
                if result == 'deleted':
                    stats['deleted'] += 1
                    panel = panel_map.get(link.panel_id)
                    panel_name = panel.name if panel else 'نامشخص'
                    deleted_users.append((link.marzban_username, panel_name))
                    
            except Exception as e:
                self.logger.error(f"Error processing {link.marzban_username}: {e}")
                stats['errors'] += 1

        # ارسال گزارش به کانال لاگ
        if deleted_users:
            await self._send_report(deleted_users)

        self.logger.info(f"Auto-delete completed: {stats}")
        return stats

    async def _process_user(self, link, panel_map: dict, grace_days: int) -> str:
        """پردازش یک کاربر برای حذف"""
        
        username = link.marzban_username
        panel_id = link.panel_id
        
        # دریافت پنل
        panel = panel_map.get(panel_id)
        if not panel:
            self.logger.warning(f"Panel {panel_id} not found for {username}")
            return 'error'

        # دریافت API پنل
        api = await panel_utils._get_api_for_panel(panel)
        if not api:
            return 'error'

        # دریافت اطلاعات کاربر از پنل
        user_data = await api.get_user_data(username)
        if not user_data:
            # کاربر در پنل وجود ندارد - فقط از دیتابیس حذف کن
            await self._delete_from_database(username)
            return 'deleted'

        # چک کردن آیا منقضی شده و grace period گذشته
        if not self._should_delete(user_data, grace_days):
            return 'not_expired'

        # حذف از پنل
        success = await self._delete_from_panel(api, username)
        
        if success:
            # حذف از دیتابیس
            await self._delete_from_database(username)
            self.logger.info(f"User {username} deleted successfully")
            return 'deleted'
        
        return 'error'

    def _should_delete(self, user_data: dict, grace_days: int) -> bool:
        """آیا کاربر باید حذف شود؟"""
        
        status = user_data.get('status', '')
        
        # فقط کاربران منقضی یا محدود شده
        if status not in ['expired', 'limited']:
            return False
        
        # چک زمان انقضا
        expire_ts = user_data.get('expire')
        if expire_ts and expire_ts > 0:
            expire_date = safe_timestamp_to_datetime(expire_ts)
            if expire_date:
                now = datetime.datetime.now()
                days_since_expire = (now - expire_date).days
                
                if days_since_expire >= grace_days:
                    return True
        
        # چک حجم (اگر حجم تمام شده)
        if status == 'limited':
            data_limit = user_data.get('data_limit') or 0
            used_traffic = user_data.get('used_traffic') or 0
            
            if data_limit > 0 and used_traffic >= data_limit:
                # حجم تمام شده - چک کن چند روز گذشته
                # برای این مورد از آخرین فعالیت استفاده می‌کنیم
                online_at = user_data.get('online_at')
                if online_at:
                    last_online = safe_timestamp_to_datetime(online_at)
                    if last_online:
                        now = datetime.datetime.now()
                        days_since_online = (now - last_online).days
                        
                        if days_since_online >= grace_days:
                            return True
        
        return False

    async def _delete_from_panel(self, api, username: str) -> bool:
        """حذف کاربر از پنل"""
        
        try:
            success, message = await api.delete_user(username)
            if success:
                self.logger.info(f"Deleted {username} from panel")
                return True
            else:
                self.logger.warning(f"Failed to delete {username} from panel: {message}")
                return False
        except Exception as e:
            self.logger.error(f"Error deleting {username} from panel: {e}")
            return False

    async def _delete_from_database(self, username: str) -> bool:
        """حذف کاربر از دیتابیس ربات"""
        
        try:
            # حذف از marzban_links (cascade به user_notes)
            await crud_marzban_link.delete_marzban_link(username)
            self.logger.info(f"Deleted {username} from database")
            return True
        except Exception as e:
            self.logger.error(f"Error deleting {username} from database: {e}")
            return False

    async def _send_report(self, deleted_users: List[Tuple[str, str]]):
        """ارسال گزارش به کانال لاگ"""
        
        report = _("auto_delete.report_title")
        report += _("auto_delete.report_body", 
                   count=len(deleted_users),
                   users="\n".join([f"  🗑️ `{u}` ({p})" for u, p in deleted_users]))
        
        await send_log(self.bot, report, parse_mode=ParseMode.MARKDOWN)