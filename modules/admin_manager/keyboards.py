# FILE: modules/admin_manager/keyboards.py

from telegram import InlineKeyboardMarkup, InlineKeyboardButton, ReplyKeyboardMarkup, KeyboardButton
from database.crud import admin as crud_admin
from shared.translator import _


async def get_admin_list_keyboard() -> InlineKeyboardMarkup:
    admins = await crud_admin.get_all_admins()
    keyboard = []

    row = []
    for admin in admins:
        name = admin.first_name or admin.username or str(admin.user_id)
        display_name = f"👤 {name}"
        callback_data = f"admin_manage_detail_{admin.user_id}"
        row.append(InlineKeyboardButton(display_name, callback_data=callback_data))
        if len(row) == 2:
            keyboard.append(row)
            row = []
    if row:
        keyboard.append(row)

    keyboard.append([InlineKeyboardButton(_("support_panel.management.btn_add_admin"), callback_data="admin_manage_add")])
    keyboard.append([InlineKeyboardButton(_("support_panel.management.btn_back"), callback_data="bot_status_back")])

    return InlineKeyboardMarkup(keyboard)

def get_admin_detail_keyboard(target_user_id: int, commission_rate: int = 20, total_services: int = 0) -> InlineKeyboardMarkup:
    keyboard = [
        [
            InlineKeyboardButton(f"📊 کمیسیون: {commission_rate}%", callback_data=f"admin_set_commission_{target_user_id}"),
            InlineKeyboardButton(_("support_panel.management.btn_delete"), callback_data=f"admin_manage_delete_{target_user_id}")
        ],
    ]
    if total_services > 0:
        keyboard.append([
            InlineKeyboardButton(f"📦 لیست سرویس‌ها ({total_services})", callback_data=f"admin_services_list_{target_user_id}")
        ])
    keyboard.append([InlineKeyboardButton(_("support_panel.management.btn_back_to_list"), callback_data="admin_manage_list")])
    return InlineKeyboardMarkup(keyboard)


def get_add_admin_cancel_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        [[KeyboardButton("🔙 بازگشت به منو اصلی")]],
        resize_keyboard=True,
        one_time_keyboard=True
    )
