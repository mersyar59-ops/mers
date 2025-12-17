# FILE: modules/reminder/actions/jobs.py (FULLY REWRITTEN FOR MULTI-PANEL)
# --- START OF FILE ---

import datetime
import logging
import jdatetime
from telegram.ext import ContextTypes, Application
from telegram.constants import ParseMode
from telegram import InlineKeyboardMarkup, InlineKeyboardButton
from shared.panel_utils import safe_timestamp_to_datetime

# Use the correct, panel-aware functions and helpers
from shared import panel_utils
from database.crud import panel_credential as crud_panel
from modules.marzban.actions.constants import GB_IN_BYTES
from shared.log_channel import send_log
from database.crud import (
    bot_setting as crud_bot_setting,
    non_renewal_user as crud_non_renewal,
    pending_invoice as crud_invoice,
    bot_managed_user as crud_managed_user,
    user_note as crud_user_note,
    user as crud_user,
    marzban_link as crud_marzban_link
)
from modules.marzban.actions.data_manager import cleanup_marzban_user_data
from modules.payment.actions.approval import approve_payment

LOGGER = logging.getLogger(__name__)


async def _perform_auto_renewal(context: ContextTypes.DEFAULT_TYPE, telegram_user_id: int, marzban_username: str, subscription_price: int, api) -> bool:
    price = float(subscription_price)
    
    # 1. کسر مبلغ از کیف پول (کسر اول و اصلی)
    new_balance = await crud_user.decrease_wallet_balance(telegram_user_id, price)
    
    if new_balance is None:
        LOGGER.error(f"Auto-renew for {marzban_username} aborted: Insufficient funds.")
        return False

    note_data = await crud_user_note.get_user_note(marzban_username)
    duration = note_data.subscription_duration if note_data else 30
    user_panel_data = await api.get_user_data(marzban_username)
    if not user_panel_data:
        LOGGER.error(f"Auto-renew for {marzban_username} failed: Could not get user data from panel.")
        # بازگشت وجه چون پنل در دسترس نیست
        await crud_user.increase_wallet_balance(telegram_user_id, price)
        return False
        
    volume_gb = (user_panel_data.get('data_limit', 0) / GB_IN_BYTES)
    plan_details = {
        'username': marzban_username, 'volume': volume_gb, 'duration': duration,
        'price': price, 'invoice_type': 'RENEWAL'
    }
    
    # 2. ساخت فاکتور
    # ✨ FIX: مقدار from_wallet_amount را 0 می‌گذاریم.
    # دلیل: مبلغ در مرحله 1 کسر شده است. اگر اینجا عدد بگذاریم، approval.py دوباره کسر می‌کند.
    invoice_obj = await crud_invoice.create_pending_invoice({
        'user_id': telegram_user_id, 
        'plan_details': plan_details, 
        'price': int(price),
        'from_wallet_amount': 0 
    })
    
    if not invoice_obj:
        LOGGER.critical(f"CRITICAL: Wallet balance for {marzban_username} was deducted, but invoice creation failed. Rolling back.")
        await crud_user.increase_wallet_balance(telegram_user_id, price)
        return False
    
    async def noop(*args, **kwargs): pass

    class MockUpdate:
        effective_user = type('obj', (object,), {'id': 0, 'full_name': "سیستم تمدید خودکار"})()
        callback_query = type('obj', (object,), {
            'data': f"approve_receipt_{invoice_obj.invoice_id}",
            'message': type('obj', (object,), {'caption': f"Auto-approved invoice #{invoice_obj.invoice_id}"})(),
            'answer': noop,
            'edit_message_caption': noop
        })()
    # --------------------------
    try:
        # 3. تایید فاکتور و اعمال تمدید در پنل
        await approve_payment(MockUpdate(), context, auto_approved=True)
        LOGGER.info(f"Auto-renewal for {marzban_username} (Invoice #{invoice_obj.invoice_id}) completed successfully.")
        return True
    except Exception as e:
        LOGGER.critical(f"CRITICAL: Auto-renewal for {marzban_username} failed at approval stage. Rolling back. Error: {e}", exc_info=True)
        # بازگشت وجه در صورت خطای اتصال به مرزبان یا خطای کد
        await crud_user.increase_wallet_balance(telegram_user_id, price)
        return False


