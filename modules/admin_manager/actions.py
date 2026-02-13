# FILE: modules/admin_manager/actions.py

import logging
from telegram import Update, error, InlineKeyboardMarkup, InlineKeyboardButton
from telegram.ext import ContextTypes, ConversationHandler
from telegram.constants import ParseMode

from database.crud import admin as crud_admin
from shared.translator import _
from .keyboards import (
    get_admin_list_keyboard,
    get_admin_detail_keyboard,
    get_add_admin_cancel_keyboard
)
from shared.keyboards import get_settings_and_tools_keyboard
from database.crud import user as crud_user
LOGGER = logging.getLogger(__name__)

GET_ADMIN_ID = 1


async def show_admin_management_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    admins = await crud_admin.get_all_admins()
    count = len(admins)

    keyboard = await get_admin_list_keyboard()
    text = _("support_panel.management.menu_title", count=count)

    if update.callback_query:
        await update.callback_query.answer()
        try:
            await update.callback_query.edit_message_text(
                text=text,
                reply_markup=keyboard,
                parse_mode=ParseMode.HTML
            )
        except error.BadRequest:
            pass
    else:
        await update.message.reply_text(
            text=text,
            reply_markup=keyboard,
            parse_mode=ParseMode.MARKDOWN
        )


async def show_admin_detail(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()

    target_user_id = int(query.data.split("_")[-1])

    admins = await crud_admin.get_all_admins()
    target_admin = next((a for a in admins if a.user_id == target_user_id), None)

    if not target_admin:
        await query.answer("❌ ادمین یافت نشد.", show_alert=True)
        await show_admin_management_menu(update, context)
        return

    join_date = target_admin.created_at.strftime("%Y-%m-%d") if target_admin.created_at else "N/A"
    promoter = target_admin.promoted_by if target_admin.promoted_by else "System"
    commission_rate = target_admin.commission_rate if target_admin.commission_rate is not None else 20
    name = target_admin.first_name or target_admin.username or "بی‌نام"

    # Get wallet balance
    wallet_balance = 0
    try:
        user_data = await crud_user.get_user_by_id(target_user_id)
        if user_data:
            wallet_balance = int(user_data.wallet_balance or 0)
    except Exception:
        pass

    # Get services stats
    from database.crud import bot_managed_user as crud_bot_managed_user
    my_usernames = await crud_bot_managed_user.get_users_created_by(target_user_id)
    total_services = len(my_usernames)
    unsettled = await crud_bot_managed_user.get_unsettled_by_admin(target_user_id)
    total_sold = await crud_bot_managed_user.get_total_debt(target_user_id)

    text = f"👤 <b>اطلاعات ادمین: {name}</b>\n"
    text += "━━━━━━━━━━━━━━━━━━━━\n\n"
    text += f"🆔 <b>آیدی:</b> <code>{target_admin.user_id}</code>\n"
    text += f"📛 <b>نام:</b> {name}\n"
    text += f"📅 <b>عضویت:</b> {join_date}\n"
    text += f"👑 <b>افزوده توسط:</b> {promoter}\n\n"
    text += "━━━━━━━━━━━━━━━━━━━━\n"
    text += f"📊 <b>کمیسیون:</b> {commission_rate}%\n"
    text += f"💰 <b>موجودی کیف پول:</b> {wallet_balance:,} تومان\n\n"
    text += "━━━━━━━━━━━━━━━━━━━━\n"
    text += f"📈 <b>آمار عملکرد:</b>\n"
    text += f"📦 <b>تعداد سرویس‌ها:</b> {total_services}\n"
    text += f"💰 <b>مجموع فروش:</b> {total_sold:,} تومان"

    keyboard = get_admin_detail_keyboard(target_user_id, commission_rate, total_services)
    await query.edit_message_text(text=text, reply_markup=keyboard, parse_mode=ParseMode.HTML)


async def delete_admin(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    target_user_id = int(query.data.split("_")[-1])

    success = await crud_admin.remove_admin(target_user_id)

    if success:
        msg = _("support_panel.management.delete_success", user_id=target_user_id)
        await query.answer(msg, show_alert=True)
    else:
        await query.answer("❌ خطا در حذف.", show_alert=True)

    await show_admin_management_menu(update, context)


async def start_add_admin(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer()

    msg = _("support_panel.management.prompt_add_admin")

    try:
        await query.message.delete()
    except:
        pass

    await context.bot.send_message(
        chat_id=update.effective_chat.id,
        text=msg,
        reply_markup=get_add_admin_cancel_keyboard(),
        parse_mode=ParseMode.MARKDOWN
    )
    return GET_ADMIN_ID


async def process_add_admin_input(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    user_input = update.message
    target_id = None
    target_username = None

    if user_input.forward_origin:
        origin = user_input.forward_origin
        if origin.type == 'user':
            target_id = origin.sender_user.id
            target_username = origin.sender_user.username or origin.sender_user.first_name
            target_first_name = origin.sender_user.first_name
        elif origin.type == 'hidden_user':
            await update.message.reply_text(
                "⚠️ کاربر Hidden است. لطفاً آیدی عددی وارد کنید.",
                reply_markup=get_add_admin_cancel_keyboard()
            )
            return GET_ADMIN_ID
        else:
            await update.message.reply_text(
                "⚠️ این نوع فوروارد پشتیبانی نمی‌شود.",
                reply_markup=get_add_admin_cancel_keyboard()
            )
            return GET_ADMIN_ID

    elif user_input.text and user_input.text.isdigit():
        target_id = int(user_input.text)
        target_username = "User"
        target_first_name = None
        try:
            chat = await context.bot.get_chat(target_id)
            target_first_name = chat.first_name
            target_username = chat.username or chat.first_name or "User"
        except Exception:
            pass
    else:
        await update.message.reply_text(
            _("support_panel.management.add_error"),
            reply_markup=get_add_admin_cancel_keyboard()
        )
        return GET_ADMIN_ID

    promoter_name = update.effective_user.first_name
    success = await crud_admin.add_admin(target_id, target_username, promoted_by=promoter_name, first_name=target_first_name)

    if success:
        await update.message.reply_text(
            _("support_panel.management.add_success", name=target_username or target_id),
            reply_markup=get_settings_and_tools_keyboard()
        )
        try:
            await context.bot.send_message(
                target_id,
                "🎉 شما ادمین شدید. /start بزنید."
            )
        except:
            pass
        return ConversationHandler.END
    else:
        await update.message.reply_text(
            _("support_panel.management.add_exists"),
            reply_markup=get_settings_and_tools_keyboard()
        )
        return ConversationHandler.END


async def cancel_add_admin(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    await update.message.reply_text(
        "❌ عملیات افزودن مدیر لغو شد.",
        reply_markup=get_settings_and_tools_keyboard()
    )
    return ConversationHandler.END


async def invalid_input_during_add_admin(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    await update.message.reply_text(
        _("support_panel.management.add_error"),
        reply_markup=get_add_admin_cancel_keyboard()
    )
    return GET_ADMIN_ID


# --- Commission Settings ---
EDITING_ADMIN_COMMISSION = 50


async def prompt_commission_rate(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer()

    target_user_id = int(query.data.split("_")[-1])
    context.user_data['commission_target_admin'] = target_user_id

    admin = await crud_admin.get_admin_by_user_id(target_user_id)
    current_rate = admin.commission_rate if admin and admin.commission_rate is not None else 20
    name = admin.first_name or admin.username or str(target_user_id)

    text = f"📊 <b>تنظیم کمیسیون برای {name}</b>\n\n💰 درصد فعلی: <b>{current_rate}%</b>\n\n🔢 درصد جدید را وارد کنید:\n(عدد بین 0 تا 100 | برای انصراف /cancel بزنید)"

    await query.edit_message_text(text=text, parse_mode=ParseMode.HTML)
    return EDITING_ADMIN_COMMISSION


async def save_admin_commission(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    text = update.message.text.strip()
    target_user_id = context.user_data.get('commission_target_admin')

    if not target_user_id:
        await update.message.reply_text("❌ خطای نشست. دوباره تلاش کنید.")
        return ConversationHandler.END

    try:
        rate = int(text)
        if rate < 0 or rate > 100:
            raise ValueError
    except ValueError:
        await update.message.reply_text(
            "❌ لطفاً یک عدد صحیح بین 0 تا 100 وارد کنید.",
            parse_mode=ParseMode.HTML
        )
        return EDITING_ADMIN_COMMISSION

    success = await crud_admin.update_admin_commission(target_user_id, rate)

    if success:
        admin = await crud_admin.get_admin_by_user_id(target_user_id)
        name = admin.first_name or admin.username or str(target_user_id)
        await update.message.reply_text(
            f"✅ درصد کمیسیون <b>{name}</b> به <b>{rate}%</b> تغییر یافت.",
            parse_mode=ParseMode.HTML
        )
    else:
        await update.message.reply_text("❌ خطا در ذخیره کمیسیون.")

    context.user_data.pop('commission_target_admin', None)
    await show_admin_management_menu(update, context)
    return ConversationHandler.END



async def show_admin_services(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()

    import math
    parts = query.data.split("_")

    if "page" in query.data:
        page = int(parts[3])
        target_user_id = int(parts[4])
    else:
        target_user_id = int(parts[-1])
        page = 1

    admin = await crud_admin.get_admin_by_user_id(target_user_id)
    name = admin.first_name or admin.username or str(target_user_id)

    from database.crud.bot_managed_user import get_session
    from database.models.bot_managed_user import BotManagedUser
    from sqlalchemy import select

    async with get_session() as session:
        stmt = select(BotManagedUser).where(
            BotManagedUser.created_by_admin_id == target_user_id
        ).order_by(BotManagedUser.created_at.desc())
        result = await session.execute(stmt)
        all_items = list(result.scalars().all())

    total = len(all_items)
    per_page = 10
    total_pages = math.ceil(total / per_page) if total > 0 else 1
    if page > total_pages: page = total_pages
    if page < 1: page = 1

    start = (page - 1) * per_page
    end = start + per_page
    page_items = all_items[start:end]

    text = f"📦 <b>لیست سرویس‌های {name}</b> ({total} سرویس)"
    if total_pages > 1:
        text += f" — صفحه {page}/{total_pages}"
    text += "\n━━━━━━━━━━━━━━━━━━━━\n\n"

    if not page_items:
        text += "❌ هیچ سرویسی ساخته نشده."
    else:
        for i, item in enumerate(page_items, start + 1):
            created = item.created_at.strftime("%Y-%m-%d") if item.created_at else "نامشخص"
            price_text = f"{item.price:,} تومان" if item.price else "رایگان"
            vol = f"{item.volume_gb}GB" if item.volume_gb else "نامحدود"
            dur = f"{item.duration_days} روز" if item.duration_days else "نامحدود"

            text += f"{i}. <code>{item.marzban_username}</code>\n"
            text += f"   📦 {vol} | ⏱ {dur} | 💰 {price_text}\n"
            text += f"   📅 {created}\n\n"

    keyboard_rows = []

    if total_pages > 1:
        nav_row = []
        if page > 1:
            nav_row.append(InlineKeyboardButton("◀️ قبلی", callback_data=f"admin_services_page_{page-1}_{target_user_id}"))
        nav_row.append(InlineKeyboardButton(f"📄 {page}/{total_pages}", callback_data="noop"))
        if page < total_pages:
            nav_row.append(InlineKeyboardButton("بعدی ▶️", callback_data=f"admin_services_page_{page+1}_{target_user_id}"))
        keyboard_rows.append(nav_row)

    keyboard_rows.append([InlineKeyboardButton("🔙 بازگشت", callback_data=f"admin_manage_detail_{target_user_id}")])

    await query.edit_message_text(
        text=text,
        reply_markup=InlineKeyboardMarkup(keyboard_rows),
        parse_mode=ParseMode.HTML
    )