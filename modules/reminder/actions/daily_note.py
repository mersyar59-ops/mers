import logging
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    ContextTypes, ConversationHandler, CallbackQueryHandler,
    MessageHandler, filters, CommandHandler
)
import uuid
from database.crud import admin_daily_note as crud_note
from shared.auth import admin_only
from shared.keyboards import get_settings_and_tools_keyboard, get_admin_main_menu_keyboard
from shared.translator import _

LOGGER = logging.getLogger(__name__)

# States for ConversationHandler
ADD_TITLE, ADD_BODY = range(2)
EDIT_VALUE = 2


def _get_main_menu_keyboard():
    """Build main menu keyboard for daily notes"""
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(_("reminder.daily_notes.btn_add"), callback_data="daily_note_add")],
        [InlineKeyboardButton(_("reminder.daily_notes.btn_list"), callback_data="daily_note_list")],

    ])


@admin_only
async def daily_notes_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show daily notes management menu"""
    await update.message.reply_text(
        _("reminder.daily_notes.menu_title"),
        reply_markup=_get_main_menu_keyboard(),
        parse_mode="Markdown"
    )


@admin_only
async def daily_notes_menu_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show daily notes menu from callback"""
    query = update.callback_query
    await query.answer()
    await query.edit_message_text(
        _("reminder.daily_notes.menu_title"),
        reply_markup=_get_main_menu_keyboard(),
        parse_mode="Markdown"
    )


@admin_only
async def list_notes(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """List all daily notes"""
    query = update.callback_query
    await query.answer()
    
    notes = await crud_note.get_all_daily_notes()
    
    text = _("reminder.daily_notes.list_title")
    
    if not notes:
        text += _("reminder.daily_notes.list_empty")
    else:
        text += _("reminder.daily_notes.list_hint")
    
    buttons = []
    for note in notes:
        title = note.title or _("reminder.daily_notes.no_title")
        buttons.append([InlineKeyboardButton(title, callback_data=f"daily_note_view_{note.id}")])
    
    buttons.append([InlineKeyboardButton(_("reminder.daily_notes.btn_back_menu"), callback_data="admin_back_to_main")])
    
    await query.edit_message_text(
        text,
        reply_markup=InlineKeyboardMarkup(buttons),
        parse_mode="Markdown"
    )


@admin_only
async def view_note(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """View a single note details"""
    query = update.callback_query
    await query.answer()
    
    note_id = query.data.split("_")[-1]
    note = await crud_note.get_daily_note_by_id(note_id)
    
    if not note:
        await query.edit_message_text(_("reminder.daily_notes.not_found"))
        return
    
    text = _("reminder.daily_notes.view_format", title=note.title, body=note.text)
    
    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton(_("reminder.daily_notes.btn_edit"), callback_data=f"daily_note_edit_{note_id}"),
            InlineKeyboardButton(_("reminder.daily_notes.btn_delete"), callback_data=f"daily_note_delete_{note_id}")
        ],
        [InlineKeyboardButton(_("reminder.daily_notes.btn_back_list"), callback_data="daily_note_list")]
    ])
    
    await query.edit_message_text(text, reply_markup=keyboard, parse_mode="Markdown")


# ===== ADD NOTE CONVERSATION =====

@admin_only
async def start_add_note(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Start adding a new note - ask for title"""
    query = update.callback_query
    await query.answer()
    
    await query.edit_message_text(
        _("reminder.daily_notes.prompt_title_step1"),
        parse_mode="Markdown"
    )
    return ADD_TITLE


@admin_only
async def receive_title(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Receive title and ask for body"""
    context.user_data['new_note_title'] = update.message.text
    
    await update.message.reply_text(
        _("reminder.daily_notes.prompt_body_step2"),
        parse_mode="Markdown"
    )
    return ADD_BODY


@admin_only
async def receive_body(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Receive body and save the note"""
    title = context.user_data.get('new_note_title', '')
    body = update.message.text
    
    note_id = str(uuid.uuid4())
    await crud_note.add_daily_note({"id": note_id, "title": title, "text": body})
    
    # Clean up
    context.user_data.pop('new_note_title', None)
    
    await update.message.reply_text(
        _("reminder.daily_notes.saved_success"),
        reply_markup=_get_main_menu_keyboard(),
        parse_mode="Markdown"
    )
    return ConversationHandler.END


# ===== DELETE NOTE =====

@admin_only
async def confirm_delete(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show delete confirmation"""
    query = update.callback_query
    await query.answer()
    
    note_id = query.data.split("_")[-1]
    context.user_data['delete_note_id'] = note_id
    
    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton(_("reminder.daily_notes.btn_confirm_yes"), callback_data=f"daily_note_confirm_delete_{note_id}"),
            InlineKeyboardButton(_("reminder.daily_notes.btn_confirm_no"), callback_data=f"daily_note_view_{note_id}")
        ]
    ])
    
    await query.edit_message_text(
        _("reminder.daily_notes.confirm_delete"),
        reply_markup=keyboard,
        parse_mode="Markdown"
    )


