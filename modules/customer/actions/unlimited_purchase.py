# --- START OF FILE modules/customer/actions/unlimited_purchase.py ---
import logging
import re
from telegram import Update, InlineKeyboardMarkup, InlineKeyboardButton
from telegram.ext import (
    ContextTypes,
    ConversationHandler,
    CallbackQueryHandler,
    MessageHandler,
    filters
)
from shared.invoice_utils import build_invoice_text, build_invoice_keyboard
from telegram.constants import ParseMode
from database.crud import user as crud_user
from database.crud import unlimited_plan as crud_unlimited_plan
from database.crud import discount_code as crud_discount
from database.crud import bot_setting as crud_bot_setting
from modules.payment.actions.creation import create_and_send_invoice
from shared.keyboards import get_back_to_main_menu_keyboard, get_customer_shop_keyboard

from modules.marzban.actions.data_manager import normalize_username
from modules.general.actions import end_conv_and_reroute
from shared.translator import _
# ✨ NEW IMPORTS FOR MULTI-PANEL ARCHITECTURE
from typing import Optional, Dict, Any
from core.panel_api.marzban import MarzbanPanel
from database.crud import panel_credential as crud_panel
# ---
LOGGER = logging.getLogger(__name__)

# ✨ MODIFIED IMPORTS AND STATES
from typing import Optional, Dict, Any
from core.panel_api.marzban import MarzbanPanel
from database.crud import panel_credential as crud_panel

SELECT_PANEL, ASK_USERNAME, CHOOSE_PLAN, CONFIRM_UNLIMITED_PLAN, ASK_DISCOUNT, GET_RECEIPT = range(6)

USERNAME_PATTERN = r"^[a-zA-Z0-9_]{5,20}$"
CANCEL_CALLBACK_DATA = "cancel_unlimited_plan"

def _get_cancel_button() -> InlineKeyboardButton:
    return InlineKeyboardButton(_("buttons.cancel_and_back_to_shop"), callback_data=CANCEL_CALLBACK_DATA)

async def _get_user_from_all_panels(username: str) -> Optional[Dict[str, Any]]:
    """Checks for a user's existence across all panels."""
    all_panels = await crud_panel.get_all_panels()
    for panel in all_panels:
        if panel.panel_type.value == "marzban":
            credentials = {'api_url': panel.api_url, 'username': panel.username, 'password': panel.password}
            api = MarzbanPanel(credentials)
            user_data = await api.get_user_data(username)
            if user_data:
                return user_data
    return None

async def _build_panel_selection_keyboard() -> Optional[InlineKeyboardMarkup]:
    """Builds an inline keyboard for active panel selection by customers."""
    panels = await crud_panel.get_visible_panels()
    if not panels:
        return None
    keyboard = [[InlineKeyboardButton(p.name, callback_data=f"unlim_select_panel_{p.id}")] for p in panels]
    keyboard.append([_get_cancel_button()])
    return InlineKeyboardMarkup(keyboard)

async def _get_user_from_all_panels(username: str) -> Optional[Dict[str, Any]]:
    """Checks for a user's existence across all panels."""
    all_panels = await crud_panel.get_all_panels()
    for panel in all_panels:
        if panel.panel_type.value == "marzban":
            credentials = {'api_url': panel.api_url, 'username': panel.username, 'password': panel.password}
            api = MarzbanPanel(credentials)
            user_data = await api.get_user_data(username)
            if user_data:
                return user_data
    return None