async def check_users_for_reminders(context: ContextTypes.DEFAULT_TYPE) -> None:
    from shared.translator import translator
    
    admin_id = context.job.chat_id
    bot_username = context.bot.username
    LOGGER.info(f"Executing daily multi-panel job for admin {admin_id}...")

    try:
        expired_count = await crud_invoice.expire_old_pending_invoices()
        if expired_count > 0:
            log_message = translator.get("reminder_jobs.invoice_expiry_report_title") + \
                          translator.get("reminder_jobs.invoice_expiry_report_body", count=f"`{expired_count}`")
            await send_log(context.bot, log_message, parse_mode=ParseMode.MARKDOWN)

        settings = await crud_bot_setting.load_bot_settings()
        days_threshold = settings.get('reminder_days', 3)
        data_gb_threshold = settings.get('reminder_data_gb', 1)
        non_renewal_list = await crud_non_renewal.get_all_non_renewal_users()
        
        all_links = await crud_marzban_link.get_all_marzban_links_with_panel()
        username_to_link_map = {link.marzban_username: link for link in all_links}
        
        all_panels = await crud_panel.get_all_panels()
        if not all_panels:
            await context.bot.send_message(admin_id, translator.get("reminder_jobs.daily_report_panel_error"))
            return

    except Exception as e:
        LOGGER.error(f"Critical error during pre-job preparation: {e}", exc_info=True)
        try:
            await context.bot.send_message(admin_id, "خطا در آماده‌سازی اولیه جاب روزانه.")
        except: pass
        return

    total_expiring, total_low_data, total_success_renew, total_fail_renew = [], [], [], []

    for panel in all_panels:
        LOGGER.info(f"--- Processing panel: {panel.name} (ID: {panel.id}) ---")
        api = await panel_utils._get_api_for_panel(panel)
        if not api:
            LOGGER.error(f"Could not create API for panel {panel.name}. Skipping.")
            continue

        panel_users = await api.get_all_users()
        if panel_users is None:
            LOGGER.error(f"Failed to fetch users from panel {panel.name}. Skipping.")
            continue
        
        panel_users_dict = {user['username']: user for user in panel_users if user.get('username')}
        
        processed_users_in_panel = set()

        auto_renew_links_for_this_panel = [link for link in all_links if link.panel_id == panel.id and link.auto_renew]
        
        for link in auto_renew_links_for_this_panel:
            marzban_username = link.marzban_username
            telegram_user_id = link.telegram_user_id
            
            LOGGER.info(f"🔍 [Auto-Renew Check] User: {marzban_username}")
            
            panel_user = panel_users_dict.get(marzban_username)
            note_info = await crud_user_note.get_user_note(marzban_username)
            
            user_status = panel_user.get('status') if panel_user else "NOT_FOUND"
            
            if not panel_user or user_status not in ['active', 'limited', 'expired'] or (note_info and note_info.is_test_account):
                LOGGER.info(f"   -> SKIPPED: Invalid status or is test account.")
                continue

            if expire_ts := panel_user.get('expire'):
                expire_date = safe_timestamp_to_datetime(expire_ts)
                if expire_date is None:
                    LOGGER.warning(f"Skipping user due to invalid expire_ts: {expire_ts!r}")
                    continue

                now = datetime.datetime.now()
                
                days_left = (expire_date - now).days
                LOGGER.info(f"   Days Left: {days_left} (Threshold: {days_threshold})")
                
                if days_left < days_threshold:
                    wallet_balance = await crud_user.get_user_wallet_balance(telegram_user_id) or 0.0
                    price = float(note_info.subscription_price) if note_info and note_info.subscription_price else 0.0
                    
                    if wallet_balance >= price and price > 0:
                        LOGGER.info(f"   🚀 STARTING RENEWAL...")
                        
                        full_user_data = {
                            "telegram_user_id": telegram_user_id, "marzban_username": marzban_username,
                            "subscription_price": int(price), "api": api
                        }
                        if await _perform_auto_renewal(context, **full_user_data):
                            panel_user['panel_name'] = panel.name
                            total_success_renew.append(panel_user)
                        else:
                            panel_user['panel_name'] = panel.name
                            total_fail_renew.append(panel_user)
                    else:
                        LOGGER.info(f"   ⚠️ SKIPPED: Insufficient funds.")
                        try:
                            await context.bot.send_message(telegram_user_id, translator.get("reminder_jobs.auto_renew_failed_customer_funds"))
                            panel_user['panel_name'] = panel.name
                            total_fail_renew.append(panel_user)
                        except Exception: pass
                    
                    processed_users_in_panel.add(marzban_username)
                else:
                    LOGGER.info(f"   -> SKIPPED: Not time yet.")
            else:
                LOGGER.info(f"   -> SKIPPED: No expire date.")
        
        for panel_user in panel_users:
            username = panel_user.get('username')
            if not username or username in processed_users_in_panel or username in non_renewal_list:
                continue

            note_info = await crud_user_note.get_user_note(username)
            if panel_user.get('status') != 'active' or (note_info and note_info.is_test_account):
                continue

            is_expiring, is_low_data, expire_date = False, False, None
            if expire_ts := panel_user.get('expire'):
                expire_date = safe_timestamp_to_datetime(expire_ts)
                if expire_date is None:
                    continue
                if datetime.datetime.now() < expire_date < (datetime.datetime.now() + datetime.timedelta(days=days_threshold)):
                    is_expiring = True
            
            data_limit = panel_user.get('data_limit') or 0
            if data_limit > 0 and (data_limit - (panel_user.get('used_traffic') or 0)) < (data_gb_threshold * GB_IN_BYTES):
                is_low_data = True
            
            user_link = username_to_link_map.get(username)
            if user_link and (is_expiring or is_low_data):
                try:
                    customer_message = translator.get("reminder_jobs.customer_reminder_title", username=f"`{username}`")
                    if is_expiring and expire_date:
                        time_left = expire_date - datetime.datetime.now()
                        customer_message += translator.get("reminder_jobs.customer_reminder_days_left", days=time_left.days + 1)
                    if is_low_data:
                        remaining_gb = (data_limit - (panel_user.get('used_traffic') or 0)) / GB_IN_BYTES
                        customer_message += translator.get("reminder_jobs.customer_reminder_data_left", gb=f"{remaining_gb:.2f}")
                    
                    # ✅ FIX: دکمه و پیام متفاوت بر اساس نوع مشکل
                    if is_low_data and not is_expiring:
                        # فقط حجم کم → دکمه خرید حجم + بستن پیام
                        customer_message += translator.get("reminder_jobs.customer_reminder_data_only_footer")
                        keyboard = InlineKeyboardMarkup([[
                            InlineKeyboardButton(translator.get("reminder_jobs.button_buy_data"), callback_data=f"purchase_data_{username}"),
                            InlineKeyboardButton(translator.get("reminder_jobs.button_close"), callback_data="close_reminder_message")
                        ]])
                    else:
                        # زمان کم (یا هر دو) → دکمه تمدید
                        customer_message += translator.get("reminder_jobs.customer_reminder_footer")
                        keyboard = InlineKeyboardMarkup([[
                            InlineKeyboardButton(translator.get("reminder_jobs.button_request_renewal"), callback_data=f"customer_renew_request_{username}"),
                            InlineKeyboardButton(translator.get("reminder_jobs.button_do_not_renew"), callback_data=f"customer_do_not_renew_{username}")
                        ]])
                    
                    await context.bot.send_message(chat_id=user_link.telegram_user_id, text=customer_message, reply_markup=keyboard, parse_mode=ParseMode.MARKDOWN)
                except Exception as e:
                    LOGGER.warning(f"Failed to send reminder to customer {user_link.telegram_user_id} for user {username}: {e}")

            if is_expiring:
                panel_user['panel_name'] = panel.name
                total_expiring.append(panel_user)
            if is_low_data and not is_expiring:
                panel_user['panel_name'] = panel.name
                total_low_data.append(panel_user)

    if any([total_expiring, total_low_data, total_success_renew, total_fail_renew]):
        jalali_today = jdatetime.datetime.now().strftime('%Y/%m/%d')
        report_parts = [translator.get("reminder_jobs.admin_daily_report_title", date=jalali_today)]
        
        def format_user_line(u, reason):
            uname = u.get('username', 'N/A')
            pname = u.get('panel_name', '??')
            return f"▪️ <a href='https://t.me/{bot_username}?start=details_{uname}'>{uname}</a> ({pname}) - <i>{reason}</i>"

        if total_success_renew:
            report_parts.append("\n✅ **تمدیدهای خودکار موفق**")
            for u in total_success_renew: report_parts.append(format_user_line(u, "موفقیت‌آمیز"))
        if total_fail_renew:
            report_parts.append("\n⚠️ **تمدیدهای خودکار ناموفق**")
            for u in total_fail_renew: report_parts.append(format_user_line(u, "ناموفق (موجودی ناکافی)"))
        if total_expiring:
            report_parts.append(translator.get("reminder_jobs.admin_report_expiring_users_title"))
            for u in total_expiring:
                expire_date = safe_timestamp_to_datetime(u['expire'])
                if expire_date is None:
                    reason = "تاریخ انقضا نامعتبر یا حذف شده"
                else:
                    time_left = expire_date - datetime.datetime.now()
                    reason = translator.get("reminder_jobs.admin_report_expiring_reason", days=time_left.days + 1)
                report_parts.append(format_user_line(u, reason))
        if total_low_data:
            report_parts.append(translator.get("reminder_jobs.admin_report_low_data_users_title"))
            for u in total_low_data:
                rem_gb = ((u.get('data_limit', 0)) - (u.get('used_traffic', 0))) / GB_IN_BYTES
                reason = translator.get("reminder_jobs.admin_report_low_data_reason", gb=f"{rem_gb:.1f}")
                report_parts.append(format_user_line(u, reason))
                
        await context.bot.send_message(admin_id, "\n".join(report_parts), parse_mode=ParseMode.HTML, disable_web_page_preview=True)
    else:
        LOGGER.info("No items to report today across all panels. Reminder job finished.")
    
    await auto_delete_expired_users(context)


