# FILE: modules/jobs/tasks/daily_report.py

import datetime
import logging
import jdatetime
from typing import Dict, Any, List
from telegram import InlineKeyboardMarkup, InlineKeyboardButton
from telegram.constants import ParseMode
from database.crud import user_alert as crud_alert
from database.models.user_alert import AlertType
from ..base import BaseJob
from ..config import DailyJobConfig
from ..utils.retry import retry_async
from shared import panel_utils
from shared.panel_utils import safe_timestamp_to_datetime
from shared.log_channel import send_log
from database.crud import panel_credential as crud_panel
from database.crud import marzban_link as crud_marzban_link
from database.crud import user_note as crud_user_note
from database.crud import non_renewal_user as crud_non_renewal
from database.crud import pending_invoice as crud_invoice
from modules.marzban.actions.constants import GB_IN_BYTES

LOGGER = logging.getLogger(__name__)


class DailyReportTask(BaseJob):
    """
    گزارش روزانه به ادمین
    شامل: کاربران رو به انقضا، حجم کم، و آمار کلی
    """
    
    name = "daily_report"
    
    def __init__(self, application, config: DailyJobConfig):
        super().__init__(application)
        self.config = config
    
    async def run(self) -> Dict[str, Any]:
        from shared.translator import _
        
        stats = {
            'panels_checked': 0,
            'expiring_users': [],
            'low_data_users': [],
            'reminders_sent': 0,
            'errors': 0,
        }
        
        admin_id = self.get_admin_id()
        if not admin_id:
            self.logger.warning("No admin ID configured")
            return stats
        
        # منقضی کردن فاکتورهای قدیمی
        try:
            expired_count = await crud_invoice.expire_old_pending_invoices()
            if expired_count > 0:
                log_message = _("daily_report.invoice_expiry_report_title") + \
                              _("daily_report.invoice_expiry_report_body", count=f"`{expired_count}`")
                await send_log(self.bot, log_message, parse_mode=ParseMode.MARKDOWN)
        except Exception as e:
            self.logger.error(f"Error expiring invoices: {e}")
        
        # دریافت داده‌ها
        all_panels = await crud_panel.get_all_panels()
        if not all_panels:
            await self.bot.send_message(admin_id, _("daily_report.panel_error"))
            return stats
        
        all_links = await crud_marzban_link.get_all_marzban_links_with_panel()
        username_to_link = {link.marzban_username: link for link in all_links}
        non_renewal_list = await crud_non_renewal.get_all_non_renewal_users()
        
        # چک هر پنل
        for panel in all_panels:
            try:
                panel_result = await self._check_panel_for_report(
                    panel, username_to_link, non_renewal_list
                )
                
                stats['panels_checked'] += 1
                stats['expiring_users'].extend(panel_result['expiring'])
                stats['low_data_users'].extend(panel_result['low_data'])
                stats['reminders_sent'] += panel_result['reminders_sent']
                
            except Exception as e:
                self.logger.error(f"Error checking panel {panel.name}: {e}")
                stats['errors'] += 1
        
        # ارسال گزارش به ادمین
        if stats['expiring_users'] or stats['low_data_users']:
            await self._send_admin_report(admin_id, stats)
        else:
            self.logger.info("No items to report today")
        
        return stats
    
    @retry_async(max_retries=2, backoff=2)
    async def _check_panel_for_report(
        self,
        panel,
        username_to_link: dict,
        non_renewal_list: list
    ) -> Dict[str, Any]:
        """چک یک پنل برای گزارش"""
        from shared.translator import _
        
        result = {
            'expiring': [],
            'low_data': [],
            'reminders_sent': 0,
        }
        
        api = await panel_utils._get_api_for_panel(panel)
        if not api:
            return result
        
        users = await api.get_all_users()
        if users is None:
            return result
        
        now = datetime.datetime.now()
        threshold_date = now + datetime.timedelta(days=self.config.days_threshold)
        
        for user in users:
            username = user.get('username')
            if not username or username in non_renewal_list:
                continue
            
            status = user.get('status', '')
            if status != 'active':
                continue
            
            note = await crud_user_note.get_user_note(username)
            if note and note.is_test_account:
                continue
            
            is_expiring = False
            is_low_data = False
            
            # چک زمان
            expire_ts = user.get('expire')
            if expire_ts:
                expire_date = safe_timestamp_to_datetime(expire_ts)
                if expire_date and now < expire_date < threshold_date:
                    is_expiring = True
                    user['days_left'] = (expire_date - now).days + 1
            
            # چک حجم
            data_limit = user.get('data_limit') or 0
            used_traffic = user.get('used_traffic') or 0
            if data_limit > 0:
                remaining_gb = (data_limit - used_traffic) / GB_IN_BYTES
                if remaining_gb < self.config.data_gb_threshold:
                    is_low_data = True
                    user['remaining_gb'] = remaining_gb
            
            # ارسال یادآوری به کاربر
            link = username_to_link.get(username)
            if link and (is_expiring or is_low_data):
                sent = await self._send_customer_reminder(link.telegram_user_id, username, user, is_expiring, is_low_data, panel.id)
                if sent:
                    result['reminders_sent'] += 1
            
            # اضافه به لیست
            if is_expiring:
                user['panel_name'] = panel.name
                result['expiring'].append(user)
            
            if is_low_data and not is_expiring:
                user['panel_name'] = panel.name
                result['low_data'].append(user)
        
        return result
    
    async def _send_customer_reminder(
        self,
        telegram_user_id: int,
        username: str,
        user_data: dict,
        is_expiring: bool,
        is_low_data: bool,
        panel_id: int
    ) -> bool:
        """ارسال یادآوری به مشتری - با چک تکرار از دیتابیس"""
        from shared.translator import _

        try:
            # تعیین نوع هشدار
            if is_expiring:
                alert_type = AlertType.TIME_LOW
            elif is_low_data:
                alert_type = AlertType.VOLUME_LOW
            else:
                return False

            # چک دیتابیس - آیا قبلاً ارسال شده؟
            already_sent = await crud_alert.was_alert_sent(
                telegram_id=telegram_user_id,
                panel_username=username,
                panel_id=panel_id,
                alert_type=alert_type,
                hours=24
            )

            if already_sent:
                self.logger.debug(f"Skipping reminder for {username} - already sent")
                return False

            # ساخت پیام
            message = _("daily_report.customer_reminder_title", username=f"`{username}`")

            if is_expiring:
                days_left = user_data.get('days_left', 0)
                message += _("daily_report.customer_reminder_days_left", days=days_left)

            if is_low_data:
                remaining_gb = user_data.get('remaining_gb', 0)
                message += _("daily_report.customer_reminder_data_left", gb=f"{remaining_gb:.2f}")

            if is_low_data and not is_expiring:
                message += _("daily_report.customer_reminder_data_only_footer")
                keyboard = InlineKeyboardMarkup([[
                    InlineKeyboardButton(
                        _("daily_report.button_buy_data"),
                        callback_data=f"purchase_data_{username}"
                    ),
                    InlineKeyboardButton(
                        _("daily_report.button_close"),
                        callback_data="close_reminder_message"
                    )
                ]])
            else:
                message += _("daily_report.customer_reminder_footer")
                keyboard = InlineKeyboardMarkup([[
                    InlineKeyboardButton(
                        _("daily_report.button_request_renewal"),
                        callback_data=f"customer_renew_request_{username}"
                    ),
                    InlineKeyboardButton(
                        _("daily_report.button_do_not_renew"),
                        callback_data=f"customer_do_not_renew_{username}"
                    )
                ]])

            await self.bot.send_message(
                chat_id=telegram_user_id,
                text=message,
                parse_mode=ParseMode.MARKDOWN,
                reply_markup=keyboard
            )

            # ثبت در دیتابیس
            await crud_alert.record_alert(
                telegram_id=telegram_user_id,
                panel_username=username,
                panel_id=panel_id,
                alert_type=alert_type,
                value=f"expiring={is_expiring}, low_data={is_low_data}"
            )

            return True

        except Exception as e:
            self.logger.warning(f"Failed to send reminder to {telegram_user_id}: {e}")
            return False
    
    async def _send_admin_report(self, admin_id: int, stats: dict):
        """ارسال گزارش به ادمین"""
        from shared.translator import _
        
        jalali_today = jdatetime.datetime.now().strftime('%Y/%m/%d')
        bot_username = self.bot.username
        
        report_parts = [_("daily_report.admin_report_title", date=jalali_today)]
        
        def format_user_line(u, reason):
            uname = u.get('username', 'N/A')
            pname = u.get('panel_name', '??')
            return f"▪️ <a href='https://t.me/{bot_username}?start=details_{uname}'>{uname}</a> ({pname}) - <i>{reason}</i>"
        
        if stats['expiring_users']:
            report_parts.append(_("daily_report.admin_report_expiring_users_title"))
            for u in stats['expiring_users']:
                days_left = u.get('days_left', 0)
                reason = _("daily_report.admin_report_expiring_reason", days=days_left)
                report_parts.append(format_user_line(u, reason))
        
        if stats['low_data_users']:
            report_parts.append(_("daily_report.admin_report_low_data_users_title"))
            for u in stats['low_data_users']:
                remaining_gb = u.get('remaining_gb', 0)
                reason = _("daily_report.admin_report_low_data_reason", gb=f"{remaining_gb:.1f}")
                report_parts.append(format_user_line(u, reason))
        
        await self.bot.send_message(
            admin_id,
            "\n".join(report_parts),
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=True
        )