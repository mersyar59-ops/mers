# FILE: modules/search/display.py

import asyncio
import logging
import jdatetime
from datetime import datetime
from telegram import Update, ReplyKeyboardMarkup, KeyboardButton, InlineKeyboardMarkup, InlineKeyboardButton
from telegram.ext import ContextTypes, ConversationHandler
from telegram.constants import ParseMode
from database.crud import user as crud_user
from database.crud import marzban_link as crud_marzban_link
from database.crud.user import toggle_user_block
from shared.keyboards import get_admin_main_menu_keyboard
from shared.callback_types import UserInfoCallback
from shared.translator import _
from shared import panel_utils

LOGGER = logging.getLogger(__name__)

# Conversation states
AWAIT_USER_ID, MAIN_MENU, EDIT_NOTE, WALLET_AMOUNT, SEND_MESSAGE = range(5)

# Constants
GB_IN_BYTES = 1024 ** 3


def _escape_markdown(text: str) -> str:
    """Escape Markdown special characters"""
    if not text:
        return "—"
    escape_chars = ["_", "*", "[", "]", "(", ")", "~", "`", ">", "#", "+", "-", "=", "|", "{", "}", ".", "!"]
    for char in escape_chars:
        text = str(text).replace(char, f"\\{char}")
    return text
def _parse_user_agent(user_agent: str) -> str:
    """Parse user agent to get client name and version"""
    if not user_agent:
        return "—"
    
    # Common clients
    clients = {
        'v2rayNG': 'v2rayNG',
        'v2rayN': 'v2rayN',
        'Clash': 'Clash',
        'ClashX': 'ClashX',
        'ClashForAndroid': 'Clash',
        'ShadowRocket': 'Shadowrocket',
        'Shadowrocket': 'Shadowrocket',
        'Quantumult': 'Quantumult',
        'Surge': 'Surge',
        'Stash': 'Stash',
        'Hiddify': 'Hiddify',
        'HiddifyNext': 'Hiddify',
        'NekoBox': 'NekoBox',
        'NekoRay': 'NekoRay',
        'Streisand': 'Streisand',
        'FoXray': 'FoXray',
        'V2Box': 'V2Box',
        'OneClick': 'OneClick',
        'Fair': 'Fair VPN',
        'Loon': 'Loon',
        'Sing-box': 'Sing-box',
        'singbox': 'Sing-box',
    }
    
    for key, name in clients.items():
        if key.lower() in user_agent.lower():
            # Try to extract version
            import re
            version_match = re.search(r'[\d.]+', user_agent)
            version = version_match.group() if version_match else ""
            return f"{name} {version}".strip()
    
    # If not found, return first part
    return user_agent.split('/')[0][:20]


def _format_online_time(online_at: str) -> str:
    """Format online_at to relative time"""
    if not online_at:
        return "—"
    
    try:
        from datetime import datetime
        # Parse ISO format
        if 'T' in online_at:
            online_dt = datetime.fromisoformat(online_at.replace('Z', '+00:00'))
        else:
            online_dt = datetime.strptime(online_at, "%Y-%m-%d %H:%M:%S")
        
        now = datetime.now()
        diff = now - online_dt.replace(tzinfo=None)
        
        minutes = int(diff.total_seconds() / 60)
        hours = int(minutes / 60)
        days = int(hours / 24)
        
        if minutes < 1:
            return "الان"
        elif minutes < 60:
            return f"{minutes} دقیقه پیش"
        elif hours < 24:
            return f"{hours} ساعت پیش"
        else:
            return f"{days} روز پیش"
    except:
        return "—"
    
def _format_jalali_date(dt: datetime) -> str:
    """تبدیل تاریخ میلادی به شمسی"""
    if not dt:
        return "—"
    try:
        jalali = jdatetime.datetime.fromgregorian(datetime=dt)
        return jalali.strftime("%Y/%m/%d - %H:%M")
    except:
        return dt.strftime("%Y/%m/%d - %H:%M")


def _format_time_ago(dt: datetime) -> str:
    """محاسبه زمان گذشته"""
    if not dt:
        return _("user_info.profile.never_active")
    
    now = datetime.now()
    diff = now - dt
    
    minutes = int(diff.total_seconds() / 60)
    hours = int(diff.total_seconds() / 3600)
    days = diff.days
    
    if minutes < 1:
        return _("user_info.profile.right_now")
    elif minutes < 60:
        return _("user_info.profile.minutes_ago", minutes=minutes)
    elif hours < 24:
        return _("user_info.profile.hours_ago", hours=hours)
    elif days < 30:
        return _("user_info.profile.days_ago", days=days)
    else:
        return _format_jalali_date(dt)


def _format_currency(amount) -> str:
    """فرمت پول"""
    if not amount:
        return "0"
    return f"{int(amount):,}"