async def auto_delete_expired_users(context: ContextTypes.DEFAULT_TYPE) -> None:
    from shared.translator import translator
    LOGGER.info("Starting multi-panel auto-delete job for expired users...")
    
    settings = await crud_bot_setting.load_bot_settings()
    grace_days = settings.get('auto_delete_grace_days', 0)
    if grace_days <= 0:
        LOGGER.info("Auto-delete is disabled. Skipping."); return

    managed_users_set = set(await crud_managed_user.get_all_managed_users())
    if not managed_users_set:
        LOGGER.info("No bot-managed users found. Auto-delete job finished."); return
    
    all_panels = await crud_panel.get_all_panels()
    if not all_panels:
        LOGGER.warning("Auto-delete job failed: No panels configured."); return

    total_deleted_users = []
    grace_period = datetime.timedelta(days=grace_days)

    for panel in all_panels:
        LOGGER.info(f"--- [Auto-Delete] Checking panel: {panel.name} ---")
        api = await panel_utils._get_api_for_panel(panel)
        if not api: continue

        panel_users = await api.get_all_users()
        if panel_users is None: continue

        for user in panel_users:
            username = user.get('username')
            status = user.get('status', '')
            
            # Skip if not managed by bot
            if not username or username not in managed_users_set:
                continue
            
            # Only delete expired or limited users (not active, on_hold, disabled)
            if status not in ['expired', 'limited']:
                continue
            
            # Check expire timestamp + grace period
            expire_ts = user.get('expire')
            if expire_ts and expire_ts > 0:
                expire_date = safe_timestamp_to_datetime(expire_ts)
                if expire_date is None:
                    continue
                if datetime.datetime.now() > (expire_date + grace_period):
                    LOGGER.info(f"User '{username}' on panel '{panel.name}' is expired for more than {grace_days} days. Deleting...")
                    success, _ = await api.delete_user(username)
                    if success:
                        await cleanup_marzban_user_data(username)
                        total_deleted_users.append(f"{username} ({panel.name})")
                    else:
                        LOGGER.error(f"Failed to delete user '{username}' from panel '{panel.name}'.")
    
    if total_deleted_users:
        safe_deleted_list = ", ".join(f"`{u}`" for u in total_deleted_users)
        log_message = translator.get("reminder_jobs.auto_delete_report_title") + \
                      translator.get("reminder_jobs.auto_delete_report_body", count=len(total_deleted_users), users=safe_deleted_list)
        await send_log(context.bot, log_message, parse_mode=ParseMode.MARKDOWN)
    else:
        LOGGER.info("Auto-delete job finished. No users met deletion criteria across all panels.")


