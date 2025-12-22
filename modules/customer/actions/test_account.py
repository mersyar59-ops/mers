# FILE: modules/customer/actions/test_account.py (FULLY REWRITTEN & FIXED)
import random
import logging
import qrcode
import io
import html
import re
import datetime
import pytz
from telegram import Update
from telegram.ext import ContextTypes, ConversationHandler
from telegram.constants import ParseMode
from typing import Optional
from database.models.panel_credential import PanelType

# Local project imports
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
from shared.keyboards import get_connection_guide_keyboard
from shared.auth import is_user_admin
from core.panel_api.base import PanelAPI
from core.panel_api.marzban import MarzbanPanel
from core.panel_api.sanaei import SanaeiPanel

# ✨ اضافه شدن ایمپورت‌های جدید برای پشتیبانی از پنل‌های دیگر
from core.panel_api.pasarguard import PasarGuardPanel
from core.panel_api.xui import XUIPanel

LOGGER = logging.getLogger(__name__)

# Conversation state
ASK_USERNAME = 0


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


        # ✨ پشتیبانی کامل از همه پنل‌ها
        if panel.panel_type == PanelType.MARZBAN:
            return MarzbanPanel(credentials)
        
        elif panel.panel_type == PanelType.PASARGUARD:
            return PasarGuardPanel(credentials)
            
        elif panel.panel_type == PanelType.ALIREZA: # همان X-UI
            return XUIPanel(credentials)
        
        elif panel.panel_type == PanelType.SANAEI:
            return SanaeiPanel(credentials)

        else:
            LOGGER.warning(f"Unsupported panel type in test account: {panel.panel_type}")
            return None

    except Exception as e:
        LOGGER.error(f"Error creating API object for panel {panel.name}: {e}")
        return None


async def _cleanup_test_account_job(context: ContextTypes.DEFAULT_TYPE):
    """
    این Job زمانی اجرا می‌شود که اکانت تست منقضی شود یا حجم آن تمام شود.
    """
    job = context.job
    marzban_username = job.data.get('marzban_username')
    chat_id = job.data.get('chat_id')
    panel_id = job.data.get('panel_id')

    if not all([marzban_username, chat_id, panel_id]):
        LOGGER.error(f"Cleanup job missing required data. Received: {job.data}")
        return

    LOGGER.info(f"Job triggered: Checking test account '{marzban_username}' for cleanup.")
    
    # دریافت اطلاعات پنل
    panel = await crud_panel.get_panel_by_id(panel_id)
    if not panel:
        LOGGER.error(f"Cleanup job for '{marzban_username}' failed: Panel not found.")
        return
    
    api = await _get_api_for_panel(panel)
    if not api:
        LOGGER.error(f"Cleanup job for '{marzban_username}' failed: Could not create API object.")
        return
    
    try:
        # دریافت اطلاعات کاربر از پنل
        user_data = await api.get_user_data(marzban_username)
        should_delete = False
        reason = ""
        
        # DEBUG LOG
        LOGGER.info(f"[DEBUG CLEANUP] username={marzban_username}, status={user_data.get('status') if user_data else 'NO_DATA'}, expire={user_data.get('expire') if user_data else 'N/A'}")
        
        if not user_data:
            should_delete = True
            reason = "اکانت در پنل یافت نشد"
        else:
            status = user_data.get('status', '')
            expire_ts = user_data.get('expire')
            
            # Check 1: Status is expired, limited, or disabled
            if status in ['expired', 'limited', 'disabled']:
                should_delete = True
                reason = f"وضعیت: {status}"
            
            # Check 2: Has expire timestamp and it's passed
            if not should_delete and expire_ts and expire_ts > 0:
                if datetime.datetime.now().timestamp() >= expire_ts:
                    should_delete = True
                    reason = "زمان اکانت به پایان رسیده"
            
            # Check 3: on_hold account - check on_hold_expire_duration
            if not should_delete and status == 'on_hold':
                on_hold_duration = user_data.get('on_hold_expire_duration', 0)
                created_at_str = user_data.get('created_at')
                
                if on_hold_duration > 0 and created_at_str:
                    try:
                        # Parse created_at and add UTC timezone if missing
                        # برخی پنل‌ها created_at را به صورت timestamp عدد می‌دهند
                        if isinstance(created_at_str, (int, float)):
                            created_at = datetime.datetime.fromtimestamp(created_at_str, tz=datetime.timezone.utc)
                        else:
                            created_at = datetime.datetime.fromisoformat(created_at_str.replace('Z', '+00:00'))
                            if created_at.tzinfo is None:
                                created_at = created_at.replace(tzinfo=datetime.timezone.utc)
                        
                        expire_time = created_at + datetime.timedelta(seconds=on_hold_duration)
                        now_utc = datetime.datetime.now(datetime.timezone.utc)
                        
                        LOGGER.info(f"[DEBUG ON_HOLD] created={created_at}, duration={on_hold_duration}s, expire_time={expire_time}, now={now_utc}")
                        
                        if now_utc >= expire_time:
                            should_delete = True
                            reason = "زمان اکانت تست (on_hold) به پایان رسیده"
                    except Exception as e:
                        LOGGER.warning(f"Could not parse created_at for {marzban_username}: {e}")
            
            # Check 4: Data limit reached
            if not should_delete:
                data_limit = user_data.get('data_limit', 0)
                used_traffic = user_data.get('used_traffic', 0)
                if data_limit > 0 and used_traffic >= data_limit:
                    should_delete = True
                    reason = "حجم اکانت به پایان رسیده"
        
        if should_delete:
            # حذف اکانت از پنل
            success, message = await api.delete_user(marzban_username)
            
            if success or ("User not found" in str(message) or "not found" in str(message).lower()):
                # تمیزکاری دیتابیس
                await crud_marzban_link.delete_marzban_link(marzban_username)
                await crud_user_note.delete_user_note(marzban_username)
                await crud_bot_managed_user.remove_from_managed_list(marzban_username)
                
                # ارسال پیام به کاربر
                keyboard = get_connection_guide_keyboard(is_for_test_account_expired=True)
                message_text = translator.get(
                    "customer.test_account.account_expired_notification", 
                    username=f"<code>{marzban_username}</code>",
                    reason=reason  # اضافه کردن دلیل
                )
                
                try:
                    await context.bot.send_message(
                        chat_id=chat_id, text=message_text,
                        parse_mode=ParseMode.HTML, reply_markup=keyboard
                    )
                except Exception as e:
                    LOGGER.warning(f"Could not send expiry message to user {chat_id}: {e}")
                
                LOGGER.info(f"Successfully cleaned up test account '{marzban_username}'. Reason: {reason}")
            else:
                LOGGER.error(f"Failed to delete test account '{marzban_username}'. API Error: {message}")
                # تلاش مجدد در ۱ ساعت آینده
                context.job_queue.run_once(
                    _cleanup_test_account_job, when=datetime.timedelta(hours=1),
                    data=job.data, name=f"retry_cleanup_{marzban_username}"
                )
        else:
            # اگر هنوز زمان/حجم باقی مانده، Job را دوباره زمان‌بندی کن (بررسی هر ۵ دقیقه)
            context.job_queue.run_once(
                _cleanup_test_account_job, when=datetime.timedelta(minutes=5),
                data=job.data, name=f"recheck_{marzban_username}"
            )
            
    except Exception as e:
        LOGGER.error(f"Critical error in _cleanup_test_account_job for {marzban_username}: {e}", exc_info=True)
        # تلاش مجدد در ۱۰ دقیقه آینده
        context.job_queue.run_once(
            _cleanup_test_account_job, when=datetime.timedelta(minutes=10),
            data=job.data, name=f"retry_error_{marzban_username}"
        )


