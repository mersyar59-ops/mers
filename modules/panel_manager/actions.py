# FILE: modules/panel_manager/actions.py

import logging
from telegram import Update, InlineKeyboardMarkup, InlineKeyboardButton
from telegram.ext import ContextTypes, ConversationHandler
from telegram.constants import ParseMode
import html
from database.models.panel_credential import PanelType
from shared.translator import translator
from database.crud import panel_credential as crud_panel
from database.crud import marzban_link as crud_marzban_link
from shared.keyboards import (
    get_panel_management_keyboard,
    get_panel_type_selection_keyboard,
    get_back_to_main_menu_keyboard,
)
from shared.callbacks import cancel_and_remove_message

LOGGER = logging.getLogger(__name__)

# States for conversations
MANAGE_PANEL_MENU = 100
SET_SUB_DOMAIN = 201
SET_SUB_PORT = 200
SET_SUB_BASE_URL = 202
SELECT_PANEL_TYPE, GET_PANEL_NAME, GET_API_URL, GET_USERNAME, GET_PASSWORD = range(5)



async def show_panel_management_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Displays the dynamic panel list ReplyKeyboard and enters the conversation."""
    await update.message.reply_text(
        translator.get("panel_manager.list.title_select_reply"),
        reply_markup=await get_panel_management_keyboard()
    )
    return MANAGE_PANEL_MENU


# --- Add Panel Conversation ---
async def start_add_panel_conv(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Starts the add panel conversation."""
    context.user_data['new_panel'] = {}
    await update.message.reply_text(
        translator.get("panel_manager.add.prompt_type"),
        reply_markup=get_panel_type_selection_keyboard()
    )
    return SELECT_PANEL_TYPE


