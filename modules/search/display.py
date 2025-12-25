# FILE: modules/search/display.py

import asyncio
import logging
import jdatetime
from datetime import datetime
from telegram import Update, ReplyKeyboardMarkup, KeyboardButton, InlineKeyboardMarkup, InlineKeyboardButton
from telegram.ext import ContextTypes, ConversationHandler
from telegram.constants import ParseMode
from telegram import InlineKeyboardMarkup, InlineKeyboardButton
from database.crud import user as crud_user
from database.crud import marzban_link as crud_marzban_link
from database.crud.user import toggle_user_block
from shared.keyboards import get_admin_main_menu_keyboard
from shared.callback_types import UserInfoCallback
from shared.translator import _
from shared import panel_utils

LOGGER = logging.getLogger(__name__)

# Conversation states
AWAIT_USER_ID, MAIN_MENU, EDIT_NOTE, WALLET_AMOUNT = range(4)

# Constants
GB_IN_BYTES = 1024 ** 3


def _format_jalali_date(dt: datetime) -> str:
    """تبدیل تاریخ میلادی به شمسی"""
    if not dt:
        return "—"
    try:
        jalali = jdatetime.datetime.fromgregorian(datetime=dt)
        return jalali.strftime("%Y/%m/%d - %H:%M")
    except:
        return dt.strftime("%Y/%m/%d - %H:%M")


def _format_time_ago(dt: datetime) -> str:
    """محاسبه زمان گذشته"""
    if not dt:
        return _("user_info.profile.never_active")
    
    now = datetime.now()
    diff = now - dt
    
    minutes = int(diff.total_seconds() / 60)
    hours = int(diff.total_seconds() / 3600)
    days = diff.days
    
    if minutes < 1:
        return "همین الان"
    elif minutes < 60:
        return _("user_info.profile.minutes_ago", minutes=minutes)
    elif hours < 24:
        return _("user_info.profile.hours_ago", hours=hours)
    elif days < 30:
        return _("user_info.profile.days_ago", days=days)
    else:
        return _format_jalali_date(dt)


def _format_currency(amount) -> str:
    """فرمت پول"""
    if not amount:
        return "0"
    return f"{int(amount):,}"


async def show_user_full_profile(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """نمایش کارت خلاصه کاربر با تب‌بندی"""
    
    target_user_id = context.user_data.get('target_user_id')
    if not target_user_id:
        await update.effective_message.reply_text(_("user_info.prompts.error_no_user_id"))
        return ConversationHandler.END
    
    user_data = await crud_user.get_user_with_relations(target_user_id)
    if not user_data:
        await update.effective_message.reply_text(
            _("user_info.prompts.user_not_found", user_id=target_user_id),
            parse_mode=ParseMode.MARKDOWN
        )
        return MAIN_MENU
    
    links = await crud_marzban_link.get_links_by_telegram_id_with_panel(target_user_id)
    pending_count = len(user_data.pending_invoices) if user_data.pending_invoices else 0
    
    status_emoji = "🚫" if user_data.is_blocked else "✅"
    status_text = "مسدود" if user_data.is_blocked else "فعال"
    username_text = f"@{user_data.username}" if user_data.username else "—"
    
    message_parts = [
        "╔══════════════════════════════════╗",
        f"║  👤 {user_data.first_name or '—'} │ {username_text}",
        f"║  🆔 `{target_user_id}` │ {status_emoji} {status_text}",
        "╠══════════════════════════════════╣",
        f"║  💳 {_format_currency(user_data.wallet_balance)} تومان │ 🧾 {pending_count} فاکتور",
        f"║  📱 {len(links)} سرویس │ 🎁 {user_data.test_accounts_received} تست",
        "╚══════════════════════════════════╝",
    ]
    
    message_text = "\n".join(message_parts)
    
    block_text = "🔓 آنبلاک" if user_data.is_blocked else "🚫 بلاک"
    
    inline_keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("👤 پروفایل", callback_data=f"tab_profile_{target_user_id}"),
            InlineKeyboardButton(f"📱 سرویس‌ها ({len(links)})", callback_data=f"tab_services_{target_user_id}"),
        ],
        [
            InlineKeyboardButton("💰 مالی", callback_data=f"tab_financial_{target_user_id}"),
            InlineKeyboardButton("📝 یادداشت", callback_data=f"tab_note_{target_user_id}"),
        ],
        [
            InlineKeyboardButton(block_text, callback_data=f"toggle_block_{target_user_id}"),
            InlineKeyboardButton("📨 پیام", callback_data=f"send_message_{target_user_id}"),
        ],
        [
            InlineKeyboardButton("🔄 بروزرسانی", callback_data=UserInfoCallback("refresh", target_user_id, "full").to_string()),
            InlineKeyboardButton("❌ بستن", callback_data=UserInfoCallback("close").to_string()),
        ]
    ])
    
    target_message = update.effective_message
    
    try:
        if update.callback_query:
            await target_message.edit_text(
                message_text, 
                reply_markup=inline_keyboard,
                parse_mode=ParseMode.MARKDOWN
            )
        else:
            await target_message.reply_text(
                message_text, 
                reply_markup=inline_keyboard,
                parse_mode=ParseMode.MARKDOWN
            )
    except Exception as e:
        LOGGER.error(f"Error sending user profile: {e}")
        try:
            if update.callback_query:
                await target_message.edit_text(message_text, reply_markup=inline_keyboard)
            else:
                await target_message.reply_text(message_text, reply_markup=inline_keyboard)
        except Exception as e2:
            LOGGER.error(f"Error sending without parse mode: {e2}")
    
    return MAIN_MENU

