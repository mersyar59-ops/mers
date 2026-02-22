# --- START OF FILE modules/customer/actions/renewal.py ---

import logging
from telegram import Update, InlineKeyboardMarkup, InlineKeyboardButton
from telegram.ext import ContextTypes, ConversationHandler
from telegram.constants import ParseMode
from telegram.helpers import escape_markdown

from config import config
from modules.marzban.actions.data_manager import normalize_username
from shared.translator import _
from database.crud import user_note as crud_user_note
from database.crud import non_renewal_user as crud_non_renewal_user
from database.crud import marzban_link as crud_marzban_link
from modules.payment.actions.renewal import send_renewal_invoice_to_user

LOGGER = logging.getLogger(__name__)


def _extract_username(callback_data: str, prefix: str) -> str:
    """Extract username from callback_data by removing the prefix."""
    return callback_data.replace(prefix, '', 1)


async def handle_renewal_request(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """
    Shows renewal options to the customer:
    1. Renew with same plan (if info exists)
    2. Choose new plan (goes to shop)
    """
    from shared.invoice_utils import round_price
    from shared.financial_utils import calculate_custom_price

    query = update.callback_query
    await query.answer()

    user_id = update.effective_user.id
    marzban_username = _extract_username(query.data, 'customer_renew_request_')

    # Get subscription details from the database
    note_data = await crud_user_note.get_user_note(marzban_username)

    # Build keyboard
    keyboard_rows = []

    if note_data and note_data.subscription_duration:
        duration = note_data.subscription_duration or 30
        data_limit_gb = note_data.subscription_data_limit_gb or 0

        # Priority: admin price > calculated price
        admin_price = note_data.subscription_price if note_data else None

        if admin_price and admin_price > 0:
            new_price = round_price(admin_price)
        elif data_limit_gb == 0:
            if note_data and getattr(note_data, 'unlimited_plan_id', None):
                from database.crud import unlimited_plan as crud_unlimited
                uplan = await crud_unlimited.get_unlimited_plan_by_id(note_data.unlimited_plan_id)
                new_price = round_price(uplan.price) if uplan else 0
            else:
                new_price = 0
        else:
            link = await crud_marzban_link.get_link_with_panel_by_username(marzban_username)
            panel_id = link.panel_id if link else None
            new_price = round_price(await calculate_custom_price(data_limit_gb, duration, panel_id=panel_id))

        if new_price > 0:
            keyboard_rows.append([
                InlineKeyboardButton(
                    _("renewal.button_renew_same_plan", price=f"{int(new_price):,}"),
                    callback_data=f"renew_same_{marzban_username}"
                )
            ])

    keyboard_rows.append([
        InlineKeyboardButton(
            _("renewal.button_choose_new_plan"),
            callback_data=f"renew_new_{marzban_username}"
        )
    ])

    keyboard_rows.append([
        InlineKeyboardButton(
            _("buttons.cancel"),
            callback_data="customer_back_to_main_menu"
        )
    ])

    text = _("renewal.choose_renewal_type", username=f"`{marzban_username}`")

    await query.edit_message_text(
        text=text,
        reply_markup=InlineKeyboardMarkup(keyboard_rows),
        parse_mode=ParseMode.MARKDOWN
    )

    return ConversationHandler.END


async def handle_renew_same_plan(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Renew with the same plan as before."""
    from shared.invoice_utils import round_price
    from shared.financial_utils import calculate_custom_price

    query = update.callback_query
    await query.answer()

    user_id = update.effective_user.id
    marzban_username = _extract_username(query.data, 'renew_same_')

    note_data = await crud_user_note.get_user_note(marzban_username)

    if not note_data:
        await query.edit_message_text(
            text=_("renewal.error_no_subscription_info"),
            reply_markup=None
        )
        return ConversationHandler.END

    duration = note_data.subscription_duration or 30
    data_limit_gb = note_data.subscription_data_limit_gb or 0

    # Priority: admin price > calculated price
    admin_price = note_data.subscription_price if note_data else None

    if admin_price and admin_price > 0:
        new_price = round_price(admin_price)
    elif data_limit_gb == 0:
        if note_data and getattr(note_data, 'unlimited_plan_id', None):
            from database.crud import unlimited_plan as crud_unlimited
            uplan = await crud_unlimited.get_unlimited_plan_by_id(note_data.unlimited_plan_id)
            new_price = round_price(uplan.price) if uplan else 0
        else:
            new_price = 0
    else:
        link = await crud_marzban_link.get_link_with_panel_by_username(marzban_username)
        panel_id = link.panel_id if link else None
        new_price = round_price(await calculate_custom_price(data_limit_gb, duration, panel_id=panel_id))

    if new_price <= 0:
        new_price = note_data.subscription_price or 0

    if new_price <= 0:
        await query.edit_message_text(
            text=_("renewal.error_no_subscription_info"),
            reply_markup=None
        )
        return ConversationHandler.END

    await query.edit_message_text(text=_("renewal.generating_invoice"), reply_markup=None)

    await send_renewal_invoice_to_user(
        context=context,
        user_telegram_id=user_id,
        username=marzban_username,
        renewal_days=duration,
        price=new_price,
        data_limit_gb=data_limit_gb
    )

    return ConversationHandler.END


async def handle_renew_new_plan(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """User wants to choose a new plan - redirect to shop."""
    query = update.callback_query
    await query.answer()

    marzban_username = _extract_username(query.data, 'renew_new_')
    context.user_data['upgrade_username'] = marzban_username

    try:
        await query.message.delete()
    except Exception:
        pass

    from modules.customer.actions.panel import show_customer_panel

    class DummyUpdate:
        def __init__(self, original_update):
            self.message = original_update.effective_message
            self.effective_chat = original_update.effective_chat
            self.effective_user = original_update.effective_user
            self.callback_query = None

    await show_customer_panel(DummyUpdate(update), context)

    return ConversationHandler.END


async def handle_do_not_renew(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handles the user's choice to opt-out of renewal reminders."""
    query = update.callback_query
    await query.answer()

    marzban_username = _extract_username(query.data, 'customer_do_not_renew_')
    normalized_user = normalize_username(marzban_username)
    user = update.effective_user

    LOGGER.info(f"User {user.id} ({normalized_user}) opted out of renewal reminders.")

    await crud_non_renewal_user.add_to_non_renewal_list(normalized_user)

    await query.edit_message_text(_("renewal.do_not_renew_success"))

    if config.AUTHORIZED_USER_IDS:
        safe_full_name = escape_markdown(user.full_name)
        user_info = f"کاربر {safe_full_name}"
        if user.username:
            user_info += f" (@{user.username})"

        safe_normalized_user = escape_markdown(normalized_user)
        message_to_admin = _("renewal.do_not_renew_admin_notification",
                             user_info=user_info,
                             username=f"`{safe_normalized_user}`")

        for admin_id in config.AUTHORIZED_USER_IDS:
            try:
                await context.bot.send_message(
                    chat_id=admin_id, text=message_to_admin, parse_mode=ParseMode.MARKDOWN
                )
            except Exception as e:
                LOGGER.error(f"Failed to send 'do not renew' notification to admin {admin_id}: {e}")

# --- END OF FILE modules/customer/actions/renewal.py ---