async def start_unlimited_purchase(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    # ✅ چک کردن آیا این ارتقای سرویس موجود است
    upgrade_username = context.user_data.get('upgrade_username')
    
    if not upgrade_username:
        # خرید جدید - پاک کن
        context.user_data.clear()
    
    keyboard = await _build_panel_selection_keyboard()
    if not keyboard:
        await update.effective_message.reply_text(_("panel_manager.add.no_panels_configured"), reply_markup=await get_customer_shop_keyboard())
        return ConversationHandler.END

    if upgrade_username:
        text = _("unlimited_purchase.upgrade_select_panel", username=f"`{upgrade_username}`")
    else:
        text = _("unlimited_purchase.step0_ask_panel")
    
    if update.callback_query:
        await update.callback_query.answer()
        await update.effective_message.edit_text(text, reply_markup=keyboard, parse_mode=ParseMode.MARKDOWN)
    else:
        await update.effective_message.reply_text(text, reply_markup=keyboard, parse_mode=ParseMode.MARKDOWN)

    return SELECT_PANEL

async def select_panel_and_ask_username(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Stores the selected panel and asks for the username with a formatted message."""
    query = update.callback_query
    await query.answer()

    panel_id = int(query.data.split('_')[-1])
    panel = await crud_panel.get_panel_by_id(panel_id)
    panel_name = panel.name if panel else ''
    context.user_data['unlimited_plan'] = {
        'panel_id': panel_id,
        'panel_name': panel_name
    }

    # چک کردن آیا برای این پنل پلن نامحدود وجود داره
    from database.crud import unlimited_plan_category as crud_unlim_cat
    categories = await crud_unlim_cat.get_categories_with_plans(panel_id=panel_id)
    if not categories:
        await query.edit_message_text(
            f"❌ در حال حاضر پلن نامحدودی برای *{panel_name}* موجود نیست.",
            parse_mode=ParseMode.MARKDOWN
        )
        return ConversationHandler.END

    # ✅ چک کردن آیا این ارتقا است
    upgrade_username = context.user_data.get('upgrade_username')
    
    if upgrade_username:
        # ارتقا - مستقیم برو به انتخاب پلن
        context.user_data['unlimited_plan']['username'] = upgrade_username
        
        active_plans = await crud_unlimited_plan.get_active_unlimited_plans()
        if not active_plans:
            await query.edit_message_text(_("unlimited_purchase.no_plans_available"), reply_markup=await get_customer_shop_keyboard())
            return ConversationHandler.END

        keyboard_rows = [
            [InlineKeyboardButton(_("unlimited_purchase.plan_button_format", name=p.plan_name, price=f"{p.price:,}"), callback_data=f"unlim_select_{p.id}")] 
            for p in active_plans
        ]
        keyboard_rows.append([_get_cancel_button()])
        
        text = _("unlimited_purchase.upgrade_select_plan", username=f"`{upgrade_username}`")
        await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(keyboard_rows), parse_mode=ParseMode.MARKDOWN)
        return CHOOSE_PLAN
    
    # خرید جدید - بپرس username
    text = (
        f"💎 <b>{_('unlimited_purchase.title')}</b>\n\n"
        f"{_('unlimited_purchase.step1_ask_username_v2')}\n\n"
        f"❗️ <b>{_('custom_purchase.username_rules_title')}</b>\n"
        f"▪️ {_('custom_purchase.username_rule_length', min=5, max=20)}\n"
        f"▪️ {_('custom_purchase.username_rule_chars')}\n"
        f"▪️ {_('custom_purchase.username_rule_no_space')}\n\n"
        f"{_('custom_purchase.cancel_instruction')}"
    )

    keyboard = InlineKeyboardMarkup([[_get_cancel_button()]])
    await query.edit_message_text(text, reply_markup=keyboard, parse_mode=ParseMode.HTML)
    
    return ASK_USERNAME

async def get_username_and_ask_plan(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    username_input = update.message.text.strip()
    if not re.match(USERNAME_PATTERN, username_input):
        await update.message.reply_text(_("custom_purchase.username_invalid"))
        return ASK_USERNAME

    username_to_check = normalize_username(username_input)
    existing_user = await _get_user_from_all_panels(username_to_check)
    if existing_user and "error" not in existing_user:
        await update.message.reply_text(_("custom_purchase.username_taken"))
        return ASK_USERNAME

    existing_user = await _get_user_from_all_panels(username_to_check)
    context.user_data['unlimited_plan']['username'] = username_to_check
    from database.crud import unlimited_plan_category as crud_unlim_cat

    panel_id = context.user_data.get('unlimited_plan', {}).get('panel_id')
    panel_name = context.user_data.get('unlimited_plan', {}).get('panel_name', '')

    categories = await crud_unlim_cat.get_categories_with_plans(panel_id=panel_id)

    if not categories:
        await update.message.reply_text(
            f"❌ در حال حاضر پلن نامحدودی برای *{panel_name}* موجود نیست.",
            reply_markup=await get_customer_shop_keyboard(),
            parse_mode=ParseMode.MARKDOWN
        )
        return ConversationHandler.END

        keyboard_rows = [
            [InlineKeyboardButton(_("unlimited_purchase.plan_button_format", name=p.plan_name, price=f"{p.price:,}"), callback_data=f"unlim_select_{p.id}")]
            for p in active_plans
        ]
        keyboard_rows.append([_get_cancel_button()])
        text = _("unlimited_purchase.step2_ask_plan", username=username_to_check)
        await update.message.reply_text(text, reply_markup=InlineKeyboardMarkup(keyboard_rows), parse_mode=ParseMode.HTML)
        return CHOOSE_PLAN

    # Save username for later
    context.user_data['unlimited_plan']['username'] = username_to_check

    keyboard_rows = []
    for cat in categories:
        active_plans = [p for p in cat.plans if p.is_active]
        if active_plans:
            button_text = f"{cat.icon} {cat.name} ({len(active_plans)} پلن)"
            keyboard_rows.append([
                InlineKeyboardButton(button_text, callback_data=f"unlim_cat_{cat.id}")
            ])

    keyboard_rows.append([_get_cancel_button()])

    text = f"💎 <b>پلن‌های نامحدود</b>\n━━━━━━━━━━━━━━━━━━━━\n\n👇 یک دسته را انتخاب کنید:"
    await update.message.reply_text(text, reply_markup=InlineKeyboardMarkup(keyboard_rows), parse_mode=ParseMode.HTML)
    return CHOOSE_PLAN
async def show_category_plans(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Show plans of a selected category."""
    from database.crud import unlimited_plan_category as crud_unlim_cat

    query = update.callback_query
    await query.answer()

    cat_id = int(query.data.split('_')[-1])
    category = await crud_unlim_cat.get_category_by_id(cat_id)

    if not category:
        await query.edit_message_text("❌ دسته پیدا نشد.")
        return ConversationHandler.END

    active_plans = [p for p in category.plans if p.is_active]

    if not active_plans:
        await query.edit_message_text("❌ این دسته پلن فعالی ندارد.")
        return ConversationHandler.END

    keyboard_rows = []
    for p in sorted(active_plans, key=lambda x: x.sort_order):
        keyboard_rows.append([
            InlineKeyboardButton(
                _("unlimited_purchase.plan_button_format", name=p.plan_name, price=f"{p.price:,}"),
                callback_data=f"unlim_select_{p.id}"
            )
        ])

    keyboard_rows.append([InlineKeyboardButton("🔙 بازگشت به دسته‌ها", callback_data="unlim_back_to_categories")])

    text = f"{category.icon} <b>{category.name}</b>\n━━━━━━━━━━━━━━━━━━━━\n\n👇 یک پلن را انتخاب کنید:"
    await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(keyboard_rows), parse_mode=ParseMode.HTML)
    return CHOOSE_PLAN


async def back_to_categories(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Go back to category list."""
    from database.crud import unlimited_plan_category as crud_unlim_cat

    query = update.callback_query
    await query.answer()

    panel_id = context.user_data.get('unlimited_plan', {}).get('panel_id')
    categories = await crud_unlim_cat.get_categories_with_plans(panel_id=panel_id)

    keyboard_rows = []
    for cat in categories:
        active_plans = [p for p in cat.plans if p.is_active]
        if active_plans:
            button_text = f"{cat.icon} {cat.name} ({len(active_plans)} پلن)"
            keyboard_rows.append([
                InlineKeyboardButton(button_text, callback_data=f"unlim_cat_{cat.id}")
            ])

    keyboard_rows.append([_get_cancel_button()])

    text = f"💎 <b>پلن‌های نامحدود</b>\n━━━━━━━━━━━━━━━━━━━━\n\n👇 یک دسته را انتخاب کنید:"
    await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(keyboard_rows), parse_mode=ParseMode.HTML)
    return CHOOSE_PLAN
    
async def select_plan_and_confirm(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Shows combined invoice with card info directly - creates invoice first."""
    from database.crud import financial_setting as crud_financial
    from database.crud import pending_invoice as crud_invoice
    from database.crud import user_note as crud_user_note
    from shared.financial_utils import calculate_payment_details
    
    query = update.callback_query
    await query.answer()

    plan_id = int(query.data.split('_')[-1])
    plan = await crud_unlimited_plan.get_unlimited_plan_by_id(plan_id)
    if not plan or not plan.is_active:
        await query.edit_message_text(_("unlimited_purchase.plan_not_available"), reply_markup=None)
        return ConversationHandler.END

    user_id = update.effective_user.id
    username = context.user_data['unlimited_plan']['username']
    duration_days = plan.duration_days or 30
    
    context.user_data['unlimited_plan'].update({
        'plan_id': plan.id,
        'plan_name': plan.plan_name,
        'price': plan.price,
        'max_ips': plan.max_ips,
        'duration_days': duration_days
    })
    
    context.user_data['unlimited_plan']['original_price'] = plan.price
    context.user_data['unlimited_plan']['discount_code'] = None
    context.user_data['unlimited_plan']['discount_amount'] = 0

    # Save user_note
    await crud_user_note.create_or_update_user_note(
        marzban_username=username,
        duration=duration_days,
        data_limit_gb=0,
        price=plan.price
    )

    # Prepare plan_details
    upgrade_username = context.user_data.get('upgrade_username')
    plan_details = {
        "invoice_type": "NEW_USER_UNLIMITED",
        "username": upgrade_username if upgrade_username else username,
        "plan_id": plan.id,
        "plan_name": plan.plan_name,
        "max_ips": plan.max_ips,
        "price": plan.price,
        "original_price": plan.price,
        "panel_id": context.user_data['unlimited_plan'].get('panel_id'),
        "duration": duration_days,
        "volume": 0,
        "plan_type": "unlimited",
        "is_upgrade": True if upgrade_username else False
    }

    # ✅ CREATE INVOICE NOW
    payment_info = await calculate_payment_details(user_id, plan.price)
    
    invoice_obj = await crud_invoice.create_pending_invoice({
        'user_id': user_id,
        'plan_details': plan_details,
        'price': plan.price,
        'from_wallet_amount': payment_info["paid_from_wallet"]
    })
    
    if not invoice_obj:
        await query.edit_message_text(_("customer_service.system_error_retry"))
        return ConversationHandler.END
    
    LOGGER.info(f"Unlimited Invoice #{invoice_obj.invoice_id} created for user {user_id}.")
    
    # Store for later use
    context.user_data['invoice_id'] = invoice_obj.invoice_id
    context.user_data['pending_plan_details'] = plan_details

    # Show combined invoice
    await _send_combined_invoice_unlimited(query, context, user_id, plan_details, invoice_obj.invoice_id, payment_info)
    
    return CONFIRM_UNLIMITED_PLAN
async def ask_discount_code(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Ask user to enter discount code."""
    query = update.callback_query
    await query.answer()
    
    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton(_("buttons.cancel"), callback_data="cancel_discount_input")]
    ])
    
    await query.edit_message_text(
        _("custom_purchase.ask_discount_code"), 
        reply_markup=keyboard,
        parse_mode=ParseMode.MARKDOWN
    )
    return ASK_DISCOUNT
async def cancel_discount_input(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Cancel discount input and show invoice again."""
    query = update.callback_query
    await query.answer()
    
    user_id = update.effective_user.id
    plan_details = context.user_data.get('pending_plan_details', {})
    invoice_id = context.user_data.get('invoice_id')
    
    if not plan_details or not invoice_id:
        await query.edit_message_text(_("errors.plan_info_not_found"))
        return ConversationHandler.END
    
    from shared.financial_utils import calculate_payment_details
    payment_info = await calculate_payment_details(user_id, plan_details['price'])
    
    # Show invoice again
    await _send_combined_invoice_unlimited(query, context, user_id, plan_details, invoice_id, payment_info)
    
    return CONFIRM_UNLIMITED_PLAN

async def apply_discount_code(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    from shared.financial_utils import calculate_payment_details
    from database.crud import pending_invoice as crud_invoice
    
    code = update.message.text.strip().upper()
    user_id = update.effective_user.id

    plan_data = context.user_data.get('unlimited_plan', {})
    plan_details = context.user_data.get('pending_plan_details', {})
    original_price = plan_data.get('original_price', plan_data.get('price', 0))
    invoice_id = context.user_data.get('invoice_id')

    is_valid, discount, error_msg = await crud_discount.validate_discount_code(code, user_id)

    if not is_valid:
        await update.message.reply_text(_("custom_purchase.discount_invalid"), parse_mode=ParseMode.MARKDOWN)
        
        # Recalculate payment_info and show invoice again
        payment_info = await calculate_payment_details(user_id, original_price)
        
        class MockQuery:
            async def edit_message_text(self, text, reply_markup=None, parse_mode=None):
                await update.message.reply_text(text, reply_markup=reply_markup, parse_mode=parse_mode)
        
        await _send_combined_invoice_unlimited(MockQuery(), context, user_id, plan_details, invoice_id, payment_info)
        return CONFIRM_UNLIMITED_PLAN

    final_price = await crud_discount.calculate_discount(original_price, discount)
    discount_amount = original_price - final_price

    # Update plan_data
    context.user_data['unlimited_plan']['price'] = final_price
    context.user_data['unlimited_plan']['discount_code'] = code
    await crud_user.increment_discount_codes_used(user_id)  # ✅ NEW
    context.user_data['unlimited_plan']['discount_amount'] = discount_amount

    # Update plan_details
    plan_details['price'] = final_price
    plan_details['discount_code'] = code
    plan_details['discount_amount'] = discount_amount
    context.user_data['pending_plan_details'] = plan_details

    # ✅ Update invoice in DB with new price
    if invoice_id:
        await crud_invoice.update_invoice_price(invoice_id, final_price, plan_details)

    # Recalculate payment_info with new price
    payment_info = await calculate_payment_details(user_id, final_price)

    await update.message.reply_text(_("custom_purchase.discount_applied"), parse_mode=ParseMode.MARKDOWN)
    
    class MockQuery:
        async def edit_message_text(self, text, reply_markup=None, parse_mode=None):
            await update.message.reply_text(text, reply_markup=reply_markup, parse_mode=parse_mode)
    
    await _send_combined_invoice_unlimited(MockQuery(), context, user_id, plan_details, invoice_id, payment_info)
    
    return CONFIRM_UNLIMITED_PLAN


async def _show_unlimited_preview_again(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Show preview again after invalid discount code."""
    plan_data = context.user_data.get('unlimited_plan', {})
    original_price = plan_data.get('original_price', plan_data.get('price', 0))

    text = _("unlimited_purchase.invoice_preview",
             username=plan_data['username'],
             plan_name=plan_data['plan_name'],
             max_ips=plan_data['max_ips'],
             price=f"{original_price:,}")

    keyboard = [
        [InlineKeyboardButton(_("buttons.apply_discount_code"), callback_data="unlim_apply_discount")],
        [InlineKeyboardButton(_("buttons.confirm_and_get_invoice"), callback_data="unlim_confirm_final")],
        [_get_cancel_button()]
    ]
    await update.message.reply_text(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.HTML)
    return CONFIRM_UNLIMITED_PLAN

async def generate_unlimited_invoice(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Handles 'send receipt' button - invoice already created, just ask for photo."""
    query = update.callback_query
    await query.answer()
    
    invoice_id = context.user_data.get('invoice_id')
    
    if not invoice_id:
        await query.edit_message_text(_("errors.plan_info_not_found"))
        return ConversationHandler.END
    
    LOGGER.info(f"User {query.from_user.id} clicked send receipt for unlimited invoice #{invoice_id}")
    
    # Ask for photo directly
    text_prompt = _("customer.receipt.photo_prompt_with_invoice", invoice_id=invoice_id)
    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton(_("keyboards.buttons.cancel_operation"), callback_data=CANCEL_CALLBACK_DATA)]
    ])
    
    await query.edit_message_text(text_prompt, reply_markup=keyboard, parse_mode=ParseMode.MARKDOWN)
    
    context.user_data.pop('upgrade_username', None)
    
    return GET_RECEIPT

async def cancel_unlimited_purchase(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    from .panel import show_customer_panel
    query = update.callback_query
    await query.answer()
    
    await query.edit_message_text(_("unlimited_purchase.purchase_cancelled"), reply_markup=None)
    context.user_data.clear()
    
    class DummyUpdate:
        def __init__(self, original_update):
            self.message = original_update.effective_message
            self.effective_chat = original_update.effective_chat
            self.callback_query = None

    await show_customer_panel(DummyUpdate(update), context)
    
    return ConversationHandler.END

MAIN_MENU_REGEX = f'^({_("keyboards.customer_main_menu.shop")}|{_("keyboards.customer_main_menu.my_services")}|{_("keyboards.customer_main_menu.connection_guide")}|{_("keyboards.general.back_to_main_menu")})$'
IGNORE_MAIN_MENU_FILTER = filters.TEXT & ~filters.COMMAND & ~filters.Regex(MAIN_MENU_REGEX)

unlimited_purchase_conv = ConversationHandler(


    name="customer_actions_unlimited_purchase_conv", persistent=True,
    entry_points=[MessageHandler(filters.Regex(f'^{_("keyboards.customer_shop.unlimited_volume_plan")}$'), start_unlimited_purchase)],
    states={
        SELECT_PANEL: [CallbackQueryHandler(select_panel_and_ask_username, pattern=r'^unlim_select_panel_\d+$')],
        ASK_USERNAME: [MessageHandler(IGNORE_MAIN_MENU_FILTER, get_username_and_ask_plan)],
        CHOOSE_PLAN: [CallbackQueryHandler(select_plan_and_confirm, pattern=r'^unlim_select_\d+$')],
        CONFIRM_UNLIMITED_PLAN: [
            CallbackQueryHandler(generate_unlimited_invoice, pattern=r'^unlim_confirm_final$'),
            CallbackQueryHandler(ask_discount_code, pattern=r'^unlim_apply_discount$'),
        ],
        ASK_DISCOUNT: [
            MessageHandler(IGNORE_MAIN_MENU_FILTER, apply_discount_code),
            CallbackQueryHandler(cancel_discount_input, pattern=r'^cancel_discount_input$'),
        ],
    },
    fallbacks=[
        CallbackQueryHandler(cancel_unlimited_purchase, pattern=f'^{CANCEL_CALLBACK_DATA}$'),
        MessageHandler(filters.Regex(MAIN_MENU_REGEX), end_conv_and_reroute),
    ],
    conversation_timeout=600,
)
# --- END OF FILE modules/customer/actions/unlimited_purchase.py ---

async def _send_combined_invoice_unlimited(
    query,
    context: ContextTypes.DEFAULT_TYPE,
    user_id: int,
    plan_details: dict,
    invoice_id: int,
    payment_info: dict
):
    """Send combined invoice with card info and discount option for unlimited plans."""
    from shared.invoice_utils import build_invoice_text, build_invoice_keyboard
    
    plan_data = context.user_data.get('unlimited_plan', {})
    
    price = plan_details['price']
    original_price = plan_details.get('original_price', price)
    discount_code = plan_details.get('discount_code')
    discount_amount = plan_details.get('discount_amount', 0)
    
    # ساخت متن فاکتور
    text = await build_invoice_text(
        invoice_id=str(invoice_id),
        username=plan_details.get('username'),
        panel_name=plan_data.get('plan_name'),
        duration_days=plan_data.get('duration_days'),
        price=price,
        original_price=original_price,
        paid_from_wallet=payment_info.get('paid_from_wallet', 0),
        payable_amount=payment_info.get('payable_amount', 0),
        is_unlimited=True,
        discount_code=discount_code,
        discount_amount=discount_amount
    )
    
    # ساخت کیبورد
    keyboard = await build_invoice_keyboard(
        invoice_id=str(invoice_id),
        price=price,
        has_sufficient_funds=payment_info.get('has_sufficient_funds', False),
        has_discount=discount_code is not None,
        discount_callback="unlim_apply_discount",
        receipt_callback="unlim_send_receipt_now",
        cancel_callback="cancel_unlimited_plan"
    )
    
    await query.edit_message_text(text, reply_markup=keyboard, parse_mode=ParseMode.MARKDOWN)

async def handle_receipt_in_unlimited(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Handles receipt photo within unlimited purchase flow."""
    from modules.customer.actions.receipt import handle_receipt_photo
    await handle_receipt_photo(update, context)
    return ConversationHandler.END


async def warn_photo_required_unlimited(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Warns user to send photo, not text."""
    await update.message.reply_text(_("customer.receipt.invalid_input_warning"))
    return GET_RECEIPT