@admin_only
async def execute_delete(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Execute the deletion"""
    query = update.callback_query
    await query.answer()
    
    note_id = query.data.split("_")[-1]
    await crud_note.delete_daily_note_by_id(note_id)
    
    await query.edit_message_text(
        _("reminder.daily_notes.deleted_success"),
        reply_markup=_get_main_menu_keyboard(),
        parse_mode="Markdown"
    )


# ===== EDIT NOTE =====

@admin_only
async def show_edit_options(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show edit options (title or body)"""
    query = update.callback_query
    await query.answer()
    
    note_id = query.data.split("_")[-1]
    context.user_data['edit_note_id'] = note_id
    
    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton(_("reminder.daily_notes.btn_edit_title"), callback_data=f"daily_note_edit_title_{note_id}")],
        [InlineKeyboardButton(_("reminder.daily_notes.btn_edit_body"), callback_data=f"daily_note_edit_body_{note_id}")],
        [InlineKeyboardButton(_("reminder.daily_notes.btn_back_details"), callback_data=f"daily_note_view_{note_id}")]
    ])
    
    await query.edit_message_text(
        _("reminder.daily_notes.edit_prompt"),
        reply_markup=keyboard,
        parse_mode="Markdown"
    )


@admin_only
async def start_edit_title(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Start editing title"""
    query = update.callback_query
    await query.answer()
    
    note_id = query.data.split("_")[-1]
    context.user_data['edit_note_id'] = note_id
    context.user_data['edit_field'] = 'title'
    
    await query.edit_message_text(
        _("reminder.daily_notes.prompt_new_title"),
        parse_mode="Markdown"
    )
    return EDIT_VALUE


@admin_only
async def start_edit_body(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Start editing body"""
    query = update.callback_query
    await query.answer()
    
    note_id = query.data.split("_")[-1]
    context.user_data['edit_note_id'] = note_id
    context.user_data['edit_field'] = 'text'
    
    await query.edit_message_text(
        _("reminder.daily_notes.prompt_new_body"),
        parse_mode="Markdown"
    )
    return EDIT_VALUE


@admin_only
async def receive_edit_value(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Receive and save the edited value"""
    note_id = context.user_data.get('edit_note_id')
    field = context.user_data.get('edit_field')
    
    if not note_id or not field:
        await update.message.reply_text(
            _("reminder.daily_notes.edit_data_error"),
            reply_markup=_get_main_menu_keyboard(),
            parse_mode="Markdown"
        )
        return ConversationHandler.END
    
    new_value = update.message.text
    
    note = await crud_note.get_daily_note_by_id(note_id)
    if note:
        if field == 'title':
            await crud_note.update_daily_note(note_id, {"title": new_value})
        else:
            await crud_note.update_daily_note(note_id, {"text": new_value})
        
        await update.message.reply_text(
            _("reminder.daily_notes.edited_success"),
            reply_markup=_get_main_menu_keyboard(),
            parse_mode="Markdown"
        )
    else:
        await update.message.reply_text(
            _("reminder.daily_notes.edit_not_found"),
            reply_markup=_get_main_menu_keyboard(),
            parse_mode="Markdown"
        )
    
    # Clean up
    context.user_data.pop('edit_note_id', None)
    context.user_data.pop('edit_field', None)
    
    return ConversationHandler.END


# ===== CANCEL =====

async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Cancel the current operation"""
    context.user_data.pop('new_note_title', None)
    context.user_data.pop('edit_note_id', None)
    context.user_data.pop('edit_field', None)
    context.user_data.pop('delete_note_id', None)
    
    if update.message:
        await update.message.reply_text(
            _("reminder.daily_notes.menu_title"),
            reply_markup=_get_main_menu_keyboard(),
            parse_mode="Markdown"
        )
    
    return ConversationHandler.END

@admin_only
async def back_to_admin_main(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Return to admin main menu"""
    query = update.callback_query
    await query.answer()
    await query.message.delete()
    await context.bot.send_message(
        chat_id=update.effective_chat.id,
        text=_("general.back_to_main_menu"),
        reply_markup=get_admin_main_menu_keyboard()
    )
# ===== CONVERSATION HANDLER =====

daily_notes_conv = ConversationHandler(


    name="reminder_actions_daily_notes_conv", persistent=True,
    entry_points=[
        MessageHandler(filters.Regex(r"^🗒️ یادداشت‌های روزانه$"), daily_notes_menu),
        CallbackQueryHandler(daily_notes_menu_callback, pattern="^daily_notes_menu$"),
        CallbackQueryHandler(start_add_note, pattern="^daily_note_add$"),
        CallbackQueryHandler(start_edit_title, pattern=r"^daily_note_edit_title_.+$"),
        CallbackQueryHandler(start_edit_body, pattern=r"^daily_note_edit_body_.+$"),
    ],
    states={
        ADD_TITLE: [MessageHandler(filters.TEXT & ~filters.COMMAND, receive_title)],
        ADD_BODY: [MessageHandler(filters.TEXT & ~filters.COMMAND, receive_body)],
        EDIT_VALUE: [MessageHandler(filters.TEXT & ~filters.COMMAND, receive_edit_value)],
    },
    fallbacks=[],
    per_user=True,
    per_chat=True,
)

# Standalone callback handlers (outside conversation)
standalone_handlers = [
    CallbackQueryHandler(list_notes, pattern="^daily_note_list$"),
    CallbackQueryHandler(view_note, pattern=r"^daily_note_view_.+$"),
    CallbackQueryHandler(show_edit_options, pattern=r"^daily_note_edit_[^_]+$"),
    CallbackQueryHandler(confirm_delete, pattern=r"^daily_note_delete_[^_]+$"),
    CallbackQueryHandler(execute_delete, pattern=r"^daily_note_confirm_delete_.+$"),
    CallbackQueryHandler(back_to_admin_main, pattern="^admin_back_to_main$"),
]