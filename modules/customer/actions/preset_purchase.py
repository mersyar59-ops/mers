# --- START OF FILE modules/customer/actions/preset_purchase.py ---
import logging
import re
from telegram import Update, InlineKeyboardMarkup, InlineKeyboardButton
from telegram.ext import ContextTypes, ConversationHandler, CallbackQueryHandler, MessageHandler, filters
from telegram.constants import ParseMode
from database.crud import pending_invoice as crud_invoice
from shared.invoice_utils import build_invoice_text, build_invoice_keyboard

from database.crud import preset_plan as crud_preset
from database.crud import panel_credential as crud_panel
from database.crud import user_note as crud_user_note
from database.crud import pending_invoice as crud_invoice
from shared import panel_utils
from shared.financial_utils import calculate_payment_details
from shared.translator import _
from modules.marzban.actions.data_manager import normalize_username
import re
LOGGER = logging.getLogger(__name__)

SELECT_PANEL, ASK_USERNAME, CONFIRM_PURCHASE, GET_RECEIPT, ASK_DISCOUNT = range(5)
USERNAME_PATTERN = r"^[a-zA-Z0-9_]{5,20}$"
CANCEL_CALLBACK = "cancel_preset_purchase"
CANCEL_BUTTON = InlineKeyboardButton("🔙 بازگشت", callback_data=CANCEL_CALLBACK)


def format_plan_name(name: str) -> str:
    """فرمت اعداد داخل نام پلن با نقطه جداکننده"""
    def replace_number(match):
        num = int(match.group())
        if num >= 1000:
            return f"{num:,}".replace(",", ".")
        return str(num)

    return re.sub(r'\d+', replace_number, name)


async def _skip_to_confirm(update: Update, context: ContextTypes.DEFAULT_TYPE, username: str) -> int:
    """Skip username step and go directly to confirm for upgrade/renewal."""
    from database.crud import financial_setting as crud_financial
    from database.crud import bot_setting as crud_bot_setting

    purchase = context.user_data['preset_purchase']
    purchase['username'] = username
    user_id = update.effective_user.id

    # Determine invoice type
    is_upgrade = context.user_data.get('upgrade_username') is not None
    invoice_type = 'RENEWAL' if is_upgrade else 'NEW_USER_PRESET'

    # Calculate payment
    payment_info = await calculate_payment_details(user_id, purchase['price'])
    context.user_data['preset_purchase']['payment_info'] = payment_info

    # Create invoice
    plan_details = {
        'username': username,
        'volume': purchase['volume'],
        'duration': purchase['duration'],
        'price': purchase['price'],
        'original_price': purchase.get('original_price', purchase['price']),
        'invoice_type': invoice_type,
        'panel_id': purchase['panel_id'],
        'preset_plan_id': purchase['plan_id'],
        'panel_name': purchase.get('panel_name'),
        'discount_code': purchase.get('discount_code'),
        'discount_amount': purchase.get('discount_amount', 0)
    }

    invoice_obj = await crud_invoice.create_pending_invoice({
        'user_id': user_id,
        'plan_details': plan_details,
        'price': purchase['price'],
        'from_wallet_amount': payment_info["paid_from_wallet"]
    })

    if not invoice_obj:
        query = update.callback_query
        await query.edit_message_text("❌ خطا در ایجاد فاکتور. لطفاً دوباره تلاش کنید.")
        return ConversationHandler.END

    context.user_data['preset_purchase']['invoice_id'] = invoice_obj.invoice_id
    context.user_data['invoice_id'] = invoice_obj.invoice_id

    # Save user note
    await crud_user_note.create_or_update_user_note(
        marzban_username=username,
        duration=purchase['duration'],
        data_limit_gb=purchase['volume'],
        price=purchase['price']
    )

    # Build invoice text
    text = await build_invoice_text(
        invoice_id=invoice_obj.invoice_id,
        username=username,
        volume_gb=purchase['volume'],
        duration_days=purchase['duration'],
        price=purchase['price'],
        original_price=purchase.get('original_price', purchase['price']),
        paid_from_wallet=payment_info['paid_from_wallet'],
        payable_amount=payment_info['payable_amount'],
        discount_code=purchase.get('discount_code'),
        discount_amount=purchase.get('discount_amount', 0)
    )

    # Build keyboard
    keyboard = await build_invoice_keyboard(
        invoice_id=invoice_obj.invoice_id,
        price=purchase['price'],
        has_sufficient_funds=payment_info['has_sufficient_funds'],
        has_discount=context.user_data['preset_purchase'].get('discount_code') is not None,
        discount_callback="preset_apply_discount",
        receipt_callback="send_receipt_now",
        cancel_callback=CANCEL_CALLBACK
    )

    query = update.callback_query
    await query.edit_message_text(
        text=text,
        reply_markup=keyboard,
        parse_mode=ParseMode.MARKDOWN
    )

    return CONFIRM_PURCHASE


