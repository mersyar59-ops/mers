# FILE: modules/panel_manager/actions.py (FINAL VERSION WITH CORRECT TRANSLATOR METHOD)

import logging
from telegram import Update, InlineKeyboardMarkup, InlineKeyboardButton
from telegram.ext import ContextTypes, ConversationHandler
from telegram.constants import ParseMode
import html
from database.models.panel_credential import PanelType
# ✨ FIX: Import the translator object itself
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

# States for conversations remain the same
MANAGE_PANEL_MENU = 100
SET_SUB_DOMAIN = 201
SELECT_PANEL_TYPE, GET_PANEL_NAME, GET_API_URL, GET_USERNAME, GET_PASSWORD = range(5)

async def show_panel_management_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Displays the dynamic panel list ReplyKeyboard and enters the conversation."""
    from shared.translator import translator
    
    await update.message.reply_text(
        translator.get("panel_manager.list.title_select_reply"),
        reply_markup=await get_panel_management_keyboard()
    )
    return MANAGE_PANEL_MENU


# --- Add Panel Conversation ---
async def start_add_panel_conv(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data['new_panel'] = {}
    await update.message.reply_text(
        translator.get("panel_manager.add.prompt_type"),
        reply_markup=get_panel_type_selection_keyboard()
    )
    return SELECT_PANEL_TYPE

async def select_panel_type(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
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
    text = update.message.text.strip()

    # اگر کاربر دکمه «بازگشت به منوی اصلی» را زد، مکالمه را لغو کن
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
        reply_markup=get_back_to_main_menu_keyboard(),   # 👈 کیبورد بزرگ با دکمه بازگشت
    )
    return GET_API_URL

async def get_api_url(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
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
    text = update.message.text.strip()

    if text == translator.get("keyboards.general.back_to_main_menu"):
        return await cancel_add_panel(update, context)

    # ✅ حتماً نوع پنل را چک کن
    panel_data = context.user_data.get("new_panel", {})
    panel_type = panel_data.get("panel_type")
    if not panel_type:
        LOGGER.error(f"get_password_and_save: panel_type is missing in user_data: {panel_data}")
        await update.message.reply_text(
            "❌ خطا در افزودن پنل: نوع پنل مشخص نشده. لطفاً دوباره تلاش کنید.",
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
    context.user_data.clear()
    if update.callback_query:
        await update.callback_query.answer()
        await update.callback_query.edit_message_text(translator.get("general.operation_cancelled"))
    return ConversationHandler.END


async def select_panel_from_reply(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handles a click on a panel name by querying the DB and shows the inline management menu."""
    from shared.translator import translator
    panel_name = update.message.text
    
    # ✨ FIX: Query the database directly instead of relying on user_data
    panel = await crud_panel.get_panel_by_name(panel_name)
    
    if not panel:
        await update.message.reply_text(translator.get("panel_manager.delete.not_found"))
        return
        
    panel_id = panel.id
    
    # --- The rest of the function remains the same ---
    test_status_emoji = "✅" if panel.is_test_panel else "❌"
    test_status_text = f'{test_status_emoji} ' + translator.get("keyboards.single_panel_management.test_panel_status")
    # ✅ وضعیت نمایش به کاربران
    visibility_emoji = "✅" if panel.is_visible else "❌"
    visibility_text = f'{visibility_emoji} وضعیت نمایش'

    keyboard = [
        [
            InlineKeyboardButton(
                translator.get("keyboards.single_panel_management.connection_status"),
                callback_data=f"panel_status_{panel_id}"
            ),
            InlineKeyboardButton(
                translator.get("keyboards.single_panel_management.delete_panel"),
                callback_data=f"confirm_delete_panel_{panel_id}"
            )
        ],
        [
            InlineKeyboardButton(
                translator.get("keyboards.helper_tools.set_template_user"),
                callback_data=f"set_template_{panel_id}"
            )
        ],
        [
            InlineKeyboardButton(
                test_status_text,
                callback_data=f"toggle_test_panel_{panel_id}"
            )
        ],
        [
            InlineKeyboardButton(
                visibility_text,
                callback_data=f"toggle_visibility_{panel_id}"
            )
        ]
    ]

    # SANAEI / ALIREZA → sub port
    if panel.panel_type in (PanelType.ALIREZA, PanelType.SANAEI):
        keyboard.insert(
            3,
            [InlineKeyboardButton("⚙️ تنظیم پورت ساب", callback_data=f"set_sub_port_{panel_id}")]
        )

    # MARZBAN / PASARGUARD → subscription settings
    elif panel.panel_type in (PanelType.MARZBAN, PanelType.PASARGUARD):
        keyboard.insert(
            3,
            [InlineKeyboardButton("⚙️ تنظیم ساب", callback_data=f"set_subscription_{panel_id}")]
        )


    
    message_text = translator.get("panel_manager.single.menu_title_inline", name=html.escape(panel_name))
    
    await update.message.reply_text(message_text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.HTML)

