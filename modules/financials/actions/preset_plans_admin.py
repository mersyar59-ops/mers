# --- START OF FILE modules/financials/actions/preset_plans_admin.py ---
import logging
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup, KeyboardButton
from telegram.ext import (
    ContextTypes, ConversationHandler, CallbackQueryHandler,
    MessageHandler, filters
)
from telegram.constants import ParseMode

from database.crud import preset_plan as crud_preset
from database.crud import preset_category as crud_category
from .settings import show_plan_management_menu

LOGGER = logging.getLogger(__name__)

GET_NAME, GET_VOLUME, GET_DURATION, GET_PRICE, SELECT_CATEGORIES, CONFIRM_ADD = range(6)
EDIT_NAME, EDIT_VOLUME, EDIT_DURATION, EDIT_PRICE, EDIT_CATEGORIES, CONFIRM_EDIT = range(6, 12)

def format_price(price: int) -> str:
    """فرمت قیمت با نقطه جداکننده"""
    return f"{price:,}".replace(",", ".")

async def manage_preset_plans_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """منوی اصلی مدیریت پلن‌های آماده"""
    query = update.callback_query
    await query.answer()

    plans = await crud_preset.get_all_preset_plans()

    text = "📋 *مدیریت انتخایس*\n"
    text += "━━━━━━━━━━━━━━━━━━━━\n\n"
    
    keyboard_rows = []

    if not plans:
        text += "❌ هنوز پلنی تعریف نشده.\n"
    else:
        for plan in plans:
            status = "✅" if plan.is_active else "❌"
            cats = ", ".join([c.name for c in plan.categories]) if plan.categories else "بدون دسته"
            plan_text = f"{status} {plan.name}"
            keyboard_rows.append([InlineKeyboardButton(plan_text, callback_data=f"preset_view_{plan.id}")])
            keyboard_rows.append([
                InlineKeyboardButton(f"📦 {plan.volume_gb}GB", callback_data=f"preset_noop_{plan.id}"),
                InlineKeyboardButton(f"⏳ {plan.duration_days}روز", callback_data=f"preset_noop_{plan.id}"),
                InlineKeyboardButton(f"💰 {format_price(plan.price)}ت", callback_data=f"preset_noop_{plan.id}")
            ])
            keyboard_rows.append([
                InlineKeyboardButton("✏️ ویرایش", callback_data=f"preset_edit_{plan.id}"),
                InlineKeyboardButton("🔄", callback_data=f"preset_toggle_{plan.id}"),
                InlineKeyboardButton("🗑", callback_data=f"preset_delete_{plan.id}")
            ])
            keyboard_rows.append([InlineKeyboardButton(f"📁 {cats}", callback_data=f"preset_noop_{plan.id}")])
            keyboard_rows.append([InlineKeyboardButton("─────────", callback_data="noop")])
    
    keyboard_rows.append([InlineKeyboardButton("➕ افزودن پلن جدید", callback_data="preset_add")])
    keyboard_rows.append([InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_plan_management")])
    
    await query.edit_message_text(
        text=text, 
        reply_markup=InlineKeyboardMarkup(keyboard_rows), 
        parse_mode=ParseMode.MARKDOWN
    )


# ═══════════════════════════════════════════════════════════════
# ADD NEW PLAN
# ═══════════════════════════════════════════════════════════════

async def start_add_plan(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """شروع افزودن پلن جدید"""
    query = update.callback_query
    await query.answer()
    context.user_data['new_preset_plan'] = {}

    text = "➕ *افزودن پلن آماده جدید*\n"
    text += "━━━━━━━━━━━━━━━━━━━━\n\n"
    text += "📝 نام پلن را وارد کنید:\n"
    text += "_(مثال: پلن اقتصادی)_"

    # کیبورد بزرگ با دکمه انصراف
    cancel_keyboard = ReplyKeyboardMarkup(
        [[KeyboardButton("❌ انصراف")]],
        resize_keyboard=True
    )

    await query.message.reply_text(
        text,
        parse_mode=ParseMode.MARKDOWN,
        reply_markup=cancel_keyboard
    )
    return GET_NAME

async def cancel_conversation(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """انصراف از عملیات"""
    context.user_data.pop('new_preset_plan', None)
    context.user_data.pop('edit_preset_plan', None)
    
    await update.message.reply_text("❌ عملیات لغو شد.")
    await manage_preset_plans_menu(update, context)
    return ConversationHandler.END

async def get_plan_name(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """دریافت نام پلن"""
    print(f"DEBUG: get_plan_name called with: {update.message.text}")
    user_input = update.message.text.strip()
    
    # چک انصراف
    if user_input == "❌ انصراف":
        return await cancel_conversation(update, context)
    
    context.user_data['new_preset_plan']['name'] = user_input
    
    text = "📦 حجم پلن را به گیگابایت وارد کنید:\n"
    text += "_(مثال: 30)_\n"
    text += "💡 _برای نامحدود: 0 یا نامحدود_"
    
    await update.message.reply_text(text, parse_mode=ParseMode.MARKDOWN)
    return GET_VOLUME

async def get_plan_volume(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """دریافت حجم پلن"""
    print(f"DEBUG: get_plan_volume called with: {update.message.text}")
    text_input = update.message.text.strip()

    # چک انصراف
    if text_input == "❌ انصراف":
        return await cancel_conversation(update, context)

    text_lower = text_input.lower()

    # اگه نامحدود بود
    if text_lower in ['0', 'نامحدود', 'unlimited']:
        volume = 0
    else:
        try:
            volume = int(text_lower)
            if volume < 0:
                raise ValueError
        except (ValueError, TypeError):
            await update.message.reply_text("❌ لطفاً یک عدد صحیح وارد کنید.\n💡 برای نامحدود: 0 یا نامحدود")
            return GET_VOLUME

    context.user_data['new_preset_plan']['volume_gb'] = volume

    text = "⏳ مدت زمان پلن را به روز وارد کنید:\n"
    text += "_(مثال: 30)_"

    await update.message.reply_text(text, parse_mode=ParseMode.MARKDOWN)
    return GET_DURATION

async def get_plan_duration(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """دریافت مدت زمان پلن"""
    text_input = update.message.text.strip()

    # چک انصراف
    if text_input == "❌ انصراف":
        return await cancel_conversation(update, context)

    try:
        duration = int(text_input)
        if duration <= 0:
            raise ValueError
    except (ValueError, TypeError):
        await update.message.reply_text("❌ لطفاً یک عدد صحیح مثبت وارد کنید.")
        return GET_DURATION

    context.user_data['new_preset_plan']['duration_days'] = duration

    text = "💰 قیمت پلن را به تومان وارد کنید:\n"
    text += "_(مثال: 50000)_"

    await update.message.reply_text(text, parse_mode=ParseMode.MARKDOWN)
    return GET_PRICE

async def get_plan_price(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """دریافت قیمت و نمایش انتخاب دسته"""
    text_input = update.message.text.strip()

    # چک انصراف
    if text_input == "❌ انصراف":
        return await cancel_conversation(update, context)

    try:
        price = int(text_input)
        if price < 0:
            raise ValueError
    except (ValueError, TypeError):
        await update.message.reply_text("❌ لطفاً یک عدد صحیح غیرمنفی وارد کنید.")
        return GET_PRICE

    context.user_data['new_preset_plan']['price'] = price
    context.user_data['new_preset_plan']['selected_categories'] = []

    # نمایش دسته‌ها برای انتخاب
    categories = await crud_category.get_all_categories()

    if not categories:
        text = "⚠️ هیچ دسته‌ای تعریف نشده!\n"
        text += "ابتدا از بخش مدیریت دسته‌ها، یک دسته بسازید."

        keyboard = [[InlineKeyboardButton("❌ انصراف", callback_data="preset_cancel_add")]]
        await update.message.reply_text(text, reply_markup=InlineKeyboardMarkup(keyboard))
        return ConversationHandler.END

    await _show_category_selection(update.message, context, categories, is_edit=False)
    return SELECT_CATEGORIES

async def _show_category_selection(message, context: ContextTypes.DEFAULT_TYPE, categories, is_edit=False):
    """نمایش کیبورد انتخاب دسته"""
    selected = context.user_data.get('new_preset_plan' if not is_edit else 'edit_preset_plan', {}).get('selected_categories', [])
    
    keyboard_rows = []
    
    for cat in categories:
        if cat.id in selected:
            btn_text = f"✅ {cat.icon} {cat.name}"
        else:
            btn_text = f"⬜ {cat.icon} {cat.name}"
        
        callback = f"preset_cat_{'edit_' if is_edit else ''}{cat.id}"
        keyboard_rows.append([InlineKeyboardButton(btn_text, callback_data=callback)])
    
    keyboard_rows.append([InlineKeyboardButton("─────────", callback_data="noop")])
    
    if selected:
        confirm_callback = "preset_cats_done_edit" if is_edit else "preset_cats_done"
        keyboard_rows.append([InlineKeyboardButton("✅ تایید و ادامه", callback_data=confirm_callback)])
    
    cancel_callback = "preset_cancel_edit" if is_edit else "preset_cancel_add"
    keyboard_rows.append([InlineKeyboardButton("❌ انصراف", callback_data=cancel_callback)])
    
    text = "📁 *انتخاب دسته‌ها*\n"
    text += "━━━━━━━━━━━━━━━━━━━━\n\n"
    text += "دسته‌هایی که این پلن در آنها نمایش داده شود را انتخاب کنید:\n"
    text += f"\n_انتخاب شده: {len(selected)} دسته_"
    
    if hasattr(message, 'reply_text'):
        await message.reply_text(text, reply_markup=InlineKeyboardMarkup(keyboard_rows), parse_mode=ParseMode.MARKDOWN)
    else:
        await message.edit_text(text, reply_markup=InlineKeyboardMarkup(keyboard_rows), parse_mode=ParseMode.MARKDOWN)


async def toggle_category_selection(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """تغییر وضعیت انتخاب دسته"""
    query = update.callback_query
    await query.answer()
    
    cat_id = int(query.data.split('_')[-1])
    
    selected = context.user_data['new_preset_plan'].get('selected_categories', [])
    
    if cat_id in selected:
        selected.remove(cat_id)
    else:
        selected.append(cat_id)
    
    context.user_data['new_preset_plan']['selected_categories'] = selected
    
    categories = await crud_category.get_all_categories()
    await _show_category_selection(query.message, context, categories, is_edit=False)
    
    return SELECT_CATEGORIES


async def confirm_categories_and_save(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """تایید دسته‌ها و نمایش خلاصه"""
    query = update.callback_query
    await query.answer()
    
    plan = context.user_data['new_preset_plan']
    selected_cats = plan.get('selected_categories', [])
    
    # دریافت نام دسته‌ها
    categories = await crud_category.get_all_categories()
    cat_names = [c.name for c in categories if c.id in selected_cats]
    
    text = "📋 *خلاصه پلن جدید:*\n"
    text += "━━━━━━━━━━━━━━━━━━━━\n\n"
    text += f"🏷 نام: *{plan['name']}*\n"
    volume_text = "نامحدود" if plan['volume_gb'] == 0 else f"{plan['volume_gb']} گیگابایت"
    text += f"📦 حجم: *{volume_text}*\n"
    text += f"⏳ مدت: *{plan['duration_days']} روز*\n"
    text += f"💰 قیمت: *{format_price(plan['price'])} تومان*\n"
    text += f"📁 دسته‌ها: *{', '.join(cat_names)}*\n\n"
    text += "آیا تایید می‌کنید؟"

    keyboard = [[
        InlineKeyboardButton("✅ ذخیره", callback_data="preset_confirm_add"),
        InlineKeyboardButton("❌ انصراف", callback_data="preset_cancel_add")
    ]]
    
    await query.edit_message_text(
        text, 
        reply_markup=InlineKeyboardMarkup(keyboard), 
        parse_mode=ParseMode.MARKDOWN
    )
    return CONFIRM_ADD


async def save_new_plan(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """ذخیره پلن جدید"""
    query = update.callback_query
    await query.answer("در حال ذخیره...")
    
    plan_data = context.user_data.pop('new_preset_plan', {})
    category_ids = plan_data.pop('selected_categories', [])
    
    plan_data['is_active'] = True
    plan_data['display_order'] = 0
    
    result = await crud_preset.add_preset_plan(plan_data, category_ids)
    
    if result:
        await query.edit_message_text("✅ پلن جدید با موفقیت اضافه شد.")
    else:
        await query.edit_message_text("❌ خطا در افزودن پلن.")
    
    await manage_preset_plans_menu(update, context)
    return ConversationHandler.END


async def cancel_add_plan(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """انصراف از افزودن پلن"""
    query = update.callback_query
    await query.answer()
    context.user_data.pop('new_preset_plan', None)
    await query.edit_message_text("❌ افزودن پلن لغو شد.")
    await manage_preset_plans_menu(update, context)
    return ConversationHandler.END


# ═══════════════════════════════════════════════════════════════
# EDIT EXISTING PLAN
# ═══════════════════════════════════════════════════════════════

async def start_edit_plan(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """شروع ویرایش پلن"""
    query = update.callback_query
    plan_id = int(query.data.split('_')[-1])
    plan = await crud_preset.get_preset_plan_by_id(plan_id)
    
    if not plan:
        await query.answer("پلن پیدا نشد!", show_alert=True)
        return ConversationHandler.END

    context.user_data['edit_preset_plan'] = {
        'id': plan.id,
        'name': plan.name,
        'volume_gb': plan.volume_gb,
        'duration_days': plan.duration_days,
        'price': plan.price,
        'selected_categories': [c.id for c in plan.categories]
    }
    await query.answer()
    
    text = f"✏️ *ویرایش پلن: {plan.name}*\n"
    text += "━━━━━━━━━━━━━━━━━━━━\n\n"
    text += f"📍 نام فعلی: `{plan.name}`\n\n"
    text += "نام جدید را وارد کنید یا /skip بزنید:"
    
    await query.edit_message_text(text, parse_mode=ParseMode.MARKDOWN)
    return EDIT_NAME


async def get_new_plan_name(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """دریافت نام جدید"""
    new_name = update.message.text.strip()
    if new_name.lower() != '/skip':
        context.user_data['edit_preset_plan']['name'] = new_name
    
    plan = context.user_data['edit_preset_plan']
    text = f"📍 حجم فعلی: `{plan['volume_gb']} گیگابایت`\n\n"
    text += "حجم جدید را وارد کنید یا /skip بزنید:"
    
    await update.message.reply_text(text, parse_mode=ParseMode.MARKDOWN)
    return EDIT_VOLUME
async def get_new_plan_volume(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """دریافت حجم جدید"""
    new_volume_text = update.message.text.strip()

    # چک انصراف
    if new_volume_text == "❌ انصراف":
        return await cancel_conversation(update, context)

    text_lower = new_volume_text.lower()

    if text_lower != '/skip':
        # اگه نامحدود بود
        if text_lower in ['0', 'نامحدود', 'unlimited']:
            context.user_data['edit_preset_plan']['volume_gb'] = 0
        else:
            try:
                new_volume = int(text_lower)
                if new_volume < 0:
                    raise ValueError
                context.user_data['edit_preset_plan']['volume_gb'] = new_volume
            except (ValueError, TypeError):
                await update.message.reply_text("❌ لطفاً یک عدد صحیح وارد کنید.\n💡 برای نامحدود: 0 یا نامحدود")
                return EDIT_VOLUME

    plan = context.user_data['edit_preset_plan']
    text = f"📍 مدت فعلی: `{plan['duration_days']} روز`\n\n"
    text += "مدت جدید را وارد کنید یا /skip بزنید:"

    await update.message.reply_text(text, parse_mode=ParseMode.MARKDOWN)
    return EDIT_DURATION

async def get_new_plan_duration(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """دریافت مدت جدید"""
    new_duration_text = update.message.text.strip()
    if new_duration_text.lower() != '/skip':
        try:
            new_duration = int(new_duration_text)
            if new_duration <= 0:
                raise ValueError
            context.user_data['edit_preset_plan']['duration_days'] = new_duration
        except (ValueError, TypeError):
            await update.message.reply_text("❌ لطفاً یک عدد صحیح مثبت وارد کنید.")
            return EDIT_DURATION
    
    plan = context.user_data['edit_preset_plan']
    text = f"📍 قیمت فعلی: `{format_price(plan['price'])} تومان`\n\n"
    text += "قیمت جدید را وارد کنید یا /skip بزنید:"
    
    await update.message.reply_text(text, parse_mode=ParseMode.MARKDOWN)
    return EDIT_PRICE


async def get_new_plan_price(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """دریافت قیمت جدید و نمایش انتخاب دسته"""
    new_price_text = update.message.text.strip()
    if new_price_text.lower() != '/skip':
        try:
            new_price = int(new_price_text)
            if new_price < 0:
                raise ValueError
            context.user_data['edit_preset_plan']['price'] = new_price
        except (ValueError, TypeError):
            await update.message.reply_text("❌ لطفاً یک عدد صحیح غیرمنفی وارد کنید.")
            return EDIT_PRICE

    categories = await crud_category.get_all_categories()
    
    if not categories:
        # اگه دسته‌ای نبود، مستقیم تایید
        return await show_edit_confirmation(update, context)
    
    await _show_category_selection(update.message, context, categories, is_edit=True)
    return EDIT_CATEGORIES


async def toggle_category_selection_edit(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """تغییر وضعیت انتخاب دسته در ویرایش"""
    query = update.callback_query
    await query.answer()
    
    cat_id = int(query.data.split('_')[-1])
    
    selected = context.user_data['edit_preset_plan'].get('selected_categories', [])
    
    if cat_id in selected:
        selected.remove(cat_id)
    else:
        selected.append(cat_id)
    
    context.user_data['edit_preset_plan']['selected_categories'] = selected
    
    categories = await crud_category.get_all_categories()
    await _show_category_selection(query.message, context, categories, is_edit=True)
    
    return EDIT_CATEGORIES


async def confirm_categories_edit(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """تایید دسته‌ها و نمایش خلاصه ویرایش"""
    query = update.callback_query
    await query.answer()
    
    return await show_edit_confirmation_query(query, context)


async def show_edit_confirmation(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """نمایش خلاصه ویرایش (از message)"""
    plan = context.user_data['edit_preset_plan']
    selected_cats = plan.get('selected_categories', [])
    
    categories = await crud_category.get_all_categories()
    cat_names = [c.name for c in categories if c.id in selected_cats] or ["بدون دسته"]
    
    text = "📋 *خلاصه تغییرات:*\n"
    text += "━━━━━━━━━━━━━━━━━━━━\n\n"
    text += f"🏷 نام: *{plan['name']}*\n"
    volume_text = "نامحدود" if plan['volume_gb'] == 0 else f"{plan['volume_gb']} گیگابایت"
    text += f"📦 حجم: *{volume_text}*\n"
    text += f"⏳ مدت: *{plan['duration_days']} روز*\n"
    text += f"💰 قیمت: *{format_price(plan['price'])} تومان*\n"
    text += f"📁 دسته‌ها: *{', '.join(cat_names)}*\n\n"
    text += "آیا تغییرات را ذخیره می‌کنید؟"

    keyboard = [[
        InlineKeyboardButton("✅ ذخیره", callback_data="preset_confirm_edit"),
        InlineKeyboardButton("❌ انصراف", callback_data="preset_cancel_edit")
    ]]
    
    await update.message.reply_text(
        text, 
        reply_markup=InlineKeyboardMarkup(keyboard), 
        parse_mode=ParseMode.MARKDOWN
    )
    return CONFIRM_EDIT


async def show_edit_confirmation_query(query, context: ContextTypes.DEFAULT_TYPE) -> int:
    """نمایش خلاصه ویرایش (از query)"""
    plan = context.user_data['edit_preset_plan']
    selected_cats = plan.get('selected_categories', [])
    
    categories = await crud_category.get_all_categories()
    cat_names = [c.name for c in categories if c.id in selected_cats] or ["بدون دسته"]
    
    text = "📋 *خلاصه تغییرات:*\n"
    text += "━━━━━━━━━━━━━━━━━━━━\n\n"
    text += f"🏷 نام: *{plan['name']}*\n"
    volume_text = "نامحدود" if plan['volume_gb'] == 0 else f"{plan['volume_gb']} گیگابایت"
    text += f"📦 حجم: *{volume_text}*\n"
    text += f"⏳ مدت: *{plan['duration_days']} روز*\n"
    text += f"💰 قیمت: *{format_price(plan['price'])} تومان*\n"
    text += f"📁 دسته‌ها: *{', '.join(cat_names)}*\n\n"
    text += "آیا تغییرات را ذخیره می‌کنید؟"

    keyboard = [[
        InlineKeyboardButton("✅ ذخیره", callback_data="preset_confirm_edit"),
        InlineKeyboardButton("❌ انصراف", callback_data="preset_cancel_edit")
    ]]
    
    await query.edit_message_text(
        text, 
        reply_markup=InlineKeyboardMarkup(keyboard), 
        parse_mode=ParseMode.MARKDOWN
    )
    return CONFIRM_EDIT


async def save_edited_plan(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """ذخیره تغییرات پلن"""
    query = update.callback_query
    await query.answer("در حال ذخیره تغییرات...")
    
    plan_data = context.user_data.pop('edit_preset_plan', {})
    
    if not plan_data:
        await query.edit_message_text("❌ اطلاعات پلن از دست رفت.")
        return ConversationHandler.END

    plan_id = plan_data.pop('id')
    category_ids = plan_data.pop('selected_categories', [])
    
    success = await crud_preset.update_preset_plan(plan_id, plan_data, category_ids)
    
    if success:
        await query.edit_message_text("✅ پلن با موفقیت ویرایش شد.")
    else:
        await query.edit_message_text("❌ خطا در ویرایش پلن.")
    
    await manage_preset_plans_menu(update, context)
    return ConversationHandler.END


async def cancel_edit_plan(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """انصراف از ویرایش"""
    query = update.callback_query
    await query.answer()
    context.user_data.pop('edit_preset_plan', None)
    await query.edit_message_text("❌ ویرایش پلن لغو شد.")
    await manage_preset_plans_menu(update, context)
    return ConversationHandler.END


# ═══════════════════════════════════════════════════════════════
# TOGGLE & DELETE
# ═══════════════════════════════════════════════════════════════

async def toggle_plan_status(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """تغییر وضعیت فعال/غیرفعال"""
    query = update.callback_query
    plan_id = int(query.data.split('_')[-1])
    
    new_status = await crud_preset.toggle_preset_plan(plan_id)
    
    if new_status is None:
        await query.answer("خطا در تغییر وضعیت!", show_alert=True)
    else:
        status_text = "فعال" if new_status else "غیرفعال"
        await query.answer(f"پلن {status_text} شد ✓")
    
    await manage_preset_plans_menu(update, context)


async def confirm_delete_plan(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """تأیید حذف پلن"""
    query = update.callback_query
    plan_id = int(query.data.split('_')[-1])
    plan = await crud_preset.get_preset_plan_by_id(plan_id)
    
    if not plan:
        await query.answer("پلن پیدا نشد!", show_alert=True)
        return

    text = f"⚠️ *حذف پلن*\n"
    text += "━━━━━━━━━━━━━━━━━━━━\n\n"
    text += f"آیا از حذف پلن *{plan.name}* مطمئن هستید?"
    
    keyboard = [[
        InlineKeyboardButton("🗑 بله، حذف شود", callback_data=f"preset_do_delete_{plan_id}"),
        InlineKeyboardButton("↩️ انصراف", callback_data="admin_manage_preset")
    ]]
    
    await query.answer()
    await query.edit_message_text(
        text, 
        reply_markup=InlineKeyboardMarkup(keyboard), 
        parse_mode=ParseMode.MARKDOWN
    )


async def execute_delete_plan(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """اجرای حذف پلن"""
    query = update.callback_query
    plan_id = int(query.data.split('_')[-1])
    
    await query.answer("در حال حذف...")
    
    success = await crud_preset.delete_preset_plan(plan_id)
    
    if success:
        await query.edit_message_text("✅ پلن با موفقیت حذف شد.")
    else:
        await query.edit_message_text("❌ خطا در حذف پلن.")
    
    await manage_preset_plans_menu(update, context)


# ═══════════════════════════════════════════════════════════════
# CONVERSATION HANDLERS
# ═══════════════════════════════════════════════════════════════

add_preset_plan_conv = ConversationHandler(
    entry_points=[CallbackQueryHandler(start_add_plan, pattern='^preset_add$')],
    states={
        GET_NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_plan_name)],
        GET_VOLUME: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_plan_volume)],
        GET_DURATION: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_plan_duration)],
        GET_PRICE: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_plan_price)],
        SELECT_CATEGORIES: [
            CallbackQueryHandler(toggle_category_selection, pattern=r'^preset_cat_\d+$'),
            CallbackQueryHandler(confirm_categories_and_save, pattern='^preset_cats_done$'),
            CallbackQueryHandler(cancel_add_plan, pattern='^preset_cancel_add$')
        ],
        CONFIRM_ADD: [
            CallbackQueryHandler(save_new_plan, pattern='^preset_confirm_add$'),
            CallbackQueryHandler(cancel_add_plan, pattern='^preset_cancel_add$')
        ]
    },
    fallbacks=[
        CallbackQueryHandler(cancel_add_plan, pattern='^preset_cancel_add$'),
        MessageHandler(filters.Regex('^❌ انصراف$'), cancel_conversation)
    ],
    conversation_timeout=600
)

edit_preset_plan_conv = ConversationHandler(
    entry_points=[CallbackQueryHandler(start_edit_plan, pattern=r'^preset_edit_\d+$')],
    states={
        EDIT_NAME: [MessageHandler(filters.TEXT, get_new_plan_name)],
        EDIT_VOLUME: [MessageHandler(filters.TEXT, get_new_plan_volume)],
        EDIT_DURATION: [MessageHandler(filters.TEXT, get_new_plan_duration)],
        EDIT_PRICE: [MessageHandler(filters.TEXT, get_new_plan_price)],
        EDIT_CATEGORIES: [
            CallbackQueryHandler(toggle_category_selection_edit, pattern=r'^preset_cat_edit_\d+$'),
            CallbackQueryHandler(confirm_categories_edit, pattern='^preset_cats_done_edit$'),
            CallbackQueryHandler(cancel_edit_plan, pattern='^preset_cancel_edit$')
        ],
        CONFIRM_EDIT: [
            CallbackQueryHandler(save_edited_plan, pattern='^preset_confirm_edit$'),
            CallbackQueryHandler(cancel_edit_plan, pattern='^preset_cancel_edit$')
        ]
    },
    fallbacks=[
        CallbackQueryHandler(cancel_edit_plan, pattern='^preset_cancel_edit$'),
        MessageHandler(filters.Regex('^❌ انصراف$'), cancel_conversation)
    ],
    conversation_timeout=600
)

# --- END OF FILE modules/financials/actions/preset_plans_admin.py ---