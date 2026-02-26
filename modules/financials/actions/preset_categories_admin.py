# --- START OF FILE modules/financials/actions/preset_categories_admin.py ---
import logging
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    ContextTypes, ConversationHandler, CallbackQueryHandler,
    MessageHandler, filters
)
from telegram.constants import ParseMode
from shared.helpers import should_skip, should_cancel
from database.crud import preset_category as crud_category
from database.crud import panel_credential as crud_panel
from shared.translator import _

LOGGER = logging.getLogger(__name__)

GET_NAME, GET_ICON, SELECT_PANEL, CONFIRM_ADD = range(4)
EDIT_NAME, EDIT_ICON, EDIT_PANEL, CONFIRM_EDIT = range(4, 8)


async def manage_categories_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """منوی اصلی مدیریت دسته‌ها"""
    query = update.callback_query
    await query.answer()

    categories = await crud_category.get_all_categories()

    text = "📁 *مدیریت دسته‌های پلن*\n"
    text += "━━━━━━━━━━━━━━━━━━━━\n\n"
    
    keyboard_rows = []

    if not categories:
        text += "❌ هنوز دسته‌ای تعریف نشده.\n"
    else:
        for cat in categories:
            status = "✅" if cat.is_active else "❌"
            plans_count = len([p for p in cat.plans if p.is_active])
            panel_name = cat.panel.name if cat.panel else "بدون پنل"
            cat_text = f"{status} {cat.icon} {cat.name} ({plans_count} پلن) 🌐{panel_name}"
            keyboard_rows.append([
                InlineKeyboardButton(cat_text, callback_data=f"cat_view_{cat.id}")
            ])
            keyboard_rows.append([
                InlineKeyboardButton("⬆️", callback_data=f"cat_up_{cat.id}"),
                InlineKeyboardButton("⬇️", callback_data=f"cat_down_{cat.id}"),
                InlineKeyboardButton("✏️", callback_data=f"cat_edit_{cat.id}"),
                InlineKeyboardButton("🔄", callback_data=f"cat_toggle_{cat.id}"),
                InlineKeyboardButton("🗑", callback_data=f"cat_delete_{cat.id}")
            ])
    
    keyboard_rows.append([InlineKeyboardButton("━━━━━━━━━━━━", callback_data="noop")])
    keyboard_rows.append([InlineKeyboardButton("➕ افزودن دسته جدید", callback_data="cat_add")])
    keyboard_rows.append([InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_plan_management")])
    
    await query.edit_message_text(
        text=text, 
        reply_markup=InlineKeyboardMarkup(keyboard_rows), 
        parse_mode=ParseMode.MARKDOWN
    )


# ═══════════════════════════════════════════════════════════════
# ADD NEW CATEGORY
# ═══════════════════════════════════════════════════════════════

async def start_add_category(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """شروع افزودن دسته جدید"""
    query = update.callback_query
    await query.answer()
    context.user_data['new_category'] = {}
    
    text = "➕ *افزودن دسته جدید*\n"
    text += "━━━━━━━━━━━━━━━━━━━━\n\n"
    text += "📝 نام دسته را وارد کنید:\n"
    text += "_(مثال: یک ماهه، اقتصادی، ویژه)_"
    
    keyboard = [[InlineKeyboardButton("❌ انصراف", callback_data="cat_cancel_add")]]
    await query.edit_message_text(
        text, 
        reply_markup=InlineKeyboardMarkup(keyboard), 
        parse_mode=ParseMode.MARKDOWN
    )
    return GET_NAME


async def get_category_name(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """دریافت نام دسته"""
    context.user_data['new_category']['name'] = update.message.text.strip()
    
    text = "🎨 آیکون دسته را وارد کنید:\n"
    text += "_(یک ایموجی مثل: 📁 🗂 📦 💎 ⭐ 🔥)_\n\n"
    text += "یا /skip بزنید برای آیکون پیش‌فرض 📁"
    
    await update.message.reply_text(text, parse_mode=ParseMode.MARKDOWN)
    return GET_ICON


async def get_category_icon(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """دریافت آیکون و نمایش لیست پنل‌ها"""
    icon_text = update.message.text.strip()

    if icon_text.lower() == '/skip':
        context.user_data['new_category']['icon'] = '📁'
    else:
        context.user_data['new_category']['icon'] = icon_text[:10]

    # نمایش لیست پنل‌ها برای انتخاب
    panels = await crud_panel.get_visible_panels()

    keyboard_rows = []
    for p in panels:
        keyboard_rows.append([
            InlineKeyboardButton(f"🌐 {p.name}", callback_data=f"cat_panel_{p.id}")
        ])
    keyboard_rows.append([InlineKeyboardButton("❌ انصراف", callback_data="cat_cancel_add")])

    text = "🌐 *انتخاب پنل*\n"
    text += "━━━━━━━━━━━━━━━━━━━━\n\n"
    text += "این دسته متعلق به کدام پنل است؟"

    await update.message.reply_text(
        text,
        reply_markup=InlineKeyboardMarkup(keyboard_rows),
        parse_mode=ParseMode.MARKDOWN
    )
    return SELECT_PANEL

async def select_panel_for_category(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """انتخاب پنل و نمایش خلاصه برای تأیید"""
    query = update.callback_query
    await query.answer()

    panel_id = int(query.data.split('_')[-1])
    panel = await crud_panel.get_panel_by_id(panel_id)

    if not panel:
        await query.edit_message_text("❌ پنل پیدا نشد.")
        return ConversationHandler.END

    context.user_data['new_category']['panel_id'] = panel.id
    context.user_data['new_category']['panel_name'] = panel.name

    cat = context.user_data['new_category']

    text = "📋 *خلاصه دسته جدید:*\n"
    text += "━━━━━━━━━━━━━━━━━━━━\n\n"
    text += f"🏷 نام: *{cat['name']}*\n"
    text += f"🎨 آیکون: {cat['icon']}\n"
    text += f"🌐 پنل: *{cat['panel_name']}*\n\n"
    text += "آیا تایید می‌کنید؟"

    keyboard = [[
        InlineKeyboardButton("✅ ذخیره", callback_data="cat_confirm_add"),
        InlineKeyboardButton("❌ انصراف", callback_data="cat_cancel_add")
    ]]

    await query.edit_message_text(
        text,
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode=ParseMode.MARKDOWN
    )
    return CONFIRM_ADD

async def save_new_category(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """ذخیره دسته جدید"""
    query = update.callback_query
    await query.answer("در حال ذخیره...")
    
    cat_data = context.user_data.pop('new_category', {})
    cat_data.pop('panel_name', None)  # حذف فیلد اضافی
    cat_data['is_active'] = True
    
    result = await crud_category.add_category(cat_data)
    
    if result:
        await query.edit_message_text("✅ دسته جدید با موفقیت اضافه شد.")
    else:
        await query.edit_message_text("❌ خطا در افزودن دسته.")
    
    await manage_categories_menu(update, context)
    return ConversationHandler.END


async def cancel_add_category(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """انصراف از افزودن"""
    query = update.callback_query
    await query.answer()
    context.user_data.pop('new_category', None)
    await query.edit_message_text("❌ افزودن دسته لغو شد.")
    await manage_categories_menu(update, context)
    return ConversationHandler.END


# ═══════════════════════════════════════════════════════════════
# EDIT CATEGORY
# ═══════════════════════════════════════════════════════════════

async def start_edit_category(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """شروع ویرایش دسته"""
    query = update.callback_query
    cat_id = int(query.data.split('_')[-1])
    category = await crud_category.get_category_by_id(cat_id)
    
    if not category:
        await query.answer("دسته پیدا نشد!", show_alert=True)
        return ConversationHandler.END

    context.user_data['edit_category'] = {
        'id': category.id,
        'name': category.name,
        'icon': category.icon or '📁',
        'panel_id': category.panel_id,
        'panel_name': category.panel.name if category.panel else 'بدون پنل'
    }
    await query.answer()
    
    text = f"✏️ *ویرایش دسته: {category.icon} {category.name}*\n"
    text += "━━━━━━━━━━━━━━━━━━━━\n\n"
    text += f"📍 نام فعلی: `{category.name}`\n\n"
    text += "نام جدید را وارد کنید یا /skip بزنید:"
    
    await query.edit_message_text(text, parse_mode=ParseMode.MARKDOWN)
    return EDIT_NAME


async def get_new_category_name(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """دریافت نام جدید"""
    new_name = update.message.text.strip()
    if new_name.lower() != '/skip':
        context.user_data['edit_category']['name'] = new_name
    
    cat = context.user_data['edit_category']
    text = f"📍 آیکون فعلی: {cat['icon']}\n\n"
    text += "آیکون جدید را وارد کنید یا /skip بزنید:"
    
    await update.message.reply_text(text, parse_mode=ParseMode.MARKDOWN)
    return EDIT_ICON


async def get_new_category_icon(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """دریافت آیکون جدید و نمایش لیست پنل‌ها"""
    new_icon = update.message.text.strip()

    # چک بازگشت
    if new_icon == "🔙 بازگشت":
        context.user_data.pop('edit_category', None)
        await update.message.reply_text("❌ ویرایش لغو شد.")
        await manage_categories_menu(update, context)
        return ConversationHandler.END

    # چک وجود edit_category
    if 'edit_category' not in context.user_data:
        await update.message.reply_text("❌ اطلاعات از دست رفت. دوباره تلاش کنید.")
        await manage_categories_menu(update, context)
        return ConversationHandler.END

    if new_icon.lower() != '/skip':
        context.user_data['edit_category']['icon'] = new_icon[:10]

    # نمایش لیست پنل‌ها برای انتخاب
    panels = await crud_panel.get_visible_panels()
    cat = context.user_data['edit_category']
    current_panel = cat.get('panel_name', 'بدون پنل')

    keyboard_rows = []
    for p in panels:
        marker = " ✅" if p.id == cat.get('panel_id') else ""
        keyboard_rows.append([
            InlineKeyboardButton(f"🌐 {p.name}{marker}", callback_data=f"cat_edit_panel_{p.id}")
        ])
    keyboard_rows.append([InlineKeyboardButton("❌ انصراف", callback_data="cat_cancel_edit")])

    text = "🌐 *انتخاب پنل*\n"
    text += "━━━━━━━━━━━━━━━━━━━━\n\n"
    text += f"📍 پنل فعلی: *{current_panel}*\n\n"
    text += "پنل جدید را انتخاب کنید یا همان را تأیید کنید:"

    await update.message.reply_text(
        text,
        reply_markup=InlineKeyboardMarkup(keyboard_rows),
        parse_mode=ParseMode.MARKDOWN
    )
    return EDIT_PANEL

async def select_panel_for_edit(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """انتخاب پنل جدید در ویرایش و نمایش خلاصه"""
    query = update.callback_query
    await query.answer()

    panel_id = int(query.data.split('_')[-1])
    panel = await crud_panel.get_panel_by_id(panel_id)

    if not panel:
        await query.edit_message_text("❌ پنل پیدا نشد.")
        return ConversationHandler.END

    context.user_data['edit_category']['panel_id'] = panel.id
    context.user_data['edit_category']['panel_name'] = panel.name

    cat = context.user_data['edit_category']

    text = "📋 *خلاصه تغییرات:*\n"
    text += "━━━━━━━━━━━━━━━━━━━━\n\n"
    text += f"🏷 نام: *{cat['name']}*\n"
    text += f"🎨 آیکون: {cat['icon']}\n"
    text += f"🌐 پنل: *{cat['panel_name']}*\n\n"
    text += "آیا تغییرات را ذخیره می‌کنید؟"

    keyboard = [[
        InlineKeyboardButton("✅ ذخیره", callback_data="cat_confirm_edit"),
        InlineKeyboardButton("❌ انصراف", callback_data="cat_cancel_edit")
    ]]

    await query.edit_message_text(
        text,
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode=ParseMode.MARKDOWN
    )
    return CONFIRM_EDIT

async def save_edited_category(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """ذخیره تغییرات"""
    query = update.callback_query
    await query.answer("در حال ذخیره...")
    
    cat_data = context.user_data.pop('edit_category', {})
    
    if not cat_data:
        await query.edit_message_text("❌ اطلاعات دسته از دست رفت.")
        return ConversationHandler.END
    cat_id = cat_data.pop('id')
    cat_data.pop('panel_name', None)  # حذف فیلد اضافی
    success = await crud_category.update_category(cat_id, cat_data)
    
    if success:
        await query.edit_message_text("✅ دسته با موفقیت ویرایش شد.")
    else:
        await query.edit_message_text("❌ خطا در ویرایش دسته.")
    
    await manage_categories_menu(update, context)
    return ConversationHandler.END


async def cancel_edit_category(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """انصراف از ویرایش"""
    query = update.callback_query
    await query.answer()
    context.user_data.pop('edit_category', None)
    await query.edit_message_text("❌ ویرایش دسته لغو شد.")
    await manage_categories_menu(update, context)
    return ConversationHandler.END


# ═══════════════════════════════════════════════════════════════
# TOGGLE, MOVE & DELETE
# ═══════════════════════════════════════════════════════════════

async def toggle_category(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """تغییر وضعیت فعال/غیرفعال"""
    query = update.callback_query
    cat_id = int(query.data.split('_')[-1])
    
    new_status = await crud_category.toggle_category(cat_id)
    
    if new_status is None:
        await query.answer("خطا در تغییر وضعیت!", show_alert=True)
    else:
        status_text = "فعال" if new_status else "غیرفعال"
        await query.answer(f"دسته {status_text} شد ✓")
    
    await manage_categories_menu(update, context)


async def move_category_up(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """جابجایی به بالا"""
    query = update.callback_query
    cat_id = int(query.data.split('_')[-1])
    
    success = await crud_category.move_category_up(cat_id)
    
    if success:
        await query.answer("⬆️ جابجا شد")
    else:
        await query.answer("بالاتر نمیشه!")
    
    await manage_categories_menu(update, context)


async def move_category_down(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """جابجایی به پایین"""
    query = update.callback_query
    cat_id = int(query.data.split('_')[-1])
    
    success = await crud_category.move_category_down(cat_id)
    
    if success:
        await query.answer("⬇️ جابجا شد")
    else:
        await query.answer("پایین‌تر نمیشه!")
    
    await manage_categories_menu(update, context)


async def confirm_delete_category(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """تأیید حذف"""
    query = update.callback_query
    cat_id = int(query.data.split('_')[-1])
    category = await crud_category.get_category_by_id(cat_id)
    
    if not category:
        await query.answer("دسته پیدا نشد!", show_alert=True)
        return

    plans_count = len(category.plans)
    
    text = f"⚠️ *حذف دسته*\n"
    text += "━━━━━━━━━━━━━━━━━━━━\n\n"
    text += f"آیا از حذف دسته *{category.icon} {category.name}* مطمئن هستید?\n\n"
    
    if plans_count > 0:
        text += f"⚠️ این دسته دارای *{plans_count} پلن* است.\n"
        text += "_(پلن‌ها حذف نمی‌شوند، فقط از این دسته خارج می‌شوند)_"
    
    keyboard = [[
        InlineKeyboardButton("🗑 بله، حذف شود", callback_data=f"cat_do_delete_{cat_id}"),
        InlineKeyboardButton("↩️ انصراف", callback_data="admin_manage_categories")
    ]]
    
    await query.answer()
    await query.edit_message_text(
        text, 
        reply_markup=InlineKeyboardMarkup(keyboard), 
        parse_mode=ParseMode.MARKDOWN
    )


async def execute_delete_category(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """اجرای حذف"""
    query = update.callback_query
    cat_id = int(query.data.split('_')[-1])
    
    await query.answer("در حال حذف...")
    
    success = await crud_category.delete_category(cat_id)
    
    if success:
        await query.edit_message_text("✅ دسته با موفقیت حذف شد.")
    else:
        await query.edit_message_text("❌ خطا در حذف دسته.")
    
    await manage_categories_menu(update, context)


# ═══════════════════════════════════════════════════════════════
# CONVERSATION HANDLERS
# ═══════════════════════════════════════════════════════════════

add_category_conv = ConversationHandler(


    name="financials_actions_add_category_conv", persistent=True,
    entry_points=[CallbackQueryHandler(start_add_category, pattern='^cat_add$')],
    states={
        GET_NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_category_name)],
        GET_ICON: [MessageHandler(filters.TEXT, get_category_icon)],
        SELECT_PANEL: [
            CallbackQueryHandler(select_panel_for_category, pattern=r'^cat_panel_\d+$'),
            CallbackQueryHandler(cancel_add_category, pattern='^cat_cancel_add$')
        ],
        CONFIRM_ADD: [
            CallbackQueryHandler(save_new_category, pattern='^cat_confirm_add$'),
            CallbackQueryHandler(cancel_add_category, pattern='^cat_cancel_add$')
        ]
    },
    fallbacks=[
        CallbackQueryHandler(cancel_add_category, pattern='^cat_cancel_add$')
    ],
    conversation_timeout=600
)

edit_category_conv = ConversationHandler(


    name="financials_actions_edit_category_conv", persistent=True,
    entry_points=[CallbackQueryHandler(start_edit_category, pattern=r'^cat_edit_\d+$')],
    states={
        EDIT_NAME: [MessageHandler(filters.TEXT, get_new_category_name)],
        EDIT_ICON: [MessageHandler(filters.TEXT, get_new_category_icon)],
        EDIT_PANEL: [
            CallbackQueryHandler(select_panel_for_edit, pattern=r'^cat_edit_panel_\d+$'),
            CallbackQueryHandler(cancel_edit_category, pattern='^cat_cancel_edit$')
        ],
        CONFIRM_EDIT: [
            CallbackQueryHandler(save_edited_category, pattern='^cat_confirm_edit$'),
            CallbackQueryHandler(cancel_edit_category, pattern='^cat_cancel_edit$')
        ]
    },
    fallbacks=[
        CallbackQueryHandler(cancel_edit_category, pattern='^cat_cancel_edit$')
    ],
    conversation_timeout=600
)


# --- END OF FILE modules/financials/actions/preset_categories_admin.py ---