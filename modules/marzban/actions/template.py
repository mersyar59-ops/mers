# FILE: modules/marzban/actions/template.py

import logging
import html
from telegram import Update, ReplyKeyboardMarkup, KeyboardButton
from telegram.ext import ContextTypes, ConversationHandler
from telegram.constants import ParseMode

from database.crud import panel_credential as crud_panel
from database.models.panel_credential import PanelType
from .constants import SET_TEMPLATE_USER_PROMPT
from database.crud import template_config as crud_template
from .data_manager import normalize_username
from shared.keyboards import get_panel_management_keyboard
from shared.panel_utils import get_user_data_from_panels as get_user_data
from shared.translator import _, translator

LOGGER = logging.getLogger(__name__)


async def set_template_user_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Start template user configuration for a panel."""
    query = update.callback_query
    await query.answer()

    try:
        panel_id = int(query.data.split('_')[-1])
    except (ValueError, IndexError):
        await query.edit_message_text(_("errors.invalid_callback_data"))
        return ConversationHandler.END

    panel = await crud_panel.get_panel_by_id(panel_id)
    if not panel:
        await query.edit_message_text(_("panel_manager.delete.not_found"))
        return ConversationHandler.END

    context.user_data['template_panel_id'] = panel_id
    context.user_data['template_panel_name'] = panel.name
    context.user_data['template_panel_type'] = panel.panel_type

    template_config_obj = await crud_template.load_template_config(panel_id)
    
    safe_panel_name = html.escape(panel.name)

    # For X-UI panels, ask for Inbound ID
    if panel.panel_type in (PanelType.ALIREZA, PanelType.SANAEI):
        current_inbound = template_config_obj.xui_inbound_id if template_config_obj else None
        current_display = str(current_inbound) if current_inbound else _("marzban_template.not_set")
        
        message = _("marzban_template.xui_inbound_title", panel_name=safe_panel_name)
        message += _("marzban_template.xui_inbound_description")
        message += _("marzban_template.xui_inbound_current", current=current_display)
        message += _("marzban_template.xui_inbound_prompt")
    else:
        # For Marzban and PasarGuard, ask for template user
        current_template = template_config_obj.template_username if template_config_obj else _("marzban_template.not_set")
        
        message = _("marzban_template.title_for_panel", panel_name=f"*{safe_panel_name}*")
        message += "\n" + _("marzban_template.description")
        message += "\n" + _("marzban_template.current_template", template=f"`{current_template}`")
        message += "\n\n" + _("marzban_template.prompt")

    back_text = translator.get("keyboards.panel_management.back_to_settings")
    reply_markup = ReplyKeyboardMarkup(
        [[KeyboardButton(back_text)]],
        resize_keyboard=True,
        is_persistent=True
    )

    try:
        await query.message.delete()
    except Exception:
        pass

    await context.bot.send_message(
        chat_id=update.effective_chat.id,
        text=message,
        reply_markup=reply_markup,
        parse_mode=ParseMode.MARKDOWN
    )

    return SET_TEMPLATE_USER_PROMPT


async def set_template_user_process(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Process template user input."""
    from modules.panel_manager.actions import show_panel_management_menu

    panel_id = context.user_data.get('template_panel_id')
    panel_name = context.user_data.get('template_panel_name', 'Unknown')
    panel_type = context.user_data.get('template_panel_type')

    if not panel_id:
        await update.message.reply_text(_("errors.generic_error_try_again"))
        return ConversationHandler.END

    user_input = update.message.text.strip()
    back_text = translator.get("keyboards.panel_management.back_to_settings")

    if user_input == back_text:
        await update.message.reply_text(_("marzban_template.back_to_panel_menu"))
        await show_panel_management_menu(update, context)
        context.user_data.clear()
        return ConversationHandler.END

    panel = await crud_panel.get_panel_by_id(panel_id)
    safe_panel_name = html.escape(panel_name)

    # For X-UI panels, directly save Inbound ID
    if panel_type in (PanelType.ALIREZA, PanelType.SANAEI):
        try:
            xui_inbound_id = int(user_input)
        except ValueError:
            await update.message.reply_text(
                _("marzban_template.xui_inbound_invalid"),
                parse_mode=ParseMode.MARKDOWN
            )
            return SET_TEMPLATE_USER_PROMPT

        template_config_data = {
            "template_username": f"inbound_{xui_inbound_id}",
            "xui_inbound_id": xui_inbound_id
        }

        LOGGER.info(f"[Template] Saving X-UI inbound config for panel {panel_id}: {template_config_data}")
        await crud_template.save_template_config(panel_id, template_config_data)

        confirmation_message = _("marzban_template.xui_inbound_saved_title", panel_name=safe_panel_name)
        confirmation_message += _("marzban_template.xui_inbound_saved_id", inbound_id=xui_inbound_id)
        confirmation_message += _("marzban_template.xui_inbound_saved_footer")

        await update.message.reply_text(
            confirmation_message,
            reply_markup=await get_panel_management_keyboard(),
            parse_mode=ParseMode.MARKDOWN
        )

        context.user_data.clear()
        return ConversationHandler.END

    # For Marzban and PasarGuard
    username = normalize_username(user_input)
    await update.message.reply_text(
        _("marzban_template.checking_user", username=f"`{username}`"),
        parse_mode=ParseMode.MARKDOWN
    )

    user_data = await get_user_data(username, panel_id)
    if not user_data:
        await update.message.reply_text(
            _("marzban_template.user_not_found", username=f"`{username}`"),
            parse_mode=ParseMode.MARKDOWN
        )
        return SET_TEMPLATE_USER_PROMPT

    if panel_type == PanelType.MARZBAN:
        proxies = user_data.get("proxies")
        inbounds = user_data.get("inbounds")
        proxy_settings = user_data.get("proxy_settings")
        group_ids = user_data.get("group_ids")
        
        if proxies and inbounds:
            template_config_data = {
                "template_username": username,
                "proxies": proxies,
                "inbounds": inbounds
            }
        elif proxy_settings and group_ids:
            template_config_data = {
                "template_username": username,
                "proxy_settings": proxy_settings,
                "group_ids": group_ids
            }
        else:
            await update.message.reply_text(
                _("marzban_template.validation_error", username=f"`{username}`"),
                parse_mode=ParseMode.MARKDOWN
            )
            return SET_TEMPLATE_USER_PROMPT

    elif panel_type == PanelType.PASARGUARD:
        proxy_settings = user_data.get("proxy_settings")
        group_ids = user_data.get("group_ids")
        
        if not proxy_settings or not group_ids:
            await update.message.reply_text(
                _("marzban_template.validation_error", username=f"`{username}`"),
                parse_mode=ParseMode.MARKDOWN
            )
            return SET_TEMPLATE_USER_PROMPT
        
        template_config_data = {
            "template_username": username,
            "proxy_settings": proxy_settings,
            "group_ids": group_ids
        }

    else:
        await update.message.reply_text(_("marzban_template.unsupported_panel_type"))
        return ConversationHandler.END

    LOGGER.info(f"[Template] Saving new template config for panel {panel_id}: {template_config_data}")
    await crud_template.save_template_config(panel_id, template_config_data)

    confirmation_message = _("marzban_template.success_title_for_panel", panel_name=f"*{safe_panel_name}*")
    confirmation_message += _("marzban_template.success_username", username=f"`{username}`")

    if panel_type == PanelType.MARZBAN:
        if "inbounds" in template_config_data:
            confirmation_message += _("marzban_template.success_inbounds", count=f"`{len(template_config_data['inbounds'])}`")
            confirmation_message += _("marzban_template.success_proxies", count=f"`{len(template_config_data['proxies'])}`")
        elif "group_ids" in template_config_data:
            confirmation_message += f"\n📦 Groups: `{len(template_config_data['group_ids'])}`"
            confirmation_message += f"\n🔧 Proxy Settings: `{len(template_config_data['proxy_settings'])}`"

    elif panel_type == PanelType.PASARGUARD:
        confirmation_message += f"\n📦 Groups: `{len(template_config_data['group_ids'])}`"
        confirmation_message += f"\n🔧 Proxy Settings: `{len(template_config_data['proxy_settings'])}`"

    confirmation_message += _("marzban_template.success_footer")

    await update.message.reply_text(
        confirmation_message,
        reply_markup=await get_panel_management_keyboard(),
        parse_mode=ParseMode.MARKDOWN
    )

    context.user_data.clear()
    return ConversationHandler.END

async def delete_template_user(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Delete template config for a panel."""
    query = update.callback_query
    await query.answer()

    try:
        panel_id = int(query.data.split('_')[-1])
    except (ValueError, IndexError):
        await query.edit_message_text(_("errors.invalid_callback_data"))
        return

    panel = await crud_panel.get_panel_by_id(panel_id)
    if not panel:
        await query.edit_message_text(_("panel_manager.delete.not_found"))
        return

    safe_panel_name = html.escape(panel.name)

    template_config_obj = await crud_template.load_template_config(panel_id)
    if not template_config_obj:
        await query.edit_message_text(
            _("marzban_template.no_template_to_delete", panel_name=safe_panel_name),
            parse_mode=ParseMode.HTML
        )
        return

    deleted = await crud_template.delete_template_config(panel_id)

    if deleted:
        await query.edit_message_text(
            _("marzban_template.delete_success", panel_name=safe_panel_name),
            parse_mode=ParseMode.HTML
        )
    else:
        await query.edit_message_text(
            _("marzban_template.delete_failed", panel_name=safe_panel_name),
            parse_mode=ParseMode.HTML
        )