async def show_user_full_profile(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """نمایش کارت خلاصه کاربر با تب‌بندی"""
    
    target_user_id = context.user_data.get('target_user_id')
    if not target_user_id:
        await update.effective_message.reply_text(_("user_info.prompts.error_no_user_id"))
        return ConversationHandler.END
    
    user_data = await crud_user.get_user_with_relations(target_user_id)
    if not user_data:
        await update.effective_message.reply_text(
            _("user_info.prompts.user_not_found", user_id=target_user_id),
            parse_mode=ParseMode.MARKDOWN
        )
        return MAIN_MENU
    
    links = await crud_marzban_link.get_links_by_telegram_id_with_panel(target_user_id)
    pending_count = len(user_data.pending_invoices) if user_data.pending_invoices else 0
    
    status_emoji = "🚫" if user_data.is_blocked else "✅"
    status_text = _("user_info.card.blocked") if user_data.is_blocked else _("user_info.card.active")
    username_text = f"@{user_data.username}" if user_data.username else "—"
    
    message_parts = [
        "╔══════════════════════════════════╗",
        f"║  👤 {user_data.first_name or '—'} │ {username_text}",
        f"║  🆔 `{target_user_id}` │ {status_emoji} {status_text}",
        "╠══════════════════════════════════╣",
        f"║  💳 {_format_currency(user_data.wallet_balance)} {_('user_info.card.toman')} │ 🧾 {pending_count} {_('user_info.card.invoice')}",
        f"║  📱 {len(links)} {_('user_info.card.service')} │ 🎁 {user_data.test_accounts_received} {_('user_info.card.test')}",
        "╚══════════════════════════════════╝",
    ]
    
    message_text = "\n".join(message_parts)
    
    block_text = _("user_info.menu.unblock_user") if user_data.is_blocked else _("user_info.menu.block_user")
    
    inline_keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton(_("user_info.buttons.refresh"), callback_data=UserInfoCallback("refresh", target_user_id, "full").to_string())
        ],
        [
            InlineKeyboardButton(_("user_info.buttons.profile"), callback_data=f"tab_profile_{target_user_id}"),
            InlineKeyboardButton(f"{_('user_info.buttons.services')} ({len(links)})", callback_data=f"tab_services_{target_user_id}"),
        ],
        [
            InlineKeyboardButton(_("user_info.buttons.financial"), callback_data=f"tab_financial_{target_user_id}"),
            InlineKeyboardButton(_("user_info.buttons.note"), callback_data=f"tab_note_{target_user_id}"),
        ],
        [
            InlineKeyboardButton(block_text, callback_data=f"toggle_block_{target_user_id}"),
            InlineKeyboardButton(_("user_info.buttons.message"), callback_data=f"send_message_{target_user_id}"),
        ],
        [
            InlineKeyboardButton(_("user_info.buttons.back_to_main"), callback_data=UserInfoCallback("close").to_string())
        ]
    ])
    
    target_message = update.effective_message
    
    try:
        if update.callback_query:
            await target_message.edit_text(
                message_text, 
                reply_markup=inline_keyboard,
                parse_mode=ParseMode.MARKDOWN
            )
        else:
            await target_message.reply_text(
                message_text, 
                reply_markup=inline_keyboard,
                parse_mode=ParseMode.MARKDOWN
            )
    except Exception as e:
        LOGGER.error(f"Error sending user profile: {e}")
        try:
            if update.callback_query:
                await target_message.edit_text(message_text, reply_markup=inline_keyboard)
            else:
                await target_message.reply_text(message_text, reply_markup=inline_keyboard)
        except Exception as e2:
            LOGGER.error(f"Error sending without parse mode: {e2}")
    
    return MAIN_MENU


async def show_tab_profile(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """تب پروفایل"""
    query = update.callback_query
    await query.answer()
    
    target_user_id = int(query.data.split("_")[-1])
    context.user_data['target_user_id'] = target_user_id
    
    user_data = await crud_user.get_user_with_relations(target_user_id)
    if not user_data:
        await query.edit_message_text(_("user_info.prompts.user_not_found", user_id=target_user_id))
        return MAIN_MENU
    
    username_text = f"@{_escape_markdown(user_data.username)}" if user_data.username else _("user_info.profile.no_username")
    status_text = _("user_info.profile.status_blocked") if user_data.is_blocked else _("user_info.profile.status_active")
    
    message_parts = [
        "╔══════════════════════════════════╗",
        f"║  {_('user_info.profile.title')}",
        "╠══════════════════════════════════╣",
        f"║  {_('user_info.profile.user_id', user_id=target_user_id)}",
        f"║  {_('user_info.profile.name', name=_escape_markdown(user_data.first_name) if user_data.first_name else '—')}",
        f"║  {_('user_info.profile.username', username=username_text)}",
        f"║  {_('user_info.profile.join_date', date=_format_jalali_date(user_data.join_date))}",
        f"║  {_('user_info.profile.last_activity', activity=_format_time_ago(user_data.last_activity))}",
        "╠══════════════════════════════════╣",  # ✅ NEW SECTION
        f"║  🎁 {_('user_info.profile.gifts_received')}: {user_data.welcome_gifts_received}",
        f"║  🏷️ {_('user_info.profile.discounts_used')}: {user_data.discount_codes_used}",
        f"║  🧪 {_('user_info.profile.tests_received')}: {user_data.test_accounts_received}",
        "╠══════════════════════════════════╣",
        f"║  🔒 {status_text}",
        "╚══════════════════════════════════╝",
    ]
    
    message_text = "\n".join(message_parts)
    
    inline_keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton(_("user_info.buttons.back"), callback_data=UserInfoCallback("refresh", target_user_id, "full").to_string()),
        ]
    ])
    
    await query.edit_message_text(message_text, reply_markup=inline_keyboard, parse_mode=ParseMode.MARKDOWN)
    return MAIN_MENU


