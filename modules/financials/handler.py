# FILE: modules/financials/handler.py

import logging
import re
from telegram.ext import (
    Application, CallbackQueryHandler, MessageHandler, 
    filters, ConversationHandler, CommandHandler
)
from telegram import Update
from shared.translator import _
from .actions.settings import (
    card_settings_conv,
    plan_name_settings_conv,
    commission_settings_conv,
    show_financial_menu,
    show_payment_methods_menu,
    show_plan_management_menu,
    back_to_main_settings_menu
)
from .actions import (
    unlimited_plans_admin,
    unlimited_categories_admin,
    volumetric_plans_admin,
    duration_plans_admin,
    preset_categories_admin,
    preset_plans_admin, 
    wallet_admin, 
    balance_management,
    gift,
    discount
)
from shared.callbacks import show_coming_soon
from shared.auth import get_admin_fallbacks

LOGGER = logging.getLogger(__name__)

def register(application: Application):
    """
    Registers handlers for the ADMIN financial settings panel.
    """
    from shared.callbacks import main_menu_fallback
    
    LOGGER.info("Registering financials settings module handlers...")
    
    cancel_fallback = [CommandHandler('cancel', main_menu_fallback)]

    # Discount codes
    discount.add_discount_conv.fallbacks.extend(cancel_fallback)
    application.add_handler(discount.add_discount_conv)
    application.add_handler(CallbackQueryHandler(discount.show_discount_menu, pattern=r'^show_discount_menu$'))
    application.add_handler(CallbackQueryHandler(discount.show_discount_details, pattern=r'^discount_details_'))
    application.add_handler(CallbackQueryHandler(discount.toggle_discount, pattern=r'^discount_toggle_'))
    application.add_handler(CallbackQueryHandler(discount.delete_discount_confirm, pattern=r'^discount_delete_[^c]'))
    application.add_handler(CallbackQueryHandler(discount.delete_discount_execute, pattern=r'^discount_delete_confirm_'))

    # --- Attaching fallbacks to imported ConversationHandlers ---
    card_settings_conv.fallbacks.extend(cancel_fallback)
    plan_name_settings_conv.fallbacks.extend(cancel_fallback)
    commission_settings_conv.fallbacks.extend(cancel_fallback)
    unlimited_plans_admin.add_unlimited_plan_conv.fallbacks.extend(cancel_fallback)

    volumetric_plans_admin.add_tier_conv.fallbacks.extend(cancel_fallback)
    volumetric_plans_admin.edit_tier_conv.fallbacks.extend(cancel_fallback)
    wallet_admin.edit_amounts_conv.fallbacks.extend(cancel_fallback)
    
    # ✅ NEW: Duration tier fallbacks
    duration_plans_admin.add_duration_tier_conv.fallbacks.extend(cancel_fallback)
    duration_plans_admin.edit_duration_tier_conv.fallbacks.extend(cancel_fallback)
        # ✅ Preset plans fallbacks
    preset_plans_admin.add_preset_plan_conv.fallbacks.extend(cancel_fallback)
    preset_plans_admin.edit_preset_plan_conv.fallbacks.extend(cancel_fallback)
    preset_categories_admin.add_category_conv.fallbacks.extend(cancel_fallback)
    preset_categories_admin.edit_category_conv.fallbacks.extend(cancel_fallback)

    # --- Conversation Handler for Balance Management ---
    balance_management_conv = ConversationHandler(

        name="financials_balance_management_conv", persistent=True,
        entry_points=[
            CallbackQueryHandler(balance_management.start_balance_management, pattern='^admin_manage_balance$')
        ],
        states={
            balance_management.GET_USER_ID: [
                MessageHandler(filters.Regex(f'^{_("keyboards.financials.balance_management_back_button")}$'), balance_management.end_management_and_show_financial_menu),
                MessageHandler(filters.TEXT & ~filters.COMMAND, balance_management.process_user_id),
            ],
            balance_management.SHOW_USER_BALANCE: [
                CallbackQueryHandler(balance_management.prompt_for_amount, pattern=r'^balance_')
            ],
            balance_management.GET_AMOUNT: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, balance_management.process_amount),
                CallbackQueryHandler(balance_management.show_user_balance_menu, pattern=r'^back_to_user_menu_from_amount$')
            ],
        },
        fallbacks=cancel_fallback,
    )

    # --- Conversation Handlers for Gift Management ---
    welcome_gift_conv = ConversationHandler(

        name="financials_welcome_gift_conv", persistent=True,
        entry_points=[CallbackQueryHandler(gift.prompt_for_welcome_gift, pattern='^admin_gift_set_welcome$')],
        states={
            gift.GET_WELCOME_AMOUNT: [MessageHandler(filters.TEXT & ~filters.COMMAND, gift.save_welcome_gift)]
        },
        fallbacks=[
            CommandHandler('cancel', main_menu_fallback),
            CallbackQueryHandler(gift.cancel_gift_flow, pattern='^back_to_gift_menu$'),
            CallbackQueryHandler(gift.cancel_gift_flow, pattern='^back_to_financial_settings$'),
            CallbackQueryHandler(gift.cancel_gift_flow, pattern='^admin_gift_management$'),
        ],
        conversation_timeout=300,
        map_to_parent={
            ConversationHandler.END: gift.MENU
        }
    )

    universal_gift_conv = ConversationHandler(


        name="financials_universal_gift_conv", persistent=True,
        entry_points=[CallbackQueryHandler(gift.prompt_for_universal_gift, pattern='^admin_gift_send_universal$')],
        states={
            gift.GET_UNIVERSAL_AMOUNT: [MessageHandler(filters.TEXT & ~filters.COMMAND, gift.prompt_for_gift_confirmation)],
            gift.CONFIRM_UNIVERSAL_GIFT: [MessageHandler(filters.TEXT & ~filters.COMMAND, gift.process_universal_gift)]
        },
        fallbacks=[
            CommandHandler('cancel', main_menu_fallback),
            CallbackQueryHandler(gift.cancel_gift_flow, pattern='^back_to_gift_menu$'),
            CallbackQueryHandler(gift.cancel_gift_flow, pattern='^back_to_financial_settings$'),
            CallbackQueryHandler(gift.cancel_gift_flow, pattern='^admin_gift_management$'),
        ],
        conversation_timeout=300,
        map_to_parent={
            ConversationHandler.END: gift.MENU
        }
    )

    gift_management_conv = ConversationHandler(


        name="financials_gift_management_conv", persistent=True,
        entry_points=[CallbackQueryHandler(gift.show_gift_management_menu, pattern='^admin_gift_management$')],
        states={
            gift.MENU: [
                welcome_gift_conv,
                universal_gift_conv,
                CallbackQueryHandler(show_financial_menu, pattern='^back_to_financial_settings$')
            ]
        },
        fallbacks=[CommandHandler('cancel', main_menu_fallback)],
        conversation_timeout=600,
        allow_reentry=True
    )

    # --- Register ALL Conversation Handlers ---
    application.add_handler(card_settings_conv)
    application.add_handler(plan_name_settings_conv)
    application.add_handler(commission_settings_conv)
    application.add_handler(unlimited_plans_admin.add_unlimited_plan_conv)

    application.add_handler(volumetric_plans_admin.add_tier_conv)
    application.add_handler(volumetric_plans_admin.edit_tier_conv)
    application.add_handler(wallet_admin.edit_amounts_conv)
    application.add_handler(balance_management_conv)
    application.add_handler(gift_management_conv)
    
    # ✅ NEW: Duration tier handlers
    application.add_handler(duration_plans_admin.add_duration_tier_conv)
    application.add_handler(duration_plans_admin.edit_duration_tier_conv)
        # ✅ Preset plans handlers
    application.add_handler(preset_plans_admin.add_preset_plan_conv)
    application.add_handler(preset_plans_admin.edit_preset_plan_conv)

    application.add_handler(preset_categories_admin.add_category_conv)
    application.add_handler(preset_categories_admin.edit_category_conv)

    # --- Register Standalone Handlers ---
    financial_settings_btn = f'^{_("keyboards.settings_and_tools.financial_settings")}$'
    
    standalone_handlers = [    
    
        MessageHandler(filters.Regex(f'^{re.escape(_("financials_settings.button_plan_management"))}$'), show_plan_management_menu),

        MessageHandler(filters.Regex(financial_settings_btn), show_financial_menu),
        CallbackQueryHandler(show_payment_methods_menu, pattern=r'^show_payment_methods$'),
        CallbackQueryHandler(show_plan_management_menu, pattern=r'^show_plan_management$'),
        CallbackQueryHandler(wallet_admin.show_wallet_settings_menu, pattern=r'^admin_wallet_settings$'),
        CallbackQueryHandler(show_financial_menu, pattern=r'^back_to_financial_settings$'),
        CallbackQueryHandler(back_to_main_settings_menu, pattern=r'^back_to_main_settings$'),
        CallbackQueryHandler(show_plan_management_menu, pattern=r'^back_to_plan_management$'),
        CallbackQueryHandler(unlimited_plans_admin.manage_unlimited_plans_menu, pattern=r'^admin_manage_unlimited$'),
        CallbackQueryHandler(unlimited_plans_admin.manage_unlimited_plans_menu, pattern=r'^manage_unlimited_plans$'),
        CallbackQueryHandler(unlimited_plans_admin.confirm_delete_plan, pattern=r'^unlimplan_delete_'),
        CallbackQueryHandler(unlimited_plans_admin.execute_delete_plan, pattern=r'^unlimplan_do_delete_'),
        CallbackQueryHandler(unlimited_plans_admin.toggle_plan_status, pattern=r'^unlimplan_toggle_'),
        CallbackQueryHandler(unlimited_plans_admin.show_category_plans_admin, pattern=r'^unlimadmin_cat_'),
                # Unlimited plan categories handlers
        CallbackQueryHandler(unlimited_categories_admin.manage_categories_menu, pattern=r'^unlimcat_manage$'),
        CallbackQueryHandler(unlimited_categories_admin.add_category_ask_name, pattern=r'^unlimcat_add_new$'),
        CallbackQueryHandler(unlimited_categories_admin.delete_category_confirm, pattern=r'^unlimcat_delete_'),
        CallbackQueryHandler(unlimited_categories_admin.execute_delete_category, pattern=r'^unlimcat_confirm_delete_'),
        CallbackQueryHandler(unlimited_categories_admin.edit_category_ask_name, pattern=r'^unlimcat_edit_'),
        CallbackQueryHandler(unlimited_categories_admin.show_category_plans, pattern=r'^unlimcat_plans_'),
        CallbackQueryHandler(unlimited_categories_admin.link_plan_to_category, pattern=r'^unlimcat_link_'),
        CallbackQueryHandler(unlimited_categories_admin.unlink_plan_from_category, pattern=r'^unlimcat_unlink_'),
        CallbackQueryHandler(volumetric_plans_admin.manage_volumetric_plans_menu, pattern=r'^admin_manage_volumetric$'),
        CallbackQueryHandler(volumetric_plans_admin.show_panel_volumetric_tiers, pattern=r'^vol_panel_'),
        CallbackQueryHandler(volumetric_plans_admin.confirm_delete_tier, pattern=r'^vol_delete_tier_'),
        CallbackQueryHandler(volumetric_plans_admin.execute_delete_tier, pattern=r'^vol_do_delete_tier_'),
        
        
        # ✅ NEW: Duration tier handlers
        CallbackQueryHandler(duration_plans_admin.manage_duration_plans_menu, pattern=r'^admin_manage_duration$'),
        CallbackQueryHandler(duration_plans_admin.confirm_delete_tier, pattern=r'^dur_delete_tier_'),
        CallbackQueryHandler(duration_plans_admin.execute_delete_tier, pattern=r'^dur_do_delete_tier_'),

                # ✅ Preset plans handlers
        CallbackQueryHandler(preset_plans_admin.manage_preset_plans_menu, pattern=r'^admin_manage_preset$'),
        CallbackQueryHandler(preset_plans_admin.start_add_plan, pattern=r'^preset_add$'),
        CallbackQueryHandler(preset_plans_admin.toggle_plan_status, pattern=r'^preset_toggle_'),
        CallbackQueryHandler(preset_plans_admin.confirm_delete_plan, pattern=r'^preset_delete_'),
        CallbackQueryHandler(preset_plans_admin.execute_delete_plan, pattern=r'^preset_do_delete_'),
        CallbackQueryHandler(preset_plans_admin.show_category_plans, pattern=r'^preset_cat_view_'),
        CallbackQueryHandler(preset_plans_admin.show_category_plans, pattern=r'^preset_page_'),
        CallbackQueryHandler(preset_plans_admin.move_plan_up, pattern=r'^preset_up_'),
        CallbackQueryHandler(preset_plans_admin.move_plan_down, pattern=r'^preset_down_'),


        CallbackQueryHandler(preset_categories_admin.manage_categories_menu, pattern=r'^admin_manage_categories$'),
        CallbackQueryHandler(preset_categories_admin.toggle_category, pattern=r'^cat_toggle_'),
        CallbackQueryHandler(preset_categories_admin.move_category_up, pattern=r'^cat_up_'),
        CallbackQueryHandler(preset_categories_admin.move_category_down, pattern=r'^cat_down_'),
        CallbackQueryHandler(preset_categories_admin.confirm_delete_category, pattern=r'^cat_delete_'),
        CallbackQueryHandler(preset_categories_admin.execute_delete_category, pattern=r'^cat_do_delete_'),
        
        CallbackQueryHandler(show_coming_soon, pattern=r'^coming_soon$'),
    ]
    # Unlimited category text handlers (for add/edit name)
    async def handle_unlimcat_text(update: Update, context):
        if context.user_data.get('unlimcat_adding'):
            await unlimited_categories_admin.save_new_category(update, context)
        elif context.user_data.get('unlimcat_editing'):
            await unlimited_categories_admin.save_edit_category(update, context)

    application.add_handler(MessageHandler(
        filters.TEXT & ~filters.COMMAND & filters.Regex(r'^(?!.*(/|🔙|💰|📊|💎|⚙️|👤|📓))'),
        handle_unlimcat_text
    ), group=5)
    application.add_handlers(standalone_handlers)
    LOGGER.info("Financials settings module handlers registered successfully.")