async def start_preset_purchase(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """شروع خرید پلن آماده - panel_id از دسته یا انتخاب قبلی خوانده می‌شود"""
    query = update.callback_query
    await query.answer()

    plan_id = int(query.data.split('_')[-1])
    plan = await crud_preset.get_preset_plan_by_id(plan_id)

    if not plan or not plan.is_active:
        await query.edit_message_text("❌ این پلن دیگر موجود نیست.")
        return ConversationHandler.END

    # خواندن panel_id از انتخاب قبلی کاربر
    selected_panel_id = context.user_data.get('selected_panel_id')
    selected_panel_name = context.user_data.get('selected_panel_name', '')

    # اگر panel_id از انتخاب قبلی نبود، از دسته‌های پلن بخوان
    if not selected_panel_id and plan.categories:
        for cat in plan.categories:
            if cat.panel_id:
                selected_panel_id = cat.panel_id
                if cat.panel:
                    selected_panel_name = cat.panel.name
                break

    # اگر هنوز panel_id نداریم، از پنل‌های فعال بخوان
    if not selected_panel_id:
        panels = await crud_panel.get_visible_panels()
        if not panels:
            await query.edit_message_text("❌ هیچ سروری برای خرید موجود نیست.")
            return ConversationHandler.END
        if len(panels) == 1:
            selected_panel_id = panels[0].id
            selected_panel_name = panels[0].name
        else:
            # چند پنل فعال - انتخاب سرور
            keyboard = [[InlineKeyboardButton(p.name, callback_data=f"preset_panel_{p.id}")] for p in panels]
            keyboard.append([CANCEL_BUTTON])

            text = f"🎯 *{format_plan_name(plan.name)}*\n"
            text += "━━━━━━━━━━━━━━━━━━━━\n\n"
            text += f"📦 حجم: *{plan.volume_gb} گیگابایت*\n"
            text += f"⏳ مدت: *{plan.duration_days} روز*\n"
            text += f"💰 قیمت: *{plan.price:,} تومان*\n\n"
            text += "━━━━━━━━━━━━━━━━━━━━\n"
            text += "🌐 لطفاً سرور مورد نظر را انتخاب کنید:"

            await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.MARKDOWN)
            return SELECT_PANEL

    # ذخیره اطلاعات پلن
    context.user_data['preset_purchase'] = {
        'plan_id': plan.id,
        'name': plan.name,
        'volume': plan.volume_gb,
        'duration': plan.duration_days,
        'price': plan.price,
        'panel_id': selected_panel_id,
        'panel_name': selected_panel_name
    }

    # Check if this is renewal/upgrade
    upgrade_username = context.user_data.get('upgrade_username')
    if upgrade_username:
        context.user_data['preset_purchase']['upgrade_username'] = upgrade_username
        return await _skip_to_confirm(update, context, upgrade_username)

    text = f"🌐 *{selected_panel_name}*\n" if selected_panel_name else ""
    text += f"🎯 *{format_plan_name(plan.name)}*\n"
    text += "━━━━━━━━━━━━━━━━━━━━\n\n"
    text += "👤 لطفاً یک نام کاربری انتخاب کنید:\n\n"
    text += "⚠️ قوانین:\n"
    text += "▪️ بین 5 تا 20 کاراکتر\n"
    text += "▪️ فقط حروف انگلیسی، اعداد و آندرلاین"

    keyboard = [[CANCEL_BUTTON]]
    await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.MARKDOWN)

    return ASK_USERNAME