async def show_tab_services(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """تب سرویس‌ها"""
    query = update.callback_query
    await query.answer()
    
    # Handle both tab click and pagination
    if query.data.startswith("services_page_"):
        parts = query.data.split("_")
        current_page = int(parts[2])
        target_user_id = int(parts[3])
        context.user_data['services_page'] = current_page
    else:
        target_user_id = int(query.data.split("_")[-1])
        current_page = context.user_data.get('services_page', 0)
    
    context.user_data['target_user_id'] = target_user_id
    
    links = await crud_marzban_link.get_links_by_telegram_id_with_panel(target_user_id)
    
    # Pagination settings
    ITEMS_PER_PAGE = 10
    total_links = len(links)
    total_pages = max(1, (total_links + ITEMS_PER_PAGE - 1) // ITEMS_PER_PAGE)
    
    # Ensure current_page is valid
    if current_page >= total_pages:
        current_page = 0
        context.user_data['services_page'] = 0
    
    start_idx = current_page * ITEMS_PER_PAGE
    end_idx = min(start_idx + ITEMS_PER_PAGE, total_links)
    page_links = links[start_idx:end_idx]
    
    # Build message header
    if total_pages > 1:
        page_info = f" - صفحه {current_page + 1}/{total_pages}"
    else:
        page_info = ""
    
    message_parts = [
        "╔══════════════════════════════════╗",
        f"║  {_('user_info.services.title')} ({total_links}){page_info}",
        "╠══════════════════════════════════╣",
    ]
    
    if not links:
        message_parts.append(f"║  {_('user_info.services.no_services')}")
    else:
        # Only fetch data for current page
        tasks = [panel_utils.get_user_data_from_panels(link.marzban_username, link.panel_id) for link in page_links]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        for i, result in enumerate(results):
            if isinstance(result, Exception) or not result:
                continue

            service = result
            username = service.get("username", "N/A")

            data_limit = service.get("data_limit") or 0
            used_traffic = service.get("used_traffic") or 0

            if data_limit > 0:
                remaining_gb = (data_limit - used_traffic) / GB_IN_BYTES
                total_gb = data_limit / GB_IN_BYTES
                data_text = f"{remaining_gb:.1f}/{total_gb:.0f} GB"
            else:
                data_text = _("user_info.services.unlimited")

            expire_ts = service.get("expire")
            if expire_ts and expire_ts > 0:
                expire_date = datetime.fromtimestamp(expire_ts)
                days_left = (expire_date - datetime.now()).days
                if days_left < 0:
                    time_text = _("user_info.services.expired")
                    status_emoji = "🔴"
                elif days_left == 0:
                    time_text = _("user_info.services.today")
                    status_emoji = "🟡"
                elif days_left <= 3:
                    time_text = _("user_info.services.days_warning", days=days_left)
                    status_emoji = "🟡"
                else:
                    time_text = _("user_info.services.days_left", days=days_left)
                    status_emoji = "🟢"
            else:
                time_text = _("user_info.services.unlimited")
                status_emoji = "🟢"

            panel_name = page_links[i].panel.name if page_links[i].panel else "—"

            # Get client info
            user_agent = service.get("sub_last_user_agent", "")
            online_at = service.get("online_at", "")
            client_text = _parse_user_agent(user_agent)
            online_text = _format_online_time(online_at)

            message_parts.append(f"║  {status_emoji} `{_escape_markdown(username)}`")
            message_parts.append(f"║     📊 {data_text} │ ⏳ {time_text}")
            message_parts.append(f"║     🖥️ {_escape_markdown(panel_name)}")
            message_parts.append(f"║     📲 {client_text} │ 🕐 {online_text}")
            message_parts.append("║  ─────────────────────")

    message_parts.append("╚══════════════════════════════════╝")

    message_text = "\n".join(message_parts)

    # Build 2-column layout for buttons
    service_buttons = []
    for i in range(0, len(page_links), 2):
        row = [
            InlineKeyboardButton(
                f"🔄 {page_links[i].marzban_username}",
                callback_data=f"transfer_single_{page_links[i].marzban_username}"
            )
        ]
        if i + 1 < len(page_links):
            row.append(
                InlineKeyboardButton(
                    f"🔄 {page_links[i+1].marzban_username}",
                    callback_data=f"transfer_single_{page_links[i+1].marzban_username}"
                )
            )
        service_buttons.append(row)
    
    # Add pagination buttons
    if total_pages > 1:
        pagination_row = []
        if current_page > 0:
            pagination_row.append(
                InlineKeyboardButton("◀️ قبلی", callback_data=f"services_page_{current_page - 1}_{target_user_id}")
            )
        pagination_row.append(
            InlineKeyboardButton(f"📄 {current_page + 1}/{total_pages}", callback_data="noop")
        )
        if current_page < total_pages - 1:
            pagination_row.append(
                InlineKeyboardButton("بعدی ▶️", callback_data=f"services_page_{current_page + 1}_{target_user_id}")
            )
        service_buttons.append(pagination_row)
    
    # Add back button
        service_buttons.append([
            InlineKeyboardButton(_("user_info.buttons.back"), callback_data=UserInfoCallback("refresh", target_user_id, "full").to_string()),
        ])

        inline_keyboard = InlineKeyboardMarkup(service_buttons)

        await query.edit_message_text(message_text, reply_markup=inline_keyboard, parse_mode=ParseMode.MARKDOWN)
        return MAIN_MENU
    
    # Build service buttons (2 columns, 10 per page)
    ITEMS_PER_PAGE = 10
    current_page = context.user_data.get('services_page', 0)
    total_links = len(links)
    total_pages = (total_links + ITEMS_PER_PAGE - 1) // ITEMS_PER_PAGE
    
    # Get current page items
    start_idx = current_page * ITEMS_PER_PAGE
    end_idx = min(start_idx + ITEMS_PER_PAGE, total_links)
    page_links = links[start_idx:end_idx]
    
    # Build 2-column layout
    service_buttons = []
    for i in range(0, len(page_links), 2):
        row = [
            InlineKeyboardButton(
                f"🔄 {page_links[i].marzban_username}",
                callback_data=f"transfer_single_{page_links[i].marzban_username}"
            )
        ]
        if i + 1 < len(page_links):
            row.append(
                InlineKeyboardButton(
                    f"🔄 {page_links[i+1].marzban_username}",
                    callback_data=f"transfer_single_{page_links[i+1].marzban_username}"
                )
            )
        service_buttons.append(row)
    
    # Add pagination buttons
    if total_pages > 1:
        pagination_row = []
        if current_page > 0:
            pagination_row.append(
                InlineKeyboardButton("◀️ قبلی", callback_data=f"services_page_{current_page - 1}_{target_user_id}")
            )
        pagination_row.append(
            InlineKeyboardButton(f"📄 {current_page + 1}/{total_pages}", callback_data="noop")
        )
        if current_page < total_pages - 1:
            pagination_row.append(
                InlineKeyboardButton("بعدی ▶️", callback_data=f"services_page_{current_page + 1}_{target_user_id}")
            )
        service_buttons.append(pagination_row)
    
    # Add back button
    service_buttons.append([
        InlineKeyboardButton(_("user_info.buttons.back"), callback_data=UserInfoCallback("refresh", target_user_id, "full").to_string()),
    ])

    inline_keyboard = InlineKeyboardMarkup(service_buttons)
    
    await query.edit_message_text(message_text, reply_markup=inline_keyboard, parse_mode=ParseMode.MARKDOWN)
    return MAIN_MENU


async def show_tab_financial(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """تب مالی"""
    query = update.callback_query
    await query.answer()
    
    target_user_id = int(query.data.split("_")[-1])
    context.user_data['target_user_id'] = target_user_id
    
    user_data = await crud_user.get_user_with_relations(target_user_id)
    if not user_data:
        await query.edit_message_text(_("user_info.prompts.user_not_found", user_id=target_user_id))
        return MAIN_MENU
    
    pending_count = len(user_data.pending_invoices) if user_data.pending_invoices else 0
    
    message_parts = [
        "╔══════════════════════════════════╗",
        f"║  {_('user_info.financial.title')}",
        "╠══════════════════════════════════╣",
        f"║  {_('user_info.financial.balance', balance=_format_currency(user_data.wallet_balance))}",
        f"║  {_('user_info.financial.pending_invoices', count=pending_count)}",
        f"║  {_('user_info.financial.test_accounts', count=user_data.test_accounts_received)}",
        "╚══════════════════════════════════╝",
    ]
    
    message_text = "\n".join(message_parts)
    
    inline_keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton(_("user_info.financial.charge_wallet"), callback_data=f"charge_wallet_{target_user_id}"),
        ],
        [
            InlineKeyboardButton(_("user_info.buttons.back"), callback_data=UserInfoCallback("refresh", target_user_id, "full").to_string()),
        ]
    ])
    
    await query.edit_message_text(message_text, reply_markup=inline_keyboard, parse_mode=ParseMode.MARKDOWN)
    return MAIN_MENU


