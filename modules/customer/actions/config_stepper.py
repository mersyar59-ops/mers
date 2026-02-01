# FILE: modules/customer/actions/config_stepper.py

import io
import qrcode
import logging
from telegram import Update, InlineKeyboardMarkup, InlineKeyboardButton
from telegram.ext import ContextTypes
from telegram.constants import ParseMode
from telegram import InputMediaPhoto

from shared.panel_utils import _get_api_for_panel
from database.crud import panel_credential as crud_panel
from database.crud import user_note as crud_user_note
from shared.translator import translator

LOGGER = logging.getLogger(__name__)


def _build_nav_keyboard(panel_id: int, username: str, idx: int, total: int) -> InlineKeyboardMarkup:
    from shared.translator import translator

    rows = []
    nav_row = []

    # 🔗 دکمه لینک اشتراک (جایگزین قبلی)
    if idx >= 0:
        nav_row.append(
            InlineKeyboardButton(
                translator.get("customer.config_stepper.btn_back_to_sub"),
                callback_data=f"cfgnav:{panel_id}:{username}:-1"
            )
        )

    # ➡️ دکمه بعدی
    if idx < total - 1:
        if idx == -1:
            next_text = translator.get("customer.config_stepper.btn_get_configs")
            next_idx = 0
        else:
            next_text = translator.get("customer.config_stepper.btn_next")
            next_idx = idx + 1

        nav_row.append(
            InlineKeyboardButton(
                next_text,
                callback_data=f"cfgnav:{panel_id}:{username}:{next_idx}"
            )
        )

    if nav_row:
        rows.append(nav_row)

    # راهنمای اتصال (همیشه)
    rows.append([
        InlineKeyboardButton(
            translator.get("keyboards.inline_keyboards.general.connection_guide"),
            callback_data="show_connection_guides"
        )
    ])

    return InlineKeyboardMarkup(rows)


def _build_caption(panel_name: str, username: str, volume_text: str, duration_days: int, link: str, is_sub: bool, idx: int, total: int) -> str:
    """Build caption for config/sub display."""
    caption = translator.get("financials_payment.user_creation_success_message_title")
    caption += translator.get("financials_payment.user_creation_success_message_location", location=f"*{panel_name}*")
    caption += translator.get("financials_payment.user_creation_success_message_username", username=f"`{username}`")
    caption += translator.get("financials_payment.user_creation_success_message_volume", volume=volume_text)
    caption += translator.get("financials_payment.user_creation_success_message_duration", duration=duration_days)

    if is_sub:
        caption += translator.get("financials_payment.user_creation_success_connection_intro")
        caption += f"\n`{link}`\n"
        caption += "\n\n" + translator.get("customer.config_stepper.hint_get_configs")
        caption += translator.get("financials_payment.user_creation_success_link_guide")
        caption += translator.get("financials_payment.user_creation_success_qr_guide")
    else:
        caption += "\n\n" + translator.get("customer.config_stepper.hint_config_index", current=idx + 1, total=total)
        caption += f"\n`{link}`\n"

    return caption


async def handle_cfgnav(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle config navigation callback."""
    query = update.callback_query
    await query.answer()

    try:
        _, panel_id_str, username, idx_str = (query.data or "").split(":", 3)
        panel_id = int(panel_id_str)
        idx = int(idx_str)
    except Exception as e:
        LOGGER.warning(f"Invalid cfgnav callback data: {query.data}, error: {e}")
        return

    panel = await crud_panel.get_panel_by_id(panel_id)
    if not panel:
        LOGGER.warning(f"Panel not found: {panel_id}")
        return

    note = await crud_user_note.get_user_note(username)
    duration_days = int(getattr(note, "subscription_duration", 0) or 0)
    data_limit_gb = int(getattr(note, "subscription_data_limit_gb", 0) or 0)
    volume_text = translator.get("marzban_display.unlimited") if data_limit_gb == 0 else f"{data_limit_gb} گیگابایت"

    api = await _get_api_for_panel(panel_id)
    if not api:
        LOGGER.warning(f"Could not get API for panel: {panel_id}")
        return

    user_data = await api.get_user_data(username) or {}
    sub_url = user_data.get("subscription_url") or ""
    links = user_data.get("links") or []
    if not isinstance(links, list):
        links = []

    total = len(links)

    # idx = -1 => show SUB link
    if idx < 0:
        link = sub_url
        is_sub = True
        nav_idx = -1
    else:
        if idx >= total:
            idx = 0
        link = links[idx] if links else ""
        is_sub = False
        nav_idx = idx

    if not link:
        LOGGER.warning(f"No link found for user {username}, idx {idx}")
        return

    # Generate QR code
    qr_image = qrcode.make(link)
    bio = io.BytesIO()
    bio.name = "qrcode.png"
    qr_image.save(bio, "PNG")
    bio.seek(0)

    # Build caption and keyboard
    display_total = total if total > 0 else 1
    caption = _build_caption(panel.name, username, volume_text, duration_days, link, is_sub, max(nav_idx, 0), display_total)
    reply_markup = _build_nav_keyboard(panel_id, username, nav_idx, total)

    media = InputMediaPhoto(media=bio, caption=caption, parse_mode=ParseMode.MARKDOWN)

    try:
        await query.edit_message_media(media=media, reply_markup=reply_markup)
    except Exception as e:
        LOGGER.warning(f"edit_message_media failed: {e}")