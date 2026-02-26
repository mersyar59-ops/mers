# modules/financials/actions/discount.py

import logging
import re
from datetime import datetime
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    ContextTypes, ConversationHandler, MessageHandler,
    CallbackQueryHandler, filters
)
from telegram.constants import ParseMode

from database.crud import discount_code as crud_discount
from database.models.discount_code import DiscountType
from shared.translator import _
from shared.auth import admin_only

LOGGER = logging.getLogger(__name__)

# States
(ASK_CODE, ASK_TYPE, ASK_VALUE, ASK_MAX_USES, ASK_EXPIRY, CONFIRM) = range(6)

def _get_cancel_keyboard() -> InlineKeyboardMarkup:
    """Simple inline cancel button for discount flow."""
    return InlineKeyboardMarkup([[
        InlineKeyboardButton(
            _("keyboards.inline_keyboards.gift_management.back_to_financial_settings"),
            callback_data="back_to_financial_settings"
        )
    ]])

@admin_only
async def show_discount_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if query:
        await query.answer()

    codes = await crud_discount.get_all_discount_codes()
    
    text = _("financials_discount.menu_title")
    
    if not codes:
        text += _("financials_discount.no_codes_found")
    else:
        text += _("financials_discount.codes_list_title") + "\n\n"
        for code in codes:
            status_icon = "✅" if code.is_active else "❌"
            type_text = _("financials_discount.type_percent") if code.discount_type == DiscountType.PERCENT else _("financials_discount.type_fixed")
            max_str = str(code.max_uses) if code.max_uses else _("financials_discount.unlimited_uses")
            
            text += _("financials_discount.code_list_item",
                     status_icon=status_icon,
                     code=code.code,
                     type_text=type_text,
                     value=code.discount_value,
                     used=code.used_count,
                     max=max_str) + "\n"

    keyboard = []
    for code in codes:
        keyboard.append([
            InlineKeyboardButton(
                f"📋 {code.code}",
                callback_data=f"discount_details_{code.code}"
            )
        ])
    
    keyboard.append([
        InlineKeyboardButton(
            _("financials_discount.button_add_new"),
            callback_data="discount_add_new"
        )
    ])
    keyboard.append([
        InlineKeyboardButton(
            _("financials_discount.button_back"),
            callback_data="back_to_financial_settings"
        )
    ])

    if query:
        await query.edit_message_text(
            text=text,
            parse_mode=ParseMode.MARKDOWN,
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
    else:
        await update.message.reply_text(
            text=text,
            parse_mode=ParseMode.MARKDOWN,
            reply_markup=InlineKeyboardMarkup(keyboard)
        )


async def start_add_discount(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    context.user_data['new_discount'] = {}
    await query.edit_message_text(
        _("financials_discount.add_step1_ask_code"),
        reply_markup=_get_cancel_keyboard(),
        parse_mode=ParseMode.MARKDOWN
    )
    return ASK_CODE


async def receive_code(update: Update, context: ContextTypes.DEFAULT_TYPE):
    code = update.message.text.strip().upper()
    
    if not re.match(r'^[A-Z0-9]+$', code):
        await update.message.reply_text(
            _("financials_discount.invalid_code_format"),
            reply_markup=_get_cancel_keyboard()
        )
        return ASK_CODE
    
    existing = await crud_discount.get_discount_by_code(code)
    if existing:
        await update.message.reply_text(
            _("financials_discount.code_exists"),
            reply_markup=_get_cancel_keyboard()
        )
        return ASK_CODE
    
    context.user_data['new_discount']['code'] = code
    
    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                _("financials_discount.button_type_percent"),
                callback_data="discount_type_percent"
            ),
            InlineKeyboardButton(
                _("financials_discount.button_type_fixed"),
                callback_data="discount_type_fixed"
            )
        ]
    ])
    
    await update.message.reply_text(
        _("financials_discount.code_saved", code=code) + _("financials_discount.add_step2_ask_type"),
        parse_mode=ParseMode.MARKDOWN,
        reply_markup=keyboard
    )
    
    return ASK_TYPE