async def check_panel_connection(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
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
        'sub_port': panel.sub_port,      # ✅ اضافه شد
        'sub_path': panel.sub_path,      # ✅ اضافه شد
    }

    # ✅ تبدیل به string برای مقایسه یکپارچه
    ptype = panel.panel_type if isinstance(panel.panel_type, str) else panel.panel_type.value
    ptype = ptype.upper()

    is_connected = False
    try:
        if ptype == "MARZBAN":
            from core.panel_api.marzban import MarzbanPanel
            api = MarzbanPanel(credentials)
            token = await api._get_token()
            is_connected = token is not None
        
        elif ptype in ["XUI", "X-UI", "ALIREZA", "SANAEI"]:  # ✅ اصلاح شد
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
        text = translator.get("panel_manager.delete.confirm_with_users", 
                              name=html.escape(panel_to_delete.name), 
                              count=links_count)
    else:
        text = translator.get("panel_manager.delete.confirm_no_users", 
                              name=html.escape(panel_to_delete.name))
    
    keyboard = [
        [InlineKeyboardButton(translator.get("panel_manager.delete.button_yes"), 
                              callback_data=f"do_delete_panel_{panel_to_delete_id}")],
        [InlineKeyboardButton(translator.get("panel_manager.delete.button_cancel"), 
                              callback_data="cancel_generic")]
    ]
    await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.HTML)
# --- Delete Panel Flow ---
async def do_delete_panel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    
    panel_id = int(query.data.split('_')[-1])
    panel = await crud_panel.get_panel_by_id(panel_id)
    
    if not panel:
        await query.edit_message_text(translator.get("panel_manager.delete.not_found"))
        return
    
    panel_name = panel.name
    
    try:
        # ✅ اول لینک‌های کاربران را پاک کن
        from database.engine import get_session
        from database.models.marzban_link import MarzbanTelegramLink
        from sqlalchemy import delete
        
        async with get_session() as session:
            stmt = delete(MarzbanTelegramLink).where(MarzbanTelegramLink.panel_id == panel_id)
            await session.execute(stmt)
            await session.commit()
        
        # ✅ بعد پنل را حذف کن
        deleted = await crud_panel.delete_panel(panel_id)
        
        if deleted:
            final_text = translator.get("panel_manager.delete.success_final", name=html.escape(panel_name))
            await query.edit_message_text(final_text, parse_mode=ParseMode.HTML)
        else:
            await query.edit_message_text(translator.get("panel_manager.delete.fail"), parse_mode=ParseMode.HTML)
            
    except Exception as e:
        LOGGER.error(f"Error deleting panel {panel_id}: {e}", exc_info=True)
        await query.edit_message_text(f"❌ خطا در حذف پنل: {e}")

