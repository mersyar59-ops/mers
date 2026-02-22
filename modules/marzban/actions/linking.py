# FILE: modules/marzban/actions/linking.py

from telegram import Update, InlineKeyboardMarkup, InlineKeyboardButton
from telegram.ext import ContextTypes, ConversationHandler
from telegram.constants import ParseMode

from shared.translator import _
from database.crud import marzban_link as crud_marzban_link
from shared.keyboards import get_back_to_main_menu_keyboard
from modules.marzban.actions.display import show_user_details_panel
from shared.panel_utils import get_user_data_from_panels as get_user_data
from config import config
import logging
from database.crud import panel_credential as crud_panel
from database.crud import template_config as crud_template
from shared import panel_utils

LOGGER = logging.getLogger(__name__)

# Conversation state
GET_CUSTOMER_ID = 99


# ============================================================================
#  Connect service to customer (via panel button)
# ============================================================================

async def start_linking_process(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """
    Start the linking process when 'Connect to Customer' button is clicked.
    """
    query = update.callback_query
    await query.answer()
    
    # Extract username from callback link_customer_{username}
    try:
        username = query.data.split('_', 2)[2]
    except IndexError:
        await query.edit_message_text(_("marzban.linking.error_reading_username"))
        return ConversationHandler.END

    context.user_data['linking_username'] = username
    
    # Save info for correct return
    context.user_data['linking_return_info'] = {
        'chat_id': query.message.chat_id,
        'message_id': query.message.message_id,
        'list_type': context.user_data.get('current_list_type', 'all'),
        'page_number': context.user_data.get('current_page', 1)
    }

    await query.message.delete()
    
    # Show prompt + big back keyboard
    bot_info = await context.bot.get_me()
    await context.bot.send_message(
        chat_id=query.message.chat_id,
        text=_("marzban.linking.prompt_connect_customer", username=username, bot_username=bot_info.username),
        reply_markup=get_back_to_main_menu_keyboard(),
        parse_mode=ParseMode.MARKDOWN
    )
    
    return GET_CUSTOMER_ID


async def process_linking_input(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """
    Processes the forwarded message or text ID to link the user.
    """
    target_id = None
    user_input = update.message
    username = context.user_data.get('linking_username')
    
    if not username:
        await update.message.reply_text(_("marzban.linking.session_error"))
        return ConversationHandler.END

    # --- 1. Detect customer ID ---
    if user_input.forward_origin:
        origin = user_input.forward_origin
        if origin.type == 'user':
            target_id = origin.sender_user.id
        elif origin.type == 'hidden_user':
            await update.message.reply_text(_("marzban.linking.user_hidden"))
            return GET_CUSTOMER_ID
    elif user_input.text and user_input.text.isdigit():
        target_id = int(user_input.text)
    else:
        await update.message.reply_text(_("marzban.linking.invalid_input"))
        return GET_CUSTOMER_ID

    # --- 2. Get panel_id from current selected panel ---
    panel_id = context.user_data.get('selected_panel_id')
    LOGGER.info(f"[Linking] Linking user '{username}' to panel_id={panel_id}")

    # --- 3. Save to database ---
    await crud_marzban_link.create_or_update_link(
        marzban_username=username,
        telegram_user_id=target_id,
        panel_id=panel_id
    )
    
    # --- 3. Success message ---
    await update.message.reply_text(
        _("marzban.linking.link_success_admin", username=username, target_id=target_id),
        parse_mode=ParseMode.MARKDOWN
    )
    
    # (Optional) Welcome message to customer
    try:
        await context.bot.send_message(
            chat_id=target_id,
            text=_("marzban.linking.link_success_customer", username=username),
            parse_mode=ParseMode.MARKDOWN
        )
    except Exception:
        pass  # Customer may not have started the bot

    # --- 4. Return to details panel ---
    return_info = context.user_data.get('linking_return_info', {})
    
    await show_user_details_panel(
        context=context,
        chat_id=update.effective_chat.id,
        username=username,
        list_type=return_info.get('list_type', 'all'),
        page_number=return_info.get('page_number', 1),
        message_id=None  # Send new message
    )
    
    # If support admin, show support menu
    if update.effective_user.id not in config.AUTHORIZED_USER_IDS:
        from modules.support_panel.actions import show_support_menu
        await show_support_menu(update, context)

    return ConversationHandler.END


async def cancel_linking(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Cancels the operation."""
    await update.message.reply_text(_("marzban.linking.operation_cancelled"))
    
    # Return correct menu
    if update.effective_user.id not in config.AUTHORIZED_USER_IDS:
        from modules.support_panel.actions import show_support_menu
        await show_support_menu(update, context)
    else:
        from shared.keyboards import get_user_management_keyboard
        await update.message.reply_text(
            _("marzban.linking.management_menu"),
            reply_markup=get_user_management_keyboard()
        )
        
    return ConversationHandler.END


# ============================================================================
#  Send subscription link
# ============================================================================

async def send_subscription_link(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """
    Handles the 'Subscription Link' button click.
    """
    query = update.callback_query
    await query.answer()
    
    username = query.data.split('_', 2)[-1]
    
    await query.edit_message_text(
        _("marzban.linking.getting_sub_link", username=username),
        parse_mode=ParseMode.MARKDOWN
    )
    
    user_data = await get_user_data(username)
    sub_url = user_data.get('subscription_url') if user_data else None
    
    list_type = context.user_data.get('current_list_type', 'all')
    page_number = context.user_data.get('current_page', 1)
    
    # Build back button callback
    if list_type == 'myusers':
        back_callback = f"user_details_{username}_{list_type}_{page_number}"
    else:
        panel_id = context.user_data.get('selected_panel_id', 0)
        back_callback = f"user_details_{username}_{list_type}_{page_number}_{panel_id}"

    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton(_("marzban.linking.back_to_details"), callback_data=back_callback)]
    ])

    if not sub_url:
        await query.edit_message_text(
            _("marzban.linking.sub_link_not_found"),
            reply_markup=keyboard
        )
        return

    await query.edit_message_text(
        _("marzban.linking.sub_link_message", username=username, url=sub_url),
        reply_markup=keyboard,
        parse_mode=ParseMode.MARKDOWN
    )