async def show_tab_profile(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """تب پروفایل"""
    query = update.callback_query
    await query.answer()
    
    target_user_id = int(query.data.split("_")[-1])
    context.user_data['target_user_id'] = target_user_id
    
    user_data = await crud_user.get_user_with_relations(target_user_id)
    if not user_data:
        await query.edit_message_text(_("user_info.prompts.user_not_found", user_id=target_user_id))
        return MAIN_MENU
    
    username_text = f"@{user_data.username}" if user_data.username else _("user_info.profile.no_username")
    status_text = "🚫 مسدود" if user_data.is_blocked else "✅ فعال"
    
    message_parts = [
        "╔══════════════════════════════════╗",
        f"║  👤 پروفایل کاربر",
        "╠══════════════════════════════════╣",
        f"║  🆔 آیدی: `{target_user_id}`",
        f"║  👤 نام: {user_data.first_name or '—'}",
        f"║  📱 یوزرنیم: {username_text}",
        f"║  📅 عضویت: {_format_jalali_date(user_data.join_date)}",
        f"║  ⏰ آخرین فعالیت: {_format_time_ago(user_data.last_activity)}",
        f"║  🔒 وضعیت: {status_text}",
        "╚══════════════════════════════════╝",
    ]
    
    message_text = "\n".join(message_parts)
    
    inline_keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("🔙 بازگشت", callback_data=UserInfoCallback("refresh", target_user_id, "full").to_string()),
        ]
    ])
    
    await query.edit_message_text(message_text, reply_markup=inline_keyboard, parse_mode=ParseMode.MARKDOWN)
    return MAIN_MENU


