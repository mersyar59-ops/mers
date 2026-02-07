# --- START OF FILE modules/customer/actions/panel.py ---
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from telegram.constants import ParseMode
import re
from shared.keyboards import get_customer_shop_keyboard, delete_active_inline_menu
from shared.translator import _
from database.crud import preset_category as crud_category
from database.crud import preset_plan as crud_preset

def format_plan_name(name: str) -> str:
    """فرمت اعداد بزرگ داخل نام پلن با نقطه جداکننده"""
    def replace_number(match):
        num = int(match.group())
        if num >= 1000:
            return f"{num:,}".replace(",", ".")
        return str(num)
    
    return re.sub(r'\d{4,}', replace_number, name)

async def show_customer_panel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """
    نمایش منوی اصلی فروشگاه
    """
    chat_id = update.effective_chat.id

    await delete_active_inline_menu(context, chat_id)
    
    reply_markup = await get_customer_shop_keyboard()
    
    target_message = update.callback_query.message if update.callback_query else update.message

    if update.callback_query:
        await update.callback_query.answer()
        try:
            await target_message.delete()
        except:
            pass
    
    await context.bot.send_message(
        chat_id=chat_id,
        text=_("customer.customer_panel.shop_welcome"),
        reply_markup=reply_markup
    )


async def show_preset_plans(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """
    نمایش دسته‌های پلن‌های آماده
    """
    chat_id = update.effective_chat.id
    
    await delete_active_inline_menu(context, chat_id)
    
    # دریافت دسته‌هایی که پلن فعال دارند
    categories = await crud_category.get_categories_with_plans()
    
    if not categories:
        await update.message.reply_text(
            "❌ در حال حاضر پلن آماده‌ای وجود ندارد.",
            parse_mode=ParseMode.MARKDOWN
        )
        return
    
    keyboard_rows = []
    
    for cat in categories:
        active_plans = [p for p in cat.plans if p.is_active]
        plans_count = len(active_plans)
        button_text = f"{cat.icon} {cat.name} ({plans_count} پلن)"
        keyboard_rows.append([
            InlineKeyboardButton(button_text, callback_data=f"show_cat_{cat.id}")
        ])
    
    keyboard_rows.append([
        InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_shop")
    ])
    
    text = "📋 * پلن های آماده*\n"
    text += "━━━━━━━━━━━━━━━━━━━━\n\n"
    text += "👇 یک دسته را انتخاب کنید:"
    
    msg = await update.message.reply_text(
        text=text,
        reply_markup=InlineKeyboardMarkup(keyboard_rows),
        parse_mode=ParseMode.MARKDOWN
    )
    
    context.user_data['active_inline_menu'] = msg.message_id

async def show_category_plans(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """
    نمایش پلن‌های یک دسته با مشخصات کامل
    """
    query = update.callback_query
    await query.answer()
    
    cat_id = int(query.data.split('_')[-1])
    category = await crud_category.get_category_by_id(cat_id)
    
    if not category:
        await query.edit_message_text("❌ دسته پیدا نشد.")
        return
    
    active_plans = [p for p in category.plans if p.is_active]
    
    if not active_plans:
        await query.edit_message_text("❌ این دسته پلن فعالی ندارد.")
        return
    
    keyboard_rows = []
    
    for plan in sorted(active_plans, key=lambda x: x.display_order):
        button_text = f"🎯 {format_plan_name(plan.name)}"
        keyboard_rows.append([
            InlineKeyboardButton(button_text, callback_data=f"buy_preset_{plan.id}")
        ])
    
    keyboard_rows.append([
        InlineKeyboardButton("🔙 بازگشت به دسته‌ها", callback_data="back_to_categories")
    ])
    
    text = f"{category.icon} *{category.name}*\n"
    text += "━━━━━━━━━━━━━━━━━━━━\n\n"
    text += "👇 یک پلن را انتخاب کنید:"
    
    await query.edit_message_text(
        text=text,
        reply_markup=InlineKeyboardMarkup(keyboard_rows),
        parse_mode=ParseMode.MARKDOWN
    )

    
async def back_to_categories(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """
    بازگشت به لیست دسته‌ها
    """
    query = update.callback_query
    await query.answer()
    
    categories = await crud_category.get_categories_with_plans()
    
    if not categories:
        await query.edit_message_text("❌ در حال حاضر پلن آماده‌ای وجود ندارد.")
        return
    
    keyboard_rows = []
    
    for cat in categories:
        active_plans = [p for p in cat.plans if p.is_active]
        plans_count = len(active_plans)
        button_text = f"{cat.icon} {cat.name} ({plans_count} پلن)"
        keyboard_rows.append([
            InlineKeyboardButton(button_text, callback_data=f"show_cat_{cat.id}")
        ])
    
    keyboard_rows.append([
        InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_shop")
    ])
    
    text = "📋 * پلن های آماده*\n"
    text += "━━━━━━━━━━━━━━━━━━━━\n\n"
    text += "👇 یک دسته را انتخاب کنید:"
    
    await query.edit_message_text(
        text=text,
        reply_markup=InlineKeyboardMarkup(keyboard_rows),
        parse_mode=ParseMode.MARKDOWN
    )


async def back_to_shop(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """
    بازگشت به منوی فروشگاه
    """
    query = update.callback_query
    await query.answer()
    
    try:
        await query.message.delete()
    except:
        pass
    
    await show_customer_panel(update, context)

# --- END OF FILE modules/customer/actions/panel.py ---