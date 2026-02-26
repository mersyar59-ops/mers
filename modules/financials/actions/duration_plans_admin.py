# --- START OF FILE modules/financials/actions/duration_plans_admin.py ---
import logging
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    ContextTypes, ConversationHandler, CallbackQueryHandler,
    MessageHandler, CommandHandler, filters
)
from telegram.constants import ParseMode

from database.crud import duration_tier as crud_duration
from .settings import show_plan_management_menu

LOGGER = logging.getLogger(__name__)

GET_TIER_NAME, GET_TIER_LIMIT, GET_TIER_PRICE, CONFIRM_TIER_ADD = range(4)
EDIT_TIER_NAME, EDIT_TIER_LIMIT, EDIT_TIER_PRICE, CONFIRM_TIER_EDIT = range(4, 8)


async def manage_duration_plans_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    from shared.translator import _
    query = update.callback_query
    await query.answer()

    tiers = await crud_duration.get_all_duration_tiers()

    text = "⏱ *مدیریت قیمت‌گذاری زمانی*\n"
    text += "━━━━━━━━━━━━━━━━━━━━━\n\n"
    text += "📊 *پله‌های قیمت‌گذاری:*\n"


    keyboard_rows = []

    if not tiers:
        text += "❌ هنوز پله‌ای تعریف نشده.\n"
    else:
        for tier in tiers:
            tier_text = f"📍 تا {tier.day_limit} روز: {tier.price_per_day:,} ت/روز"
            keyboard_rows.append([
                InlineKeyboardButton(tier_text, callback_data=f"dur_noop_{tier.id}")
            ])
            keyboard_rows.append([
                InlineKeyboardButton("✏️ ویرایش", callback_data=f"dur_edit_tier_{tier.id}"),
                InlineKeyboardButton("🗑 حذف", callback_data=f"dur_delete_tier_{tier.id}")
            ])

    # دکمه‌های تمام‌عرض (تمیز)
    keyboard_rows.append([
        InlineKeyboardButton("➕ افزودن پله جدید", callback_data="dur_add_tier")
    ])
    keyboard_rows.append([
        InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_plan_management")
    ])

    await query.edit_message_text(
        text=text,
        reply_markup=InlineKeyboardMarkup(keyboard_rows),
        parse_mode=ParseMode.MARKDOWN
    )



# ═══════════════════════════════════════════════════════════════
# ADD NEW TIER
# ═══════════════════════════════════════════════════════════════