async def cleanup_expired_test_accounts(context: ContextTypes.DEFAULT_TYPE) -> None:
    """
    این Job فقط به عنوان BACKUP کار می‌کنه.
    اکانت‌هایی که Job اصلیشون (بعد از ریستارت) از بین رفته رو پیدا و حذف می‌کنه.
    """
    from shared.translator import translator
    from shared.keyboards import get_connection_guide_keyboard
    
    LOGGER.info("Starting BACKUP cleanup for expired test accounts...")
    
    # 1. لیست اکانت‌هایی که Job فعال دارن (نباید بهشون دست بزنیم)
    active_job_usernames = set()
    if context.job_queue:
        for job in context.job_queue.jobs():
            if job.name and job.name.startswith(("cleanup_test_", "recheck_", "retry_")):
                if job.data and job.data.get('marzban_username'):
                    active_job_usernames.add(job.data['marzban_username'])
    
    LOGGER.info(f"Found {len(active_job_usernames)} test accounts with active jobs. Skipping them.")
    
    # 2. دریافت همه اکانت‌های تست از دیتابیس
    test_accounts = await crud_user_note.get_all_test_accounts()
    if not test_accounts:
        LOGGER.info("No test accounts in database. Backup cleanup finished.")
        return
    
    all_panels = await crud_panel.get_all_panels()
    if not all_panels:
        LOGGER.warning("No panels configured. Backup cleanup aborted.")
        return
    
    # 3. ساخت map برای API ها
    panel_apis = {}
    for panel in all_panels:
        api = await panel_utils._get_api_for_panel(panel)
        if api:
            panel_apis[panel.id] = api
    
    all_links = await crud_marzban_link.get_all_marzban_links_with_panel()
    username_to_link = {link.marzban_username: link for link in all_links}
    
    deleted_count = 0
    
    for test_account in test_accounts:
        username = test_account.username
        
        # اگر Job فعال داره، رد شو
        if username in active_job_usernames:
            LOGGER.debug(f"Skipping '{username}': has active cleanup job.")
            continue
        
        # دریافت اطلاعات پنل
        link = username_to_link.get(username)
        if not link or not link.panel_id:
            LOGGER.warning(f"Test account '{username}' has no panel link. Cleaning DB only.")
            await cleanup_marzban_user_data(username)
            deleted_count += 1
            continue
        
        api = panel_apis.get(link.panel_id)
        if not api:
            LOGGER.error(f"No API for panel ID {link.panel_id}. Skipping '{username}'.")
            continue
        
        # بررسی وضعیت در پنل
        user_data = await api.get_user_data(username)
        
        if not user_data:
            LOGGER.info(f"Test account '{username}' not found in panel. Cleaning DB.")
            await cleanup_marzban_user_data(username)
            deleted_count += 1
            continue
        
        # بررسی انقضا
        should_delete = False
        reason = ""
        
        status = user_data.get('status', '')
        expire_ts = user_data.get('expire', 0)
        
        # Check 1: Status is expired, limited, or disabled
        if status in ['expired', 'limited', 'disabled']:
            should_delete = True
            reason = f"وضعیت: {status}"
        
        # Check 2: Has expire timestamp and it's passed
        if not should_delete and expire_ts and expire_ts > 0:
            if datetime.datetime.now().timestamp() >= expire_ts:
                should_delete = True
                reason = "زمان به پایان رسیده"
        
        # Check 3: on_hold account - check on_hold_expire_duration
        if not should_delete and status == 'on_hold':
            on_hold_duration = user_data.get('on_hold_expire_duration', 0)
            created_at_str = user_data.get('created_at')
            
            if on_hold_duration > 0 and created_at_str:
                try:
                    created_at = datetime.datetime.fromisoformat(created_at_str.replace('Z', '+00:00'))
                    if created_at.tzinfo is None:
                        created_at = created_at.replace(tzinfo=datetime.timezone.utc)
                    
                    expire_time = created_at + datetime.timedelta(seconds=on_hold_duration)
                    now_utc = datetime.datetime.now(datetime.timezone.utc)
                    
                    if now_utc >= expire_time:
                        should_delete = True
                        reason = "زمان اکانت تست (on_hold) به پایان رسیده"
                except Exception as e:
                    LOGGER.warning(f"Could not parse created_at for {username}: {e}")
        
        # Check 4: Data limit reached
        if not should_delete:
            data_limit = user_data.get('data_limit', 0)
            used_traffic = user_data.get('used_traffic', 0)
            if data_limit > 0 and used_traffic >= data_limit:
                should_delete = True
                reason = "حجم تمام شده"
        
        if should_delete:
            LOGGER.info(f"BACKUP: Deleting orphan test account '{username}'. Reason: {reason}")
            success, _ = await api.delete_user(username)
            if success:
                await cleanup_marzban_user_data(username)
                deleted_count += 1
                
                # ارسال پیام به کاربر
                if link and link.telegram_user_id:
                    try:
                        keyboard = get_connection_guide_keyboard(is_for_test_account_expired=True)
                        message_text = translator.get(
                            "customer.test_account.account_expired_notification",
                            username=f"<code>{username}</code>",
                            reason=reason
                        )
                        await context.bot.send_message(
                            chat_id=link.telegram_user_id,
                            text=message_text,
                            parse_mode=ParseMode.HTML,
                            reply_markup=keyboard
                        )
                    except Exception as e:
                        LOGGER.warning(f"Could not notify user about expired test account '{username}': {e}")
    
    if deleted_count > 0:
        log_message = translator.get("reminder_jobs.test_account_cleanup_report", count=deleted_count)
        await send_log(context.bot, log_message)
        LOGGER.info(f"BACKUP cleanup finished. Deleted {deleted_count} orphan test accounts.")
    else:
        LOGGER.info("BACKUP cleanup finished. No orphan test accounts found.")


