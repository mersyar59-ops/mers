# --- START OF FILE modules/customer/actions/custom_purchase.py ---
import logging
import re
from telegram import Update, InlineKeyboardMarkup, InlineKeyboardButton
from telegram.ext import ContextTypes, ConversationHandler, CallbackQueryHandler, MessageHandler, filters
from telegram.constants import ParseMode
from shared import panel_utils  
from . import panel, service, guide
from database.crud import volumetric_tier as crud_volumetric
from database.crud import financial_setting as crud_financial
from database.crud import discount_code as crud_discount
from database.crud import bot_setting as crud_bot_setting
from modules.payment.actions.creation import create_and_send_invoice
from shared.keyboards import get_back_to_main_menu_keyboard, get_customer_shop_keyboard
from database.crud import user as crud_user
from modules.marzban.actions.data_manager import normalize_username
from shared.translator import _
from database.crud import duration_tier as crud_duration
from shared.invoice_utils import build_invoice_text, build_invoice_keyboard
# ✨ NEW IMPORTS FOR MULTI-PANEL ARCHITECTURE
from typing import Optional, Dict, Any
from core.panel_api.marzban import MarzbanPanel
from database.crud import panel_credential as crud_panel
# ---
LOGGER = logging.getLogger(__name__)

SELECT_PANEL, ASK_VOLUME, ASK_DURATION, ASK_USERNAME, CONFIRM_PLAN, ASK_DISCOUNT, GET_RECEIPT = range(7)
MIN_VOLUME_GB, MAX_VOLUME_GB = 10, 120
MIN_DURATION_DAYS, MAX_DURATION_DAYS = 15, 90
USERNAME_PATTERN = r"^[a-zA-Z0-9_]{5,20}$"
CANCEL_CALLBACK_DATA = "cancel_custom_plan"
CANCEL_BUTTON = InlineKeyboardButton(_("buttons.cancel_custom_plan"), callback_data=CANCEL_CALLBACK_DATA)

async def _build_panel_selection_keyboard() -> Optional[InlineKeyboardMarkup]:
    """Builds an inline keyboard for active panel selection by customers."""
    panels = await crud_panel.get_visible_panels()
    if not panels:
        return None
    keyboard = [[InlineKeyboardButton(p.name, callback_data=f"cp_select_panel_{p.id}")] for p in panels]
    keyboard.append([CANCEL_BUTTON])
    return InlineKeyboardMarkup(keyboard)


async def _get_user_from_all_panels(username: str) -> Optional[Dict[str, Any]]:
    """Checks for a user's existence across all panels (هر نوع پنل)."""
    all_panels = await crud_panel.get_visible_panels()
    for panel in all_panels:
        api = await panel_utils._get_api_for_panel(panel)
        if not api:
            continue
        try:
            user_data = await api.get_user_data(username)
        except Exception:
            continue
        if user_data:
            # می‌توانی در صورت نیاز panel_id هم اضافه کنی
            user_data["panel_id"] = panel.id
            return user_data
    return None