async def show_tab_note(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """تب یادداشت"""
    query = update.callback_query
    await query.answer()
    
    target_user_id = int(query.data.split("_")[-1])
    context.user_data['target_user_id'] = target_user_id
    
    user_data = await crud_user.get_user_by_id(target_user_id)
    if not user_data:
        await query.edit_message_text(_("user_info.prompts.user_not_found", user_id=target_user_id))
        return MAIN_MENU
    
    current_note = user_data.admin_note if user_data.admin_note else _("user_info.note.no_note")
    
    message_parts = [
        "╔══════════════════════════════════╗",
        f"║  {_('user_info.note.title')}",
        "╠══════════════════════════════════╣",
        f"║  {current_note}",
        "╚══════════════════════════════════╝",
    ]
    
    message_text = "\n".join(message_parts)
    
    buttons = [
        [InlineKeyboardButton(_("user_info.buttons.edit_note"), callback_data=UserInfoCallback("edit_note", target_user_id).to_string())]
    ]
    if user_data.admin_note:
        buttons.append([InlineKeyboardButton(_("user_info.buttons.delete_note"), callback_data=UserInfoCallback("delete_note", target_user_id).to_string())])
    buttons.append([InlineKeyboardButton(_("user_info.buttons.back"), callback_data=UserInfoCallback("refresh", target_user_id, "full").to_string())])
    
    inline_keyboard = InlineKeyboardMarkup(buttons)
    
    await query.edit_message_text(message_text, reply_markup=inline_keyboard, parse_mode=ParseMode.MARKDOWN)
    return MAIN_MENU


async def start_customer_info(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    await update.message.reply_text(
        _("user_info.prompts.enter_user_id"),
        reply_markup=ReplyKeyboardMarkup(
            [[KeyboardButton(_("user_info.menu.back_to_main"))]],
            resize_keyboard=True
        )
    )
    return AWAIT_USER_ID


async def process_user_id(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """پردازش آیدی کاربر و نمایش پروفایل کامل"""
    
    target_user_id = context.user_data.get('target_user_id')
    
    if not target_user_id:
        user_input = update.message.text.strip()
        if not user_input.isdigit():
            await update.message.reply_text(_("user_info.prompts.invalid_user_id"))
            return AWAIT_USER_ID
        target_user_id = int(user_input)
    
    context.user_data['target_user_id'] = target_user_id
    
    return await show_user_full_profile(update, context)


async def show_comprehensive_info(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """نمایش اطلاعات جامع - ریدایرکت به پروفایل کامل"""
    return await show_user_full_profile(update, context)


async def show_services(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """نمایش سرویس‌ها - ریدایرکت به پروفایل کامل"""
    return await show_user_full_profile(update, context)


async def show_note_manager(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """مدیریت یادداشت"""
    target_user_id = context.user_data.get('target_user_id')
    if not target_user_id:
        await update.message.reply_text(_("user_info.prompts.error_no_user_id"))
        return ConversationHandler.END

    user_data = await crud_user.get_user_by_id(target_user_id)
    if not user_data:
        await update.message.reply_text(_("user_info.prompts.user_not_found", user_id=target_user_id))
        return MAIN_MENU

    current_note = user_data.admin_note if user_data.admin_note else _("user_info.note.no_note")

    message_parts = [
        "╔══════════════════════════════════╗",
        f"║  {_('user_info.note.title')}",
        "╠══════════════════════════════════╣",
        f"║ 📝 {current_note}",
        "╚══════════════════════════════════╝",
    ]
    message_text = "\n".join(message_parts)

    buttons = [
        [InlineKeyboardButton(_("user_info.buttons.edit_note"), callback_data=UserInfoCallback("edit_note", target_user_id).to_string())]
    ]
    if user_data.admin_note:
        buttons.append([InlineKeyboardButton(_("user_info.buttons.delete_note"), callback_data=UserInfoCallback("delete_note", target_user_id).to_string())])
    buttons.append([InlineKeyboardButton(_("user_info.buttons.back"), callback_data=UserInfoCallback("refresh", target_user_id, "full").to_string())])

    inline_keyboard = InlineKeyboardMarkup(buttons)

    await update.effective_message.reply_text(message_text, reply_markup=inline_keyboard)
    return MAIN_MENU


async def prompt_for_note(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer()

    callback_data = UserInfoCallback.from_str(query.data)
    if not callback_data:
        return MAIN_MENU

    if callback_data.action == "delete_note":
        success = await crud_user.update_user_note(callback_data.user_id, None)
        if success:
            await query.edit_message_text(_("user_info.note.note_deleted"))
        else:
            await query.edit_message_text(_("user_info.note.delete_error"))
        return MAIN_MENU

    await query.message.reply_text(_("user_info.prompts.note_prompt"))
    context.user_data['editing_note_for'] = callback_data.user_id
    return EDIT_NOTE


async def save_note(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    note_text = update.message.text.strip()
    target_user_id = context.user_data.get('editing_note_for')

    if not target_user_id:
        await update.message.reply_text(_("user_info.prompts.error_no_user_id"))
        return ConversationHandler.END

    success = await crud_user.update_user_note(target_user_id, note_text)

    if success:
        await update.message.reply_text(_("user_info.note.note_saved"))
    else:
        await update.message.reply_text(_("user_info.note.note_error"))

    del context.user_data['editing_note_for']
    
    context.user_data['target_user_id'] = target_user_id
    return await show_user_full_profile(update, context)


async def refresh_data(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer(_("user_info.messages.refreshing"))

    callback_data = UserInfoCallback.from_str(query.data)
    if not callback_data or not callback_data.user_id:
        return MAIN_MENU

    context.user_data['target_user_id'] = callback_data.user_id
    return await show_user_full_profile(update, context)


async def close_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if update.callback_query:
        await update.callback_query.answer()
        await update.callback_query.message.delete()
        await update.callback_query.message.reply_text(
            _("user_info.messages.back_to_main"),
            reply_markup=get_admin_main_menu_keyboard()
        )
    else:
        await update.message.reply_text(
            _("user_info.messages.back_to_main"),
            reply_markup=get_admin_main_menu_keyboard()
        )

    context.user_data.pop('target_user_id', None)
    context.user_data.pop('editing_note_for', None)

    return ConversationHandler.END


async def handle_block_toggle(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """تغییر وضعیت بلاک کاربر"""
    target_user_id = context.user_data.get('target_user_id')
    if not target_user_id:
        await update.effective_message.reply_text(_("user_info.prompts.error_no_user_id"))
        return MAIN_MENU

    success, is_blocked = await toggle_user_block(target_user_id)

    if not success:
        await update.effective_message.reply_text(_("user_info.block.error"))
        return MAIN_MENU

    if is_blocked:
        await update.effective_message.reply_text(_("user_info.block.blocked", user_id=target_user_id))
    else:
        await update.effective_message.reply_text(_("user_info.block.unblocked", user_id=target_user_id))

    return await show_user_full_profile(update, context)


async def handle_toggle_block(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """تغییر وضعیت بلاک از دکمه شیشه‌ای"""
    query = update.callback_query
    
    target_user_id = int(query.data.split("_")[-1])
    context.user_data['target_user_id'] = target_user_id
    
    LOGGER.info(f"Toggling block for user: {target_user_id}")
    
    success, is_blocked = await toggle_user_block(target_user_id)
    
    LOGGER.info(f"Result: success={success}, is_blocked={is_blocked}")
    
    if not success:
        await query.answer(_("user_info.block.error"), show_alert=True)
        return MAIN_MENU
    
    if is_blocked:
        await query.answer(_("user_info.block.blocked", user_id=target_user_id), show_alert=True)
    else:
        await query.answer(_("user_info.block.unblocked", user_id=target_user_id), show_alert=True)
    
    return await show_user_full_profile(update, context)


async def display_user_info_action(update: Update, context: ContextTypes.DEFAULT_TYPE, telegram_id: int):
    """تابع wrapper برای نمایش اطلاعات کاربر از ماژول‌های دیگر"""
    context.user_data['target_user_id'] = telegram_id
    return await show_user_full_profile(update, context)


async def handle_coming_soon(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """پیام موقت برای دکمه‌های در حال توسعه"""
    query = update.callback_query
    await query.answer(_("user_info.messages.coming_soon"), show_alert=True)
    return MAIN_MENU


async def handle_send_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """شروع ارسال پیام به کاربر"""
    query = update.callback_query
    await query.answer()
    
    target_user_id = int(query.data.split("_")[-1])
    context.user_data['message_target_user_id'] = target_user_id
    
    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton(_("user_info.buttons.cancel"), callback_data=UserInfoCallback("refresh", target_user_id, "full").to_string())]
    ])
    
    await query.edit_message_text(
        _("user_info.message.enter"),
        reply_markup=keyboard
    )
    return SEND_MESSAGE


async def process_send_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """پردازش و ارسال پیام به کاربر"""
    message_text = update.message.text
    target_user_id = context.user_data.get('message_target_user_id')
    
    if not target_user_id:
        await update.message.reply_text(_("user_info.messages.error_generic"))
        return MAIN_MENU
    
    try:
        await context.bot.send_message(
            chat_id=target_user_id,
            text=f"{_('user_info.message.prefix')}{message_text}"
        )
        await update.message.reply_text(_("user_info.message.sent"))
    except Exception as e:
        LOGGER.warning(f"Could not send message to {target_user_id}: {e}")
        await update.message.reply_text(_("user_info.message.failed"))
    
    context.user_data.pop('message_target_user_id', None)
    context.user_data['target_user_id'] = target_user_id
    return await show_user_full_profile(update, context)


async def handle_charge_wallet(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """شارژ کیف پول - ریدایرکت به مدیریت موجودی"""
    query = update.callback_query
    await query.answer()
    
    target_user_id = int(query.data.split("_")[-1])
    
    user_info = await crud_user.get_user_by_id(target_user_id)
    if not user_info:
        await query.answer(_("user_info.prompts.user_not_found", user_id=target_user_id), show_alert=True)
        return MAIN_MENU
    
    context.user_data['managed_user_id'] = target_user_id
    context.user_data['managed_user_info'] = user_info
    
    balance = await crud_user.get_user_wallet_balance(target_user_id) or 0
    
    text = f"{_('user_info.financial.title')}\n\n"
    text += f"{_('user_info.profile.name', name=user_info.first_name)}\n"
    text += f"{_('user_info.profile.user_id', user_id=target_user_id)}\n"
    text += f"{_('user_info.financial.balance', balance=f'{int(balance):,}')}\n\n"
    text += _("user_info.messages.select_option")
    
    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton(_("user_info.financial.increase"), callback_data=f"wallet_increase_{target_user_id}"),
            InlineKeyboardButton(_("user_info.financial.decrease"), callback_data=f"wallet_decrease_{target_user_id}")
        ],
        [
            InlineKeyboardButton(_("user_info.buttons.back"), callback_data=UserInfoCallback("refresh", target_user_id, "full").to_string())
        ]
    ])
    
    await query.edit_message_text(text, reply_markup=keyboard, parse_mode=ParseMode.MARKDOWN)
    return MAIN_MENU


async def handle_wallet_increase(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """درخواست مبلغ افزایش"""
    query = update.callback_query
    await query.answer()
    
    target_user_id = int(query.data.split("_")[-1])
    context.user_data['wallet_action'] = 'increase'
    context.user_data['wallet_user_id'] = target_user_id
    
    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton(_("user_info.buttons.cancel"), callback_data=f"charge_wallet_{target_user_id}")]
    ])
    
    await query.edit_message_text(
        _("user_info.financial.enter_increase"),
        reply_markup=keyboard
    )
    return WALLET_AMOUNT


async def handle_wallet_decrease(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """درخواست مبلغ کاهش"""
    query = update.callback_query
    await query.answer()
    
    target_user_id = int(query.data.split("_")[-1])
    context.user_data['wallet_action'] = 'decrease'
    context.user_data['wallet_user_id'] = target_user_id
    
    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton(_("user_info.buttons.cancel"), callback_data=f"charge_wallet_{target_user_id}")]
    ])
    
    await query.edit_message_text(
        _("user_info.financial.enter_decrease"),
        reply_markup=keyboard
    )
    return WALLET_AMOUNT


async def process_wallet_amount(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """پردازش مبلغ وارد شده"""
    try:
        amount = int(update.message.text.strip().replace(",", ""))
        if amount <= 0:
            raise ValueError
    except (ValueError, TypeError):
        await update.message.reply_text(_("user_info.financial.invalid_amount"))
        return WALLET_AMOUNT
    
    action = context.user_data.get('wallet_action')
    target_user_id = context.user_data.get('wallet_user_id')
    
    if not action or not target_user_id:
        await update.message.reply_text(_("user_info.messages.error_generic"))
        return MAIN_MENU
    
    admin_name = update.effective_user.full_name
    new_balance = None
    
    if action == 'increase':
        new_balance = await crud_user.increase_wallet_balance(target_user_id, amount)
        if new_balance is not None:
            await update.message.reply_text(_("user_info.financial.increased", amount=f"{amount:,}", new_balance=f"{int(new_balance):,}"))
            try:
                await context.bot.send_message(
                    chat_id=target_user_id,
                    text=_("user_info.financial.notify_increase", admin=admin_name, amount=f"{amount:,}", new_balance=f"{int(new_balance):,}")
                )
            except Exception as e:
                LOGGER.warning(f"Could not notify user {target_user_id}: {e}")
    else:
        new_balance = await crud_user.decrease_wallet_balance(target_user_id, amount)
        if new_balance is not None:
            await update.message.reply_text(_("user_info.financial.decreased", amount=f"{amount:,}", new_balance=f"{int(new_balance):,}"))
            try:
                await context.bot.send_message(
                    chat_id=target_user_id,
                    text=_("user_info.financial.notify_decrease", admin=admin_name, amount=f"{amount:,}", new_balance=f"{int(new_balance):,}")
                )
            except Exception as e:
                LOGGER.warning(f"Could not notify user {target_user_id}: {e}")
        else:
            await update.message.reply_text(_("user_info.financial.insufficient"))
            return WALLET_AMOUNT
    
    context.user_data.pop('wallet_action', None)
    context.user_data.pop('wallet_user_id', None)
    
    context.user_data['target_user_id'] = target_user_id
    return await show_user_full_profile(update, context)

async def start_single_transfer(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Start single user transfer to another panel."""
    query = update.callback_query
    await query.answer()
    
    username = query.data.replace("transfer_single_", "")
    context.user_data['transfer_single_username'] = username
    
    # Get current panel
    from database.crud import marzban_link as crud_link
    from database.crud import panel_credential as crud_panel
    
    link = await crud_link.get_link_with_panel_by_username(username)
    if not link:
        await query.edit_message_text(_("user_info.transfer.user_not_found"))
        return
    
    current_panel = link.panel
    context.user_data['transfer_single_source_panel_id'] = current_panel.id
    context.user_data['transfer_single_source_panel_name'] = current_panel.name
    
    # Get other panels of same type
    all_panels = await crud_panel.get_all_panels()
    target_panels = [p for p in all_panels if p.id != current_panel.id and p.panel_type == current_panel.panel_type]
    
    if not target_panels:
        await query.edit_message_text(_("user_info.transfer.no_target_panels"))
        return
    
    # Build keyboard
    keyboard = []
    for panel in target_panels:
        keyboard.append([
            InlineKeyboardButton(
                f"📦 {panel.name}",
                callback_data=f"transfer_single_to_{panel.id}"
            )
        ])
    keyboard.append([
        InlineKeyboardButton(_("user_info.buttons.cancel"), callback_data="cancel_single_transfer")
    ])
    
    await query.edit_message_text(
        _("user_info.transfer.select_target", username=username, panel_name=current_panel.name),
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode=ParseMode.HTML
    )


async def confirm_single_transfer(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Confirm single user transfer."""
    query = update.callback_query
    await query.answer()
    
    target_panel_id = int(query.data.replace("transfer_single_to_", ""))
    
    from database.crud import panel_credential as crud_panel
    target_panel = await crud_panel.get_panel_by_id(target_panel_id)
    
    username = context.user_data.get('transfer_single_username')
    source_panel_name = context.user_data.get('transfer_single_source_panel_name')
    
    if not all([username, source_panel_name, target_panel]):
        await query.edit_message_text(_("errors.generic_error_try_again"))
        return
    
    context.user_data['transfer_single_target_panel_id'] = target_panel_id
    context.user_data['transfer_single_target_panel_name'] = target_panel.name
    
    keyboard = [
        [InlineKeyboardButton(_("user_info.transfer.confirm_yes"), callback_data="do_single_transfer")],
        [InlineKeyboardButton(_("user_info.transfer.confirm_no"), callback_data="cancel_single_transfer")]
    ]
    
    await query.edit_message_text(
        _("user_info.transfer.confirm_message", username=username, source=source_panel_name, target=target_panel.name),
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode=ParseMode.HTML
    )


async def do_single_transfer(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Execute single user transfer."""
    query = update.callback_query
    await query.answer()
    
    username = context.user_data.get('transfer_single_username')
    target_panel_id = context.user_data.get('transfer_single_target_panel_id')
    source_panel_name = context.user_data.get('transfer_single_source_panel_name')
    target_panel_name = context.user_data.get('transfer_single_target_panel_name')
    
    if not all([username, target_panel_id]):
        await query.edit_message_text(_("errors.generic_error_try_again"))
        return
    
    from database.crud import marzban_link as crud_link
    from database.crud import user_note as crud_user_note
    from shared.financial_utils import calculate_custom_price
    from shared.invoice_utils import round_price
    from database.engine import get_session
    from database.models.marzban_link import MarzbanTelegramLink
    from sqlalchemy import update as sql_update
    
    # Step 1: Update price
    note = await crud_user_note.get_user_note(username)
    price_updated = False
    if note and note.subscription_data_limit_gb and note.subscription_duration:
        try:
            new_price = round_price(await calculate_custom_price(
                note.subscription_data_limit_gb,
                note.subscription_duration,
                panel_id=target_panel_id
            ))
            await crud_user_note.create_or_update_user_note(
                marzban_username=username,
                price=new_price
            )
            price_updated = True
        except Exception as e:
            pass
    
    # Step 2: Update panel_id
    async with get_session() as session:
        stmt = sql_update(MarzbanTelegramLink).where(
            MarzbanTelegramLink.marzban_username == username
        ).values(panel_id=target_panel_id)
        await session.execute(stmt)
        await session.commit()
    
    # Build back button
    target_user_id = context.user_data.get('target_user_id')
    keyboard = [[
        InlineKeyboardButton(
            _("user_info.buttons.back_to_services"),
            callback_data=f"tab_services_{target_user_id}"
        )
    ]]
    
    if price_updated:
        await query.edit_message_text(
            _("user_info.transfer.success_with_price", username=username, source=source_panel_name, target=target_panel_name),
            reply_markup=InlineKeyboardMarkup(keyboard),
            parse_mode=ParseMode.HTML
        )
    else:
        await query.edit_message_text(
            _("user_info.transfer.success", username=username, source=source_panel_name, target=target_panel_name),
            reply_markup=InlineKeyboardMarkup(keyboard),
            parse_mode=ParseMode.HTML
        )
    
    # Clean up
    for key in ['transfer_single_username', 'transfer_single_source_panel_id',
                'transfer_single_source_panel_name', 'transfer_single_target_panel_id',
                'transfer_single_target_panel_name']:
        context.user_data.pop(key, None)


async def cancel_single_transfer(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Cancel single transfer."""
    query = update.callback_query
    await query.answer()

    # Clean up
    for key in ['transfer_single_username', 'transfer_single_source_panel_id',
                'transfer_single_source_panel_name', 'transfer_single_target_panel_id',
                'transfer_single_target_panel_name']:
        context.user_data.pop(key, None)

    # Build back button
    target_user_id = context.user_data.get('target_user_id')
    if target_user_id:
        keyboard = [[
            InlineKeyboardButton(
                _("user_info.buttons.back_to_services"),
                callback_data=f"tab_services_{target_user_id}"
            )
        ]]
        await query.edit_message_text(
            _("user_info.transfer.cancelled"),
            reply_markup=InlineKeyboardMarkup(keyboard),
            parse_mode=ParseMode.HTML
        )
    else:
        await query.edit_message_text(_("user_info.transfer.cancelled"))
    
    return MAIN_MENU

async def handle_services_pagination(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Handle pagination for services list."""
    query = update.callback_query
    await query.answer()
    
    # Parse callback data: services_page_{page}_{user_id}
    parts = query.data.split('_')
    page = int(parts[2])
    target_user_id = int(parts[3])
    
    context.user_data['services_page'] = page
    context.user_data['target_user_id'] = target_user_id
    
    # Recreate the update object to call show_tab_services
    return await show_tab_services(update, context)