# --- ADD THIS NEW FUNCTION to the end of modules/panel_manager/actions.py ---
async def toggle_test_panel_status(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handles the callback to toggle the is_test_panel status."""
    from shared.translator import translator
    query = update.callback_query
    await query.answer()

    try:
        panel_id = int(query.data.split('_')[-1])
    except (ValueError, IndexError):
        await query.edit_message_text(translator.get("errors.invalid_callback_data"))
        return

    new_status = await crud_panel.toggle_test_panel_status(panel_id)

    if new_status is None:
        await query.answer(translator.get("panel_manager.errors.toggle_failed"), show_alert=True)
        return

    # After toggling, we need to rebuild and show the same menu again with the updated status
    # We can do this by calling the select_panel_from_reply function again with a mock update
    panel = await crud_panel.get_panel_by_id(panel_id)
    if panel:
        # Create a mock update object to re-trigger the menu display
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
    
    current_port = getattr(panel, 'sub_port', None) or "تنظیم نشده"
    
    await query.edit_message_text(
        f"⚙️ *تنظیم پورت ساب برای پنل {panel.name}*\n\n"
        f"🔹 پورت فعلی: `{current_port}`\n\n"
        "لطفاً پورت ساب را وارد کنید (مثلاً: `2096`):",
        parse_mode=ParseMode.MARKDOWN
    )
    
    return 200  # SET_SUB_PORT state


async def save_sub_port(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Saves the sub port."""
    panel_id = context.user_data.get('setting_sub_port_panel_id')
    
    if not panel_id:
        await update.message.reply_text("❌ خطا: پنل مشخص نشده.")
        return ConversationHandler.END
    
    try:
        sub_port = int(update.message.text.strip())
        if sub_port < 1 or sub_port > 65535:
            raise ValueError
    except ValueError:
        await update.message.reply_text("❌ لطفاً یک عدد معتبر بین 1 تا 65535 وارد کنید.")
        return 200
    
    # ذخیره در دیتابیس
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
        f"✅ پورت ساب با موفقیت به `{sub_port}` تغییر کرد!",
        reply_markup=await get_panel_management_keyboard(),
        parse_mode=ParseMode.MARKDOWN
    )
    
    context.user_data.clear()
    return ConversationHandler.END

# --- اضافه کن به انتهای فایل ---

async def toggle_panel_visibility(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """تغییر وضعیت نمایش پنل به کاربران."""
    query = update.callback_query
    await query.answer()

    try:
        panel_id = int(query.data.split('_')[-1])
    except (ValueError, IndexError):
        await query.answer("❌ خطای داده", show_alert=True)
        return

    new_status = await crud_panel.toggle_visibility(panel_id)

    if new_status is None:
        await query.answer("❌ خطا در تغییر وضعیت", show_alert=True)
        return

    # بازسازی منو با وضعیت جدید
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
    query = update.callback_query
    await query.answer()

    panel_id = int(query.data.split('_')[-1])
    panel = await crud_panel.get_panel_by_id(panel_id)
    if not panel:
        await query.edit_message_text(translator.get("panel_manager.delete.not_found"))
        return ConversationHandler.END

    context.user_data['setting_sub_domain_panel_id'] = panel_id
    current = getattr(panel, 'sub_domain', None) or "تنظیم نشده"

    await query.edit_message_text(
        f"⚙️ تنظیم ساب برای پنل {panel.name}\n\n"
        f"🔹 آدرس فعلی: `{current}`\n\n"
        "لطفاً آدرس ساب را وارد کنید (مثلاً: `sub.example.com`):",
        parse_mode=ParseMode.MARKDOWN
    )
    return SET_SUB_DOMAIN


async def save_sub_domain(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    panel_id = context.user_data.get('setting_sub_domain_panel_id')
    if not panel_id:
        await update.message.reply_text("❌ خطا: پنل مشخص نشده.")
        return ConversationHandler.END

    sub_domain = update.message.text.strip()
    
    # ✅ FIX: Check if user clicked back button
    back_buttons = [
        translator.get("keyboards.panel_management.back_to_settings"),
        translator.get("keyboards.general.back_to_main_menu"),
        "بازگشت",
        "🔙"
    ]
    if any(btn in sub_domain for btn in back_buttons):
        context.user_data.clear()
        await update.message.reply_text(
            translator.get("general.operation_cancelled"),
            reply_markup=await get_panel_management_keyboard()
        )
        return ConversationHandler.END
    
    if not sub_domain:
        await update.message.reply_text("❌ آدرس معتبر وارد کنید.")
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
        f"✅ ساب با موفقیت ذخیره شد:\n`{sub_domain}`",
        reply_markup=await get_panel_management_keyboard(),
        parse_mode=ParseMode.MARKDOWN
    )
    context.user_data.clear()
    return ConversationHandler.END