async def select_panel_type(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Handles panel type selection callback."""
    query = update.callback_query
    await query.answer()
    panel_type_str = query.data.replace("add_panel_type_", "")

    if panel_type_str == "marzban":
        context.user_data['new_panel']['panel_type'] = PanelType.MARZBAN
    elif panel_type_str == "alireza":
        context.user_data['new_panel']['panel_type'] = PanelType.ALIREZA
    elif panel_type_str == "sanaei":
        context.user_data['new_panel']['panel_type'] = PanelType.SANAEI
    elif panel_type_str == "pasarguard":
        context.user_data['new_panel']['panel_type'] = PanelType.PASARGUARD
    else:
        await query.edit_message_text("Unknown panel type")
        return ConversationHandler.END

    await query.edit_message_text(translator.get("panel_manager.add.prompt_name"))
    return GET_PANEL_NAME


async def get_panel_name(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Gets panel name from user input."""
    text = update.message.text.strip()

    # Check if user clicked back button
    if text == translator.get("keyboards.general.back_to_main_menu"):
        return await cancel_add_panel(update, context)

    context.user_data['new_panel']['name'] = text

    panel_type = context.user_data['new_panel'].get('panel_type')

    if panel_type == PanelType.MARZBAN:
        prompt_key = "panel_manager.add.prompt_url_marzban"
    elif panel_type in (PanelType.ALIREZA, PanelType.SANAEI):
        prompt_key = "panel_manager.add.prompt_url_xui"
    elif panel_type == PanelType.PASARGUARD:
        prompt_key = "panel_manager.add.prompt_url_pasarguard"
    else:
        prompt_key = "panel_manager.add.prompt_url"

    await update.message.reply_text(
        translator.get(prompt_key),
        reply_markup=get_back_to_main_menu_keyboard(),
    )
    return GET_API_URL


async def get_api_url(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Gets API URL from user input."""
    text = update.message.text.strip()

    if text == translator.get("keyboards.general.back_to_main_menu"):
        return await cancel_add_panel(update, context)

    api_url = text
    if not api_url.startswith("http"):
        api_url = f"https://{api_url}"
    context.user_data['new_panel']['api_url'] = api_url

    await update.message.reply_text(
        translator.get("panel_manager.add.prompt_username"),
        reply_markup=get_back_to_main_menu_keyboard(),
    )
    return GET_USERNAME


async def get_username(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Gets username from user input."""
    text = update.message.text.strip()

    if text == translator.get("keyboards.general.back_to_main_menu"):
        return await cancel_add_panel(update, context)

    context.user_data['new_panel']['username'] = text

    await update.message.reply_text(
        translator.get("panel_manager.add.prompt_password"),
        reply_markup=get_back_to_main_menu_keyboard(),
    )
    return GET_PASSWORD


async def get_password_and_save(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Gets password and saves the new panel."""
    text = update.message.text.strip()

    if text == translator.get("keyboards.general.back_to_main_menu"):
        return await cancel_add_panel(update, context)

    # Check panel type
    panel_data = context.user_data.get("new_panel", {})
    panel_type = panel_data.get("panel_type")
    if not panel_type:
        LOGGER.error(f"get_password_and_save: panel_type is missing in user_data: {panel_data}")
        await update.message.reply_text(
            translator.get("panel_manager.add.panel_type_missing"),
            reply_markup=await get_panel_management_keyboard(),
        )
        context.user_data.clear()
        return ConversationHandler.END

    panel_data["password"] = text

    new_panel = await crud_panel.add_panel(panel_data)
    if new_panel:
        message_text = translator.get(
            "panel_manager.add.success",
            name=new_panel.name,
            type=new_panel.panel_type if isinstance(new_panel.panel_type, str) else new_panel.panel_type.value,
        )
        await update.message.reply_text(
            message_text,
            reply_markup=await get_panel_management_keyboard(),
        )
    else:
        await update.message.reply_text(
            translator.get("panel_manager.add.db_error"),
            reply_markup=await get_panel_management_keyboard(),
        )

    context.user_data.clear()
    return ConversationHandler.END


async def cancel_add_panel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Cancels the add panel conversation."""
    context.user_data.clear()
    if update.callback_query:
        await update.callback_query.answer()
        await update.callback_query.edit_message_text(translator.get("general.operation_cancelled"))
    return ConversationHandler.END


async def select_panel_from_reply(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handles a click on a panel name by querying the DB and shows the inline management menu."""
    panel_name = update.message.text

    # If we're editing panel info, handle it here
    if 'edit_panel_step' in context.user_data:
        step = context.user_data['edit_panel_step']
        panel_id = context.user_data.get('edit_panel_id')
        text = panel_name.strip()

        # Cancel edit if user clicked a keyboard button instead of entering data
        is_menu_button = await crud_panel.get_panel_by_name(text) is not None
        if is_menu_button or text == translator.get("keyboards.panel_management.add_panel") or text == translator.get("keyboards.panel_management.back_to_settings") or text == translator.get("keyboards.general.back_to_main_menu"):
            context.user_data.pop('edit_panel_step', None)
            context.user_data.pop('edit_panel_id', None)
            context.user_data.pop('edit_panel_new_name', None)
            context.user_data.pop('edit_panel_new_url', None)
            context.user_data.pop('edit_panel_new_user', None)
            # Fall through to normal handling below
        elif step == 'name':
            context.user_data['edit_panel_new_name'] = text
            context.user_data['edit_panel_step'] = 'url'
            panel = await crud_panel.get_panel_by_id(panel_id)
            await update.message.reply_text(
                f"مرحله ۲/۴: <b>آدرس جدید</b> را وارد کنید:\n"
                f"(اگر تغییر نمیکنه، همین رو بفرستید: <code>{panel.api_url}</code>)",
                parse_mode=ParseMode.HTML
            )
            return

        elif step == 'url':
            if not text.startswith(('http://', 'https://')):
                await update.message.reply_text(
                    "❌ آدرس باید با http:// یا https:// شروع شود.\nدوباره وارد کنید:"
                )
                return
            context.user_data['edit_panel_new_url'] = text.rstrip('/')
            context.user_data['edit_panel_step'] = 'username'
            await update.message.reply_text(
              "مرحله ۳/۴: <b>یوزرنیم جدید</b> را وارد کنید:\n"
                "(اگر تغییر نمیکنه، یوزرنیم فعلی رو بفرستید)",
                parse_mode=ParseMode.HTML
            )
            return

        elif step == 'username':
            context.user_data['edit_panel_new_user'] = text
            context.user_data['edit_panel_step'] = 'password'
            await update.message.reply_text(
              "مرحله ۴/۴: <b>پسورد جدید</b> را وارد کنید:\n"
                "(اگر تغییر نمیکنه، پسورد فعلی رو بفرستید)",
                parse_mode=ParseMode.HTML
            )
            return

        elif step == 'password':
            new_url = context.user_data.get('edit_panel_new_url')
            new_user = context.user_data.get('edit_panel_new_user')
            new_pass = text

            panel = await crud_panel.get_panel_by_id(panel_id)
            if not panel:
                await update.message.reply_text(translator.get("panel_manager.delete.not_found"))
                context.user_data.pop('edit_panel_step', None)
                context.user_data.pop('edit_panel_id', None)
                return

            old_url = panel.api_url
            old_user = panel.username

            from database.engine import get_session
            from sqlalchemy import update as sql_update
            from database.models.panel_credential import PanelCredential

            new_name = context.user_data.get('edit_panel_new_name', panel.name)

            async with get_session() as session:
                await session.execute(
                    sql_update(PanelCredential)
                    .where(PanelCredential.id == panel_id)
                    .values(
                        name=new_name,
                        api_url=new_url,
                        username=new_user,
                        password=new_pass
                    )
                )
                await session.commit()

            import database.crud.panel_credential as pc
            pc._panel_cache = None
            pc._cache_timestamp = 0

            # Cleanup
            context.user_data.pop('edit_panel_step', None)
            context.user_data.pop('edit_panel_id', None)
            context.user_data.pop('edit_panel_new_url', None)
            context.user_data.pop('edit_panel_new_user', None)

            await update.message.reply_text(
                f"✅ <b>اطلاعات پنل بروزرسانی شد</b>\n\n"
                f"📛 <b>نام:</b> {html.escape(new_name)}\n"
                f"🌐 <b>آدرس:</b> <code>{new_url}</code>\n"
                f"👤 <b>یوزرنیم:</b> <code>{new_user}</code>\n"
                f"🔑 <b>پسورد:</b> ✅ ذخیره شد\n\n"
                f"برای ادامه، یکی از دکمه‌های زیر را بزنید 👇",
                parse_mode=ParseMode.HTML,
                reply_markup=await get_panel_management_keyboard()
            )
            return

    
    # Query the database directly
    panel = await crud_panel.get_panel_by_name(panel_name)
    
    if not panel:
        await update.message.reply_text(translator.get("panel_manager.delete.not_found"))
        return
        
    panel_id = panel.id
    
    # Test panel status
    test_status_emoji = "✅" if panel.is_test_panel else "❌"
    test_status_text = f'{test_status_emoji} ' + translator.get("keyboards.single_panel_management.test_panel_status")
    
    # Visibility status
    visibility_emoji = "✅" if panel.is_visible else "❌"
    visibility_text = f'{visibility_emoji} {translator.get("panel_manager.buttons.visibility_status")}'

    keyboard = [
        [
            InlineKeyboardButton(
                translator.get("keyboards.single_panel_management.connection_status"),
                callback_data=f"panel_status_{panel_id}"
            ),
            InlineKeyboardButton(
                "✏️ ویرایش آدرس",
                callback_data=f"edit_panel_url_{panel_id}"
            )
        ],
        [
            InlineKeyboardButton(
                translator.get("keyboards.helper_tools.set_template_user"),
                callback_data=f"set_template_{panel_id}"
            ),
            InlineKeyboardButton(
                translator.get("keyboards.helper_tools.delete_template_user"),
                callback_data=f"delete_template_{panel_id}"
            )
        ],
        [
            InlineKeyboardButton(
                test_status_text,
                callback_data=f"toggle_test_panel_{panel_id}"
            ),
            InlineKeyboardButton(
                visibility_text,
                callback_data=f"toggle_visibility_{panel_id}"
            )
        ],
        [
            InlineKeyboardButton(
                translator.get("keyboards.single_panel_management.transfer_users"),
                callback_data=f"transfer_users_{panel_id}"
            ),
            InlineKeyboardButton(
                translator.get("keyboards.single_panel_management.delete_panel"),
                callback_data=f"confirm_delete_panel_{panel_id}"
            )
        ],
        [
            InlineKeyboardButton("❌ بستن", callback_data="cancel_generic")
        ]
    ]

    # SANAEI / ALIREZA → subscription base url + sub port
    if panel.panel_type in (PanelType.ALIREZA, PanelType.SANAEI):
        keyboard.insert(
            3,
            [
                InlineKeyboardButton(
                    "تنظیم ساب (نمونه لینک)",
                    callback_data=f"set_sub_base_url_{panel_id}"
                ),
                InlineKeyboardButton(
                    translator.get("panel_manager.buttons.set_sub_port"),
                    callback_data=f"set_sub_port_{panel_id}"
                ),
            ]
        )

    # MARZBAN / PASARGUARD → subscription settings
    elif panel.panel_type in (PanelType.MARZBAN, PanelType.PASARGUARD):
        keyboard.insert(
            3,
            [InlineKeyboardButton(
                translator.get("panel_manager.buttons.set_subscription"),
                callback_data=f"set_subscription_{panel_id}"
            )]
        )

    message_text = translator.get("panel_manager.single.menu_title_inline", name=html.escape(panel_name))
    
    await update.message.reply_text(
        message_text,
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode=ParseMode.HTML
    )


async def check_panel_connection(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Checks connection to the selected panel."""
    query = update.callback_query
    await query.answer(translator.get("panel_manager.status.checking"), show_alert=False)

    panel_id = int(query.data.split('_')[-1])
    panel = await crud_panel.get_panel_by_id(panel_id)

    if not panel:
        await query.answer(translator.get("panel_manager.delete.not_found"), show_alert=True)
        try:
            await query.message.delete()
        except Exception:
            pass
        return

    credentials = {
        'api_url': panel.api_url,
        'username': panel.username,
        'password': panel.password,
        'sub_port': panel.sub_port,
        'sub_path': panel.sub_path,
    }

    # Convert to string for consistent comparison
    ptype = panel.panel_type if isinstance(panel.panel_type, str) else panel.panel_type.value
    ptype = ptype.upper()

    is_connected = False
    try:
        if ptype == "MARZBAN":
            from core.panel_api.marzban import MarzbanPanel
            api = MarzbanPanel(credentials)
            token = await api._get_token()
            is_connected = token is not None
        
        elif ptype in ["XUI", "X-UI", "ALIREZA", "SANAEI"]:
            from core.panel_api.xui import XUIPanel
            api = XUIPanel(credentials)
            is_connected = await api._login()
        
        elif ptype == "PASARGUARD":
            from core.panel_api.pasarguard import PasarGuardPanel
            api = PasarGuardPanel(credentials)
            token = await api._get_token()
            is_connected = token is not None
        
        else:
            await query.message.reply_text(
                translator.get("panel_manager.status.unsupported_type")
            )
            return
            
    except Exception as e:
        LOGGER.error(f"Connection check failed for panel {panel.name}: {e}")
        is_connected = False

    if is_connected:
        message_text = translator.get("panel_manager.status.success", name=panel.name)
    else:
        message_text = translator.get("panel_manager.status.fail", name=panel.name)

    await query.message.reply_text(message_text)


async def confirm_delete_panel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Shows delete confirmation dialog."""
    query = update.callback_query
    await query.answer()
    
    panel_to_delete_id = int(query.data.split('_')[-1])
    panel_to_delete = await crud_panel.get_panel_by_id(panel_to_delete_id)

    if not panel_to_delete:
        await query.answer(translator.get("panel_manager.delete.not_found"), show_alert=True)
        try:
            await query.message.delete()
        except Exception:
            pass
        return

    links_count = await crud_marzban_link.count_links_for_panel(panel_to_delete_id)

    if links_count > 0:
        text = translator.get(
            "panel_manager.delete.confirm_with_users", 
            name=html.escape(panel_to_delete.name), 
            count=links_count
        )
    else:
        text = translator.get(
            "panel_manager.delete.confirm_no_users", 
            name=html.escape(panel_to_delete.name)
        )
    
    keyboard = [
        [InlineKeyboardButton(
            translator.get("panel_manager.delete.button_yes"), 
            callback_data=f"do_delete_panel_{panel_to_delete_id}"
        )],
        [InlineKeyboardButton(
            translator.get("panel_manager.delete.button_cancel"), 
            callback_data="cancel_generic"
        )]
    ]
    await query.edit_message_text(
        text,
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode=ParseMode.HTML
    )
    return


async def do_delete_panel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Executes panel deletion."""
    query = update.callback_query
    await query.answer()
    
    panel_id = int(query.data.split('_')[-1])
    panel = await crud_panel.get_panel_by_id(panel_id)
    
    if not panel:
        await query.edit_message_text(translator.get("panel_manager.delete.not_found"))
        return
    
    panel_name = panel.name
    
    try:
        # First delete user links
        from database.engine import get_session
        from database.models.marzban_link import MarzbanTelegramLink
        from sqlalchemy import delete
        
        async with get_session() as session:
            stmt = delete(MarzbanTelegramLink).where(MarzbanTelegramLink.panel_id == panel_id)
            await session.execute(stmt)
            await session.commit()
        
        # Then delete the panel
        deleted = await crud_panel.delete_panel(panel_id)
        
        if deleted:
            final_text = translator.get(
                "panel_manager.delete.success_final",
                name=html.escape(panel_name)
            )
            await query.edit_message_text(final_text, parse_mode=ParseMode.HTML)
        else:
            await query.edit_message_text(
                translator.get("panel_manager.delete.fail"),
                parse_mode=ParseMode.HTML
            )
            
    except Exception as e:
        LOGGER.error(f"Error deleting panel {panel_id}: {e}", exc_info=True)
        await query.edit_message_text(
            translator.get("panel_manager.errors.delete_failed", error=str(e))
        )


async def toggle_test_panel_status(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handles the callback to toggle the is_test_panel status."""
    query = update.callback_query
    await query.answer()

    try:
        panel_id = int(query.data.split('_')[-1])
    except (ValueError, IndexError):
        await query.edit_message_text(translator.get("panel_manager.errors.invalid_callback_data"))
        return

    new_status = await crud_panel.toggle_test_panel_status(panel_id)

    if new_status is None:
        await query.answer(translator.get("panel_manager.errors.toggle_failed"), show_alert=True)
        return

    # Rebuild and show the same menu with updated status
    panel = await crud_panel.get_panel_by_id(panel_id)
    if panel:
        class MockMessage:
            def __init__(self, text):
                self.text = text
            async def reply_text(self, text, reply_markup, parse_mode=None):
                await query.message.edit_text(text, reply_markup=reply_markup, parse_mode=parse_mode)
        
        mock_update = type('obj', (object,), {'message': MockMessage(panel.name)})()
        await select_panel_from_reply(mock_update, context)


async def prompt_set_sub_port(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Prompts admin to enter sub port."""
    query = update.callback_query
    await query.answer()
    
    panel_id = int(query.data.split('_')[-1])
    panel = await crud_panel.get_panel_by_id(panel_id)
    
    if not panel:
        await query.edit_message_text(translator.get("panel_manager.delete.not_found"))
        return ConversationHandler.END
    
    context.user_data['setting_sub_port_panel_id'] = panel_id
    
    current_port = getattr(panel, 'sub_port', None) or translator.get("panel_manager.sub_port.not_set")
    
    await query.edit_message_text(
        translator.get("panel_manager.sub_port.prompt", name=panel.name, current=current_port),
        parse_mode=ParseMode.MARKDOWN
    )
    
    return SET_SUB_PORT


async def save_sub_port(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Saves the sub port."""
    panel_id = context.user_data.get('setting_sub_port_panel_id')
    
    if not panel_id:
        await update.message.reply_text(translator.get("panel_manager.errors.panel_not_specified"))
        return ConversationHandler.END
    
    try:
        sub_port = int(update.message.text.strip())
        if sub_port < 1 or sub_port > 65535:
            raise ValueError
    except ValueError:
        await update.message.reply_text(translator.get("panel_manager.sub_port.invalid"))
        return SET_SUB_PORT
    
    # Save to database
    from database.engine import get_session
    from sqlalchemy import update as sql_update
    from database.models.panel_credential import PanelCredential
    
    async with get_session() as session:
        await session.execute(
            sql_update(PanelCredential)
            .where(PanelCredential.id == panel_id)
            .values(sub_port=sub_port)
        )
        await session.commit()
    
    await update.message.reply_text(
        translator.get("panel_manager.sub_port.success", port=sub_port),
        reply_markup=await get_panel_management_keyboard(),
        parse_mode=ParseMode.MARKDOWN
    )
    
    context.user_data.clear()
    return ConversationHandler.END


async def toggle_panel_visibility(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Toggles panel visibility status for users."""
    query = update.callback_query
    await query.answer()

    try:
        panel_id = int(query.data.split('_')[-1])
    except (ValueError, IndexError):
        await query.answer(translator.get("panel_manager.errors.invalid_callback_data"), show_alert=True)
        return

    new_status = await crud_panel.toggle_visibility(panel_id)

    if new_status is None:
        await query.answer(translator.get("panel_manager.errors.toggle_failed"), show_alert=True)
        return

    # Rebuild menu with new status
    panel = await crud_panel.get_panel_by_id(panel_id)
    if panel:
        class MockMessage:
            def __init__(self, text):
                self.text = text
            async def reply_text(self, text, reply_markup, parse_mode=None):
                await query.message.edit_text(text, reply_markup=reply_markup, parse_mode=parse_mode)
        
        mock_update = type('obj', (object,), {'message': MockMessage(panel.name)})()
        await select_panel_from_reply(mock_update, context)


async def prompt_set_subscription(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Prompts admin to enter subscription domain."""
    query = update.callback_query
    await query.answer()

    panel_id = int(query.data.split('_')[-1])
    panel = await crud_panel.get_panel_by_id(panel_id)
    if not panel:
        await query.edit_message_text(translator.get("panel_manager.delete.not_found"))
        return ConversationHandler.END

    context.user_data['setting_sub_domain_panel_id'] = panel_id
    current = getattr(panel, 'sub_domain', None) or translator.get("panel_manager.sub_port.not_set")

    await query.edit_message_text(
        translator.get("panel_manager.sub_domain.prompt", name=panel.name, current=current),
        parse_mode=ParseMode.MARKDOWN
    )
    return SET_SUB_DOMAIN


async def save_sub_domain(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Saves the subscription domain."""
    panel_id = context.user_data.get('setting_sub_domain_panel_id')
    if not panel_id:
        await update.message.reply_text(translator.get("panel_manager.errors.panel_not_specified"))
        return ConversationHandler.END

    sub_domain = update.message.text.strip()
    
    # Check if user clicked back button
    back_buttons = [
        translator.get("keyboards.panel_management.back_to_settings"),
        translator.get("keyboards.general.back_to_main_menu"),
    ]
    if any(btn in sub_domain for btn in back_buttons if btn):
        context.user_data.clear()
        await update.message.reply_text(
            translator.get("general.operation_cancelled"),
            reply_markup=await get_panel_management_keyboard()
        )
        return ConversationHandler.END
    
    if not sub_domain:
        await update.message.reply_text(translator.get("panel_manager.sub_domain.invalid"))
        return SET_SUB_DOMAIN

    from database.engine import get_session
    from sqlalchemy import update as sql_update
    from database.models.panel_credential import PanelCredential

    async with get_session() as session:
        await session.execute(
            sql_update(PanelCredential)
            .where(PanelCredential.id == panel_id)
            .values(sub_domain=sub_domain)
        )
        await session.commit()

    await update.message.reply_text(
        translator.get("panel_manager.sub_domain.success", domain=sub_domain),
        reply_markup=await get_panel_management_keyboard(),
        parse_mode=ParseMode.MARKDOWN
    )
    context.user_data.clear()
    return ConversationHandler.END

async def prompt_set_sub_base_url(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer()

    panel_id = int(query.data.split('_')[-1])
    panel = await crud_panel.get_panel_by_id(panel_id)

    if not panel:
        await query.edit_message_text(translator.get("panel_manager.delete.not_found"))
        return ConversationHandler.END

    context.user_data['setting_sub_base_url_panel_id'] = panel_id

    current_domain = getattr(panel, 'sub_domain', None) or "-"
    current_port = getattr(panel, 'sub_port', None) or "-"
    current_path = getattr(panel, 'sub_path', None) or "-"

    text = (
        f"پنل: {panel.name}\n"
        f"sub_domain: {current_domain}\n"
        f"sub_port: {current_port}\n"
        f"sub_path: {current_path}\n\n"
        "یک نمونه URL پایه ساب بفرست (بدون sub_id):\n\n"
        "مثال:\n"
        "`https://panel.example.com:443/sub`\n"
        "`http://1.2.3.4:2096/mysub`"
    )

    await query.edit_message_text(text)
    return SET_SUB_BASE_URL


async def save_sub_base_url(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    panel_id = context.user_data.get('setting_sub_base_url_panel_id')

    if not panel_id:
        await update.message.reply_text(translator.get("panel_manager.errors.panel_not_specified"))
        return ConversationHandler.END

    raw = update.message.text.strip()

    from urllib.parse import urlparse
    p = urlparse(raw)

    if p.scheme not in ("http", "https") or not p.hostname:
        await update.message.reply_text("فرمت URL نامعتبر است")
        return SET_SUB_BASE_URL

    sub_domain = f"{p.scheme}://{p.hostname}"
    sub_port = p.port
    sub_path = p.path.strip("/")

    if not sub_path:
        await update.message.reply_text("مسیر ساب نباید خالی باشد (مثلاً /door)")
        return SET_SUB_BASE_URL

    from database.engine import get_session
    from sqlalchemy import update as sql_update
    from database.models.panel_credential import PanelCredential

    async with get_session() as session:
        await session.execute(
            sql_update(PanelCredential)
            .where(PanelCredential.id == panel_id)
            .values(
                sub_domain=sub_domain,
                sub_port=sub_port,
                sub_path=sub_path
            )
        )
        await session.commit()

    base = f"{sub_domain}{(':' + str(sub_port)) if sub_port else ''}/{sub_path}"

    await update.message.reply_text(
        f"ثبت شد:\n{base}\n\nخروجی نهایی:\n{base}/<sub_id>",
        reply_markup=await get_panel_management_keyboard()
    )

    context.user_data.clear()
    return ConversationHandler.END


# ─────────────────────────────────────────────
# Edit Panel URL
# ─────────────────────────────────────────────
async def cancel_edit_url(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Cancel URL editing."""
    query = update.callback_query
    await query.answer()
    context.user_data.pop('edit_url_panel_id', None)
    await query.message.delete()


# ─────────────────────────────────────────────
# Edit Panel URL
# ─────────────────────────────────────────────
async def cancel_edit_url(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Cancel URL editing."""
    query = update.callback_query
    await query.answer()
    context.user_data.pop('edit_panel_step', None)
    context.user_data.pop('edit_panel_id', None)
    context.user_data.pop('edit_panel_new_url', None)
    context.user_data.pop('edit_panel_new_user', None)
    await query.message.delete()


async def edit_panel_url_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Shows current info and asks for new URL."""
    query = update.callback_query
    await query.answer()

    panel_id = int(query.data.split('_')[-1])
    panel = await crud_panel.get_panel_by_id(panel_id)

    if not panel:
        await query.edit_message_text(translator.get("panel_manager.delete.not_found"))
        return

    context.user_data['edit_panel_id'] = panel_id
    context.user_data['edit_panel_step'] = 'name'

    text = (
        f"✏️ <b>ویرایش اطلاعات پنل</b>\n\n"
        f"📛 <b>نام:</b> {html.escape(panel.name)}\n"
        f"🌐 <b>آدرس:</b> <code>{panel.api_url}</code>\n"
        f"👤 <b>یوزرنیم:</b> <code>{panel.username}</code>\n"
        f"🔑 <b>پسورد:</b> <code>{'*' * len(panel.password)}</code>\n\n"
        f"مرحله ۱/۴: <b>نام جدید پنل</b> را وارد کنید:\n"
        f"(اگر تغییر نمیکنه، همین رو بفرستید: <code>{html.escape(panel.name)}</code>)"
    )

    keyboard = [[InlineKeyboardButton("❌ انصراف", callback_data="cancel_edit_url")]]

    await query.edit_message_text(
        text,
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode=ParseMode.HTML
    )
async def start_transfer_users(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Shows list of target panels to transfer users to."""
    query = update.callback_query
    await query.answer()

    source_panel_id = int(query.data.split('_')[-1])
    source_panel = await crud_panel.get_panel_by_id(source_panel_id)

    if not source_panel:
        await query.edit_message_text(translator.get("panel_manager.transfer.source_not_found"))
        return

    # Count users on this panel
    from database.crud import marzban_link as crud_link
    user_count = await crud_link.count_links_for_panel(source_panel_id)

    if user_count == 0:
        await query.edit_message_text(
            translator.get("panel_manager.transfer.no_users", panel_name=html.escape(source_panel.name))
        )
        return

    # Get other panels of same type
    all_panels = await crud_panel.get_all_panels()
    target_panels = [p for p in all_panels if p.id != source_panel_id and p.panel_type == source_panel.panel_type]

    if not target_panels:
        await query.edit_message_text(
            translator.get("panel_manager.transfer.no_target_panels", panel_type=source_panel.panel_type.value)
        )
        return

    # Store source panel info
    context.user_data['transfer_source_panel_id'] = source_panel_id
    context.user_data['transfer_source_panel_name'] = source_panel.name
    context.user_data['transfer_user_count'] = user_count

    # Build keyboard with target panels
    keyboard = []
    for panel in target_panels:
        keyboard.append([
            InlineKeyboardButton(
                f"📦 {panel.name}",
                callback_data=f"transfer_to_{panel.id}"
            )
        ])
    keyboard.append([
        InlineKeyboardButton(
            translator.get("panel_manager.transfer.cancel"),
            callback_data="cancel_generic"
        )
    ])

    await query.edit_message_text(
        translator.get(
            "panel_manager.transfer.select_target",
            panel_name=html.escape(source_panel.name),
            count=user_count
        ),
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode=ParseMode.HTML
    )


async def confirm_transfer_users(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Shows confirmation before transferring users."""
    query = update.callback_query
    await query.answer()

    target_panel_id = int(query.data.split('_')[-1])
    target_panel = await crud_panel.get_panel_by_id(target_panel_id)

    source_panel_id = context.user_data.get('transfer_source_panel_id')
    source_panel_name = context.user_data.get('transfer_source_panel_name')
    user_count = context.user_data.get('transfer_user_count')

    if not all([source_panel_id, source_panel_name, user_count, target_panel]):
        await query.edit_message_text(translator.get("errors.generic_error_try_again"))
        return

    # Store target info
    context.user_data['transfer_target_panel_id'] = target_panel_id
    context.user_data['transfer_target_panel_name'] = target_panel.name

    keyboard = [
        [InlineKeyboardButton(
            translator.get("panel_manager.transfer.confirm_yes"),
            callback_data="do_transfer_users"
        )],
        [InlineKeyboardButton(
            translator.get("panel_manager.transfer.confirm_no"),
            callback_data="cancel_generic"
        )]
    ]

    await query.edit_message_text(
        translator.get(
            "panel_manager.transfer.confirm_message",
            count=user_count,
            source=html.escape(source_panel_name),
            target=html.escape(target_panel.name)
        ),
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode=ParseMode.HTML
    )


async def do_transfer_users(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Executes the user transfer between panels."""
    query = update.callback_query
    await query.answer()

    source_panel_id = context.user_data.get('transfer_source_panel_id')
    target_panel_id = context.user_data.get('transfer_target_panel_id')
    source_panel_name = context.user_data.get('transfer_source_panel_name')
    target_panel_name = context.user_data.get('transfer_target_panel_name')

    if not all([source_panel_id, target_panel_id]):
        await query.edit_message_text(translator.get("errors.generic_error_try_again"))
        return

    from database.crud import marzban_link as crud_link
    from database.crud import user_note as crud_user_note
    from shared.financial_utils import calculate_custom_price
    from shared.invoice_utils import round_price

    # Step 1: Get all users on source panel
    from database.engine import get_session
    from database.models.marzban_link import MarzbanTelegramLink
    from sqlalchemy import select

    async with get_session() as session:
        stmt = select(MarzbanTelegramLink).where(
            MarzbanTelegramLink.panel_id == source_panel_id
        )
        result = await session.execute(stmt)
        links = list(result.scalars().all())

    # Step 2: Update prices for each user
    price_updated = 0
    LOGGER.info(f"[TRANSFER] Found {len(links)} users to process")
    for link in links:
        LOGGER.info(f"[TRANSFER] Processing user: {link.marzban_username}")
        note = await crud_user_note.get_user_note(link.marzban_username)
        if note:
            LOGGER.info(f"[TRANSFER] User {link.marzban_username}: volume={note.subscription_data_limit_gb}, duration={note.subscription_duration}, old_price={note.subscription_price}")
        if note and note.subscription_data_limit_gb and note.subscription_duration:
            try:
                new_price = round_price(await calculate_custom_price(
                    note.subscription_data_limit_gb,
                    note.subscription_duration,
                    panel_id=target_panel_id
                ))
                LOGGER.info(f"[TRANSFER] User {link.marzban_username}: new_price={new_price}")
                await crud_user_note.create_or_update_user_note(
                    marzban_username=link.marzban_username,
                    price=new_price
                )
                LOGGER.info(f"[TRANSFER] User {link.marzban_username}: price updated successfully")
                price_updated += 1
            except Exception as e:
                LOGGER.warning(f"[TRANSFER] Could not update price for {link.marzban_username}: {e}")
        else:
            LOGGER.warning(f"[TRANSFER] User {link.marzban_username}: skipped (no note or missing data)")

    # Step 3: Transfer all links
    migrated_count = await crud_link.migrate_users_to_new_panel(source_panel_id, target_panel_id)

    if migrated_count > 0:
        await query.edit_message_text(
            translator.get(
                "panel_manager.transfer.success_with_price",
                count=migrated_count,
                source=html.escape(source_panel_name),
                target=html.escape(target_panel_name),
                price_count=price_updated
            ),
            parse_mode=ParseMode.HTML
        )
    else:
        await query.edit_message_text(
            translator.get("panel_manager.transfer.failed")
        )

    # Clean up user data
    for key in ['transfer_source_panel_id', 'transfer_source_panel_name',
                'transfer_target_panel_id', 'transfer_target_panel_name', 'transfer_user_count']:
        context.user_data.pop(key, None)