async def select_panel_ask_username(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """انتخاب پنل و درخواست نام کاربری"""
    query = update.callback_query
    await query.answer()

    panel_id = int(query.data.split('_')[-1])
    panel = await crud_panel.get_panel_by_id(panel_id)

    if not panel:
        await query.edit_message_text("❌ سرور پیدا نشد.")
        return ConversationHandler.END

    context.user_data['preset_purchase']['panel_id'] = panel_id
    context.user_data['preset_purchase']['panel_name'] = panel.name

    # If upgrade, skip username step
    upgrade_username = context.user_data.get('upgrade_username') or context.user_data.get('preset_purchase', {}).get('upgrade_username')
    if upgrade_username:
        return await _skip_to_confirm(update, context, upgrade_username)

    text = "👤 انتخاب نام کاربری\n\n"
    text += "لطفاً یک نام کاربری برای اشتراک خود انتخاب کنید:\n\n"
    text += "⚠️ قوانین:\n"
    text += "▪️ بین 5 تا 20 کاراکتر\n"
    text += "▪️ فقط حروف انگلیسی، اعداد و آندرلاین\n"
    text += "▪️ بدون فاصله\n"

    keyboard = [[CANCEL_BUTTON]]
    await query.edit_message_text(
        text=text,
        reply_markup=InlineKeyboardMarkup(keyboard)
    )

    return ASK_USERNAME


async def get_username_and_confirm(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """دریافت نام کاربری و نمایش فاکتور کامل"""
    from database.crud import financial_setting as crud_financial
    from database.crud import bot_setting as crud_bot_setting

    username_input = update.message.text.strip()

    # اعتبارسنجی نام کاربری
    if not re.match(USERNAME_PATTERN, username_input):
        await update.message.reply_text(
            "❌ نام کاربری نامعتبر است.\n\n"
            "▪️ بین 5 تا 20 کاراکتر\n"
            "▪️ فقط حروف انگلیسی، اعداد و آندرلاین"
        )
        return ASK_USERNAME

    username = normalize_username(username_input)

    # چک وجود نام کاربری
    panel_id = context.user_data['preset_purchase'].get('panel_id')
    panel = await crud_panel.get_panel_by_id(panel_id)
    api = await panel_utils._get_api_for_panel(panel) if panel else None

    if api:
        try:
            existing_user = await api.get_user_data(username)
            if existing_user and "error" not in existing_user:
                await update.message.reply_text("❌ این نام کاربری قبلاً استفاده شده. لطفاً نام دیگری انتخاب کنید.")
                return ASK_USERNAME
        except Exception:
            pass

    context.user_data['preset_purchase']['username'] = username
    purchase = context.user_data['preset_purchase']
    user_id = update.effective_user.id

    # Determine invoice type
    is_upgrade = context.user_data.get('upgrade_username') is not None
    invoice_type = 'RENEWAL' if is_upgrade else 'NEW_USER_PRESET'

    # محاسبه پرداخت
    payment_info = await calculate_payment_details(user_id, purchase['price'])
    context.user_data['preset_purchase']['payment_info'] = payment_info

    # ایجاد فاکتور
    plan_details = {
        'username': username,
        'volume': purchase['volume'],
        'duration': purchase['duration'],
        'price': purchase['price'],
        'original_price': purchase.get('original_price', purchase['price']),
        'invoice_type': invoice_type,
        'panel_id': purchase['panel_id'],
        'preset_plan_id': purchase['plan_id'],
        'panel_name': purchase.get('panel_name'),
        'discount_code': purchase.get('discount_code'),
        'discount_amount': purchase.get('discount_amount', 0)
    }

    invoice_obj = await crud_invoice.create_pending_invoice({
        'user_id': user_id,
        'plan_details': plan_details,
        'price': purchase['price'],
        'from_wallet_amount': payment_info["paid_from_wallet"]
    })

    if not invoice_obj:
        await update.message.reply_text("❌ خطا در ایجاد فاکتور. لطفاً دوباره تلاش کنید.")
        return ConversationHandler.END

    context.user_data['preset_purchase']['invoice_id'] = invoice_obj.invoice_id
    context.user_data['invoice_id'] = invoice_obj.invoice_id

    # ذخیره user note
    await crud_user_note.create_or_update_user_note(
        marzban_username=username,
        duration=purchase['duration'],
        data_limit_gb=purchase['volume'],
        price=purchase['price']
    )

    # دریافت اطلاعات کارت
    financial_settings = await crud_financial.load_financial_settings()
    bot_settings = await crud_bot_setting.load_bot_settings()
    is_discount_enabled = bot_settings.get('is_discount_enabled', True)

    # ساخت متن فاکتور با تابع مشترک
    text = await build_invoice_text(
        invoice_id=invoice_obj.invoice_id,
        username=username,
        volume_gb=purchase['volume'],
        duration_days=purchase['duration'],
        price=purchase['price'],
        original_price=purchase.get('original_price', purchase['price']),
        paid_from_wallet=payment_info['paid_from_wallet'],
        payable_amount=payment_info['payable_amount'],
        discount_code=purchase.get('discount_code'),
        discount_amount=purchase.get('discount_amount', 0)
    )

    # ساخت کیبورد با تابع مشترک
    keyboard = await build_invoice_keyboard(
        invoice_id=invoice_obj.invoice_id,
        price=purchase['price'],
        has_sufficient_funds=payment_info['has_sufficient_funds'],
        has_discount=context.user_data['preset_purchase'].get('discount_code') is not None,
        discount_callback="preset_apply_discount",
        receipt_callback="send_receipt_now",
        cancel_callback=CANCEL_CALLBACK
    )

    await update.message.reply_text(
        text=text,
        reply_markup=keyboard,
        parse_mode=ParseMode.MARKDOWN
    )

    return CONFIRM_PURCHASE


async def handle_send_receipt(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """هدایت به آپلود رسید"""
    query = update.callback_query
    await query.answer()

    invoice_id = context.user_data.get('preset_purchase', {}).get('invoice_id')

    if not invoice_id:
        await query.edit_message_text("❌ خطا: فاکتور پیدا نشد.")
        return ConversationHandler.END

    text = f"📤 لطفاً تصویر رسید پرداخت را ارسال کنید.\n\n"
    text += f"📄 شماره فاکتور: {invoice_id}"

    keyboard = [[InlineKeyboardButton("❌ انصراف", callback_data=CANCEL_CALLBACK)]]

    await query.edit_message_text(
        text=text,
        reply_markup=InlineKeyboardMarkup(keyboard)
    )

    return GET_RECEIPT


async def handle_receipt_photo(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """پردازش عکس رسید"""
    from modules.customer.actions.receipt import handle_receipt_photo as process_receipt

    # Set invoice_id for receipt handler
    preset_data = context.user_data.get('preset_purchase', {})
    context.user_data['invoice_id'] = preset_data.get('invoice_id')

    await process_receipt(update, context)

    context.user_data.pop('preset_purchase', None)
    context.user_data.pop('upgrade_username', None)
    return ConversationHandler.END


async def cancel_preset_purchase(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """انصراف از خرید - برگشت به دسته‌ها"""
    query = update.callback_query
    await query.answer()
    context.user_data.pop('preset_purchase', None)
    context.user_data.pop('upgrade_username', None)

    # برگشت به لیست دسته‌ها
    from database.crud import preset_category as crud_category

    panel_id = context.user_data.get('selected_panel_id')
    categories = await crud_category.get_categories_with_plans(panel_id=panel_id)

    if not categories:
        await query.edit_message_text("❌ خرید لغو شد.")
        return ConversationHandler.END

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

    try:
        await query.edit_message_text(
            text=text,
            reply_markup=InlineKeyboardMarkup(keyboard_rows),
            parse_mode=ParseMode.MARKDOWN
        )
    except:
        await context.bot.send_message(
            chat_id=update.effective_chat.id,
            text=text,
            reply_markup=InlineKeyboardMarkup(keyboard_rows),
            parse_mode=ParseMode.MARKDOWN
        )

    return ConversationHandler.END


async def ask_discount_code(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """درخواست کد تخفیف"""
    query = update.callback_query
    await query.answer()

    keyboard = [[InlineKeyboardButton("❌ انصراف", callback_data="preset_cancel_discount")]]

    await query.edit_message_text(
        "🏷 *کد تخفیف*\n\nلطفاً کد تخفیف خود را وارد کنید:",
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode=ParseMode.MARKDOWN
    )
    return ASK_DISCOUNT


async def apply_discount_code(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """اعمال کد تخفیف"""
    from database.crud import discount_code as crud_discount
    from database.crud import financial_setting as crud_financial
    from database.crud import bot_setting as crud_bot_setting
    from database.crud import user as crud_user

    code = update.message.text.strip().upper()
    user_id = update.effective_user.id
    purchase = context.user_data.get('preset_purchase', {})
    original_price = purchase.get('price', 0)

    is_valid, discount, error_msg = await crud_discount.validate_discount_code(code, user_id)

    if not is_valid:
        await update.message.reply_text(f"❌ {error_msg}")
        # نمایش مجدد فاکتور
        return await _show_invoice_again(update, context)

    # محاسبه تخفیف
    final_price = await crud_discount.calculate_discount(original_price, discount)
    discount_amount = original_price - final_price

    # ذخیره تخفیف
    context.user_data['preset_purchase']['price'] = final_price
    context.user_data['preset_purchase']['discount_code'] = code
    context.user_data['preset_purchase']['discount_amount'] = discount_amount
    context.user_data['preset_purchase']['original_price'] = original_price

    # آپدیت فاکتور در دیتابیس
    # Determine invoice type
    is_upgrade = context.user_data.get('upgrade_username') is not None
    invoice_type = 'RENEWAL' if is_upgrade else 'NEW_USER_PRESET'

    invoice_id = context.user_data['preset_purchase'].get('invoice_id')
    if invoice_id:
        updated_plan_details = {
            'username': purchase.get('username'),
            'volume': purchase.get('volume'),
            'duration': purchase.get('duration'),
            'price': final_price,
            'original_price': original_price,
            'invoice_type': invoice_type,
            'panel_id': purchase.get('panel_id'),
            'preset_plan_id': purchase.get('plan_id'),
            'panel_name': purchase.get('panel_name'),
            'discount_code': code,
            'discount_amount': discount_amount
        }
        await crud_invoice.update_invoice_price(invoice_id, final_price, updated_plan_details)
    await crud_user.increment_discount_codes_used(user_id)

    await update.message.reply_text(f"✅ کد تخفیف اعمال شد! ({discount_amount:,} تومان تخفیف)")

    return await _show_invoice_again(update, context)


async def cancel_discount(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """انصراف از کد تخفیف"""
    query = update.callback_query
    await query.answer()
    return await _show_invoice_again_query(query, context)


async def _show_invoice_again(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """نمایش مجدد فاکتور"""
    from database.crud import financial_setting as crud_financial
    from database.crud import bot_setting as crud_bot_setting

    purchase = context.user_data.get('preset_purchase', {})
    user_id = update.effective_user.id

    payment_info = await calculate_payment_details(user_id, purchase['price'])
    context.user_data['preset_purchase']['payment_info'] = payment_info

    financial_settings = await crud_financial.load_financial_settings()
    bot_settings = await crud_bot_setting.load_bot_settings()
    is_discount_enabled = bot_settings.get('is_discount_enabled', True)

    # ساخت متن فاکتور
    text = "🧾 *فاکتور خرید*\n"
    text += "━━━━━━━━━━━━━━━━━━━━\n\n"
    text += f"📄 شماره فاکتور: `{purchase.get('invoice_id')}`\n\n"
    text += f"🎯 پلن: *{purchase['name']}*\n"
    text += f"👤 نام کاربری: `{purchase['username']}`\n"
    text += f"🌐 سرور: *{purchase['panel_name']}*\n"
    text += f"📦 حجم: *{purchase['volume']} GB*\n"
    text += f"⏳ مدت: *{purchase['duration']} روز*\n\n"

    original_price = purchase.get('original_price', purchase['price'])
    text += f"💰 قیمت: *{original_price:,} تومان*\n"

    if purchase.get('discount_code'):
        text += f"🏷 تخفیف ({purchase['discount_code']}): *-{purchase['discount_amount']:,} تومان*\n"

    if payment_info["paid_from_wallet"] > 0:
        text += f"💳 کسر از کیف پول: *{payment_info['paid_from_wallet']:,} تومان*\n"

    text += f"✅ قابل پرداخت: *{payment_info['payable_amount']:,} تومان*\n"

    if payment_info['payable_amount'] > 0 and financial_settings and financial_settings.card_number:
        text += "\n━━━━━━━━━━━━━━━━━━━━\n"
        text += "💳 *اطلاعات کارت:*\n"
        text += f"▪️ شماره: `{financial_settings.card_number}`\n"
        text += f"▪️ به نام: *{financial_settings.card_holder}*\n"

    keyboard_rows = []

    if is_discount_enabled and not purchase.get('discount_code'):
        keyboard_rows.append([
            InlineKeyboardButton("🏷 اعمال کد تخفیف", callback_data="preset_apply_discount")
        ])

    if payment_info["has_sufficient_funds"]:
        keyboard_rows.append([
            InlineKeyboardButton(
                f"💳 پرداخت از کیف پول ({purchase['price']:,}ت)",
                callback_data=f"wallet_pay_{purchase.get('invoice_id')}"
            )
        ])
    else:
        keyboard_rows.append([
            InlineKeyboardButton("📤 ارسال رسید", callback_data="send_receipt_now")
        ])

    keyboard_rows.append([CANCEL_BUTTON])

    await update.message.reply_text(
        text=text,
        reply_markup=InlineKeyboardMarkup(keyboard_rows),
        parse_mode=ParseMode.MARKDOWN
    )

    return CONFIRM_PURCHASE


async def _show_invoice_again_query(query, context: ContextTypes.DEFAULT_TYPE) -> int:
    """نمایش مجدد فاکتور از query"""
    from shared.invoice_utils import build_invoice_text, build_invoice_keyboard

    purchase = context.user_data.get('preset_purchase', {})
    payment_info = purchase.get('payment_info', {})

    text = await build_invoice_text(
        invoice_id=purchase.get('invoice_id'),
        username=purchase.get('username'),
        volume_gb=purchase.get('volume'),
        duration_days=purchase.get('duration'),
        price=purchase.get('price', 0),
        original_price=purchase.get('original_price', purchase.get('price', 0)),
        paid_from_wallet=payment_info.get('paid_from_wallet', 0),
        payable_amount=payment_info.get('payable_amount', 0),
        discount_code=purchase.get('discount_code'),
        discount_amount=purchase.get('discount_amount', 0)
    )

    keyboard = await build_invoice_keyboard(
        invoice_id=purchase.get('invoice_id'),
        price=purchase.get('price', 0),
        has_sufficient_funds=payment_info.get('has_sufficient_funds', False),
        has_discount=purchase.get('discount_code') is not None,
        discount_callback="preset_apply_discount",
        receipt_callback="send_receipt_now",
        cancel_callback=CANCEL_CALLBACK
    )

    await query.edit_message_text(
        text=text,
        reply_markup=keyboard,
        parse_mode=ParseMode.MARKDOWN
    )

    return CONFIRM_PURCHASE


# Conversation Handler
preset_purchase_conv = ConversationHandler(

    name="customer_actions_preset_purchase_conv", persistent=True,
    entry_points=[
        CallbackQueryHandler(start_preset_purchase, pattern=r'^buy_preset_\d+$')
    ],
    states={
        SELECT_PANEL: [
            CallbackQueryHandler(select_panel_ask_username, pattern=r'^preset_panel_\d+$')
        ],
        ASK_USERNAME: [
            MessageHandler(filters.TEXT & ~filters.COMMAND, get_username_and_confirm)
        ],
        CONFIRM_PURCHASE: [
            CallbackQueryHandler(handle_send_receipt, pattern='^send_receipt_now$'),
            CallbackQueryHandler(ask_discount_code, pattern='^preset_apply_discount$')
        ],
        ASK_DISCOUNT: [
            MessageHandler(filters.TEXT & ~filters.COMMAND, apply_discount_code),
            CallbackQueryHandler(cancel_discount, pattern='^preset_cancel_discount$')
        ],
        GET_RECEIPT: [
            MessageHandler(filters.PHOTO & ~filters.COMMAND, handle_receipt_photo)
        ]
    },
    fallbacks=[
        CallbackQueryHandler(cancel_preset_purchase, pattern=f'^{CANCEL_CALLBACK}$')
    ],
    conversation_timeout=600
)

# --- END OF FILE modules/customer/actions/preset_purchase.py ---