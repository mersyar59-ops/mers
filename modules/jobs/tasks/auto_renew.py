# FILE: modules/jobs/tasks/auto_renew.py

import datetime
import logging
from typing import Dict, Any, Optional
from telegram.constants import ParseMode

from ..base import BaseJob
from ..config import AutoRenewConfig
from ..utils.retry import retry_async
from shared import panel_utils
from shared.panel_utils import safe_timestamp_to_datetime
from shared.log_channel import send_log
from shared.translator import _
from database.crud import panel_credential as crud_panel
from database.crud import marzban_link as crud_marzban_link
from database.crud import user_note as crud_user_note
from database.crud import user as crud_user

LOGGER = logging.getLogger(__name__)

# ۲۴ ساعت = زمان قبل از انقضا برای تمدید خودکار
AUTO_RENEW_HOURS_BEFORE = 24


class AutoRenewTask(BaseJob):
    """تمدید خودکار کاربران - روزی یکبار"""

    name = "auto_renew"

    def __init__(self, application, config: AutoRenewConfig):
        super().__init__(application)
        self.config = config

    async def run(self) -> Dict[str, Any]:
        stats = {
            'checked': 0,
            'renewed': 0,
            'insufficient_funds': 0,
            'no_plan_info': 0,
            'errors': 0
        }

        if not self.config.enabled:
            self.logger.info("Auto-renew is disabled")
            return stats

        # دریافت همه لینک‌هایی که تمدید خودکار فعال دارند
        auto_renew_links = await crud_marzban_link.get_all_auto_renew_links()
        
        if not auto_renew_links:
            self.logger.info("No users with auto-renew enabled")
            return stats

        self.logger.info(f"Found {len(auto_renew_links)} users with auto-renew enabled")

        # دریافت همه پنل‌ها
        all_panels = await crud_panel.get_all_panels()
        panel_map = {p.id: p for p in all_panels}

        renewed_users = []
        failed_users = []

        for link in auto_renew_links:
            stats['checked'] += 1
            
            try:
                result = await self._process_user(link, panel_map)
                
                if result == 'renewed':
                    stats['renewed'] += 1
                    renewed_users.append(link.marzban_username)
                elif result == 'insufficient_funds':
                    stats['insufficient_funds'] += 1
                    failed_users.append((link.marzban_username, 'کیف پول ناکافی'))
                elif result == 'no_plan_info':
                    stats['no_plan_info'] += 1
                elif result == 'not_expiring':
                    pass  # هنوز زمان تمدید نرسیده
                    
            except Exception as e:
                self.logger.error(f"Error processing {link.marzban_username}: {e}")
                stats['errors'] += 1

        # ارسال گزارش به کانال لاگ
        if renewed_users or failed_users:
            await self._send_report(renewed_users, failed_users)

        self.logger.info(f"Auto-renew completed: {stats}")
        return stats

    async def _process_user(self, link, panel_map: dict) -> str:
        """پردازش یک کاربر برای تمدید خودکار"""
        
        username = link.marzban_username
        panel_id = link.panel_id
        telegram_id = link.telegram_user_id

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
            return 'error'

        # چک کردن آیا در آستانه انقضا است
        if not self._is_expiring_soon(user_data):
            return 'not_expiring'

        # دریافت اطلاعات پلن از user_note
        note = await crud_user_note.get_user_note(username)
        if not note or not note.subscription_duration:
            self.logger.warning(f"No plan info for {username}")
            return 'no_plan_info'

        duration = note.subscription_duration
        data_limit_gb = note.subscription_data_limit_gb or 0

        # محاسبه قیمت از پلن‌های فعلی
        from shared.financial_utils import calculate_custom_price
        from shared.invoice_utils import round_price

        if data_limit_gb == 0:
            # پلن نامحدود
            if note.unlimited_plan_id:
                from database.crud import unlimited_plan as crud_unlimited
                uplan = await crud_unlimited.get_unlimited_plan_by_id(note.unlimited_plan_id)
                price = round_price(uplan.price) if uplan else note.subscription_price
            else:
                price = note.subscription_price or 0
        else:
            # پلن حجمی - محاسبه از پلن‌های آماده
            price = round_price(await calculate_custom_price(data_limit_gb, duration, panel_id=panel_id))

        if not price or price <= 0:
            price = note.subscription_price or 0

        if price <= 0:
            self.logger.warning(f"No valid price for {username}")
            return 'no_plan_info'

        # چک کردن کیف پول
        wallet_balance = await crud_user.get_user_wallet_balance(telegram_id) or 0
        
        if wallet_balance < price:
            # کیف پول ناکافی - ارسال پیام به کاربر
            await self._notify_insufficient_funds(telegram_id, username, price, wallet_balance)
            return 'insufficient_funds'

        # تمدید در پنل
        success = await self._renew_in_panel(api, username, duration, data_limit_gb)

        if not success:
            return 'error'

        # پاک کردن هشدارهای قبلی بعد از تمدید خودکار
        try:
            from database.crud import user_alert as crud_alert
            await crud_alert.clear_user_alerts(
                telegram_id=telegram_id,
                panel_username=username,
                panel_id=panel_id
            )
            self.logger.info(f"Cleared alerts for {username} after auto-renew")
        except Exception as e:
            self.logger.warning(f"Failed to clear alerts for {username}: {e}")

        # کسر از کیف پول
        await crud_user.decrease_wallet_balance(telegram_id, price)
        new_balance = await crud_user.get_user_wallet_balance(telegram_id) or 0

        # ارسال پیام موفقیت به کاربر
        await self._notify_success(telegram_id, username, duration, price, new_balance)

        return 'renewed'

    def _is_expiring_soon(self, user_data: dict) -> bool:
        """آیا کاربر در ۲۴ ساعت آینده منقضی می‌شود؟"""
        
        expire_ts = user_data.get('expire')
        if not expire_ts or expire_ts <= 0:
            return False  # نامحدود
        
        expire_date = safe_timestamp_to_datetime(expire_ts)
        if not expire_date:
            return False
        
        now = datetime.datetime.now()
        hours_left = (expire_date - now).total_seconds() / 3600
        
        # بین ۰ تا ۲۴ ساعت مانده
        return 0 < hours_left <= AUTO_RENEW_HOURS_BEFORE

    async def _renew_in_panel(self, api, username: str, duration: int, data_limit_gb: int) -> bool:
        """تمدید کاربر در پنل"""
        
        try:
            # ۱. اول ریست ترافیک
            try:
                success, msg = await api.reset_user_traffic(username)
                if success:
                    self.logger.info(f"Traffic reset for {username}")
                else:
                    self.logger.warning(f"Failed to reset traffic for {username}: {msg}")
                    # اگه ریست نشد، دستی صفر کن
                    await api.modify_user(username, {'used_traffic': 0})
            except Exception as e:
                self.logger.warning(f"Exception resetting traffic for {username}: {e}")
            
            # ۲. محاسبه تاریخ جدید انقضا
            new_expire = datetime.datetime.now() + datetime.timedelta(days=duration)
            new_expire_ts = int(new_expire.timestamp())
            
            # ۳. محاسبه حجم به بایت
            data_limit_bytes = int(data_limit_gb * 1024 * 1024 * 1024) if data_limit_gb > 0 else 0
            
            # ۴. آپدیت کاربر در پنل
            update_data = {
                'expire': new_expire_ts,
                'status': 'active'
            }
            
            if data_limit_bytes > 0:
                update_data['data_limit'] = data_limit_bytes
            
            result = await api.modify_user(username, update_data)
            return result is not None

        except Exception as e:
            self.logger.error(f"Failed to renew {username} in panel: {e}")
            return False

    async def _clear_alerts_after_renew(self, telegram_id: int, username: str, panel_id: int):
        """پاک کردن هشدارهای قبلی بعد از تمدید خودکار"""
        try:
            from database.crud import user_alert as crud_alert
            await crud_alert.clear_user_alerts(
                telegram_id=telegram_id,
                panel_username=username,
                panel_id=panel_id
            )
            self.logger.info(f"Cleared alerts for {username} after auto-renew")
        except Exception as e:
            self.logger.warning(f"Failed to clear alerts for {username}: {e}")

    async def _notify_success(self, telegram_id: int, username: str, duration: int, price: int, new_balance: int):
        """ارسال پیام موفقیت به کاربر"""
        
        try:
            message = _("auto_renew.success_customer",
                       username=f"`{username}`",
                       duration=duration,
                       price=f"{price:,}",
                       new_balance=f"{new_balance:,}")
            
            await self.bot.send_message(
                chat_id=telegram_id,
                text=message,
                parse_mode=ParseMode.MARKDOWN
            )
        except Exception as e:
            self.logger.warning(f"Failed to notify {telegram_id}: {e}")

    async def _notify_insufficient_funds(self, telegram_id: int, username: str, price: int, balance: int):
        """ارسال پیام کیف پول ناکافی به کاربر"""
        
        try:
            needed = price - balance
            message = _("auto_renew.insufficient_funds",
                       username=f"`{username}`",
                       price=f"{price:,}",
                       balance=f"{balance:,}",
                       needed=f"{needed:,}")
            
            await self.bot.send_message(
                chat_id=telegram_id,
                text=message,
                parse_mode=ParseMode.MARKDOWN
            )
        except Exception as e:
            self.logger.warning(f"Failed to notify {telegram_id}: {e}")

    async def _send_report(self, renewed: list, failed: list):
        """ارسال گزارش به کانال لاگ"""
        
        report = _("auto_renew.report_title")
        
        if renewed:
            report += _("auto_renew.report_renewed_title")
            for username in renewed:
                report += f"  ✅ `{username}`\n"
        
        if failed:
            report += _("auto_renew.report_failed_title")
            for username, reason in failed:
                report += f"  ❌ `{username}` - {reason}\n"
        
        await send_log(self.bot, report, parse_mode=ParseMode.MARKDOWN)