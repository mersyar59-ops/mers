# --- START OF FILE modules/marzban/actions/note.py ---
import math
import logging
from decimal import Decimal
from telegram import Update, InlineKeyboardMarkup, InlineKeyboardButton
from telegram.ext import ContextTypes, ConversationHandler
from telegram.constants import ParseMode
from telegram.helpers import escape_markdown

from .data_manager import normalize_username
from shared.keyboards import get_user_management_keyboard
from shared import panel_utils
from database.crud import user_note as crud_user_note

LOGGER = logging.getLogger(__name__)

GET_DURATION, GET_DATA_LIMIT, GET_PRICE, GET_IP_LIMIT = range(4)
USERS_PER_PAGE = 10


async def prompt_for_note_details(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    LOGGER.critical("!!!!!! [NOTE DEBUG] Entering prompt_for_note_details (Step 1) !!!!!!")
    from shared.translator import _

    query = update.callback_query
    await query.answer()
    username = normalize_username(query.data.split('_', 1)[1])
    context.user_data['note_username'] = username
    context.user_data['note_details'] = {}

    current_note = await crud_user_note.get_user_note(username)
    undefined_str = _("marzban.marzban_note.undefined")

    current_duration = current_note.subscription_duration if current_note and current_note.subscription_duration is not None else undefined_str
    current_datalimit = current_note.subscription_data_limit_gb if current_note and current_note.subscription_data_limit_gb is not None else undefined_str
    current_price = f"{current_note.subscription_price:,}" if current_note and current_note.subscription_price is not None else undefined_str
    username_md = escape_markdown(username, version=2)

    message = _("marzban.marzban_note.title", username=username_md)
    message += _("marzban.marzban_note.current_duration", duration=current_duration)
    message += _("marzban.marzban_note.current_datalimit", datalimit=current_datalimit)
    message += _("marzban.marzban_note.current_price", price=current_price)
    message += _("marzban.marzban_note.step1_ask_duration")

    keyboard = []
    if current_note and any([current_note.subscription_duration, current_note.subscription_data_limit_gb, current_note.subscription_price]):
        keyboard.append([InlineKeyboardButton(_("marzban.marzban_note.button_delete_note"), callback_data=f"delete_note_{username}")])

    await query.edit_message_text(message, reply_markup=InlineKeyboardMarkup(keyboard) if keyboard else None, parse_mode=ParseMode.MARKDOWN_V2)
    return GET_DURATION


async def get_duration_and_ask_for_data_limit(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    LOGGER.critical("!!!!!! [NOTE DEBUG] Entering get_duration_and_ask_for_data_limit (Step 2) !!!!!!")
    from shared.translator import _
    try:
        duration = int(update.message.text)
        if duration <= 0:
            await update.message.reply_text(_("marzban.marzban_note.duration_must_be_positive")); return GET_DURATION
    except (ValueError, TypeError):
        await update.message.reply_text(_("marzban.marzban_note.invalid_number_input")); return GET_DURATION

    if 'note_details' not in context.user_data:
        context.user_data['note_details'] = {}
    context.user_data['note_details']['duration'] = duration
    message = _("marzban.marzban_note.duration_saved", duration=duration) + _("marzban.marzban_note.step2_ask_datalimit")
    await update.message.reply_text(message, parse_mode=ParseMode.HTML)
    return GET_DATA_LIMIT


async def get_data_limit_and_ask_next(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Gets data limit, then asks for IP limit (if unlimited) or calculates price."""
    from shared.translator import _
    try:
        data_limit = int(update.message.text)
        if data_limit < 0:
            await update.message.reply_text(_("marzban.marzban_note.datalimit_cannot_be_negative")); return GET_DATA_LIMIT
    except (ValueError, TypeError):
        await update.message.reply_text(_("marzban.marzban_note.invalid_number_input")); return GET_DATA_LIMIT

    if 'note_details' not in context.user_data:
        context.user_data['note_details'] = {}
    context.user_data['note_details']['data_limit_gb'] = data_limit

    if data_limit == 0:
        # Unlimited plan - ask for IP limit
        message = _("marzban.marzban_note.datalimit_saved", datalimit=data_limit)
        message += "\n\n👥 *تعداد کاربر (IP) را وارد کنید:*\n"
        message += "▪️ عددی بین 1 تا 10\n"
        message += "▪️ مثال: 1 (تک کاربره)"
        await update.message.reply_text(message, parse_mode=ParseMode.MARKDOWN)
        return GET_IP_LIMIT
    else:
        # Volume plan - calculate price automatically
        from shared.financial_utils import calculate_custom_price
        from database.crud import marzban_link as crud_marzban_link
        duration = context.user_data['note_details'].get('duration', 30)
        username = context.user_data.get('note_username')
        panel_id = None
        if username:
            link = await crud_marzban_link.get_link_with_panel_by_username(username)
            panel_id = link.panel_id if link else context.user_data.get('selected_panel_id')
        if not panel_id:
            panel_id = context.user_data.get('selected_panel_id')
        suggested_price = await calculate_custom_price(data_limit, duration, panel_id=panel_id)
        context.user_data['note_details']['suggested_price'] = suggested_price

        message = _("marzban.marzban_note.datalimit_saved", datalimit=data_limit)
        message += f"\n\n💰 *قیمت پیشنهادی:* `{suggested_price:,}` تومان"
        message += "\n\n" + _("marzban.marzban_note.step3_ask_price")
        message += "\n\n💡 _برای قبول قیمت پیشنهادی، عدد 0 بزنید_"
        await update.message.reply_text(message, parse_mode=ParseMode.MARKDOWN)
        return GET_PRICE


async def get_ip_limit_and_ask_price(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Gets IP limit for unlimited plans, finds matching plan, suggests price."""
    from shared.translator import _
    from database.crud import unlimited_plan as crud_unlimited

    try:
        ip_limit = int(update.message.text)
        if ip_limit < 1 or ip_limit > 10:
            await update.message.reply_text("❌ تعداد کاربر باید بین 1 تا 10 باشد.")
            return GET_IP_LIMIT
    except (ValueError, TypeError):
        await update.message.reply_text(_("marzban.marzban_note.invalid_number_input"))
        return GET_IP_LIMIT

    context.user_data['note_details']['ip_limit'] = ip_limit

    # Find matching unlimited plan
    duration = context.user_data['note_details'].get('duration', 30)
    all_plans = await crud_unlimited.get_all_unlimited_plans()

    matched_plan = None
    for plan in all_plans:
        if plan.duration_days == duration and plan.max_ips == ip_limit:
            matched_plan = plan
            break

    suggested_price = 0
    if matched_plan:
        suggested_price = matched_plan.price
        context.user_data['note_details']['unlimited_plan_id'] = matched_plan.id
        message = f"✅ تعداد کاربر: **{ip_limit}** ثبت شد.\n"
        message += f"📋 پلن مطابق: **{matched_plan.plan_name}**\n"
        message += f"💰 قیمت پیشنهادی: `{suggested_price:,}` تومان\n\n"
    else:
        message = f"✅ تعداد کاربر: **{ip_limit}** ثبت شد.\n"
        message += f"⚠️ پلن نامحدود مطابق ({duration} روزه / {ip_limit} کاربره) پیدا نشد.\n\n"

    context.user_data['note_details']['suggested_price'] = suggested_price
    message += _("marzban.marzban_note.step3_ask_price")
    message += "\n\n💡 _برای قبول قیمت پیشنهادی، عدد 0 بزنید_"
    await update.message.reply_text(message, parse_mode=ParseMode.MARKDOWN)
    return GET_PRICE


async def get_price_and_save_note(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    from shared.translator import _
    from config import config

    username = context.user_data.get('note_username')
    if not username:
        if update.effective_user.id in config.AUTHORIZED_USER_IDS:
            reply_markup = get_user_management_keyboard()
        else:
            from modules.support_panel.actions import show_support_menu
            await show_support_menu(update, context)
            return ConversationHandler.END
        await update.message.reply_text(_("marzban_modify_user.conversation_expired"), reply_markup=reply_markup)
        return ConversationHandler.END

    try:
        price = int(update.message.text)
        if price < 0:
            await update.message.reply_text(_("marzban.marzban_note.price_cannot_be_negative")); return GET_PRICE
    except (ValueError, TypeError):
        await update.message.reply_text(_("marzban.marzban_note.invalid_number_input")); return GET_PRICE

    note_details = context.user_data.get('note_details', {})

    # If price is 0, use suggested price
    if price == 0:
        price = note_details.get('suggested_price', 0)

    await crud_user_note.create_or_update_user_note(
        marzban_username=username,
        price=Decimal(price),
        duration=note_details.get('duration'),
        data_limit_gb=note_details.get('data_limit_gb'),
        ip_limit=note_details.get('ip_limit'),
        unlimited_plan_id=note_details.get('unlimited_plan_id'),
    )

    user_id = update.effective_user.id

    if user_id in config.AUTHORIZED_USER_IDS:
        reply_markup = get_user_management_keyboard()
    else:
        reply_markup = None

    await update.message.reply_text(
        _("marzban.marzban_note.note_saved_successfully", username=f"`{username}`"),
        parse_mode=ParseMode.MARKDOWN,
        reply_markup=reply_markup
    )

    if user_id not in config.AUTHORIZED_USER_IDS:
        from modules.support_panel.actions import show_support_menu
        await show_support_menu(update, context)

    context.user_data.clear()
    return ConversationHandler.END


async def delete_note_from_prompt(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    from shared.translator import _

    query = update.callback_query
    await query.answer(_("marzban.marzban_note.note_deleted_successfully"), show_alert=True)
    username = normalize_username(query.data.split('_', 2)[2])

    await crud_user_note.delete_user_note(username)

    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton(_("marzban.marzban_display.back_to_subs_list"), callback_data="list_subs_page_1")]
    ])
    await query.edit_message_text(
        _("marzban.marzban_note.note_deleted_message", username=f"`{username}`"),
        reply_markup=keyboard, parse_mode=ParseMode.MARKDOWN
    )
    context.user_data.clear()
    return ConversationHandler.END


async def list_users_with_subscriptions(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    from shared.translator import _

    query = update.callback_query
    page = 1

    if query:
        await query.answer()
        if query.data.startswith('list_subs_page_'): page = int(query.data.split('_')[-1])
        message_to_edit = query.message
    else:
        message_to_edit = await update.message.reply_text(_("marzban.marzban_note.loading_subscriptions"))

    all_notes_obj = await crud_user_note.get_all_users_with_notes()
    marzban_users = await panel_utils.get_all_users_from_all_panels()

    if marzban_users is None:
        await message_to_edit.edit_text(_("marzban.marzban_display.panel_connection_error")); return

    marzban_usernames = {normalize_username(u['username']) for u in marzban_users if u.get('username')}
    valid_notes = sorted(
        [note for note in all_notes_obj if normalize_username(note.username) in marzban_usernames],
        key=lambda x: x.username.lower()
    )

    if not valid_notes:
        await message_to_edit.edit_text(_("marzban.marzban_note.no_active_subscriptions")); return

    total_pages = math.ceil(len(valid_notes) / USERS_PER_PAGE)
    page = max(1, min(page, total_pages))
    page_notes = valid_notes[(page - 1) * USERS_PER_PAGE : page * USERS_PER_PAGE]

    keyboard_rows = []
    it = iter(page_notes)
    for note1 in it:
        row = [InlineKeyboardButton(_("marzban.marzban_note.button_user_prefix", username=note1.username), callback_data=f"user_details_{note1.username}_subs_{page}")]
        try:
            note2 = next(it)
            row.append(InlineKeyboardButton(_("marzban.marzban_note.button_user_prefix", username=note2.username), callback_data=f"user_details_{note2.username}_subs_{page}"))
        except StopIteration:
            pass
        keyboard_rows.append(row)

    nav_row = []
    if page > 1: nav_row.append(InlineKeyboardButton(_("marzban.marzban_display.pagination_prev"), callback_data=f"list_subs_page_{page - 1}"))
    if total_pages > 1: nav_row.append(InlineKeyboardButton(f"{page}/{total_pages}", callback_data="noop"))
    if page < total_pages: nav_row.append(InlineKeyboardButton(_("marzban.marzban_display.pagination_next"), callback_data=f"list_subs_page_{page + 1}"))
    if nav_row: keyboard_rows.append(nav_row)
    keyboard_rows.append([InlineKeyboardButton(_("marzban.marzban_display.pagination_close"), callback_data="close_pagination")])

    message_parts = [_("marzban.marzban_note.subscriptions_list_title")]
    undefined_str = _("marzban.marzban_note.undefined")
    for note in page_notes:
        price = note.subscription_price
        line = _("marzban.marzban_note.subscription_list_item",
                username=note.username,
                duration=note.subscription_duration or undefined_str,
                datalimit=note.subscription_data_limit_gb or undefined_str,
                price=f"{price:,}" if price is not None else undefined_str)
        message_parts.append(line)

    await message_to_edit.edit_text("\n\n".join(message_parts), reply_markup=InlineKeyboardMarkup(keyboard_rows), parse_mode=ParseMode.MARKDOWN)

# --- END OF FILE modules/marzban/actions/note.py ---