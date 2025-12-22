# FILE: modules/customer_chat/actions.py

import logging
import time
from telegram import Update, ReplyKeyboardMarkup, KeyboardButton, InlineKeyboardMarkup, InlineKeyboardButton
from telegram.ext import ContextTypes, ConversationHandler
from telegram.constants import ParseMode

from shared.translator import _
from shared.keyboards import get_admin_main_menu_keyboard
from config import config

LOGGER = logging.getLogger(__name__)

# Conversation states
WAITING_FOR_MESSAGE = 100
WAITING_FOR_REPLY = 101


async def show_support_contact(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Shows the support contact options to customer."""
    keyboard = ReplyKeyboardMarkup(
        [
            [KeyboardButton(_("customer_chat.btn_send_message"))],
            [KeyboardButton(_("keyboards.general.back_to_main_menu"))]
        ],
        resize_keyboard=True
    )
    
    await update.message.reply_text(
        _("customer_chat.welcome"),
        reply_markup=keyboard
    )
    return ConversationHandler.END


async def prompt_customer_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Prompts customer to write their message."""
    await update.message.reply_text(_("customer_chat.prompt_message"))
    return WAITING_FOR_MESSAGE


async def receive_customer_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Receives customer message and forwards to admins."""
    user = update.effective_user
    message_text = update.message.text.strip()
    
    if not message_text:
        await update.message.reply_text(_("customer_chat.message_empty"))
        return WAITING_FOR_MESSAGE
    
    # Confirm to customer
    await update.message.reply_text(_("customer_chat.message_sent"))
    
    # Prepare message for admins
    username = f"@{user.username}" if user.username else "ندارد"
    admin_message = _("customer_chat.admin_new_message",
        name=user.full_name,
        user_id=user.id,
        username=username,
        message=message_text
    )
    
    # Reply and close buttons
    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton(
            _("customer_chat.btn_reply"),
            callback_data=f"support_reply_{user.id}"
        )],
        [InlineKeyboardButton(
            _("customer_chat.btn_close_conversation"),
            callback_data=f"support_close_{user.id}"
        )]
    ])
    
    # Send to all admins
    for admin_id in config.AUTHORIZED_USER_IDS:
        try:
            await context.bot.send_message(
                chat_id=admin_id,
                text=admin_message,
                reply_markup=keyboard,
                parse_mode=ParseMode.MARKDOWN
            )
        except Exception as e:
            LOGGER.warning(f"Failed to send support message to admin {admin_id}: {e}")
    
    # Return to main menu
    from shared.keyboards import get_customer_main_menu_keyboard
    keyboard = await get_customer_main_menu_keyboard(user.id)
    await update.message.reply_text(
        _("general.returned_to_main_menu"),
        reply_markup=keyboard
    )
    return ConversationHandler.END


async def start_admin_reply(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Admin clicks reply button - prompt for reply message."""
    query = update.callback_query
    await query.answer()
    
    # Extract customer ID from callback
    try:
        customer_id = int(query.data.split("_")[-1])
    except (ValueError, IndexError):
        await query.message.reply_text(_("customer_chat.error_processing"))
        return ConversationHandler.END
    
    # Store customer ID and original message ID for reference
    context.user_data['replying_to_customer'] = customer_id
    context.user_data['original_message_id'] = query.message.message_id
    
    # Set expiry time (5 minutes from now)
    context.user_data['reply_expires_at'] = time.time() + (5 * 60)
    
    await query.message.reply_text(_("customer_chat.prompt_reply"))
    return WAITING_FOR_REPLY


async def send_admin_reply(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Admin sends reply - forward to customer. Supports text and photo."""
    customer_id = context.user_data.get('replying_to_customer')
    expires_at = context.user_data.get('reply_expires_at', 0)
    
    # Check expiry
    if time.time() > expires_at:
        await update.message.reply_text(_("customer_chat.conversation_expired"))
        context.user_data.pop('replying_to_customer', None)
        context.user_data.pop('reply_expires_at', None)
        return ConversationHandler.END
    
    if not customer_id:
        await update.message.reply_text(_("customer_chat.error_user_not_found"))
        return ConversationHandler.END
    
    # Check if it's a photo or text
    if update.message.photo:
        # Handle photo reply
        photo = update.message.photo[-1]  # Get highest quality
        caption = update.message.caption or ""
        
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton(
                _("customer_chat.btn_reply_back"),
                callback_data=f"customer_reply_{update.effective_user.id}"
            )]
        ])
        
        try:
            await context.bot.send_photo(
                chat_id=customer_id,
                photo=photo.file_id,
                caption=f"{_('customer_chat.support_reply_prefix')}\n\n{caption}" if caption else _("customer_chat.support_reply_prefix"),
                reply_markup=keyboard,
                parse_mode=ParseMode.MARKDOWN
            )
            await update.message.reply_text(
                _("customer_chat.reply_sent"),
                reply_markup=get_admin_main_menu_keyboard()
            )
        except Exception as e:
            LOGGER.error(f"Failed to send photo reply to customer {customer_id}: {e}")
            await update.message.reply_text(_("customer_chat.error_sending_photo", error=str(e)))
        
        # Cleanup
        context.user_data.pop('replying_to_customer', None)
        context.user_data.pop('reply_expires_at', None)
        return ConversationHandler.END
    
    # Handle text reply
    reply_text = update.message.text.strip() if update.message.text else ""
    
    if not reply_text:
        await update.message.reply_text(_("customer_chat.message_empty"))
        return WAITING_FOR_REPLY
    
    # Send to customer with reply button
    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton(
            _("customer_chat.btn_reply_back"),
            callback_data=f"customer_reply_{update.effective_user.id}"
        )]
    ])
    
    try:
        sent_msg = await context.bot.send_message(
            chat_id=customer_id,
            text=_("customer_chat.reply_from_support", message=reply_text),
            reply_markup=keyboard,
            parse_mode=ParseMode.MARKDOWN
        )
        # Store in bot_data (shared across all users)
        context.bot_data[f'customer_msg_{customer_id}'] = sent_msg.message_id
            
        await update.message.reply_text(
            _("customer_chat.reply_sent"),
            reply_markup=get_admin_main_menu_keyboard()
        )
    except Exception as e:
        LOGGER.error(f"Failed to send reply to customer {customer_id}: {e}")
        await update.message.reply_text(_("customer_chat.error_sending_message", error=str(e)))
    
    # Cleanup
    context.user_data.pop('replying_to_customer', None)
    context.user_data.pop('reply_expires_at', None)
    
    return ConversationHandler.END


async def start_customer_reply(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Customer clicks reply button - prompt for reply message."""
    query = update.callback_query
    await query.answer()
    
    # ✅ حذف دکمه بلافاصله بعد از کلیک
    try:
        await query.edit_message_reply_markup(reply_markup=None)
    except Exception as e:
        LOGGER.warning(f"Failed to remove reply button: {e}")
    
    # Check if button is expired (5 min)
    message_time = query.message.date.timestamp()
    if time.time() - message_time > (5 * 60):
        await query.message.reply_text(_("customer_chat.conversation_expired"))
        return ConversationHandler.END
    
    # Extract admin ID from callback
    try:
        admin_id = int(query.data.split("_")[-1])
    except (ValueError, IndexError):
        await query.message.reply_text(_("customer_chat.error_processing"))
        return ConversationHandler.END
    
    context.user_data['replying_to_admin'] = admin_id
    context.user_data['reply_expires_at'] = time.time() + (5 * 60)
    
    await query.message.reply_text(_("customer_chat.prompt_message"))
    return WAITING_FOR_MESSAGE


async def send_customer_reply_to_admin(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Customer sends reply back to admin."""
    admin_id = context.user_data.get('replying_to_admin')
    expires_at = context.user_data.get('reply_expires_at', 0)
    
    # Check expiry
    if time.time() > expires_at:
        await update.message.reply_text(_("customer_chat.conversation_expired"))
        context.user_data.pop('replying_to_admin', None)
        context.user_data.pop('reply_expires_at', None)
        return ConversationHandler.END
    
    if not admin_id:
        # No specific admin, send to all
        return await receive_customer_message(update, context)
    
    user = update.effective_user
    message_text = update.message.text.strip()
    
    if not message_text:
        await update.message.reply_text(_("customer_chat.message_empty"))
        return WAITING_FOR_MESSAGE
    
    # Confirm to customer
    await update.message.reply_text(_("customer_chat.message_sent"))
    
    # Prepare message for admin
    username = f"@{user.username}" if user.username else _("customer_chat.no_username")
    admin_message = _("customer_chat.admin_new_message",
        name=user.full_name,
        user_id=user.id,
        username=username,
        message=message_text
    )
    
    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton(
            _("customer_chat.btn_reply"),
            callback_data=f"support_reply_{user.id}"
        )]
    ])
    
    try:
        await context.bot.send_message(
            chat_id=admin_id,
            text=admin_message,
            reply_markup=keyboard,
            parse_mode=ParseMode.MARKDOWN
        )
    except Exception as e:
        LOGGER.warning(f"Failed to send reply to admin {admin_id}: {e}")
        # Fallback: send to all admins
        for aid in config.AUTHORIZED_USER_IDS:
            try:
                await context.bot.send_message(
                    chat_id=aid,
                    text=admin_message,
                    reply_markup=keyboard,
                    parse_mode=ParseMode.MARKDOWN
                )
            except:
                pass
    
    # Cleanup
    context.user_data.pop('replying_to_admin', None)
    context.user_data.pop('reply_expires_at', None)
    
    # Return to main menu
    from modules.general.actions import send_main_menu
    await send_main_menu(update, context)
    return ConversationHandler.END


async def cancel_chat(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Cancel the chat conversation."""
    context.user_data.pop('replying_to_customer', None)
    context.user_data.pop('replying_to_admin', None)
    context.user_data.pop('reply_expires_at', None)
    
    from modules.general.actions import send_main_menu
    await send_main_menu(update, context)
    return ConversationHandler.END

async def close_conversation(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Admin closes the conversation."""
    query = update.callback_query
    await query.answer()
    
    # Extract customer ID
    try:
        customer_id = int(query.data.split("_")[-1])
    except (ValueError, IndexError):
        await query.message.reply_text(_("customer_chat.error_processing"))
        return
    
    # Remove reply button from admin's original message
    try:
        await query.edit_message_reply_markup(reply_markup=None)
    except Exception as e:
        LOGGER.warning(f"Failed to remove admin message buttons: {e}")
    
    # Get stored message ID from bot_data and remove button
    customer_msg_id = context.bot_data.get(f'customer_msg_{customer_id}')
    if customer_msg_id:
        try:
            await context.bot.edit_message_reply_markup(
                chat_id=customer_id,
                message_id=customer_msg_id,
                reply_markup=None
            )
        except Exception as e:
            LOGGER.warning(f"Failed to remove reply button from customer message: {e}")
        context.bot_data.pop(f'customer_msg_{customer_id}', None)
    
    # Notify customer
    try:
        await context.bot.send_message(
            chat_id=customer_id,
            text=_("customer_chat.conversation_closed_customer")
        )
    except Exception as e:
        LOGGER.warning(f"Failed to notify customer {customer_id}: {e}")
    
    # Confirm to admin
    await query.message.reply_text(
        _("customer_chat.conversation_closed_admin"),
        reply_markup=get_admin_main_menu_keyboard()
    )