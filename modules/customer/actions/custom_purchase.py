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

# ✨ NEW IMPORTS FOR MULTI-PANEL ARCHITECTURE
from typing import Optional, Dict, Any
from core.panel_api.marzban import MarzbanPanel
from database.crud import panel_credential as crud_panel
# ---
LOGGER = logging.getLogger(__name__)

SELECT_PANEL, ASK_USERNAME, ASK_VOLUME, ASK_DURATION, CONFIRM_PLAN, ASK_DISCOUNT, GET_RECEIPT = range(7)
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
    
    keyboard = await _build_panel_selection_keyboard()
    if not keyboard:
        await target_message.reply_text(_("panel_manager.add.no_panels_configured"), reply_markup=await get_customer_shop_keyboard())
        return ConversationHandler.END

    text = _("custom_purchase.step0_ask_panel")
    
    chat_id = update.effective_chat.id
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
    """Stores the selected panel and asks for the username with a formatted message."""
    query = update.callback_query
    await query.answer()
    
    panel_id = int(query.data.split('_')[-1])
    panel = await crud_panel.get_panel_by_id(panel_id)
    if not panel:
        await query.edit_message_text(_("panel_manager.add.panel_not_found"))
        return ConversationHandler.END

    context.user_data.setdefault('custom_plan', {})['panel_id'] = panel_id
    
    # ✅ چک کردن آیا این ارتقا است
    upgrade_username = context.user_data.get('upgrade_username')
    
    if upgrade_username:
        # ارتقا - مستقیم برو به حجم
        context.user_data['custom_plan']['username'] = upgrade_username
        
        text = _("custom_purchase.upgrade_ask_volume", 
                 username=f"`{upgrade_username}`",
                 min_volume=MIN_VOLUME_GB,
                 max_volume=MAX_VOLUME_GB)
        
        keyboard = InlineKeyboardMarkup([[CANCEL_BUTTON]])
        await query.edit_message_text(text, reply_markup=keyboard, parse_mode=ParseMode.MARKDOWN)
        return ASK_VOLUME
    
    # خرید جدید - بپرس username
    text = (
        f"✨ <b>{_('custom_purchase.title')}</b>\n\n"
        f"{_('custom_purchase.step1_ask_username_v2')}\n\n"
        f"⚠️ <b>{_('custom_purchase.username_rules_title')}</b>\n"
        f"▪️ {_('custom_purchase.username_rule_length', min=5, max=20)}\n"
        f"▪️ {_('custom_purchase.username_rule_chars')}\n"
        f"▪️ {_('custom_purchase.username_rule_no_space')}\n\n"
        f"{_('custom_purchase.cancel_instruction')}"
    )
    
    keyboard = InlineKeyboardMarkup([[CANCEL_BUTTON]])
    await query.edit_message_text(text, reply_markup=keyboard, parse_mode=ParseMode.HTML)
    
    return ASK_USERNAME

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
        await update.message.reply_text(_("custom_purchase.volume_invalid", min_volume=MIN_VOLUME_GB, max_volume=MAX_VOLUME_GB), parse_mode=ParseMode.MARKDOWN)
        return ASK_VOLUME
    context.user_data['custom_plan']['volume'] = volume
    plan_data = context.user_data['custom_plan']
    text = _("custom_purchase.step3_ask_duration", username=f"`{plan_data['username']}`", volume=f"`{plan_data['volume']}`", min_duration=MIN_DURATION_DAYS, max_duration=MAX_DURATION_DAYS)
    await update.message.reply_text(text, parse_mode=ParseMode.MARKDOWN)
    return ASK_DURATION