async def start_custom_purchase(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    financial_settings = await crud_financial.load_financial_settings()
    tiers = await crud_volumetric.get_all_pricing_tiers()
    
    target_message = update.callback_query.message if update.callback_query else update.message

    if not financial_settings or not financial_settings.base_daily_price or not tiers:
        error_text = _("custom_purchase.not_configured")
        if update.callback_query:
            await update.callback_query.answer(error_text, show_alert=True)
        else:
            await target_message.reply_text(error_text, reply_markup=await get_customer_shop_keyboard())
        return ConversationHandler.END
    
    # ✅ چک کردن آیا این ارتقای سرویس موجود است
    upgrade_username = context.user_data.get('upgrade_username')
    
    if upgrade_username:
        # ارتقا - مستقیم برو به انتخاب پنل، username رو از قبل داریم
        context.user_data['custom_plan'] = {'username': upgrade_username}
        
        keyboard = await _build_panel_selection_keyboard()
        if not keyboard:
            await target_message.reply_text(_("panel_manager.add.no_panels_configured"), reply_markup=await get_customer_shop_keyboard())
            return ConversationHandler.END

        text = _("custom_purchase.upgrade_select_panel", username=f"`{upgrade_username}`")
        
        if update.callback_query:
            await update.callback_query.answer()
            try:
                await target_message.edit_text(text, reply_markup=keyboard, parse_mode=ParseMode.MARKDOWN)
            except:
                await context.bot.send_message(chat_id=update.effective_chat.id, text=text, reply_markup=keyboard, parse_mode=ParseMode.MARKDOWN)
        else:
            await target_message.reply_text(text, reply_markup=keyboard, parse_mode=ParseMode.MARKDOWN)

        return SELECT_PANEL
    
    # خرید جدید - روال عادی
    context.user_data.clear()
    context.user_data['custom_plan'] = {}

    # چک کردن تعداد پنل‌ها
    panels = await crud_panel.get_visible_panels()
    
    if not panels:
        await target_message.reply_text(_("panel_manager.add.no_panels_configured"), reply_markup=await get_customer_shop_keyboard())
        return ConversationHandler.END
    
    chat_id = update.effective_chat.id
    
    # اگه فقط یه پنل داریم، مستقیم برو به حجم
    if len(panels) == 1:
        context.user_data['custom_plan']['panel_id'] = panels[0].id
        context.user_data['custom_plan']['panel_name'] = panels[0].name
        
        text = f"📦 *حجم سرویس را وارد کنید:*\n\n"
        text += f"▪️ حداقل: {MIN_VOLUME_GB} گیگابایت\n"
        text += f"▪️ حداکثر: {MAX_VOLUME_GB} گیگابایت\n\n"
        text += "فقط عدد وارد کنید (مثال: 50)"
        
        keyboard = InlineKeyboardMarkup([[CANCEL_BUTTON]])
        
        if update.callback_query:
            await update.callback_query.answer()
            try:
                await target_message.edit_text(text, reply_markup=keyboard, parse_mode=ParseMode.MARKDOWN)
            except:
                await context.bot.send_message(chat_id=chat_id, text=text, reply_markup=keyboard, parse_mode=ParseMode.MARKDOWN)
        else:
            await target_message.reply_text(text, reply_markup=keyboard, parse_mode=ParseMode.MARKDOWN)
        
        return ASK_VOLUME
    
    # بیش از یک پنل - نمایش لیست
    keyboard = await _build_panel_selection_keyboard()
    text = _("custom_purchase.step0_ask_panel")

    if update.callback_query:
        await update.callback_query.answer()
        try:
            await target_message.edit_text(text, reply_markup=keyboard)
        except:
            await context.bot.send_message(chat_id=chat_id, text=text, reply_markup=keyboard)
    else:
        await target_message.reply_text(text, reply_markup=keyboard)

    return SELECT_PANEL

async def select_panel_and_ask_username(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Stores the selected panel and asks for volume."""
    query = update.callback_query
    await query.answer()

    panel_id = int(query.data.split('_')[-1])
    panel = await crud_panel.get_panel_by_id(panel_id)
    if not panel:
        await query.edit_message_text(_("panel_manager.add.panel_not_found"))
        return ConversationHandler.END

    context.user_data.setdefault('custom_plan', {})['panel_id'] = panel_id
    context.user_data['custom_plan']['panel_name'] = panel.name

    # ✅ چک کردن آیا این ارتقا است
    upgrade_username = context.user_data.get('upgrade_username')

    if upgrade_username:
        # ارتقا - ذخیره username و برو به حجم
        context.user_data['custom_plan']['username'] = upgrade_username

    # برو به حجم
    text = f"📦 *حجم سرویس را وارد کنید:*\n\n"
    text += f"▪️ حداقل: {MIN_VOLUME_GB} گیگابایت\n"
    text += f"▪️ حداکثر: {MAX_VOLUME_GB} گیگابایت\n\n"
    text += "فقط عدد وارد کنید (مثال: 50)"

    keyboard = InlineKeyboardMarkup([[CANCEL_BUTTON]])
    await query.edit_message_text(text, reply_markup=keyboard, parse_mode=ParseMode.MARKDOWN)
    return ASK_VOLUME

async def get_username_and_ask_volume(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    LOGGER.info("custom_purchase: get_username_and_ask_volume called")
    username_input = update.message.text.strip()
    LOGGER.info(f"custom_purchase: raw username_input = {username_input!r}")

    if not re.match(USERNAME_PATTERN, username_input):
        LOGGER.info("custom_purchase: username invalid by regex")
        await update.message.reply_text(_("custom_purchase.username_invalid"))
        return ASK_USERNAME

    username_to_check = normalize_username(username_input)
    LOGGER.info(f"custom_purchase: normalized username = {username_to_check!r}")

    plan_panel_id = context.user_data.get("custom_plan", {}).get("panel_id")
    LOGGER.info(f"custom_purchase: plan_panel_id = {plan_panel_id}")

    existing_user = None
    if plan_panel_id:
        panel = await crud_panel.get_panel_by_id(plan_panel_id)
        api = await panel_utils._get_api_for_panel(panel) if panel else None
        LOGGER.info(f"custom_purchase: api resolved = {bool(api)}")
        if api:
            try:
                existing_user = await api.get_user_data(username_to_check)
                LOGGER.info(f"custom_purchase: existing_user response = {existing_user}")
            except Exception as e:
                LOGGER.warning(f"custom_purchase: error checking existing user on panel {plan_panel_id}: {e}")
                existing_user = None
    else:
        LOGGER.info("custom_purchase: no panel_id, falling back to _get_user_from_all_panels")
        existing_user = await _get_user_from_all_panels(username_to_check)

    if isinstance(existing_user, dict) and "error" not in existing_user:
        LOGGER.info("custom_purchase: username already taken")
        await update.message.reply_text(_("custom_purchase.username_taken"))
        return ASK_USERNAME

    LOGGER.info("custom_purchase: username free, asking for volume")
    context.user_data.setdefault('custom_plan', {})['username'] = username_to_check

    user_message = _("custom_purchase.step2_ask_volume",
                     username=f"`{username_to_check}`",
                     min_volume=MIN_VOLUME_GB,
                     max_volume=MAX_VOLUME_GB)
    await update.message.reply_text(user_message, parse_mode=ParseMode.MARKDOWN)
    return ASK_VOLUME


async def get_volume_and_ask_for_duration(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    volume_text = update.message.text.strip()
    try:
        volume = int(volume_text)
        if not (MIN_VOLUME_GB <= volume <= MAX_VOLUME_GB): raise ValueError 
    except (ValueError, TypeError):
        await update.message.reply_text(
            f"❌ حجم نامعتبر! لطفاً عددی بین {MIN_VOLUME_GB} تا {MAX_VOLUME_GB} وارد کنید."
        )
        return ASK_VOLUME
    
    context.user_data['custom_plan']['volume'] = volume
    
    text = f"⏳ *مدت سرویس را وارد کنید:*\n\n"
    text += f"▪️ حداقل: {MIN_DURATION_DAYS} روز\n"
    text += f"▪️ حداکثر: {MAX_DURATION_DAYS} روز\n\n"
    text += "فقط عدد وارد کنید (مثال: 30)"
    
    await update.message.reply_text(text, parse_mode=ParseMode.MARKDOWN)
    return ASK_DURATION


async def get_duration_and_confirm(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """دریافت مدت و رفتن به نام کاربری"""
    duration_text = update.message.text.strip()
    try:
        duration = int(duration_text)
        if not (MIN_DURATION_DAYS <= duration <= MAX_DURATION_DAYS): raise ValueError
    except (ValueError, TypeError):
        await update.message.reply_text(
            f"❌ مدت نامعتبر! لطفاً عددی بین {MIN_DURATION_DAYS} تا {MAX_DURATION_DAYS} وارد کنید."
        )
        return ASK_DURATION

    context.user_data['custom_plan']['duration'] = duration
    
    # حالا بپرس نام کاربری
    text = "👤 *نام کاربری را وارد کنید:*\n\n"
    text += "▪️ بین 5 تا 20 کاراکتر\n"
    text += "▪️ فقط حروف انگلیسی، اعداد و \\_\n"
    text += "▪️ بدون فاصله\n\n"
    text += "مثال: `ali1234`"
    
    await update.message.reply_text(text, parse_mode=ParseMode.MARKDOWN)
    return ASK_USERNAME

async def get_username_and_confirm(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """دریافت نام کاربری و نمایش فاکتور"""
    from database.crud import user_note as crud_user_note
    from database.crud import pending_invoice as crud_invoice
    from shared.financial_utils import calculate_payment_details
    
    username_input = update.message.text.strip()
    
    # اعتبارسنجی نام کاربری
    if not re.match(USERNAME_PATTERN, username_input):
        await update.message.reply_text(
            "❌ نام کاربری نامعتبر!\n\n"
            "▪️ بین 5 تا 20 کاراکتر\n"
            "▪️ فقط حروف انگلیسی، اعداد و آندرلاین"
        )
        return ASK_USERNAME
    
    username = normalize_username(username_input)
    
    # چک وجود نام کاربری
    panel_id = context.user_data['custom_plan'].get('panel_id')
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

    context.user_data['custom_plan']['username'] = username
    plan = context.user_data['custom_plan']
    user_id = update.effective_user.id

    # محاسبه قیمت
    financial_settings = await crud_financial.load_financial_settings()
    tiers = await crud_volumetric.get_all_pricing_tiers()
    duration_tiers = await crud_duration.get_all_duration_tiers()
    
    base_price = financial_settings.base_daily_price
    volume = plan['volume']
    duration = plan['duration']
    
    # محاسبه قیمت حجم
    price_per_gb = base_price
    for tier in sorted(tiers, key=lambda t: t.volume_limit_gb):
        if volume <= tier.volume_limit_gb:
            price_per_gb = tier.price_per_gb
            break
    
    # محاسبه قیمت مدت
    price_per_day = base_price
    for tier in sorted(duration_tiers, key=lambda t: t.day_limit):
        if duration <= tier.day_limit:
            price_per_day = tier.price_per_day
            break
    
    total_price = int(price_per_gb * volume) + int(price_per_day * duration)
    
    plan['price'] = total_price
    plan['panel_name'] = panel.name if panel else "نامشخص"
    
    # محاسبه پرداخت
    payment_info = await calculate_payment_details(user_id, total_price)
    context.user_data['custom_plan']['payment_info'] = payment_info

    # ایجاد فاکتور
    plan_details = {
        'username': username,
        'volume': volume,
        'duration': duration,
        'price': total_price,
        'original_price': total_price,
        'invoice_type': 'NEW_USER_CUSTOM',
        'panel_id': panel_id,
    }

    invoice_obj = await crud_invoice.create_pending_invoice({
        'user_id': user_id,
        'plan_details': plan_details,
        'price': total_price,
        'from_wallet_amount': payment_info["paid_from_wallet"]
    })

    if not invoice_obj:
        await update.message.reply_text("❌ خطا در ایجاد فاکتور. لطفاً دوباره تلاش کنید.")
        return ConversationHandler.END

    context.user_data['invoice_id'] = invoice_obj.invoice_id
    context.user_data['pending_plan_details'] = plan_details

    # ساخت فاکتور
    await _send_combined_invoice(update, context, user_id, plan_details, invoice_obj.invoice_id, payment_info)

    return CONFIRM_PLAN

async def ask_discount_code(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Ask user to enter discount code."""
    query = update.callback_query
    await query.answer()
    
    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton(_("buttons.cancel"), callback_data="cancel_discount_input")]
    ])
    
    await query.edit_message_text(
        _("custom_purchase.ask_discount_code"), 
        reply_markup=keyboard,
        parse_mode=ParseMode.MARKDOWN
    )
    return ASK_DISCOUNT