async def schedule_initial_daily_job(application: Application):
    try:
        settings = await crud_bot_setting.load_bot_settings()
        admin_id = application.bot_data.get('admin_id_for_jobs')
        if not admin_id: LOGGER.warning("Cannot schedule daily job: Admin ID not found."); return
        time_obj = datetime.datetime.strptime(settings.get('reminder_time', "09:00"), '%H:%M').time()
        await schedule_daily_job(application, time_obj)
    except Exception as e:
        LOGGER.error(f"Failed to schedule initial daily job: {e}", exc_info=True)

async def schedule_daily_job(application: Application, time_obj: datetime.time):
    admin_id = application.bot_data.get('admin_id_for_jobs')
    if not admin_id: return
    
    job_queue = application.job_queue
    if not job_queue: LOGGER.warning("JobQueue is not available."); return
        
    job_name = f"daily_reminder_job_{admin_id}"
    for job in job_queue.get_jobs_by_name(job_name): job.schedule_removal()

    tehran_tz = datetime.timezone(datetime.timedelta(hours=3, minutes=30))
    job_time = datetime.time(hour=time_obj.hour, minute=time_obj.minute, tzinfo=tehran_tz)
    
    job_queue.run_daily(callback=check_users_for_reminders, time=job_time, chat_id=admin_id, name=job_name)
    LOGGER.info(f"Daily job (reminders & cleanup) scheduled for {job_time.strftime('%H:%M')} Tehran time.")

# --- END OF FILE ---