async def start_add_tier(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer()
    context.user_data['new_duration_tier'] = {}
    text = "➕ *افزودن پله زمانی جدید*\n\n📝 نام پله را وارد کنید:\n(مثال: کوتاه‌مدت)"
    await query.edit_message_text(text, parse_mode=ParseMode.MARKDOWN)
    return GET_TIER_NAME


async def get_tier_name(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data['new_duration_tier']['tier_name'] = update.message.text.strip()
    await update.message.reply_text("📊 سقف روز این پله را وارد کنید:\n(مثال: 30)", parse_mode=ParseMode.MARKDOWN)
    return GET_TIER_LIMIT


async def get_tier_limit(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    try:
        limit = int(update.message.text.strip())
        if limit <= 0: raise ValueError
    except (ValueError, TypeError):
        await update.message.reply_text("❌ لطفاً یک عدد صحیح مثبت وارد کنید.")
        return GET_TIER_LIMIT
    
    context.user_data['new_duration_tier']['day_limit'] = limit
    await update.message.reply_text("💰 قیمت هر روز را به تومان وارد کنید:\n(مثال: 1000)", parse_mode=ParseMode.MARKDOWN)
    return GET_TIER_PRICE


async def get_tier_price_and_confirm(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    try:
        price = int(update.message.text.strip())
        if price < 0: raise ValueError
    except (ValueError, TypeError):
        await update.message.reply_text("❌ لطفاً یک عدد صحیح غیرمنفی وارد کنید.")
        return GET_TIER_PRICE

    context.user_data['new_duration_tier']['price_per_day'] = price
    tier_data = context.user_data['new_duration_tier']
    
    text = f"📋 *خلاصه پله جدید:*\n\n"
    text += f"▪️ نام: *{tier_data['tier_name']}*\n"
    text += f"▪️ سقف: *{tier_data['day_limit']} روز*\n"
    text += f"▪️ قیمت: *{tier_data['price_per_day']:,} تومان/روز*\n\n"
    text += "آیا تایید می‌کنید؟"

    keyboard = [[
        InlineKeyboardButton("✅ ذخیره", callback_data="dur_confirm_add"),
        InlineKeyboardButton("❌ انصراف", callback_data="dur_cancel_add")
    ]]
    await update.message.reply_text(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.MARKDOWN)
    return CONFIRM_TIER_ADD


async def save_new_tier(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer("در حال ذخیره...")
    tier_data = context.user_data.pop('new_duration_tier', {})
    
    await crud_duration.add_duration_tier(tier_data)
    await query.edit_message_text("✅ پله جدید با موفقیت اضافه شد.")
    await manage_duration_plans_menu(update, context)
    return ConversationHandler.END


async def cancel_add_tier(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer()
    context.user_data.pop('new_duration_tier', None)
    await query.edit_message_text("❌ افزودن پله لغو شد.")
    await manage_duration_plans_menu(update, context)
    return ConversationHandler.END


# ═══════════════════════════════════════════════════════════════
# EDIT EXISTING TIER
# ═══════════════════════════════════════════════════════════════

async def start_edit_tier(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    tier_id = int(query.data.split('_')[-1])
    tier = await crud_duration.get_duration_tier_by_id(tier_id)
    
    if not tier:
        await query.answer("پله پیدا نشد!", show_alert=True)
        return ConversationHandler.END

    context.user_data['edit_duration_tier'] = {
        'id': tier.id,
        'tier_name': tier.tier_name,
        'day_limit': tier.day_limit,
        'price_per_day': tier.price_per_day
    }
    await query.answer()
    
    text = f"✏️ *ویرایش پله: {tier.tier_name}*\n\n"
    text += f"📍 مقدار فعلی: `{tier.tier_name}`\n"
    text += "نام جدید را وارد کنید یا /skip بزنید:"
    
    await query.edit_message_text(text, parse_mode=ParseMode.MARKDOWN)
    return EDIT_TIER_NAME


async def get_new_tier_name(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    new_name = update.message.text.strip()
    if new_name.lower() != '/skip':
        context.user_data['edit_duration_tier']['tier_name'] = new_name
    
    tier = context.user_data['edit_duration_tier']
    text = f"📍 مقدار فعلی: `{tier['day_limit']} روز`\n"
    text += "سقف روز جدید را وارد کنید یا /skip بزنید:"
    await update.message.reply_text(text, parse_mode=ParseMode.MARKDOWN)
    return EDIT_TIER_LIMIT
async def get_new_tier_limit(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    LOGGER.error(
        "EDIT_LIMIT HIT update.message=%s text=%r",
        bool(update.message),
        getattr(update.message, "text", None)
    )

    new_limit_text = update.message.text.strip()
    if new_limit_text.lower() != '/skip':
        try:
            new_limit = int(new_limit_text)
            if new_limit <= 0:
                raise ValueError
            context.user_data['edit_duration_tier']['day_limit'] = new_limit
        except (ValueError, TypeError):
            await update.message.reply_text("❌ لطفاً یک عدد صحیح مثبت وارد کنید.")
            return EDIT_TIER_LIMIT

    tier = context.user_data['edit_duration_tier']
    text = f"📍 مقدار فعلی: `{tier['price_per_day']:,} تومان`\n"
    text += "قیمت جدید را وارد کنید یا /skip بزنید:"
    await update.message.reply_text(text, parse_mode=ParseMode.MARKDOWN)
    return EDIT_TIER_PRICE

async def get_new_tier_price_and_confirm(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    new_price_text = update.message.text.strip()
    if new_price_text.lower() != '/skip':
        try:
            new_price = int(new_price_text)
            if new_price < 0: raise ValueError
            context.user_data['edit_duration_tier']['price_per_day'] = new_price
        except (ValueError, TypeError):
            await update.message.reply_text("❌ لطفاً یک عدد صحیح غیرمنفی وارد کنید.")
            return EDIT_TIER_PRICE

    tier_data = context.user_data['edit_duration_tier']
    text = f"📋 *خلاصه تغییرات:*\n\n"
    text += f"▪️ نام: *{tier_data['tier_name']}*\n"
    text += f"▪️ سقف: *{tier_data['day_limit']} روز*\n"
    text += f"▪️ قیمت: *{tier_data['price_per_day']:,} تومان/روز*\n\n"
    text += "آیا تغییرات را ذخیره می‌کنید؟"

    keyboard = [[
        InlineKeyboardButton("✅ ذخیره", callback_data="dur_confirm_edit"),
        InlineKeyboardButton("❌ انصراف", callback_data="dur_cancel_edit")
    ]]
    await update.message.reply_text(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.MARKDOWN)
    return CONFIRM_TIER_EDIT


async def save_edited_tier(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer("در حال ذخیره تغییرات...")
    tier_data = context.user_data.pop('edit_duration_tier', {})
    
    if not tier_data:
        await query.edit_message_text("❌ اطلاعات پله از دست رفت.")
        return ConversationHandler.END

    tier_id = tier_data.pop('id')
    await crud_duration.update_duration_tier(tier_id=tier_id, update_data=tier_data)
    
    await query.edit_message_text("✅ پله با موفقیت ویرایش شد.")
    await manage_duration_plans_menu(update, context)
    return ConversationHandler.END


async def cancel_edit_tier(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer()
    context.user_data.pop('edit_duration_tier', None)
    await query.edit_message_text("❌ ویرایش پله لغو شد.")
    await manage_duration_plans_menu(update, context)
    return ConversationHandler.END


# ═══════════════════════════════════════════════════════════════
# DELETE TIER
# ═══════════════════════════════════════════════════════════════

async def confirm_delete_tier(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    tier_id = int(query.data.split('_')[-1])
    tier = await crud_duration.get_duration_tier_by_id(tier_id)
    
    if not tier:
        await query.answer("پله پیدا نشد!", show_alert=True)
        return

    text = f"⚠️ آیا از حذف پله *{tier.tier_name}* مطمئن هستید؟"
    keyboard = [[
        InlineKeyboardButton("🗑 بله، حذف شود", callback_data=f"dur_do_delete_tier_{tier_id}"),
        InlineKeyboardButton("↩️ انصراف", callback_data="admin_manage_duration")
    ]]
    await query.answer()
    await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.MARKDOWN)


async def execute_delete_tier(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    tier_id = int(query.data.split('_')[-1])
    await query.answer("در حال حذف...")
    
    await crud_duration.delete_duration_tier(tier_id)
    await query.edit_message_text("✅ پله با موفقیت حذف شد.")
    await manage_duration_plans_menu(update, context)


# ═══════════════════════════════════════════════════════════════
# CONVERSATION HANDLERS
# ═══════════════════════════════════════════════════════════════

add_duration_tier_conv = ConversationHandler(


    name="financials_actions_add_duration_tier_conv", persistent=True,
    entry_points=[CallbackQueryHandler(start_add_tier, pattern='^dur_add_tier$')],
    states={
        GET_TIER_NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_tier_name)],
        GET_TIER_LIMIT: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_tier_limit)],
        GET_TIER_PRICE: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_tier_price_and_confirm)],
        CONFIRM_TIER_ADD: [
            CallbackQueryHandler(save_new_tier, pattern='^dur_confirm_add$'),
            CallbackQueryHandler(cancel_add_tier, pattern='^dur_cancel_add$')
        ]
    },
    fallbacks=[],
    conversation_timeout=600
)

edit_duration_tier_conv = ConversationHandler(


    name="financials_actions_edit_duration_tier_conv", persistent=True,
    entry_points=[CallbackQueryHandler(start_edit_tier, pattern=r'^dur_edit_tier_\d+$')],
    states={
        EDIT_TIER_NAME: [
            CommandHandler('skip', get_new_tier_name),
            MessageHandler(filters.TEXT & ~filters.COMMAND, get_new_tier_name)
        ],
        EDIT_TIER_LIMIT: [
            CommandHandler('skip', get_new_tier_limit),
            MessageHandler(filters.TEXT & ~filters.COMMAND, get_new_tier_limit)
        ],
        EDIT_TIER_PRICE: [
            CommandHandler('skip', get_new_tier_price_and_confirm),
            MessageHandler(filters.TEXT & ~filters.COMMAND, get_new_tier_price_and_confirm)
        ],
        CONFIRM_TIER_EDIT: [
            CallbackQueryHandler(save_edited_tier, pattern='^dur_confirm_edit$'),
            CallbackQueryHandler(cancel_edit_tier, pattern='^dur_cancel_edit$')
        ]
    },
    fallbacks=[],
    conversation_timeout=600
)

# --- END OF FILE modules/financials/actions/duration_plans_admin.py ---