async def show_tab_services(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """تب سرویس‌ها"""
    query = update.callback_query
    await query.answer()
    
    target_user_id = int(query.data.split("_")[-1])
    context.user_data['target_user_id'] = target_user_id
    
    links = await crud_marzban_link.get_links_by_telegram_id_with_panel(target_user_id)
    
    message_parts = [
        "╔══════════════════════════════════╗",
        f"║  📱 سرویس‌ها ({len(links)})",
        "╠══════════════════════════════════╣",
    ]
    
    if not links:
        message_parts.append("║  ❌ هیچ سرویسی متصل نیست")
    else:
        tasks = [panel_utils.get_user_data_from_panels(link.marzban_username) for link in links]
        results = await asyncio.gather(*tasks, return_exceptions=True)
        
        for i, result in enumerate(results):
            if isinstance(result, Exception) or not result:
                continue
            
            service = result
            username = service.get("username", "N/A")
            status = service.get("status", "unknown")
            
            data_limit = service.get("data_limit", 0)
            used_traffic = service.get("used_traffic", 0)
            
            if data_limit > 0:
                remaining_gb = (data_limit - used_traffic) / GB_IN_BYTES
                total_gb = data_limit / GB_IN_BYTES
                data_text = f"{remaining_gb:.1f}/{total_gb:.0f} GB"
            else:
                data_text = "♾️ نامحدود"
            
            expire_ts = service.get("expire")
            if expire_ts and expire_ts > 0:
                expire_date = datetime.fromtimestamp(expire_ts)
                days_left = (expire_date - datetime.now()).days
                if days_left < 0:
                    time_text = "❌ منقضی"
                    status_emoji = "🔴"
                elif days_left == 0:
                    time_text = "⚠️ امروز"
                    status_emoji = "🟡"
                elif days_left <= 3:
                    time_text = f"⚠️ {days_left} روز"
                    status_emoji = "🟡"
                else:
                    time_text = f"{days_left} روز"
                    status_emoji = "🟢"
            else:
                time_text = "♾️ نامحدود"
                status_emoji = "🟢"
            
            panel_name = links[i].panel.name if links[i].panel else "—"
            
            message_parts.append(f"║  {status_emoji} `{username}`")
            message_parts.append(f"║     📊 {data_text} │ ⏳ {time_text}")
            message_parts.append(f"║     🖥️ {panel_name}")
            message_parts.append("║  ─────────────────────")
    
    message_parts.append("╚══════════════════════════════════╝")
    
    message_text = "\n".join(message_parts)
    
    inline_keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("🔙 بازگشت", callback_data=UserInfoCallback("refresh", target_user_id, "full").to_string()),
        ]
    ])
    
    await query.edit_message_text(message_text, reply_markup=inline_keyboard, parse_mode=ParseMode.MARKDOWN)
    return MAIN_MENU


async def show_tab_financial(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """تب مالی"""
    query = update.callback_query
    await query.answer()
    
    target_user_id = int(query.data.split("_")[-1])
    context.user_data['target_user_id'] = target_user_id
    
    user_data = await crud_user.get_user_with_relations(target_user_id)
    if not user_data:
        await query.edit_message_text(_("user_info.prompts.user_not_found", user_id=target_user_id))
        return MAIN_MENU
    
    pending_count = len(user_data.pending_invoices) if user_data.pending_invoices else 0
    
    message_parts = [
        "╔══════════════════════════════════╗",
        f"║  💰 اطلاعات مالی",
        "╠══════════════════════════════════╣",
        f"║  💳 موجودی: {_format_currency(user_data.wallet_balance)} تومان",
        f"║  🧾 فاکتور باز: {pending_count}",
        f"║  🎁 اکانت تست: {user_data.test_accounts_received}",
        "╚══════════════════════════════════╝",
    ]
    
    message_text = "\n".join(message_parts)
    
    inline_keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("💰 شارژ کیف پول", callback_data=f"charge_wallet_{target_user_id}"),
        ],
        [
            InlineKeyboardButton("🔙 بازگشت", callback_data=UserInfoCallback("refresh", target_user_id, "full").to_string()),
        ]
    ])
    
    await query.edit_message_text(message_text, reply_markup=inline_keyboard, parse_mode=ParseMode.MARKDOWN)
    return MAIN_MENU