async def handle_test_account_request(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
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
        await query.message.delete()

    if not await is_user_admin(user.id):
        limit = bot_settings.get('test_account_limit', 1)
        received_count = await crud_user.get_user_test_account_count(user.id)
        if received_count >= limit:
            await reply(translator.get("customer.test_account.limit_reached", limit=limit))
            return ConversationHandler.END
    
    await reply(translator.get("customer.test_account.prompt_for_username"))
    return ASK_USERNAME


async def get_username_and_create_account(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    user = update.effective_user
    base_username = update.message.text.strip()
    
    # اعتبارسنجی نام کاربری
    if not base_username or ' ' in base_username or not re.match(r"^[a-zA-Z0-9_]+$", base_username):
        await update.message.reply_text(translator.get("customer.test_account.invalid_username"))
        return ASK_USERNAME

    final_username = f"{base_username}test"

    # دریافت پنل‌های فعال برای تست
    active_test_panels = await crud_panel.get_active_test_panels()
    if not active_test_panels:
        await update.message.reply_text(translator.get("customer.test_account.not_available_now"))
        return ConversationHandler.END

    # انتخاب تصادفی یک پنل
    panel_for_test = random.choice(active_test_panels)
    panel_name_for_log = panel_for_test.name
    
    # ساخت آبجکت API
    api = await _get_api_for_panel(panel_for_test)
    if not api:
        await update.message.reply_text(translator.get('marzban.marzban_add_user.error_generic'))
        LOGGER.error(f"Failed to create API for panel {panel_for_test.name} (Type: {panel_for_test.panel_type})")
        return ConversationHandler.END

    # بررسی تکراری بودن نام کاربری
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
        # ادامه می‌دهیم، شاید خطا موقت باشد

    processing_message = await update.message.reply_text(translator.get("customer.test_account.processing"))

    bot_settings = await crud_bot_setting.load_bot_settings()
    
    try:
        hours = float(bot_settings.get('test_account_hours', 3.0))
        gb = float(bot_settings.get('test_account_gb', 1.0))
        if hours <= 0 or gb <= 0: raise ValueError
    except (ValueError, TypeError):
        LOGGER.warning("Invalid test account settings in DB. Using defaults (3 hours, 1 GB).")
        hours = 3.0
        gb = 1.0
        
    days_from_hours = hours / 24

    # ساخت کاربر با استفاده از تابع مشترک (که حالا از همه پنل‌ها پشتیبانی می‌کند)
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
        await send_log(bot=context.bot, text=f"🔴 API Error for Test Account\nUser: {user.id}\nUsername: `{final_username}`\nPanel: {panel_name_for_log}")
        return ConversationHandler.END

    # --- پردازش نتیجه موفقیت‌آمیز ---
    marzban_username = new_user_data.get('username', final_username)
    sub_link = new_user_data.get("subscription_url", "N/A")
    all_links = new_user_data.get("links", [])
    expire_timestamp = new_user_data.get('expire')

    # ذخیره در دیتابیس
    await crud_user.increment_user_test_account_count(user.id)
    await crud_marzban_link.create_or_update_link(marzban_username, user.id, panel_for_test.id)
    await crud_bot_managed_user.add_to_managed_list(marzban_username)
    await crud_user_note.create_or_update_user_note(
        marzban_username=marzban_username, duration=round(days_from_hours, 2),
        data_limit_gb=gb, price=0, is_test_account=True
    )
    
    # زمان‌بندی حذف خودکار
    if context.job_queue:
        try:
            if expire_timestamp and expire_timestamp > 0:
                cleanup_time = datetime.datetime.fromtimestamp(expire_timestamp, tz=datetime.timezone.utc)
            else:
                cleanup_time = datetime.datetime.now(tz=datetime.timezone.utc) + datetime.timedelta(hours=hours)
            
            context.job_queue.run_once(
                _cleanup_test_account_job, 
                when=cleanup_time,
                data={
                    'marzban_username': marzban_username, 
                    'chat_id': update.effective_chat.id,
                    'panel_id': panel_for_test.id
                },
                name=f"cleanup_test_{marzban_username}"
            )
            LOGGER.info(f"Scheduled cleanup job for '{marzban_username}' at {cleanup_time}.")
        except Exception as e:
            LOGGER.error(f"CRITICAL: Failed to schedule cleanup job for '{marzban_username}': {e}", exc_info=True)
    
    # ارسال پیام به کاربر
    caption_text = translator.get(
        "customer.test_account.success_v2", 
        hours=hours, 
        gb=gb, 
        username=f"<code>{html.escape(marzban_username)}</code>",
        panel_name=f"<b>{html.escape(panel_name_for_log)}</b>"
    )
    caption_text += f"\n\n<code>{html.escape(sub_link)}</code>"
    reply_markup = get_connection_guide_keyboard()
    
    qr_code_image = None
    if sub_link and sub_link != "N/A":
        try:
            img = qrcode.make(sub_link)
            buffer = io.BytesIO()
            img.save(buffer, 'PNG')
            buffer.seek(0)
            qr_code_image = buffer
        except Exception as e:
            LOGGER.error(f"Failed to generate QR code for test account: {e}")

    await processing_message.delete()
    
    if qr_code_image:
        await update.message.reply_photo(photo=qr_code_image, caption=caption_text, parse_mode=ParseMode.HTML, reply_markup=reply_markup)
    else:
        await update.message.reply_text(text=caption_text, parse_mode=ParseMode.HTML, disable_web_page_preview=True, reply_markup=reply_markup)

    if all_links and panel_for_test.panel_type != PanelType.MARZBAN:
        links_str = "\n".join([f"<code>{html.escape(link)}</code>" for link in all_links])
        await update.message.reply_text(
            translator.get("customer.test_account.individual_links_title") + "\n\n" + links_str,
            parse_mode=ParseMode.HTML, disable_web_page_preview=True
        )


    # لاگ ادمین
    user_is_admin = await is_user_admin(user.id)
    admin_flag = " (Admin)" if user_is_admin else ""
    log_message = (
        f"🧪 *Test Account Created*{admin_flag}\n\n"
        f"👤 **User:** {user.mention_html()}\n"
        f"🆔 **ID:** `{user.id}`\n"
        f"🤖 **Account:** `{marzban_username}`\n"
        f"🖥️ **Panel:** `{panel_name_for_log}`"
    )
    await send_log(bot=context.bot, text=log_message, parse_mode=ParseMode.HTML)

    from shared.keyboards import get_customer_main_menu_keyboard
    keyboard = await get_customer_main_menu_keyboard(user_id=user.id)
    await update.message.reply_text(translator.get("general.returned_to_main_menu"), reply_markup=keyboard)
    
    return ConversationHandler.END