async def get_duration_and_confirm(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    from database.crud import user_note as crud_user_note
    from database.crud import pending_invoice as crud_invoice
    from shared.financial_utils import calculate_payment_details
    
    duration_text = update.message.text.strip()
    try:
        duration = int(duration_text)
        if not (MIN_DURATION_DAYS <= duration <= MAX_DURATION_DAYS): raise ValueError
    except (ValueError, TypeError):
        await update.message.reply_text(
            _("custom_purchase.duration_invalid", min_duration=MIN_DURATION_DAYS, max_duration=MAX_DURATION_DAYS), 
            parse_mode=ParseMode.MARKDOWN
        )
        return ASK_DURATION
    
    context.user_data['custom_plan']['duration'] = duration
    plan = context.user_data['custom_plan']
    user_id = update.effective_user.id
    
    # Load settings and tiers
    financial_settings = await crud_financial.load_financial_settings()
    volume_tiers = await crud_volumetric.get_all_pricing_tiers()
    duration_tiers = await crud_duration.get_all_duration_tiers()
    
    # Calculate VOLUME price (tiered)
    data_fee = 0
    remaining_volume = plan['volume']
    last_tier_limit = 0
    for tier in volume_tiers:
        tier_limit, tier_price = tier.volume_limit_gb, tier.price_per_gb
        volume_in_this_tier = max(0, min(remaining_volume, tier_limit - last_tier_limit))
        data_fee += volume_in_this_tier * tier_price
        remaining_volume -= volume_in_this_tier
        last_tier_limit = tier_limit
        if remaining_volume <= 0: break
    if remaining_volume > 0 and volume_tiers:
        data_fee += remaining_volume * volume_tiers[-1].price_per_gb
    
    # Calculate DURATION price (tiered) with multiplier
    DURATION_MULTIPLIER = 1.5  # ضریب قیمت زمانی
    
    if duration_tiers:
        base_fee = crud_duration.calculate_duration_price(duration, duration_tiers)
        base_fee = int(base_fee * DURATION_MULTIPLIER)
    else:
        base_daily_price = financial_settings.base_daily_price or 1000
        base_fee = int(duration * base_daily_price * DURATION_MULTIPLIER)
    
    # Final price
    raw_price = base_fee + data_fee
    # AUTO DISCOUNT FOR HIGH VOLUME
    AUTO_DISCOUNT_VOLUME_GB = 100
    AUTO_DISCOUNT_AMOUNT = 20000  # تومان

    if plan['volume'] >= AUTO_DISCOUNT_VOLUME_GB:
        raw_price -= AUTO_DISCOUNT_AMOUNT

    total_price = round(raw_price / 5000) * 5000
    
    context.user_data['custom_plan']['price'] = total_price
    context.user_data['custom_plan']['original_price'] = total_price
    context.user_data['custom_plan']['discount_code'] = None
    context.user_data['custom_plan']['discount_amount'] = 0

    # Save user_note
    await crud_user_note.create_or_update_user_note(
        marzban_username=plan['username'],
        duration=plan['duration'],
        data_limit_gb=plan['volume'],
        price=total_price
    )

    # Prepare plan_details
    upgrade_username = context.user_data.get('upgrade_username')
    plan_details = {
        'username': upgrade_username if upgrade_username else plan['username'],
        'volume': plan['volume'],
        'duration': plan['duration'],
        'price': total_price,
        'original_price': total_price,
        'invoice_type': 'NEW_USER_CUSTOM',
        'panel_id': plan.get('panel_id'),
        'is_upgrade': True if upgrade_username else False
    }
    
    # ✅ CREATE INVOICE NOW (before showing the message)
    payment_info = await calculate_payment_details(user_id, total_price)
    
    invoice_obj = await crud_invoice.create_pending_invoice({
        'user_id': user_id,
        'plan_details': plan_details,
        'price': total_price,
        'from_wallet_amount': payment_info["paid_from_wallet"]
    })
    
    if not invoice_obj:
        await update.message.reply_text(_("customer_service.system_error_retry"))
        return ConversationHandler.END
    
    LOGGER.info(f"Invoice #{invoice_obj.invoice_id} created for user {user_id}.")
    
    # Store for later use
    context.user_data['invoice_id'] = invoice_obj.invoice_id
    context.user_data['pending_plan_details'] = plan_details

    # Show combined invoice WITH correct invoice_id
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
        ASK_USERNAME: [MessageHandler(IGNORE_MAIN_MENU_FILTER, get_username_and_ask_volume)],
        ASK_VOLUME: [MessageHandler(IGNORE_MAIN_MENU_FILTER, get_volume_and_ask_for_duration)],
        ASK_DURATION: [MessageHandler(IGNORE_MAIN_MENU_FILTER, get_duration_and_confirm)],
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
    from database.crud import financial_setting as crud_financial
    
    financial_settings = await crud_financial.load_financial_settings()
    price = plan_details['price']
    original_price = plan_details.get('original_price', price)
    discount_code = plan_details.get('discount_code')
    discount_amount = plan_details.get('discount_amount', 0)
    
    payable_amount = payment_info["payable_amount"]
    paid_from_wallet = payment_info["paid_from_wallet"]
    
    # Build invoice text
    text = f"🧾 {_('custom_purchase.combined_invoice_title')}\n"
    text += "➖➖➖➖➖➖➖➖➖➖\n"
    text += f"📄 {_('custom_purchase.invoice_number_label')} `{invoice_id}`\n\n"
    
    text += f"🔻 {_('custom_purchase.service_details_label')}\n"
    text += f"👤 {_('custom_purchase.username_label')} `{plan_details['username']}`\n"
    text += f"📦 {_('custom_purchase.volume_label')} *{plan_details['volume']} GB*\n"
    text += f"⏳ {_('custom_purchase.duration_label')} *{plan_details['duration']} {_('custom_purchase.days')}*\n\n"
    
    text += f"💳 {_('custom_purchase.payment_details_label')}\n"
    text += f"💰 {_('custom_purchase.total_price_label')} `{original_price:,.0f}` {_('custom_purchase.toman')}\n"
    
    if discount_code and discount_amount > 0:
        text += f"🏷️ {_('custom_purchase.discount_label')} ({discount_code}): `-{discount_amount:,.0f}` {_('custom_purchase.toman')}\n"
    
    if paid_from_wallet > 0:
        text += f"💸 {_('custom_purchase.wallet_deduction_label')} `-{paid_from_wallet:,.0f}` {_('custom_purchase.toman')}\n"
    
    text += "➖➖➖➖➖➖➖➖➖➖\n"
    text += f"✅ {_('custom_purchase.payable_amount_label')} *{payable_amount:,.0f} {_('custom_purchase.toman')}*\n\n"
    
    if payable_amount > 0 and financial_settings.card_number:
        text += f"👇 {_('custom_purchase.card_info_label')}\n"
        text += f"▪️ {_('custom_purchase.card_number_label')} `{financial_settings.card_number}`\n"
        text += f"▪️ {_('custom_purchase.card_holder_label')} *{financial_settings.card_holder}*\n\n"
        text += f"{_('custom_purchase.send_receipt_prompt')}"
    
    # Build keyboard
    keyboard_rows = []
    
    # Discount button (only if enabled)
    bot_settings = await crud_bot_setting.load_bot_settings()
    is_discount_enabled = bot_settings.get('is_discount_enabled', True)
    if is_discount_enabled and not discount_code:
        keyboard_rows.append([
            InlineKeyboardButton(_("buttons.apply_discount_code"), callback_data="apply_discount")
        ])
    
    # ✅ FIX: Correct callback for wallet payment
    if payment_info["has_sufficient_funds"]:
        keyboard_rows.append([
            InlineKeyboardButton(
                _("buttons.pay_with_wallet_full", price=f"{int(price):,}"), 
                callback_data=f"wallet_pay_{invoice_id}"  # ✅ CORRECT CALLBACK
            )
        ])
    else:
        keyboard_rows.append([
            InlineKeyboardButton(_("buttons.send_receipt"), callback_data="send_receipt_now")
        ])
    
    keyboard_rows.append([CANCEL_BUTTON])
    keyboard = InlineKeyboardMarkup(keyboard_rows)
    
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