# --- START OF FILE modules/payment/actions/renewal.py ---
import logging
from telegram import Update, InlineKeyboardMarkup, InlineKeyboardButton
from telegram.ext import ContextTypes
from telegram.constants import ParseMode
from telegram.error import TelegramError

from database.crud import (
    financial_setting as crud_financial,
    user_note as crud_user_note,
    marzban_link as crud_marzban_link,
    pending_invoice as crud_invoice,
    discount_code as crud_discount,
    bot_setting as crud_bot_setting
)
from shared.translator import _
from shared.callback_types import SendReceipt, StartManualInvoice
from shared.financial_utils import calculate_payment_details

LOGGER = logging.getLogger(__name__)


async def send_renewal_invoice_to_user(context: ContextTypes.DEFAULT_TYPE, user_telegram_id: int, username: str, renewal_days: int, price: int, data_limit_gb: int):
    try:
        financials = await crud_financial.load_financial_settings()
        if not financials or not financials.card_holder or not financials.card_number:
            LOGGER.error(f"Cannot send renewal invoice to {username}: Financial settings not configured.")
            return

        # 1. اول محاسبه را انجام می‌دهیم
        payment_info = await calculate_payment_details(user_telegram_id, price)
        payable_amount = payment_info["payable_amount"]
        paid_from_wallet = payment_info["paid_from_wallet"]
        has_sufficient_funds = payment_info["has_sufficient_funds"]

        # 2. جزئیات پلن را آماده می‌کنیم
        plan_details = {
            'invoice_type': 'RENEWAL',
            'username': username,
            'duration': renewal_days,
            'volume': data_limit_gb,
            'price': price
        }
        
        # 3. فاکتور را می‌سازیم و مقدار کسر از کیف پول را هم ذخیره می‌کنیم
        invoice_obj = await crud_invoice.create_pending_invoice({
            'user_id': user_telegram_id,
            'plan_details': plan_details,
            'price': price,
            'from_wallet_amount': paid_from_wallet  # <-- این مقدار بسیار مهم است
        })

        if not invoice_obj:
            LOGGER.error(f"Failed to create renewal invoice for {username}.")
            return

        invoice_id = invoice_obj.invoice_id
        payment_info = await calculate_payment_details(user_telegram_id, price)
        payable_amount = payment_info["payable_amount"]
        paid_from_wallet = payment_info["paid_from_wallet"]
        has_sufficient_funds = payment_info["has_sufficient_funds"]

        # Build beautiful invoice text
        text = f"🧾 {_('renewal.combined_invoice_title')}\n"
        text += "➖➖➖➖➖➖➖➖➖➖\n"
        text += f"📄 {_('renewal.invoice_number_label')} `{invoice_id}`\n\n"

        text += f"🔻 {_('renewal.service_details_label')}\n"
        text += f"👤 {_('renewal.username_label')} `{username}`\n"
        text += f"📦 {_('renewal.volume_label')} *{data_limit_gb} GB*\n"
        text += f"⏳ {_('renewal.duration_label')} *{renewal_days} {_('renewal.days')}*\n\n"

        text += f"💳 {_('renewal.payment_details_label')}\n"
        text += f"💰 {_('renewal.total_price_label')} `{price:,.0f}` {_('renewal.toman')}\n"

        if paid_from_wallet > 0:
            text += f"💸 {_('renewal.wallet_deduction_label')} `-{paid_from_wallet:,.0f}` {_('renewal.toman')}\n"

        text += "➖➖➖➖➖➖➖➖➖➖\n"
        text += f"✅ {_('renewal.payable_amount_label')} *{payable_amount:,.0f} {_('renewal.toman')}*\n\n"

        if payable_amount > 0 and financials.card_number:
            text += f"👇 {_('renewal.card_info_label')}\n"
            text += f"▪️ {_('renewal.card_number_label')} `{financials.card_number}`\n"
            text += f"▪️ {_('renewal.card_holder_label')} *{financials.card_holder}*\n\n"
            text += f"{_('renewal.send_receipt_prompt')}"

        # Build keyboard
        keyboard_rows = []

        # Discount button (only if enabled)
        bot_settings = await crud_bot_setting.load_bot_settings()
        is_discount_enabled = bot_settings.get('is_discount_enabled', True)
        if is_discount_enabled:
            keyboard_rows.append([
                InlineKeyboardButton(_("buttons.apply_discount_code"), callback_data=f"renewal_apply_discount_{invoice_id}")
            ])

        if has_sufficient_funds:
            wallet_button_text = _("buttons.pay_with_wallet_full", price=f"{int(price):,}")
            keyboard_rows.append([
                InlineKeyboardButton(wallet_button_text, callback_data=f"wallet_pay_{invoice_id}")
            ])
        elif payable_amount > 0:
            send_receipt_callback = SendReceipt(invoice_id=invoice_id).to_string()
            keyboard_rows.append([
                InlineKeyboardButton(_("buttons.send_receipt"), callback_data=send_receipt_callback)
            ])

        keyboard_rows.append([
            InlineKeyboardButton(_("buttons.back_to_menu"), callback_data="payment_back_to_menu")
        ])
        keyboard = InlineKeyboardMarkup(keyboard_rows)

        await context.bot.send_message(chat_id=user_telegram_id, text=text, parse_mode=ParseMode.MARKDOWN, reply_markup=keyboard)
        LOGGER.info(f"Renewal invoice #{invoice_id} sent to user {username} ({user_telegram_id}). Payable: {payable_amount}, From Wallet: {paid_from_wallet}")

    except TelegramError as e:
        if "bot was blocked" in str(e).lower():
            LOGGER.warning(f"Could not send renewal invoice to {user_telegram_id}: User blocked the bot.")
        else:
            LOGGER.error(f"Telegram error sending renewal invoice to {user_telegram_id}: {e}", exc_info=True)
    except Exception as e:
        LOGGER.error(f"Unexpected error in send_renewal_invoice_to_user for {username}: {e}", exc_info=True)


