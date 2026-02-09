# --- START OF FILE modules/payment/actions/creation.py ---
import logging
import html
from typing import Dict, Any, Optional
from telegram import Update, InlineKeyboardMarkup, InlineKeyboardButton
from telegram.ext import ContextTypes
from telegram.constants import ParseMode
from shared.invoice_utils import build_invoice_text, build_invoice_keyboard
from database.crud import pending_invoice as crud_invoice
from database.crud import financial_setting as crud_financial
from shared.translator import _
from shared.callback_types import SendReceipt
from shared.financial_utils import calculate_payment_details

LOGGER = logging.getLogger(__name__)


async def create_and_send_invoice(
    context: ContextTypes.DEFAULT_TYPE,
    user_id: int,
    plan_details: Dict[str, Any]
) -> Optional[Dict[str, Any]]:
    """
    Creates an invoice in the database, calculates payment details,
    and sends a beautifully formatted invoice message to the user.
    Returns the created invoice object on success, None on failure.
    """
    price = plan_details.get('price')
    if price is None:
        LOGGER.error(f"Invoice creation failed: price not set in plan_details")
        return None

    payment_info = await calculate_payment_details(user_id, price)
    payable_amount = payment_info["payable_amount"]
    paid_from_wallet = payment_info["paid_from_wallet"]
    has_sufficient_funds = payment_info["has_sufficient_funds"]

    invoice_obj = await crud_invoice.create_pending_invoice({
        'user_id': user_id,
        'plan_details': plan_details,
        'price': price,
        'from_wallet_amount': paid_from_wallet
    })

    if not invoice_obj:
        LOGGER.error(f"Failed to create pending invoice in DB for user {user_id}.")
        try:
            await context.bot.send_message(chat_id=user_id, text=_("financials_payment.error_processing_plan"))
        except Exception: pass
        return None

    financial_settings = await crud_financial.load_financial_settings()
    if not financial_settings or not financial_settings.card_holder or not financial_settings.card_number:
        LOGGER.warning("Financial settings (card holder/number) are not configured.")
        try:
            await context.bot.send_message(chat_id=user_id, text=_("financials_payment.invoice_generation_unavailable"))
        except Exception: pass
        return None

    # --- ساخت فاکتور با تابع مشترک ---
    invoice_type = plan_details.get("invoice_type", "LEGACY")
    is_unlimited = invoice_type == "NEW_USER_UNLIMITED"
    
    invoice_text = await build_invoice_text(
        invoice_id=str(invoice_obj.invoice_id),
        username=plan_details.get('username'),
        panel_name=plan_details.get('panel_name'),
        volume_gb=plan_details.get('volume'),
        duration_days=plan_details.get('duration') if invoice_type != "DATA_TOP_UP" else None,
        price=price,
        paid_from_wallet=paid_from_wallet,
        payable_amount=payable_amount,
        is_unlimited=is_unlimited
    )
    
    keyboard = await build_invoice_keyboard(
        invoice_id=str(invoice_obj.invoice_id),
        price=price,
        has_sufficient_funds=has_sufficient_funds,
        show_discount=False,
        receipt_callback=f"send_receipt:{invoice_obj.invoice_id}",
        cancel_callback="cancel_invoice"
    )
        
    # --- END: Building the new invoice text ---

    keyboard_rows = []
    
    if has_sufficient_funds:
        wallet_button_text = _("financials_payment.button_pay_with_wallet_full", price=f"{int(price):,}")
        keyboard_rows.append([
            InlineKeyboardButton(wallet_button_text, callback_data=f"wallet_pay_{invoice_obj.invoice_id}")
        ])
    elif payable_amount > 0:
        send_receipt_callback = SendReceipt(invoice_id=invoice_obj.invoice_id).to_string()
        keyboard_rows.append(
            [InlineKeyboardButton(_("financials_payment.button_send_receipt"), callback_data=send_receipt_callback)]
        )

    keyboard_rows.append([InlineKeyboardButton(_("financials_payment.button_back_to_menu"), callback_data="payment_back_to_menu")])
    keyboard = InlineKeyboardMarkup(keyboard_rows)
    
    try:
        await context.bot.send_message(
            chat_id=user_id, 
            text=invoice_text, 
            parse_mode=ParseMode.MARKDOWN, 
            reply_markup=keyboard
        )
        LOGGER.info(f"Invoice #{invoice_obj.invoice_id} sent to user {user_id}. Payable: {payable_amount}, From Wallet: {paid_from_wallet}")
        return invoice_obj
    except Exception as e:
        LOGGER.error(f"Failed to send invoice #{invoice_obj.invoice_id} to user {user_id}: {e}", exc_info=True)
        return None