import io
import qrcode
import logging
from telegram import Update, InlineKeyboardMarkup, InlineKeyboardButton, InputMediaPhoto
from telegram.ext import ContextTypes
from telegram.constants import ParseMode

from shared.panel_utils import _get_api_for_panel
from database.crud import panel_credential as crud_panel
from database.crud import user_note as crud_user_note
from shared.translator import translator

LOGGER = logging.getLogger(__name__)

CALLBACK_PREFIX = "service_cfgnav"


def _build_nav_keyboard(panel_id: int, username: str, idx: int, total: int) -> InlineKeyboardMarkup:
    rows = []
    nav = []

    # ◀ قبلی
    if idx >= 0:
        prev_idx = -1 if idx == 0 else idx - 1
        nav.append(
            InlineKeyboardButton(
                translator.get("customer.config_stepper.btn_back"),
                callback_data=f"{CALLBACK_PREFIX}:{panel_id}:{username}:{prev_idx}"
            )
        )

    # 🔗 لینک اشتراک
    if idx >= 0:
        nav.append(
            InlineKeyboardButton(
                translator.get("customer.config_stepper.btn_back_to_sub"),
                callback_data=f"{CALLBACK_PREFIX}:{panel_id}:{username}:-1"
            )
        )

    # ▶ بعدی
    if idx < total - 1:
        next_idx = 0 if idx == -1 else idx + 1
        text = (
            translator.get("customer.config_stepper.btn_get_configs")
            if idx == -1
            else translator.get("customer.config_stepper.btn_next")
        )
        nav.append(
            InlineKeyboardButton(
                text,
                callback_data=f"{CALLBACK_PREFIX}:{panel_id}:{username}:{next_idx}"
            )
        )

    if nav:
        rows.append(nav)

    rows.append([
        InlineKeyboardButton(
            translator.get("keyboards.deeplink_targets.my_services"),
            callback_data="customer_my_services"
        )
    ])
    return InlineKeyboardMarkup(rows)


def _build_caption(panel_name, username, volume_text, duration_days, link, is_sub, idx, total):
    cap = translator.get("financials_payment.user_creation_success_message_title")
    cap += translator.get("financials_payment.user_creation_success_message_location", location=f"*{panel_name}*")
    cap += translator.get("financials_payment.user_creation_success_message_username", username=f"`{username}`")
    cap += translator.get("financials_payment.user_creation_success_message_volume", volume=volume_text)
    cap += translator.get("financials_payment.user_creation_success_message_duration", duration=duration_days)

    if is_sub:
        cap += translator.get("financials_payment.user_creation_success_connection_intro")
        cap += f"\n\n`{link}`"
        cap += "\n\n" + translator.get("customer.config_stepper.sub_link_warning")


    else:
        cap += "\n\n" + translator.get(
            "customer.config_stepper.hint_config_index",
            current=idx + 1,
            total=total
        )
        cap += f"\n`{link}`\n"

    return cap


async def handle_service_cfgnav(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()

    try:
        _, panel_id, username, idx = q.data.split(":", 3)
        panel_id = int(panel_id)
        idx = int(idx)
    except Exception:
        return

    panel = await crud_panel.get_panel_by_id(panel_id)
    if not panel:
        return

    note = await crud_user_note.get_user_note(username)
    duration_days = int(getattr(note, "subscription_duration", 0) or 0)
    data_limit = int(getattr(note, "subscription_data_limit_gb", 0) or 0)
    volume_text = translator.get("marzban_display.unlimited") if data_limit == 0 else f"{data_limit} گیگابایت"

    api = await _get_api_for_panel(panel_id)
    if not api:
        await q.answer(translator.get("customer.config_stepper.panel_error"), show_alert=True)
        return

    user_data = await api.get_user_data(username)
    if not user_data or "error" in user_data:
        await q.answer(translator.get("customer.config_stepper.connection_error"), show_alert=True)
        return

    sub_url = user_data.get("subscription_url") or ""
    links = user_data.get("links") or []
    if not isinstance(links, list):
        links = []

    total = len(links)

    if idx < 0:
        link = sub_url
        is_sub = True
        nav_idx = -1
    else:
        if idx >= total:
            idx = 0
        link = links[idx]
        is_sub = False
        nav_idx = idx

    if not link:
        return

    qr = qrcode.make(link)
    bio = io.BytesIO()
    bio.name = "qr.png"
    qr.save(bio, "PNG")
    bio.seek(0)

    caption = _build_caption(
        panel.name, username, volume_text, duration_days,
        link, is_sub, max(nav_idx, 0), max(total, 1)
    )

    keyboard = _build_nav_keyboard(panel_id, username, nav_idx, total)
    media = InputMediaPhoto(bio, caption=caption, parse_mode=ParseMode.MARKDOWN)

    await q.edit_message_media(media=media, reply_markup=keyboard)