async def send_manual_invoice(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    username = query.data.split('_', 2)[-1]
    admin_chat_id = update.effective_chat.id

    try:
        customer_id = await crud_marzban_link.get_telegram_id_by_marzban_username(username)
        if not customer_id:
            await context.bot.send_message(admin_chat_id, _("financials_payment.error_customer_telegram_not_found", username=f"`{username}`"), parse_mode=ParseMode.MARKDOWN)
            return
            
        note_data = await crud_user_note.get_user_note(username)
        price = note_data.subscription_price if note_data else None
        duration = note_data.subscription_duration if note_data else None
        
        if price is None or duration is None:
            callback_obj = StartManualInvoice(customer_id=customer_id, username=username)
            admin_keyboard = InlineKeyboardMarkup([[InlineKeyboardButton(
                _("financials_payment.button_create_send_invoice"), 
                callback_data=callback_obj.to_string()
            )]])
            await context.bot.send_message(
                admin_chat_id, 
                _("financials_payment.note_not_set_prompt_manual_invoice", username=f"`{username}`"), 
                reply_markup=admin_keyboard, 
                parse_mode=ParseMode.MARKDOWN
            )
            return

        data_limit_gb = note_data.subscription_data_limit_gb if note_data and note_data.subscription_data_limit_gb is not None else 0
        await send_renewal_invoice_to_user(
            context,
            user_telegram_id=customer_id,
            username=username,
            renewal_days=duration,
            price=price,
            data_limit_gb=data_limit_gb
        )
        await context.bot.send_message(admin_chat_id, _("financials_payment.invoice_sent_to_user_success_no_id"))

    except Exception as e:
        LOGGER.error(f"Failed to send manual invoice for user {username}: {e}", exc_info=True)
        await context.bot.send_message(admin_chat_id, _("financials_payment.unknown_error"), parse_mode=ParseMode.MARKDOWN)

async def ask_renewal_discount_code(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Ask user to enter discount code for renewal."""
    query = update.callback_query
    await query.answer()
    
    invoice_id = int(query.data.split('_')[-1])
    context.user_data['renewal_discount_invoice_id'] = invoice_id
    
    text = f"🏷️ {_('renewal.ask_discount_code')}"
    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton(_("buttons.cancel"), callback_data=f"renewal_cancel_discount_{invoice_id}")]
    ])
    
    await query.edit_message_text(text, reply_markup=keyboard, parse_mode=ParseMode.MARKDOWN)


async def cancel_renewal_discount(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Cancel discount input and go back."""
    query = update.callback_query
    await query.answer()
    context.user_data.pop('renewal_discount_invoice_id', None)
    await query.edit_message_text(_("renewal.discount_cancelled"))

async def apply_renewal_discount_code(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Process the discount code entered by user for renewal."""
    from database.crud import discount_code as crud_discount
    
    invoice_id = context.user_data.get('renewal_discount_invoice_id')
    if not invoice_id:
        return  # Not in discount flow, ignore
    
    code = update.message.text.strip().upper()
    user_id = update.effective_user.id
    
    # Get invoice
    invoice = await crud_invoice.get_pending_invoice_by_id(invoice_id)
    if not invoice:
        await update.message.reply_text(_("errors.invoice_not_found"))
        context.user_data.pop('renewal_discount_invoice_id', None)
        return
    
    original_price = invoice.price
    plan_details = invoice.plan_details
    
    # Validate discount code
    is_valid, discount, error_msg = await crud_discount.validate_discount_code(code, user_id)
    
    if not is_valid:
        await update.message.reply_text(_("custom_purchase.discount_invalid"), parse_mode=ParseMode.MARKDOWN)
        context.user_data.pop('renewal_discount_invoice_id', None)
        return
    
    # Calculate new price
    final_price = await crud_discount.calculate_discount(original_price, discount)
    discount_amount = original_price - final_price
    
    # Update invoice in DB
    await crud_invoice.update_invoice_price(invoice_id, final_price)
    
    # ✅ NEW: Track discount usage
    from database.crud import user as crud_user
    await crud_user.increment_discount_codes_used(user_id)
    
    # Recalculate payment details
    payment_info = await calculate_payment_details(user_id, final_price)
    payable_amount = payment_info["payable_amount"]
    paid_from_wallet = payment_info["paid_from_wallet"]
    has_sufficient_funds = payment_info["has_sufficient_funds"]
    
    # Get financial settings
    financials = await crud_financial.load_financial_settings()
    
    # Get plan details
    username = plan_details.get('username', 'N/A')
    duration = plan_details.get('duration', 'N/A')
    volume = plan_details.get('volume', 0)
    
    # Build updated invoice text
    text = f"🧾 {_('renewal.combined_invoice_title')}\n"
    text += "➖➖➖➖➖➖➖➖➖➖\n"
    text += f"📄 {_('renewal.invoice_number_label')} `{invoice_id}`\n\n"

    text += f"🔻 {_('renewal.service_details_label')}\n"
    text += f"👤 {_('renewal.username_label')} `{username}`\n"
    text += f"📦 {_('renewal.volume_label')} *{volume} GB*\n"
    text += f"⏳ {_('renewal.duration_label')} *{duration} {_('renewal.days')}*\n\n"

    text += f"💳 {_('renewal.payment_details_label')}\n"
    text += f"💰 {_('renewal.total_price_label')} `{original_price:,.0f}` {_('renewal.toman')}\n"
    text += f"🏷️ {_('renewal.discount_label')} ({code}): `-{discount_amount:,.0f}` {_('renewal.toman')}\n"

    if paid_from_wallet > 0:
        text += f"💸 {_('renewal.wallet_deduction_label')} `-{paid_from_wallet:,.0f}` {_('renewal.toman')}\n"

    text += "➖➖➖➖➖➖➖➖➖➖\n"
    text += f"✅ {_('renewal.payable_amount_label')} *{payable_amount:,.0f} {_('renewal.toman')}*\n\n"

    if payable_amount > 0 and financials and financials.card_number:
        text += f"👇 {_('renewal.card_info_label')}\n"
        text += f"▪️ {_('renewal.card_number_label')} `{financials.card_number}`\n"
        text += f"▪️ {_('renewal.card_holder_label')} *{financials.card_holder}*\n\n"
        text += f"{_('renewal.send_receipt_prompt')}"

    # Build keyboard
    keyboard_rows = []

    if has_sufficient_funds:
        wallet_button_text = _("buttons.pay_with_wallet_full", price=f"{int(final_price):,}")
        keyboard_rows.append([
            InlineKeyboardButton(wallet_button_text, callback_data=f"wallet_pay_{invoice_id}")
        ])
    elif payable_amount > 0:
        send_receipt_callback = SendReceipt(invoice_id=invoice_id).to_string()
        keyboard_rows.append([
            InlineKeyboardButton(_("buttons.send_receipt"), callback_data=send_receipt_callback)
        ])

    keyboard_rows.append([
        InlineKeyboardButton(_("buttons.back_to_menu"), callback_data="payment_back_to_menu")
    ])
    keyboard = InlineKeyboardMarkup(keyboard_rows)

    await update.message.reply_text(
        f"✅ {_('custom_purchase.discount_applied')}\n\n" + text,
        parse_mode=ParseMode.MARKDOWN,
        reply_markup=keyboard
    )
    
    # Clear state
    context.user_data.pop('renewal_discount_invoice_id', None)
    
    LOGGER.info(f"Discount {code} applied to renewal invoice #{invoice_id}. New price: {final_price}")
# --- END OF FILE modules/payment/actions/renewal.py ---
