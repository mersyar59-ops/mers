# --- START OF FILE modules/customer/actions/panel.py ---
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from telegram.constants import ParseMode
import re
from shared.keyboards import get_customer_shop_keyboard, delete_active_inline_menu
from shared.translator import _
from database.crud import preset_category as crud_category
from database.crud import preset_plan as crud_preset
from database.crud import panel_credential as crud_panel


def format_plan_name(name: str) -> str:
    """فرمت اعداد بزرگ داخل نام پلن با نقطه جداکننده"""
    def replace_number(match):
        num = int(match.group())
        if num >= 1000:
            return f"{num:,}".replace(",", ".")
        return str(num)

    return re.sub(r'\d{4,}', replace_number, name)


async def show_customer_panel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """نمایش منوی اصلی فروشگاه"""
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
    نمایش لیست پنل‌ها برای انتخاب سریع
    اگر فقط یک پنل فعال باشد، مستقیم دسته‌ها نمایش داده می‌شود
    """
    chat_id = update.effective_chat.id
    await delete_active_inline_menu(context, chat_id)

    # دریافت پنل‌های فعال
    panels = await crud_panel.get_visible_panels()

    if not panels:
        await update.message.reply_text(
            "❌ در حال حاضر سرویسی برای خرید موجود نیست.",
            parse_mode=ParseMode.MARKDOWN
        )
        return

    # اگر فقط یک پنل فعال است، مستقیم دسته‌ها را نشان بده
    if len(panels) == 1:
        context.user_data['selected_panel_id'] = panels[0].id
        context.user_data['selected_panel_name'] = panels[0].name
        await _show_categories_for_panel(update, context, panels[0].id, is_message=True)
        return

    # چند پنل فعال - نمایش لیست پنل‌ها
    keyboard_rows = []
    for p in panels:
        keyboard_rows.append([
            InlineKeyboardButton(
                f"🌐 {p.name}",
                callback_data=f"preset_select_panel_{p.id}"
            )
        ])

    keyboard_rows.append([
        InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_shop")
    ])

    text = "🛒 *انتخاب سریع سرویس*\n"
    text += "━━━━━━━━━━━━━━━━━━━━\n\n"
    text += "🌐 لطفاً سرور مورد نظر خود را انتخاب کنید:"

    msg = await update.message.reply_text(
        text=text,
        reply_markup=InlineKeyboardMarkup(keyboard_rows),
        parse_mode=ParseMode.MARKDOWN
    )
    context.user_data['active_inline_menu'] = msg.message_id


async def handle_panel_selection_for_preset(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """پس از انتخاب پنل، دسته‌های مربوط به آن پنل نمایش داده می‌شود"""
    query = update.callback_query
    await query.answer()

    panel_id = int(query.data.split('_')[-1])
    panel = await crud_panel.get_panel_by_id(panel_id)

    if not panel:
        await query.edit_message_text("❌ سرور پیدا نشد.")
        return

    context.user_data['selected_panel_id'] = panel.id
    context.user_data['selected_panel_name'] = panel.name

    await _show_categories_for_panel(update, context, panel_id, is_message=False)


async def _show_categories_for_panel(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    panel_id: int,
    is_message: bool = False
) -> None:
    """نمایش دسته‌های فیلتر شده بر اساس پنل"""

    categories = await crud_category.get_categories_with_plans(panel_id=panel_id)
    panel_name = context.user_data.get('selected_panel_name', '')

    if not categories:
        no_plan_text = f"❌ در حال حاضر پلنی برای *{panel_name}* موجود نیست."
        if is_message:
            await update.message.reply_text(no_plan_text, parse_mode=ParseMode.MARKDOWN)
        else:
            await update.callback_query.edit_message_text(no_plan_text, parse_mode=ParseMode.MARKDOWN)
        return

    keyboard_rows = []
    for cat in categories:
        active_plans = [p for p in cat.plans if p.is_active]
        plans_count = len(active_plans)
        button_text = f"{cat.icon} {cat.name} ({plans_count} پلن)"
        keyboard_rows.append([
            InlineKeyboardButton(button_text, callback_data=f"show_cat_{cat.id}")
        ])

    # دکمه بازگشت: اگر چند پنل هست به لیست پنل‌ها، وگرنه به فروشگاه
    panels = await crud_panel.get_visible_panels()
    if len(panels) > 1:
        keyboard_rows.append([
            InlineKeyboardButton("🔙 بازگشت به سرورها", callback_data="back_to_panel_selection")
        ])
    else:
        keyboard_rows.append([
            InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_shop")
        ])

    text = f"🌐 *{panel_name}*\n"
    text += "━━━━━━━━━━━━━━━━━━━━\n\n"
    text += "📋 *پلن‌های آماده*\n\n"
    text += "👇 یک دسته را انتخاب کنید:"

    if is_message:
        msg = await update.message.reply_text(
            text=text,
            reply_markup=InlineKeyboardMarkup(keyboard_rows),
            parse_mode=ParseMode.MARKDOWN
        )
        context.user_data['active_inline_menu'] = msg.message_id
    else:
        await update.callback_query.edit_message_text(
            text=text,
            reply_markup=InlineKeyboardMarkup(keyboard_rows),
            parse_mode=ParseMode.MARKDOWN
        )


async def show_category_plans(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """نمایش پلن‌های یک دسته با مشخصات کامل"""
    query = update.callback_query
    await query.answer()

    cat_id = int(query.data.split('_')[-1])
    category = await crud_category.get_category_by_id(cat_id)

    if not category:
        await query.edit_message_text("❌ دسته پیدا نشد.")
        return

    # ذخیره panel_id از دسته (برای استفاده در خرید)
    if category.panel_id:
        context.user_data['selected_panel_id'] = category.panel_id
        if category.panel:
            context.user_data['selected_panel_name'] = category.panel.name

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

    panel_name = context.user_data.get('selected_panel_name', '')
    text = f"🌐 *{panel_name}*\n" if panel_name else ""
    text += f"{category.icon} *{category.name}*\n"
    text += "━━━━━━━━━━━━━━━━━━━━\n\n"
    text += "👇 یک پلن را انتخاب کنید:"

    await query.edit_message_text(
        text=text,
        reply_markup=InlineKeyboardMarkup(keyboard_rows),
        parse_mode=ParseMode.MARKDOWN
    )


async def back_to_categories(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """بازگشت به لیست دسته‌های پنل انتخاب شده"""
    query = update.callback_query
    await query.answer()

    panel_id = context.user_data.get('selected_panel_id')

    if not panel_id:
        # fallback: اگر panel_id نبود، همه دسته‌ها
        categories = await crud_category.get_categories_with_plans()
    else:
        categories = await crud_category.get_categories_with_plans(panel_id=panel_id)

    panel_name = context.user_data.get('selected_panel_name', '')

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

    # دکمه بازگشت
    panels = await crud_panel.get_visible_panels()
    if len(panels) > 1:
        keyboard_rows.append([
            InlineKeyboardButton("🔙 بازگشت به سرورها", callback_data="back_to_panel_selection")
        ])
    else:
        keyboard_rows.append([
            InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_shop")
        ])

    text = f"🌐 *{panel_name}*\n" if panel_name else ""
    text += "📋 *پلن‌های آماده*\n"
    text += "━━━━━━━━━━━━━━━━━━━━\n\n"
    text += "👇 یک دسته را انتخاب کنید:"

    await query.edit_message_text(
        text=text,
        reply_markup=InlineKeyboardMarkup(keyboard_rows),
        parse_mode=ParseMode.MARKDOWN
    )


async def back_to_panel_selection(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """بازگشت به لیست پنل‌ها"""
    query = update.callback_query
    await query.answer()

    # پاک کردن انتخاب قبلی
    context.user_data.pop('selected_panel_id', None)
    context.user_data.pop('selected_panel_name', None)

    panels = await crud_panel.get_visible_panels()

    if not panels:
        await query.edit_message_text("❌ سرویسی موجود نیست.")
        return

    keyboard_rows = []
    for p in panels:
        keyboard_rows.append([
            InlineKeyboardButton(
                f"🌐 {p.name}",
                callback_data=f"preset_select_panel_{p.id}"
            )
        ])

    keyboard_rows.append([
        InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_shop")
    ])

    text = "🛒 *انتخاب سریع سرویس*\n"
    text += "━━━━━━━━━━━━━━━━━━━━\n\n"
    text += "🌐 لطفاً سرور مورد نظر خود را انتخاب کنید:"

    await query.edit_message_text(
        text=text,
        reply_markup=InlineKeyboardMarkup(keyboard_rows),
        parse_mode=ParseMode.MARKDOWN
    )


async def back_to_shop(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """بازگشت به منوی فروشگاه"""
    query = update.callback_query
    await query.answer()

    # پاک کردن داده‌های انتخاب
    context.user_data.pop('selected_panel_id', None)
    context.user_data.pop('selected_panel_name', None)

    try:
        await query.message.delete()
    except:
        pass

    await show_customer_panel(update, context)
# --- END OF FILE modules/customer/actions/panel.py ---