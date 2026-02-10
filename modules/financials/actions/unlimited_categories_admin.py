# --- START OF FILE modules/financials/actions/unlimited_categories_admin.py ---

import html
import logging
from telegram import Update, InlineKeyboardMarkup, InlineKeyboardButton
from telegram.ext import ContextTypes
from telegram.constants import ParseMode

from database.crud import unlimited_plan_category as crud_unlim_cat
from database.crud import unlimited_plan as crud_unlimited_plan
from shared.translator import _

LOGGER = logging.getLogger(__name__)


async def manage_categories_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Show unlimited plan categories management menu."""
    query = update.callback_query
    await query.answer()

    categories = await crud_unlim_cat.get_all_categories()

    text = "📁 <b>مدیریت دسته‌های پلن نامحدود</b>\n\n"
    keyboard_rows = []

    if not categories:
        text += "هیچ دسته‌ای تعریف نشده است."
    else:
        for cat in categories:
            status_icon = "✅" if cat.is_active else "❌"
            plans_count = len([p for p in cat.plans if p.is_active]) if cat.plans else 0
            cat_name = html.escape(cat.name)
            cat_text = f"{status_icon} {cat.icon} {cat_name} ({plans_count} پلن)"

            keyboard_rows.append([InlineKeyboardButton(cat_text, callback_data=f"unlimcat_view_{cat.id}")])
            keyboard_rows.append([
                InlineKeyboardButton("🗑 حذف", callback_data=f"unlimcat_delete_{cat.id}"),
                InlineKeyboardButton("✏️ ویرایش", callback_data=f"unlimcat_edit_{cat.id}"),
                InlineKeyboardButton("📋 پلن‌ها", callback_data=f"unlimcat_plans_{cat.id}")
            ])

    keyboard_rows.append([InlineKeyboardButton("➕ افزودن دسته جدید", callback_data="unlimcat_add_new")])
    keyboard_rows.append([InlineKeyboardButton("🔙 بازگشت", callback_data="manage_unlimited_plans")])

    await query.edit_message_text(
        text=text,
        reply_markup=InlineKeyboardMarkup(keyboard_rows),
        parse_mode=ParseMode.HTML
    )


async def add_category_ask_name(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Ask for new category name."""
    query = update.callback_query
    await query.answer()

    context.user_data['unlimcat_adding'] = True

    await query.edit_message_text(
        text="📁 <b>افزودن دسته جدید</b>\n\nلطفاً نام دسته را ارسال کنید:\n\n(مثال: پلن یک ماهه 💎)\n\nبرای لغو /cancel ارسال کنید.",
        parse_mode=ParseMode.HTML
    )