async def show_tab_note(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """تب یادداشت"""
    query = update.callback_query
    await query.answer()
    
    target_user_id = int(query.data.split("_")[-1])
    context.user_data['target_user_id'] = target_user_id
    
    user_data = await crud_user.get_user_by_id(target_user_id)
    if not user_data:
        await query.edit_message_text(_("user_info.prompts.user_not_found", user_id=target_user_id))
        return MAIN_MENU
    
    current_note = user_data.admin_note if user_data.admin_note else "یادداشتی ثبت نشده"
    
    message_parts = [
        "╔══════════════════════════════════╗",
        f"║  📝 یادداشت مدیر",
        "╠══════════════════════════════════╣",
        f"║  {current_note}",
        "╚══════════════════════════════════╝",
    ]
    
    message_text = "\n".join(message_parts)
    
    buttons = [
        [InlineKeyboardButton("✏️ ویرایش", callback_data=UserInfoCallback("edit_note", target_user_id).to_string())]
    ]
    if user_data.admin_note:
        buttons.append([InlineKeyboardButton("🗑️ حذف", callback_data=UserInfoCallback("delete_note", target_user_id).to_string())])
    buttons.append([InlineKeyboardButton("🔙 بازگشت", callback_data=UserInfoCallback("refresh", target_user_id, "full").to_string())])
    
    inline_keyboard = InlineKeyboardMarkup(buttons)
    
    await query.edit_message_text(message_text, reply_markup=inline_keyboard, parse_mode=ParseMode.MARKDOWN)
    return MAIN_MENU

async def start_customer_info(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    await update.message.reply_text(
        _("user_info.prompts.enter_user_id"),
        reply_markup=ReplyKeyboardMarkup(
            [[KeyboardButton(_("user_info.menu.back_to_main"))]],
            resize_keyboard=True
        )
    )
    return AWAIT_USER_ID


async def process_user_id(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """پردازش آیدی کاربر و نمایش پروفایل کامل"""
    
    target_user_id = context.user_data.get('target_user_id')
    
    if not target_user_id:
        user_input = update.message.text.strip()
        if not user_input.isdigit():
            await update.message.reply_text(_("user_info.prompts.invalid_user_id"))
            return AWAIT_USER_ID
        target_user_id = int(user_input)
    
    context.user_data['target_user_id'] = target_user_id
    
    return await show_user_full_profile(update, context)


async def show_comprehensive_info(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """نمایش اطلاعات جامع - ریدایرکت به پروفایل کامل"""
    return await show_user_full_profile(update, context)


async def show_services(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """نمایش سرویس‌ها - ریدایرکت به پروفایل کامل"""
    return await show_user_full_profile(update, context)


async def show_note_manager(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """مدیریت یادداشت"""
    target_user_id = context.user_data.get('target_user_id')
    if not target_user_id:
        await update.message.reply_text(_("user_info.prompts.error_no_user_id"))
        return ConversationHandler.END

    user_data = await crud_user.get_user_by_id(target_user_id)
    if not user_data:
        await update.message.reply_text(_("user_info.prompts.user_not_found", user_id=target_user_id))
        return MAIN_MENU

    current_note = user_data.admin_note if user_data.admin_note else _("user_info.note.no_note")

    message_parts = [
        "╔══════════════════════════════════╗",
        f"║  {_('user_info.note.title')}",
        "╠══════════════════════════════════╣",
        f"║ 📝 {current_note}",
        "╚══════════════════════════════════╝",
    ]
    message_text = "\n".join(message_parts)

    buttons = [
        [InlineKeyboardButton(_("user_info.buttons.edit_note"), callback_data=UserInfoCallback("edit_note", target_user_id).to_string())]
    ]
    if user_data.admin_note:
        buttons.append([InlineKeyboardButton(_("user_info.buttons.delete_note"), callback_data=UserInfoCallback("delete_note", target_user_id).to_string())])
    buttons.append([InlineKeyboardButton("🔙 بازگشت", callback_data=UserInfoCallback("refresh", target_user_id, "full").to_string())])

    inline_keyboard = InlineKeyboardMarkup(buttons)

    await update.effective_message.reply_text(message_text, reply_markup=inline_keyboard)
    return MAIN_MENU


async def prompt_for_note(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer()

    callback_data = UserInfoCallback.from_str(query.data)
    if not callback_data:
        return MAIN_MENU

    if callback_data.action == "delete_note":
        success = await crud_user.update_user_note(callback_data.user_id, None)
        if success:
            await query.edit_message_text(_("user_info.note.note_deleted"))
        else:
            await query.edit_message_text(_("user_info.note.delete_error"))
        return MAIN_MENU

    await query.message.reply_text(_("user_info.prompts.note_prompt"))
    context.user_data['editing_note_for'] = callback_data.user_id
    return EDIT_NOTE


async def save_note(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    note_text = update.message.text.strip()
    target_user_id = context.user_data.get('editing_note_for')

    if not target_user_id:
        await update.message.reply_text(_("user_info.prompts.error_no_user_id"))
        return ConversationHandler.END

    success = await crud_user.update_user_note(target_user_id, note_text)

    if success:
        await update.message.reply_text(_("user_info.note.note_saved"))
    else:
        await update.message.reply_text(_("user_info.note.note_error"))

    del context.user_data['editing_note_for']
    
    context.user_data['target_user_id'] = target_user_id
    return await show_user_full_profile(update, context)


async def refresh_data(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer(_("user_info.messages.refreshing"))

    callback_data = UserInfoCallback.from_str(query.data)
    if not callback_data or not callback_data.user_id:
        return MAIN_MENU

    context.user_data['target_user_id'] = callback_data.user_id
    return await show_user_full_profile(update, context)


async def close_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if update.callback_query:
        await update.callback_query.answer()
        await update.callback_query.message.delete()
        await update.callback_query.message.reply_text(
            _("user_info.messages.back_to_main"),
            reply_markup=get_admin_main_menu_keyboard()
        )
    else:
        await update.message.reply_text(
            _("user_info.messages.back_to_main"),
            reply_markup=get_admin_main_menu_keyboard()
        )

    context.user_data.pop('target_user_id', None)
    context.user_data.pop('editing_note_for', None)

    return ConversationHandler.END


async def handle_block_toggle(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """تغییر وضعیت بلاک کاربر"""
    target_user_id = context.user_data.get('target_user_id')
    if not target_user_id:
        await update.effective_message.reply_text(_("user_info.prompts.error_no_user_id"))
        return MAIN_MENU

    success, is_blocked = await toggle_user_block(target_user_id)

    if not success:
        await update.effective_message.reply_text(_("user_info.block.error"))
        return MAIN_MENU

    if is_blocked:
        await update.effective_message.reply_text(_("user_info.block.blocked", user_id=target_user_id))
    else:
        await update.effective_message.reply_text(_("user_info.block.unblocked", user_id=target_user_id))

    return await show_user_full_profile(update, context)
async def handle_toggle_block(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """تغییر وضعیت بلاک از دکمه شیشه‌ای"""
    query = update.callback_query
    
    target_user_id = int(query.data.split("_")[-1])
    context.user_data['target_user_id'] = target_user_id
    
    LOGGER.info(f"Toggling block for user: {target_user_id}")
    
    success, is_blocked = await toggle_user_block(target_user_id)
    
    LOGGER.info(f"Result: success={success}, is_blocked={is_blocked}")
    
    if not success:
        await query.answer("❌ خطا در تغییر وضعیت", show_alert=True)
        return MAIN_MENU
    
    if is_blocked:
        await query.answer("🚫 کاربر مسدود شد", show_alert=True)
    else:
        await query.answer("✅ کاربر آزاد شد", show_alert=True)
    
    return await show_user_full_profile(update, context)

async def display_user_info_action(update: Update, context: ContextTypes.DEFAULT_TYPE, telegram_id: int):
    """تابع wrapper برای نمایش اطلاعات کاربر از ماژول‌های دیگر"""
    context.user_data['target_user_id'] = telegram_id
    return await show_user_full_profile(update, context)

async def handle_coming_soon(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """پیام موقت برای دکمه‌های در حال توسعه"""
    query = update.callback_query
    await query.answer("🚧 این قابلیت به زودی اضافه می‌شود!", show_alert=True)
    return MAIN_MENU


async def handle_charge_wallet(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """شارژ کیف پول - ریدایرکت به مدیریت موجودی"""
    query = update.callback_query
    await query.answer()
    
    target_user_id = int(query.data.split("_")[-1])
    
    # ذخیره اطلاعات برای balance_management
    user_info = await crud_user.get_user_by_id(target_user_id)
    if not user_info:
        await query.answer("❌ کاربر یافت نشد", show_alert=True)
        return MAIN_MENU
    
    context.user_data['managed_user_id'] = target_user_id
    context.user_data['managed_user_info'] = user_info
    
    # نمایش منوی شارژ
    balance = await crud_user.get_user_wallet_balance(target_user_id) or 0
    
    text = f"💰 مدیریت موجودی\n\n"
    text += f"👤 کاربر: {user_info.first_name}\n"
    text += f"🆔 آیدی: `{target_user_id}`\n"
    text += f"💳 موجودی فعلی: {int(balance):,} تومان\n\n"
    text += "یک گزینه انتخاب کنید:"
    
    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("➕ افزایش", callback_data=f"wallet_increase_{target_user_id}"),
            InlineKeyboardButton("➖ کاهش", callback_data=f"wallet_decrease_{target_user_id}")
        ],
        [
            InlineKeyboardButton("🔙 بازگشت", callback_data=UserInfoCallback("refresh", target_user_id, "full").to_string())
        ]
    ])
    
    await query.edit_message_text(text, reply_markup=keyboard, parse_mode=ParseMode.MARKDOWN)
    return MAIN_MENU

async def handle_wallet_increase(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """درخواست مبلغ افزایش"""
    query = update.callback_query
    await query.answer()
    
    target_user_id = int(query.data.split("_")[-1])
    context.user_data['wallet_action'] = 'increase'
    context.user_data['wallet_user_id'] = target_user_id
    
    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("❌ انصراف", callback_data=f"charge_wallet_{target_user_id}")]
    ])
    
    await query.edit_message_text(
        "➕ مبلغ افزایش موجودی را به تومان وارد کنید:",
        reply_markup=keyboard
    )
    return WALLET_AMOUNT


async def handle_wallet_decrease(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """درخواست مبلغ کاهش"""
    query = update.callback_query
    await query.answer()
    
    target_user_id = int(query.data.split("_")[-1])
    context.user_data['wallet_action'] = 'decrease'
    context.user_data['wallet_user_id'] = target_user_id
    
    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("❌ انصراف", callback_data=f"charge_wallet_{target_user_id}")]
    ])
    
    await query.edit_message_text(
        "➖ مبلغ کاهش موجودی را به تومان وارد کنید:",
        reply_markup=keyboard
    )
    return WALLET_AMOUNT


async def process_wallet_amount(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """پردازش مبلغ وارد شده"""
    try:
        amount = int(update.message.text.strip().replace(",", ""))
        if amount <= 0:
            raise ValueError
    except (ValueError, TypeError):
        await update.message.reply_text("❌ مبلغ نامعتبر است. لطفاً یک عدد مثبت وارد کنید:")
        return WALLET_AMOUNT
    
    action = context.user_data.get('wallet_action')
    target_user_id = context.user_data.get('wallet_user_id')
    
    if not action or not target_user_id:
        await update.message.reply_text("❌ خطا! لطفاً دوباره تلاش کنید.")
        return MAIN_MENU
    
    admin_name = update.effective_user.full_name
    new_balance = None
    
    if action == 'increase':
        new_balance = await crud_user.increase_wallet_balance(target_user_id, amount)
        if new_balance is not None:
            await update.message.reply_text(f"✅ مبلغ {amount:,} تومان به کیف پول اضافه شد.\n💳 موجودی جدید: {int(new_balance):,} تومان")
            try:
                await context.bot.send_message(
                    chat_id=target_user_id,
                    text=f"💰 کیف پول شما توسط {admin_name} شارژ شد!\n➕ مبلغ: {amount:,} تومان\n💳 موجودی جدید: {int(new_balance):,} تومان"
                )
            except Exception as e:
                LOGGER.warning(f"Could not notify user {target_user_id}: {e}")
    else:
        new_balance = await crud_user.decrease_wallet_balance(target_user_id, amount)
        if new_balance is not None:
            await update.message.reply_text(f"✅ مبلغ {amount:,} تومان از کیف پول کسر شد.\n💳 موجودی جدید: {int(new_balance):,} تومان")
            try:
                await context.bot.send_message(
                    chat_id=target_user_id,
                    text=f"💰 از کیف پول شما توسط {admin_name} کسر شد.\n➖ مبلغ: {amount:,} تومان\n💳 موجودی جدید: {int(new_balance):,} تومان"
                )
            except Exception as e:
                LOGGER.warning(f"Could not notify user {target_user_id}: {e}")
        else:
            await update.message.reply_text("❌ موجودی کافی نیست!")
            return WALLET_AMOUNT
    
    # پاکسازی
    context.user_data.pop('wallet_action', None)
    context.user_data.pop('wallet_user_id', None)
    
    # بازگشت به پروفایل
    context.user_data['target_user_id'] = target_user_id
    return await show_user_full_profile(update, context)