async def apply_discount_code(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    from shared.financial_utils import calculate_payment_details
    from database.crud import pending_invoice as crud_invoice
    
    code = update.message.text.strip().upper()
    user_id = update.effective_user.id
    
    plan_details = context.user_data.get('pending_plan_details', {})
    original_price = plan_details.get('original_price', plan_details.get('price', 0))
    invoice_id = context.user_data.get('invoice_id')

    is_valid, discount, error_msg = await crud_discount.validate_discount_code(code, user_id)

    if not is_valid:
        await update.message.reply_text(_("custom_purchase.discount_invalid"), parse_mode=ParseMode.MARKDOWN)
        
        # Recalculate payment_info and show invoice again
        payment_info = await calculate_payment_details(user_id, original_price)
        
        # Send as new message (can't edit from text message)
        class MockUpdate:
            message = update.message
        
        await _send_combined_invoice(MockUpdate(), context, user_id, plan_details, invoice_id, payment_info)
        return CONFIRM_PLAN

    final_price = await crud_discount.calculate_discount(original_price, discount)
    discount_amount = original_price - final_price

    # Update plan_details
    plan_details['price'] = final_price
    plan_details['discount_code'] = code
    plan_details['discount_amount'] = discount_amount
    context.user_data['pending_plan_details'] = plan_details
    
    # Also update custom_plan
    context.user_data['custom_plan']['price'] = final_price
    context.user_data['custom_plan']['discount_code'] = code
    await crud_user.increment_discount_codes_used(user_id)  # ✅ NEW
    
    context.user_data['custom_plan']['discount_amount'] = discount_amount

    # ✅ Update invoice in DB with new price
    if invoice_id:
        await crud_invoice.update_invoice_price(invoice_id, final_price, plan_details)

    # Recalculate payment_info with new price
    payment_info = await calculate_payment_details(user_id, final_price)

    await update.message.reply_text(_("custom_purchase.discount_applied"), parse_mode=ParseMode.MARKDOWN)
    
    # Send updated invoice
    class MockUpdate:
        message = update.message
    
    await _send_combined_invoice(MockUpdate(), context, user_id, plan_details, invoice_id, payment_info)
    
    return CONFIRM_PLAN

async def cancel_discount_input(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Cancel discount input and show invoice again."""
    query = update.callback_query
    await query.answer()

    user_id = update.effective_user.id
    plan_details = context.user_data.get('pending_plan_details', {})
    invoice_id = context.user_data.get('invoice_id')

    if not plan_details or not invoice_id:
        await query.edit_message_text(_("errors.plan_info_not_found"))
        return ConversationHandler.END

    from shared.financial_utils import calculate_payment_details
    payment_info = await calculate_payment_details(user_id, plan_details['price'])

    # Show invoice again
    await _send_combined_invoice(update, context, user_id, plan_details, invoice_id, payment_info, message_to_edit=query.message)

    return CONFIRM_PLAN
async def _show_preview_again(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    plan = context.user_data.get('custom_plan', {})
    original_price = plan.get('original_price', plan.get('price', 0))

    text = _("custom_purchase.invoice_preview",
             username=plan['username'],
             volume=plan['volume'],
             duration=plan['duration'],
             price=original_price)

    keyboard = [
        [InlineKeyboardButton(_("buttons.apply_discount_code"), callback_data="apply_discount")],
        [InlineKeyboardButton(_("buttons.confirm_and_get_invoice"), callback_data="confirm_custom_plan"), CANCEL_BUTTON]
    ]
    await update.message.reply_text(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.MARKDOWN)
    return CONFIRM_PLAN

async def generate_invoice(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Handles 'send receipt' button - invoice already created, just ask for photo."""
    query = update.callback_query
    await query.answer()
    
    invoice_id = context.user_data.get('invoice_id')
    
    if not invoice_id:
        await query.edit_message_text(_("errors.plan_info_not_found"))
        return ConversationHandler.END
    
    LOGGER.info(f"User {query.from_user.id} clicked send receipt for invoice #{invoice_id}")
    
    # Ask for photo directly
    text_prompt = _("customer.receipt.photo_prompt_with_invoice", invoice_id=invoice_id)
    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton(_("keyboards.buttons.cancel_operation"), callback_data=CANCEL_CALLBACK_DATA)]
    ])
    
    await query.edit_message_text(text_prompt, reply_markup=keyboard, parse_mode=ParseMode.MARKDOWN)
    
    context.user_data.pop('upgrade_username', None)
    
    return GET_RECEIPT