async def receive_type(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    if query.data == "discount_type_percent":
        context.user_data['new_discount']['type'] = DiscountType.PERCENT
        type_text = _("financials_discount.type_percent")
        hint = _("financials_discount.hint_percent")
    else:
        context.user_data['new_discount']['type'] = DiscountType.FIXED
        type_text = _("financials_discount.type_fixed")
        hint = _("financials_discount.hint_fixed")
    
    await query.edit_message_text(
        _("financials_discount.type_saved", type=type_text) + 
        _("financials_discount.add_step3_ask_value", hint=hint),
        parse_mode=ParseMode.MARKDOWN
    )
    
    return ASK_VALUE


async def receive_value(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        value = int(update.message.text.strip())
        if value <= 0:
            raise ValueError
    except ValueError:
        await update.message.reply_text(
            _("financials_discount.invalid_value"),
            reply_markup=_get_cancel_keyboard()
        )
        return ASK_VALUE
    
    discount_type = context.user_data['new_discount']['type']
    
    if discount_type == DiscountType.PERCENT and (value < 1 or value > 100):
        await update.message.reply_text(
            _("financials_discount.invalid_percent"),
            reply_markup=_get_cancel_keyboard()
        )
        return ASK_VALUE
    
    context.user_data['new_discount']['value'] = value
    
    await update.message.reply_text(
        _("financials_discount.value_saved", value=value) +
        _("financials_discount.add_step4_ask_max_uses"),
        parse_mode=ParseMode.MARKDOWN
    )
    
    return ASK_MAX_USES


async def receive_max_uses(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        max_uses = int(update.message.text.strip())
        if max_uses < 0:
            raise ValueError
    except ValueError:
        await update.message.reply_text(
            _("financials_discount.invalid_max_uses"),
            reply_markup=_get_cancel_keyboard()
        )
        return ASK_MAX_USES
    
    context.user_data['new_discount']['max_uses'] = max_uses if max_uses > 0 else None
    max_str = str(max_uses) if max_uses > 0 else _("financials_discount.unlimited_uses")
    
    await update.message.reply_text(
        _("financials_discount.max_uses_saved", max=max_str) +
        _("financials_discount.add_step5_ask_expiry"),
        parse_mode=ParseMode.MARKDOWN
    )
    
    return ASK_EXPIRY


async def receive_expiry(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.strip()
    
    if text == "0":
        context.user_data['new_discount']['expiry'] = None
        expiry_str = _("financials_discount.no_expiry")
    else:
        try:
            from jdatetime import datetime as jdatetime
            parts = text.split('/')
            jdate = jdatetime(int(parts[0]), int(parts[1]), int(parts[2]))
            gdate = jdate.togregorian()
            context.user_data['new_discount']['expiry'] = datetime(gdate.year, gdate.month, gdate.day, 23, 59, 59)
            expiry_str = text
        except:
            await update.message.reply_text(
                _("financials_discount.invalid_date_format"),
                reply_markup=_get_cancel_keyboard()
            )
            return ASK_EXPIRY
    
    data = context.user_data['new_discount']
    type_text = _("financials_discount.type_percent") if data['type'] == DiscountType.PERCENT else _("financials_discount.type_fixed")
    max_str = str(data['max_uses']) if data['max_uses'] else _("financials_discount.unlimited_uses")
    
    text = _("financials_discount.confirm_title")
    text += _("financials_discount.confirm_code", code=data['code'])
    text += _("financials_discount.confirm_type", type=type_text)
    text += _("financials_discount.confirm_value", value=data['value'])
    text += _("financials_discount.confirm_max_uses", max=max_str)
    text += _("financials_discount.confirm_expiry", expiry=expiry_str)
    text += _("financials_discount.confirm_question")
    
    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                _("financials_discount.button_confirm"),
                callback_data="discount_confirm_add"
            ),
            InlineKeyboardButton(
                _("financials_discount.button_cancel"),
                callback_data="discount_cancel_add"
            )
        ]
    ])
    
    await update.message.reply_text(
        text,
        parse_mode=ParseMode.MARKDOWN,
        reply_markup=keyboard
    )
    
    return CONFIRM