async def save_new_category(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Save new category from user input."""
    if not context.user_data.get('unlimcat_adding'):
        return

    name = update.message.text.strip()

    if name.startswith('/'):
        context.user_data.pop('unlimcat_adding', None)
        await update.message.reply_text("❌ عملیات لغو شد.")
        return

    # Get next display_order
    categories = await crud_unlim_cat.get_all_categories()
    next_order = max([c.display_order for c in categories], default=0) + 1

    cat = await crud_unlim_cat.create_category({
        'name': name,
        'icon': '📅',
        'display_order': next_order,
        'is_active': True
    })

    context.user_data.pop('unlimcat_adding', None)

    if cat:
        await update.message.reply_text(
            f"✅ دسته <b>{html.escape(name)}</b> با موفقیت ایجاد شد.\n\nحالا از منوی مدیریت، پلن‌ها رو به این دسته اختصاص بدید.",
            parse_mode=ParseMode.HTML
        )
    else:
        await update.message.reply_text("❌ خطا در ایجاد دسته.")


async def delete_category_confirm(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Confirm category deletion."""
    query = update.callback_query
    await query.answer()

    cat_id = int(query.data.split('_')[-1])
    category = await crud_unlim_cat.get_category_by_id(cat_id)

    if not category:
        await query.edit_message_text("❌ دسته پیدا نشد.")
        return

    keyboard = [
        [
            InlineKeyboardButton("✅ بله، حذف شود", callback_data=f"unlimcat_confirm_delete_{cat_id}"),
            InlineKeyboardButton("❌ خیر", callback_data="unlimcat_manage")
        ]
    ]

    await query.edit_message_text(
        text=f"⚠️ آیا از حذف دسته <b>{html.escape(category.name)}</b> مطمئن هستید?\n\n(پلن‌ها حذف نمی‌شوند، فقط از دسته خارج می‌شوند)",
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode=ParseMode.HTML
    )


async def execute_delete_category(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Execute category deletion."""
    query = update.callback_query
    await query.answer()

    cat_id = int(query.data.split('_')[-1])
    success = await crud_unlim_cat.delete_category(cat_id)

    if success:
        await query.edit_message_text("✅ دسته با موفقیت حذف شد.")
    else:
        await query.edit_message_text("❌ خطا در حذف دسته.")


async def edit_category_ask_name(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Ask for new name to edit category."""
    query = update.callback_query
    await query.answer()

    cat_id = int(query.data.split('_')[-1])
    context.user_data['unlimcat_editing'] = cat_id

    await query.edit_message_text(
        text="✏️ <b>ویرایش نام دسته</b>\n\nنام جدید را ارسال کنید:\n\nبرای لغو /cancel ارسال کنید.",
        parse_mode=ParseMode.HTML
    )


async def save_edit_category(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Save edited category name."""
    cat_id = context.user_data.get('unlimcat_editing')
    if not cat_id:
        return

    name = update.message.text.strip()

    if name.startswith('/'):
        context.user_data.pop('unlimcat_editing', None)
        await update.message.reply_text("❌ عملیات لغو شد.")
        return

    success = await crud_unlim_cat.update_category(cat_id, {'name': name})
    context.user_data.pop('unlimcat_editing', None)

    if success:
        await update.message.reply_text(f"✅ نام دسته به <b>{html.escape(name)}</b> تغییر کرد.", parse_mode=ParseMode.HTML)
    else:
        await update.message.reply_text("❌ خطا در ویرایش دسته.")


async def show_category_plans(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Show plans in a category with add/remove options."""
    query = update.callback_query
    await query.answer()

    cat_id = int(query.data.split('_')[-1])
    category = await crud_unlim_cat.get_category_by_id(cat_id)

    if not category:
        await query.edit_message_text("❌ دسته پیدا نشد.")
        return

    text = f"📋 <b>پلن‌های دسته: {html.escape(category.name)}</b>\n\n"
    keyboard_rows = []

    current_plan_ids = [p.id for p in category.plans] if category.plans else []

    if category.plans:
        for plan in category.plans:
            status = "✅" if plan.is_active else "❌"
            plan_name = html.escape(plan.plan_name)
            text += f"{status} {plan_name} - {plan.price:,} تومان\n"
            keyboard_rows.append([
                InlineKeyboardButton(f"❌ حذف {plan_name} از دسته", callback_data=f"unlimcat_unlink_{cat_id}_{plan.id}")
            ])
    else:
        text += "هیچ پلنی در این دسته نیست.\n"

    # Show plans not in this category
    all_plans = await crud_unlimited_plan.get_all_unlimited_plans()
    unlinked_plans = [p for p in all_plans if p.id not in current_plan_ids]

    if unlinked_plans:
        text += "\n<b>پلن‌های بدون دسته:</b>\n"
        for plan in unlinked_plans:
            plan_name = html.escape(plan.plan_name)
            keyboard_rows.append([
                InlineKeyboardButton(f"➕ افزودن {plan_name}", callback_data=f"unlimcat_link_{cat_id}_{plan.id}")
            ])

    keyboard_rows.append([InlineKeyboardButton("🔙 بازگشت به دسته‌ها", callback_data="unlimcat_manage")])

    await query.edit_message_text(
        text=text,
        reply_markup=InlineKeyboardMarkup(keyboard_rows),
        parse_mode=ParseMode.HTML
    )


async def link_plan_to_category(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Add a plan to a category."""
    query = update.callback_query
    await query.answer()

    parts = query.data.split('_')
    cat_id = int(parts[-2])
    plan_id = int(parts[-1])

    success = await crud_unlim_cat.add_plan_to_category(plan_id, cat_id)

    if success:
        await query.answer("✅ پلن اضافه شد", show_alert=True)
    else:
        await query.answer("❌ خطا در افزودن پلن", show_alert=True)

    # Refresh the view
    query.data = f"unlimcat_plans_{cat_id}"
    await show_category_plans(update, context)


async def unlink_plan_from_category(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Remove a plan from a category."""
    query = update.callback_query
    await query.answer()

    parts = query.data.split('_')
    cat_id = int(parts[-2])
    plan_id = int(parts[-1])

    success = await crud_unlim_cat.remove_plan_from_category(plan_id, cat_id)

    if success:
        await query.answer("✅ پلن حذف شد", show_alert=True)
    else:
        await query.answer("❌ خطا در حذف پلن", show_alert=True)

    # Refresh the view
    query.data = f"unlimcat_plans_{cat_id}"
    await show_category_plans(update, context)

# --- END OF FILE modules/financials/actions/unlimited_categories_admin.py ---