async def cancel_custom_purchase(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer()
    await query.edit_message_text(_("custom_purchase.plan_cancelled"), reply_markup=None)
    context.user_data.clear()

    class DummyUpdate:
        def __init__(self, original_update):
            self.message = original_update.effective_message
            self.effective_chat = original_update.effective_chat
            self.callback_query = None
            
    await panel.show_customer_panel(DummyUpdate(update), context)
    return ConversationHandler.END


async def end_conv_and_reroute(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    text = update.message.text
    LOGGER.info(f"--- Main menu fallback triggered by '{text}'. Ending conversation. ---")
    
    shop_button = _("keyboards.customer_main_menu.shop")
    service_button = _("keyboards.customer_main_menu.my_services")
    guide_button = _("keyboards.customer_main_menu.connection_guide")

    if shop_button in text:
        await panel.show_customer_panel(update, context)
    elif service_button in text:
        await service.handle_my_service(update, context)
    elif guide_button in text:
        await guide.handle_customer_guide(update, context)
    
    return ConversationHandler.END


MAIN_MENU_REGEX = f'^({_("keyboards.customer_main_menu.shop")}|{_("keyboards.customer_main_menu.my_services")}|{_("keyboards.customer_main_menu.connection_guide")}|{_("keyboards.general.back_to_main_menu")})$'
IGNORE_MAIN_MENU_FILTER = filters.TEXT & ~filters.COMMAND & ~filters.Regex(MAIN_MENU_REGEX)

custom_purchase_conv = ConversationHandler(
    entry_points=[MessageHandler(filters.Regex(f'^{_("keyboards.customer_shop.custom_volume_plan")}$'), start_custom_purchase)],
    states={
        SELECT_PANEL: [CallbackQueryHandler(select_panel_and_ask_username, pattern=r'^cp_select_panel_\d+$')],
        ASK_VOLUME: [MessageHandler(IGNORE_MAIN_MENU_FILTER, get_volume_and_ask_for_duration)],
        ASK_DURATION: [MessageHandler(IGNORE_MAIN_MENU_FILTER, get_duration_and_confirm)],
        ASK_USERNAME: [MessageHandler(IGNORE_MAIN_MENU_FILTER, get_username_and_confirm)],
        CONFIRM_PLAN: [
            CallbackQueryHandler(generate_invoice, pattern='^confirm_custom_plan$'),
            CallbackQueryHandler(ask_discount_code, pattern='^apply_discount$'),
        ],
        ASK_DISCOUNT: [MessageHandler(IGNORE_MAIN_MENU_FILTER, apply_discount_code)],
    },
    fallbacks=[
        CallbackQueryHandler(cancel_custom_purchase, pattern=f'^{CANCEL_CALLBACK_DATA}$'),
        MessageHandler(filters.Regex(MAIN_MENU_REGEX), end_conv_and_reroute),
    ],
    conversation_timeout=600,
)

async def _send_combined_invoice(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    user_id: int,
    plan_details: dict,
    invoice_id: int,
    payment_info: dict,
    message_to_edit=None
):
    """Send combined invoice with card info and discount option."""
    from shared.invoice_utils import build_invoice_text, build_invoice_keyboard
    
    price = plan_details['price']
    original_price = plan_details.get('original_price', price)
    discount_code = plan_details.get('discount_code')
    discount_amount = plan_details.get('discount_amount', 0)
    
    # ساخت متن فاکتور
    text = await build_invoice_text(
        invoice_id=str(invoice_id),
        username=plan_details.get('username'),
        panel_name=plan_details.get('panel_name'),
        volume_gb=plan_details.get('volume'),
        duration_days=plan_details.get('duration'),
        price=price,
        original_price=original_price,
        paid_from_wallet=payment_info.get('paid_from_wallet', 0),
        payable_amount=payment_info.get('payable_amount', 0),
        discount_code=discount_code,
        discount_amount=discount_amount
    )
    
    # ساخت کیبورد
    keyboard = await build_invoice_keyboard(
        invoice_id=str(invoice_id),
        price=price,
        has_sufficient_funds=payment_info.get('has_sufficient_funds', False),
        has_discount=discount_code is not None,
        discount_callback="apply_discount",
        receipt_callback="send_receipt_now",
        cancel_callback=CANCEL_CALLBACK_DATA
    )
    
    # Send or edit message
    if message_to_edit:
        await message_to_edit.edit_text(text, reply_markup=keyboard, parse_mode=ParseMode.MARKDOWN)
    else:
        await update.message.reply_text(text, reply_markup=keyboard, parse_mode=ParseMode.MARKDOWN)

async def handle_receipt_in_custom(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Handles receipt photo within custom purchase flow."""
    from modules.customer.actions.receipt import handle_receipt_photo
    await handle_receipt_photo(update, context)
    return ConversationHandler.END


async def warn_photo_required(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Warns user to send photo, not text."""
    await update.message.reply_text(_("customer.receipt.invalid_input_warning"))
    return GET_RECEIPT