async def confirm_add(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    if query.data == "discount_cancel_add":
        await query.edit_message_text(_("financials_discount.add_cancelled"))
        context.user_data.pop('new_discount', None)
        return ConversationHandler.END
    
    data = context.user_data.get('new_discount', {})
    
    result = await crud_discount.create_discount_code(
        code=data['code'],
        discount_type=data['type'],
        discount_value=data['value'],
        max_uses=data.get('max_uses'),
        expires_at=data.get('expiry')
    )
    
    if result:
        await query.edit_message_text(_("financials_discount.add_success"))
    else:
        await query.edit_message_text(_("financials_discount.add_error"))
    
    context.user_data.pop('new_discount', None)
    return ConversationHandler.END


async def show_discount_details(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    code = query.data.replace("discount_details_", "")
    discount = await crud_discount.get_discount_by_code(code)
    
    if not discount:
        await query.edit_message_text(_("financials_discount.customer_invalid_code"))
        return
    
    status = _("financials_discount.status_active") if discount.is_active else _("financials_discount.status_inactive")
    type_text = _("financials_discount.type_percent") if discount.discount_type == DiscountType.PERCENT else _("financials_discount.type_fixed")
    max_str = str(discount.max_uses) if discount.max_uses else _("financials_discount.unlimited_uses")
    expiry_str = discount.expires_at.strftime("%Y/%m/%d") if discount.expires_at else _("financials_discount.no_expiry")
    user_str = str(discount.specific_user_id) if discount.specific_user_id else "-"
    created_str = discount.created_at.strftime("%Y/%m/%d")
    
    text = _("financials_discount.details_title")
    text += _("financials_discount.details_code", code=discount.code)
    text += _("financials_discount.details_status", status=status)
    text += _("financials_discount.details_type", type=type_text)
    text += _("financials_discount.details_value", value=discount.discount_value)
    text += _("financials_discount.details_used", used=discount.used_count)
    text += _("financials_discount.details_max_uses", max=max_str)
    text += _("financials_discount.details_expiry", expiry=expiry_str)
    text += _("financials_discount.details_specific_user", user=user_str)
    text += _("financials_discount.details_created", date=created_str)
    
    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                _("financials_discount.button_toggle"),
                callback_data=f"discount_toggle_{code}"
            ),
            InlineKeyboardButton(
                _("financials_discount.button_delete"),
                callback_data=f"discount_delete_{code}"
            )
        ],
        [
            InlineKeyboardButton(
                _("financials_discount.button_back"),
                callback_data="show_discount_menu"
            )
        ]
    ])
    
    await query.edit_message_text(
        text,
        parse_mode=ParseMode.MARKDOWN,
        reply_markup=keyboard
    )


async def toggle_discount(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    code = query.data.replace("discount_toggle_", "")
    new_status = await crud_discount.toggle_discount_code(code)
    
    if new_status is True:
        text = _("financials_discount.toggle_success_activated", code=code)
    else:
        text = _("financials_discount.toggle_success_deactivated", code=code)
    
    await query.answer(text, show_alert=True)
    await show_discount_menu(update, context)


async def delete_discount_confirm(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    code = query.data.replace("discount_delete_", "")
    
    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                _("financials_discount.button_confirm_delete"),
                callback_data=f"discount_delete_confirm_{code}"
            ),
            InlineKeyboardButton(
                _("financials_discount.button_cancel"),
                callback_data="show_discount_menu"
            )
        ]
    ])
    
    await query.edit_message_text(
        _("financials_discount.delete_confirm", code=code),
        parse_mode=ParseMode.MARKDOWN,
        reply_markup=keyboard
    )


async def delete_discount_execute(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    code = query.data.replace("discount_delete_confirm_", "")
    success = await crud_discount.delete_discount_code(code)
    
    if success:
        await query.answer(_("financials_discount.delete_success"), show_alert=True)
    else:
        await query.answer(_("financials_discount.delete_error"), show_alert=True)
    
    await show_discount_menu(update, context)


async def cancel_add(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Cancel discount flow and return to financial menu."""
    context.user_data.pop('new_discount', None)
    
    if update.callback_query:
        await update.callback_query.answer()
        from .settings import show_financial_menu
        await show_financial_menu(update, context)
    else:
        await show_discount_menu(update, context)
    
    return ConversationHandler.END


# ConversationHandler
add_discount_conv = ConversationHandler(

    name="financials_actions_add_discount_conv", persistent=True,
    entry_points=[CallbackQueryHandler(start_add_discount, pattern=r'^discount_add_new$')],
    states={
        ASK_CODE: [
            MessageHandler(filters.TEXT & ~filters.COMMAND, receive_code),
            CallbackQueryHandler(cancel_add, pattern=r'^back_to_financial_settings$'),
        ],
        ASK_TYPE: [
            CallbackQueryHandler(receive_type, pattern=r'^discount_type_'),
            CallbackQueryHandler(cancel_add, pattern=r'^back_to_financial_settings$'),
        ],
        ASK_VALUE: [
            MessageHandler(filters.TEXT & ~filters.COMMAND, receive_value),
            CallbackQueryHandler(cancel_add, pattern=r'^back_to_financial_settings$'),
        ],
        ASK_MAX_USES: [
            MessageHandler(filters.TEXT & ~filters.COMMAND, receive_max_uses),
            CallbackQueryHandler(cancel_add, pattern=r'^back_to_financial_settings$'),
        ],
        ASK_EXPIRY: [
            MessageHandler(filters.TEXT & ~filters.COMMAND, receive_expiry),
            CallbackQueryHandler(cancel_add, pattern=r'^back_to_financial_settings$'),
        ],
        CONFIRM: [CallbackQueryHandler(confirm_add, pattern=r'^discount_(confirm|cancel)_add$')],
    },
    fallbacks=[
        CallbackQueryHandler(cancel_add, pattern=r'^back_to_financial_settings$'),
    ],
    map_to_parent={},
    per_message=False,
    conversation_timeout=300,
)