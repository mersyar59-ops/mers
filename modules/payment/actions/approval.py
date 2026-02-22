# FILE: modules/payment/actions/approval.py
# Note: All instances of parse_mode have been reviewed and set to ParseMode.HTML 
# to correctly render HTML tags like <b> and <code> in Telegram messages.

import qrcode
import io
import logging
from telegram import Update
from telegram.ext import ContextTypes
from telegram.constants import ParseMode
from decimal import Decimal
from database.models.panel_credential import PanelType
from shared.panel_utils import _get_api_for_panel as _get_api_for_panel_by_obj
from database.crud import (
    pending_invoice as crud_invoice,
    marzban_link as crud_marzban_link,
    user as crud_user,
    user_note as crud_user_note,
    panel_credential as crud_panel,
    bot_managed_user as crud_bot_managed_user,
    discount_code as crud_discount
)
from telegram import InlineKeyboardMarkup, InlineKeyboardButton
from shared.panel_utils import _get_api_for_panel
from shared.keyboards import get_customer_main_menu_keyboard
from core.panel_api.base import PanelAPI
from core.panel_api.marzban import MarzbanPanel
from modules.marzban.actions import helpers as marzban_helpers
from typing import Optional
from shared.translator import _
from shared.log_channel import send_log
from database.models.pending_invoice import PendingInvoice
from database.crud import user_alert as crud_alert

LOGGER = logging.getLogger(__name__)


async def _use_discount_if_exists(plan_details: dict) -> None:
    """Mark discount code as used if it was applied to this invoice."""
    discount_code = plan_details.get('discount_code')
    if discount_code:
        try:
            await crud_discount.use_discount_code(discount_code)
            LOGGER.info(f"Discount code '{discount_code}' marked as used.")
        except Exception as e:
            LOGGER.warning(f"Failed to mark discount code '{discount_code}' as used: {e}")


async def _get_api_for_user(marzban_username: str) -> Optional[PanelAPI]:
    link = await crud_marzban_link.get_link_with_panel_by_username(marzban_username)
    if not link or not link.panel:
        LOGGER.error(f"Could not find a panel for user '{marzban_username}'. Link or panel data is missing.")
        return None
    
    return await _get_api_for_panel(link.panel_id)


async def _approve_manual_invoice(context: ContextTypes.DEFAULT_TYPE, invoice: PendingInvoice, query: Update, admin_user):
    customer_id = invoice.user_id
    plan_details = invoice.plan_details
    invoice_id = invoice.invoice_id

    username = plan_details.get('username')
    duration = plan_details.get('duration')
    volume = plan_details.get('volume')
    price = plan_details.get('price')

    if not all([username, duration is not None, volume is not None, price is not None]):
        await query.edit_message_caption(caption=f"{query.message.caption}\n\n{_('financials_payment.error_incomplete_plan_details')}")
        return

    await crud_user_note.create_or_update_user_note(
        marzban_username=username,
        duration=duration,
        data_limit_gb=volume,
        price=price
    )
    LOGGER.info(f"Subscription details for '{username}' saved/updated from manual invoice #{invoice_id}.")

    await crud_invoice.update_invoice_status(invoice_id, 'approved')

    # پاک کردن هشدارهای قبلی
    try:
        link = await crud_marzban_link.get_link_with_panel_by_username(username)
        if link:
            await crud_alert.clear_user_alerts(
                telegram_id=customer_id,
                panel_username=username,
                panel_id=link.panel_id
            )
            LOGGER.info(f"Cleared alerts for {username} after manual invoice approval")
    except Exception as e:
        LOGGER.warning(f"Failed to clear alerts for {username}: {e}")

    try:
        await context.bot.send_message(
            customer_id, 
            _("financials_payment.payment_approved_existing_user", id=invoice_id, username=username),
            parse_mode=ParseMode.HTML
        )
    except Exception as e:
        LOGGER.error(f"Failed to send manual payment confirmation to customer {customer_id}: {e}")

    final_caption = f"{query.message.caption}{_('financials_payment.admin_log_payment_approved_existing', username=username, admin_name=admin_user.full_name)}"
    await query.edit_message_caption(caption=final_caption, parse_mode=ParseMode.HTML)
    
    log_message = _("log.manual_invoice_approved", 
                    invoice_id=invoice_id, 
                    username=f"<code>{username}</code>", 
                    price=f"{int(price):,}",
                    customer_id=customer_id,
                    admin_name=admin_user.full_name)
    await send_log(context.bot, log_message, parse_mode=ParseMode.HTML)

async def _approve_new_user_creation(context: ContextTypes.DEFAULT_TYPE, invoice: PendingInvoice, query: Update, admin_user):
    from modules.marzban.actions.add_user import add_user_to_panel_from_template
    from modules.marzban.actions import helpers as marzban_helpers
    
    customer_id = invoice.user_id
    plan_details = invoice.plan_details
    invoice_id = invoice.invoice_id
    
    panel_id = plan_details.get('panel_id')
    if not panel_id:
        await query.edit_message_caption(caption=f"{query.message.caption}\n\n{_('financials_payment.error_no_panel_id')}")
        return

    panel = await crud_panel.get_panel_by_id(panel_id)
    if not panel:
        await query.edit_message_caption(caption=f"{query.message.caption}\n\n{_('panel_manager.errors.panel_not_found_in_invoice')}")
        return
    panel_name = panel.name

    marzban_username = plan_details.get('username')
    plan_type = plan_details.get("plan_type")
    duration_days = plan_details.get('duration')
    price = plan_details.get('price')
    max_ips = plan_details.get('max_ips')
    data_limit_gb = 0 if plan_type == "unlimited" else plan_details.get('volume')
    
    # ✅ چک کردن آیا این تمدید با پلن جدید است
    is_upgrade = plan_details.get('is_upgrade', False)

    # Check if panel actually changed (user exists on different panel)
    is_panel_change = False
    old_panel_id = None
    if is_upgrade:
        link = await crud_marzban_link.get_link_with_panel_by_username(marzban_username)
        if link and link.panel_id != panel_id:
            is_panel_change = True
            old_panel_id = link.panel_id
            LOGGER.info(f"[Upgrade] Panel change detected: {link.panel_id} -> {panel_id}, will migrate user")

    if not all([marzban_username, data_limit_gb is not None, duration_days is not None, price is not None]):
        await query.edit_message_caption(caption=f"{query.message.caption}\n\n{_('financials_payment.error_incomplete_plan_details')}")
        return

    try:
        api = await _get_api_for_panel(panel_id)
        if not api:
            raise Exception(f"Could not create API object for panel ID {panel_id}.")

        if is_panel_change:
            # ✅ Safety check
            if not marzban_username or not old_panel_id:
                raise Exception("Safety check failed: missing username or old_panel_id for panel migration.")

            import copy
            from database.crud import template_config as crud_template

            # Step 1: Load template config from NEW panel
            new_template = await crud_template.load_template_config(panel_id)
            if not new_template or not new_template.inbounds:
                raise Exception(f"Template config not found for new panel {panel_id}.")

            # Step 2: Get user data from OLD panel
            old_api = await _get_api_for_panel(old_panel_id)
            if not old_api:
                raise Exception(f"Could not connect to old panel {old_panel_id}.")

            user_data = await old_api.get_user_data(marzban_username)
            if not user_data:
                raise Exception(f"User '{marzban_username}' not found on old panel {old_panel_id}.")

            # Step 3: Update inbounds & proxies from new template (sub link stays the same!)
            new_proxies = copy.deepcopy(new_template.proxies or {})
            for proto in ['vless', 'vmess']:
                if proto in new_proxies and 'id' in new_proxies[proto]:
                    del new_proxies[proto]['id']

            settings = {
                "inbounds": new_template.inbounds,
                "proxies": new_proxies,
                "data_limit": int(data_limit_gb * 1024 * 1024 * 1024) if data_limit_gb > 0 else 0,
                "status": "active",
            }

            # Set expiry
            import datetime
            now_ts = int(datetime.datetime.now().timestamp())
            settings["expire"] = now_ts + (duration_days * 24 * 60 * 60)

            if max_ips and max_ips > 0:
                settings["limit_ip"] = max_ips

            success, result = await old_api.modify_user(marzban_username, settings)
            if not success:
                raise Exception(f"Failed to update user '{marzban_username}': {result}")

            # Step 4: Reset traffic
            await old_api.reset_user_traffic(marzban_username)

            LOGGER.info(f"[Upgrade] Successfully migrated user '{marzban_username}' inbounds from panel {old_panel_id} to {panel_id}")

        elif is_upgrade and not is_panel_change:
            # ✅ تمدید با پلن جدید - فقط تنظیمات رو تغییر بده
            # وضعیت فعلی کاربر رو حفظ کن (اگه on_hold بود، on_hold بمونه)
            user_data = await api.get_user_data(marzban_username)
            current_status = user_data.get('status', 'active') if user_data else 'active'
            
            settings = {
                "data_limit": int(data_limit_gb * 1024 * 1024 * 1024) if data_limit_gb > 0 else 0,
            }
            
            # اگه on_hold بود، on_hold بمونه با مدت جدید
            if current_status == 'on_hold':
                settings["status"] = "on_hold"
                settings["on_hold_expire_duration"] = duration_days * 24 * 60 * 60
            else:
                settings["status"] = "active"
            
            # اگه on_hold نیست، expire رو ست کن
            if current_status != 'on_hold':
                import datetime
                current_expire = user_data.get('expire', 0) if user_data else 0
                now_ts = int(datetime.datetime.now().timestamp())
                start_ts = current_expire if current_expire and current_expire > now_ts else now_ts
                new_expire = start_ts + (duration_days * 24 * 60 * 60)
                settings["expire"] = new_expire
            
            if max_ips and max_ips > 0:
                settings["limit_ip"] = max_ips
            
            success, result = await api.modify_user(marzban_username, settings)
            
            if not success:
                raise Exception(f"Failed to upgrade user: {result}")
            
            # ریست ترافیک
            await api.reset_user_traffic(marzban_username)
            
            LOGGER.info(f"[Upgrade] Successfully upgraded user '{marzban_username}' with new plan.")
            
        else:
            # ✅ ساخت کاربر جدید (منطق قبلی)
            new_user_data = await add_user_to_panel_from_template(
                api=api,
                panel_id=panel_id,
                data_limit_gb=data_limit_gb, 
                expire_days=duration_days, 
                username=marzban_username, 
                max_ips=max_ips
            )
            if not new_user_data or 'username' not in new_user_data:
                raise Exception("Failed to create user in panel, received empty response.")
            
            marzban_username = new_user_data['username']
            
    except Exception as e:
        LOGGER.error(f"Failed to create/upgrade Marzban user for invoice #{invoice_id}: {e}", exc_info=True)

        # notify customer
        try:
            await context.bot.send_message(
                chat_id=customer_id,
                text=_("financials_payment.error_creating_user_in_marzban"),
                parse_mode=ParseMode.HTML,
                reply_markup=await get_customer_main_menu_keyboard(customer_id),
            )
        except Exception as ex:
            LOGGER.error(f"Failed to notify customer {customer_id} on invoice #{invoice_id}: {ex}", exc_info=True)

        # notify admin
        try:
            await context.bot.send_message(
                chat_id=admin_user.id,
                text=(
                    f"❌ Create user failed\n"
                    f"invoice=<code>{invoice_id}</code>\n"
                    f"user=<code>{marzban_username}</code>\n"
                    f"panel=<b>{panel_name}</b>\n"
                    f"error=<code>{str(e)}</code>"
                ),
                parse_mode=ParseMode.HTML,
            )
        except Exception as ex:
            LOGGER.error(f"Failed to notify admin {admin_user.id} on invoice #{invoice_id}: {ex}", exc_info=True)

        # log channel
        try:
            await send_log(
                context.bot,
                (
                    f"❌ Create user failed | "
                    f"invoice=<code>{invoice_id}</code> | "
                    f"user=<code>{marzban_username}</code> | "
                    f"panel=<b>{panel_name}</b> | "
                    f"error=<code>{str(e)}</code>"
                ),
                parse_mode=ParseMode.HTML,
            )
        except Exception as ex:
            LOGGER.error(f"Failed to send log for invoice #{invoice_id}: {ex}", exc_info=True)

        await query.edit_message_caption(
            caption=f"{query.message.caption}\n\n{_('financials_payment.error_creating_user_in_marzban')}",
            parse_mode=ParseMode.HTML
        )
        return
    
    # Save note with plan info
    note_kwargs = {
        'marzban_username': marzban_username,
        'duration': duration_days,
        'price': price,
        'data_limit_gb': data_limit_gb,
    }
    if plan_type == "unlimited":
        note_kwargs['ip_limit'] = max_ips
        # Find matching unlimited plan
        from database.crud import unlimited_plan as crud_unlimited
        all_plans = await crud_unlimited.get_all_unlimited_plans()
        for p in all_plans:
            if p.duration_days == duration_days and p.max_ips == max_ips:
                note_kwargs['unlimited_plan_id'] = p.id
                break
    await crud_user_note.create_or_update_user_note(**note_kwargs)
    
    if not is_upgrade or is_panel_change:
        LOGGER.info(f"Creating marzban link: username={marzban_username}, customer_id={customer_id}, panel_id={panel_id}")
        link_result = await crud_marzban_link.create_or_update_link(marzban_username, customer_id, panel_id)
        LOGGER.info(f"Link creation result: {link_result}")
    
    await crud_invoice.update_invoice_status(invoice_id, 'approved')
    
    # ✅ ثبت استفاده از کد تخفیف
    await _use_discount_if_exists(plan_details)
    
    # پاک کردن هشدارهای قبلی بعد از ارتقا
    if is_upgrade:
        try:
            await crud_alert.clear_user_alerts(
                telegram_id=customer_id,
                panel_username=marzban_username,
                panel_id=panel_id
            )
            LOGGER.info(f"Cleared alerts for {marzban_username} after upgrade")
        except Exception as e:
            LOGGER.warning(f"Failed to clear alerts for {marzban_username}: {e}")
    
    # دریافت کیبورد مشتری
    customer_keyboard = await get_customer_main_menu_keyboard(customer_id)

    try:
        if is_panel_change:
            # ✅ پنل عوض شده - چک کن لینک ساب تغییر کرده یا نه
            old_panel = await crud_panel.get_panel_by_id(old_panel_id)
            new_panel = await crud_panel.get_panel_by_id(panel_id)
            old_sub = getattr(old_panel, 'sub_domain', '') or ''
            new_sub = getattr(new_panel, 'sub_domain', '') or ''

            if old_sub == new_sub and old_sub:
                # لینک ساب یکیه - فقط refresh کنه
                volume_text = _("marzban_display.unlimited") if data_limit_gb == 0 else f"{data_limit_gb} گیگابایت"
                await context.bot.send_message(
                    chat_id=customer_id,
                    text=f"✅ سرویس <code>{marzban_username}</code> به <b>{panel_name}</b> ارتقا یافت.\n\n"
                         f"📦 حجم: {volume_text}\n"
                         f"⏳ مدت: {duration_days} روز\n\n"
                         f"🔄 لطفاً اپ خود را refresh کنید تا کانفیگ‌های جدید دریافت شود.",
                    parse_mode=ParseMode.HTML,
                    reply_markup=customer_keyboard,
                )
            else:
                # لینک ساب فرق داره - لینک جدید ارسال بشه
                subscription_url = new_user_data.get('subscription_url', '')
                if subscription_url.startswith("/") and not subscription_url.startswith("http"):
                    if hasattr(new_panel, 'sub_domain') and new_panel.sub_domain:
                        base = new_panel.sub_domain.rstrip("/")
                        if not base.startswith("http"):
                            base = f"https://{base}"
                    else:
                        base = new_panel.api_url.rstrip("/")
                    subscription_url = f"{base}{subscription_url}"

                volume_text = _("marzban_display.unlimited") if data_limit_gb == 0 else f"{data_limit_gb} گیگابایت"
                qr_image = qrcode.make(subscription_url)
                bio = io.BytesIO(); bio.name = 'qrcode.png'; qr_image.save(bio, 'PNG'); bio.seek(0)

                caption = (f"✅ سرویس <code>{marzban_username}</code> به <b>{panel_name}</b> ارتقا یافت.\n\n"
                           f"📦 حجم: {volume_text}\n"
                           f"⏳ مدت: {duration_days} روز\n\n"
                           f"🔗 لینک اشتراک جدید:\n<code>{subscription_url}</code>")

                await context.bot.send_photo(
                    chat_id=customer_id,
                    photo=bio,
                    caption=caption,
                    parse_mode=ParseMode.HTML,
                    reply_markup=customer_keyboard,
                )

        elif is_upgrade:
            # پیام تمدید با پلن جدید (پنل عوض نشده)
            volume_text = _("marzban_display.unlimited") if data_limit_gb == 0 else f"{data_limit_gb} گیگابایت"
            await context.bot.send_message(
                chat_id=customer_id,
                text=_("financials_payment.upgrade_success_message",
                       username=f"<code>{marzban_username}</code>",
                       volume=volume_text,
                       duration=duration_days),
                parse_mode=ParseMode.HTML,
                reply_markup=customer_keyboard,
            )
        else:
            # پیام ساخت کاربر جدید (منطق قبلی)
            subscription_url = new_user_data.get('subscription_url') if 'new_user_data' in dir() else None

            if subscription_url:
                if subscription_url.startswith("/") and not subscription_url.startswith("http"):
                    # ✅ FIX: Use sub_domain if available, otherwise fall back to api_url
                    if hasattr(panel, 'sub_domain') and panel.sub_domain:
                        base = panel.sub_domain.rstrip("/")
                        # اگه sub_domain پروتکل نداره، اضافه کن
                        if not base.startswith("http"):
                            base = f"https://{base}"
                    else:
                        base = panel.api_url.rstrip("/")
                    subscription_url = f"{base}{subscription_url}"

                qr_image = qrcode.make(subscription_url)
                bio = io.BytesIO(); bio.name = 'qrcode.png'; qr_image.save(bio, 'PNG'); bio.seek(0)

                volume_text = _("marzban_display.unlimited") if plan_type == "unlimited" else f"{data_limit_gb} گیگابایت"
                user_limit_text = _("financials_payment.user_creation_success_message_ips", ips=max_ips) if max_ips else ""
                caption = _("financials_payment.user_creation_success_message_title")
                caption += _("financials_payment.user_creation_success_message_location", location=f"*{panel_name}*")
                caption += _("financials_payment.user_creation_success_message_username", username=f"`{marzban_username}`")
                caption += _("financials_payment.user_creation_success_message_volume", volume=volume_text)
                caption += _("financials_payment.user_creation_success_message_duration", duration=duration_days) + user_limit_text
                caption += _("financials_payment.user_creation_success_connection_intro")
                caption += f"\n`{subscription_url}`\n"
                caption += "\n\n" + _("customer.config_stepper.sub_link_warning")


                # ✅ دکمه راهنمای اتصال
                guide_keyboard = InlineKeyboardMarkup([
                    [InlineKeyboardButton(_("keyboards.inline_keyboards.general.connection_guide"), callback_data="show_connection_guides")]
                ])

                # ✅ NEW: Stepper keyboard for configs (Marzban links)
                stepper_keyboard = None
                try:
                    from shared.translator import translator
                    user_data = await api.get_user_data(marzban_username)
                    links = (user_data or {}).get("links") or []
                    if isinstance(links, list) and len(links) > 0:
                        stepper_keyboard = InlineKeyboardMarkup([
                            [InlineKeyboardButton(
                                translator.get("customer.config_stepper.btn_get_configs"),
                                callback_data=f"cfgnav:{panel_id}:{marzban_username}:0"
                            )],
                            [InlineKeyboardButton(
                                translator.get("keyboards.inline_keyboards.general.connection_guide"),
                                callback_data="show_connection_guides"
                            )],
                        ])
                except Exception:
                    stepper_keyboard = None

                await context.bot.send_photo(
                    chat_id=customer_id,
                    photo=bio,
                    caption=caption,
                    parse_mode=ParseMode.MARKDOWN,
                    reply_markup=stepper_keyboard or guide_keyboard,
                )


                # ✅ ارسال منوی اصلی جداگانه
                await context.bot.send_message(
                    chat_id=customer_id,
                    text=_("general.returned_to_main_menu"),
                    reply_markup=customer_keyboard,
                )
            else:
                await context.bot.send_message(customer_id, _("financials_payment.user_creation_fallback_message", username=f"`{marzban_username}`"), parse_mode=ParseMode.MARKDOWN, reply_markup=customer_keyboard)
                
    except Exception as e:
        LOGGER.error(f"Failed to send success message to customer {customer_id} for invoice #{invoice_id}: {e}", exc_info=True)
    
    action_text = "ارتقا یافت" if is_upgrade else "ساخته شد"
    final_caption = f"{query.message.caption}\n\n✅ کاربر <code>{marzban_username}</code> روی پنل <b>{panel_name}</b> {action_text}.\n(ادمین: {admin_user.full_name})"
    await query.edit_message_caption(caption=final_caption, parse_mode=ParseMode.HTML)
    
    volume_text_log = _("marzban_display.unlimited") if data_limit_gb == 0 else f"{data_limit_gb} GB"
    discount_code = plan_details.get('discount_code')
    discount_text = f"\n🏷 کد تخفیف: {discount_code}" if discount_code else ""
    log_message = _("log.new_user_approved", invoice_id=invoice_id, username=f"<code>{marzban_username}</code>", volume=volume_text_log, duration=duration_days, price=f"{int(price):,}", discount=discount_text, customer_id=customer_id, admin_name=admin_user.full_name)
    await send_log(context.bot, log_message, parse_mode=ParseMode.HTML)

async def _approve_renewal(context: ContextTypes.DEFAULT_TYPE, invoice: PendingInvoice, query: Update, admin_user):
    customer_id = invoice.user_id
    plan_details = invoice.plan_details
    invoice_id = invoice.invoice_id
    
    username = plan_details.get('username')
    note_data = await crud_user_note.get_user_note(username)
    renewal_days = plan_details.get('duration') or (note_data.subscription_duration if note_data else None)
    price = invoice.price

    if not all([username, renewal_days is not None]):
        await query.edit_message_caption(caption=f"{query.message.caption}\n\n{_('financials_payment.error_incomplete_plan_details')}")
        return

    api = await _get_api_for_user(username)
    if not api:
        await query.edit_message_caption(caption=f"{query.message.caption}\n\n{_('financials_payment.error_user_panel_not_found')}")
        return

    data_limit_gb = plan_details.get('volume')
    success, message = await marzban_helpers.renew_user_subscription(api, username, renewal_days, data_limit_gb=data_limit_gb)
    
    if not success:
        await query.edit_message_caption(caption=f"{query.message.caption}\n\n{_('marzban_modify_user.renew_error_modify', error=message)}")
        return

    await crud_invoice.update_invoice_status(invoice_id, 'approved')

    # Update user note with new plan details
    await crud_user_note.create_or_update_user_note(
        marzban_username=username,
        duration=renewal_days,
        data_limit_gb=data_limit_gb if data_limit_gb is not None else (note_data.subscription_data_limit_gb if note_data else 0),
        price=price
    )
    # ✅ ثبت استفاده از کد تخفیف
    await _use_discount_if_exists(plan_details)
    
    # پاک کردن هشدارهای قبلی بعد از تمدید
    try:
        link = await crud_marzban_link.get_link_with_panel_by_username(username)
        if link:
            await crud_alert.clear_user_alerts(
                telegram_id=customer_id,
                panel_username=username,
                panel_id=link.panel_id
            )
            LOGGER.info(f"Cleared alerts for {username} after renewal")
    except Exception as e:
        LOGGER.warning(f"Failed to clear alerts for {username}: {e}")
    
    data_limit_gb = plan_details.get('volume') or (note_data.subscription_data_limit_gb if note_data else 0)
    data_limit_gb = data_limit_gb or 0
    
    try:
        # ✨ FIX: Added reply_markup
        await context.bot.send_message(
            customer_id,
            _("financials_payment.renewal_success_customer", 
              username=f"<code>{username}</code>", days=renewal_days, gb=data_limit_gb),
            parse_mode=ParseMode.HTML,
            reply_markup=await get_customer_main_menu_keyboard(customer_id)
        )
    except Exception as e:
        LOGGER.error(f"Failed to send renewal confirmation to customer {customer_id}: {e}")

    final_caption = f"{query.message.caption}{_('financials_payment.admin_log_renewal_success', username=f'<code>{username}</code>', admin_name=admin_user.full_name)}"
    await query.edit_message_caption(caption=final_caption, parse_mode=ParseMode.HTML)
    
    volume_text_log = _("marzban_display.unlimited") if data_limit_gb == 0 else f"{data_limit_gb} GB"
    log_message = _("log.renewal_approved",
                    invoice_id=invoice_id,
                    username=f"<code>{username}</code>",
                    volume=volume_text_log,
                    duration=renewal_days,
                    price=f"{int(price):,}",
                    customer_id=customer_id,
                    admin_name=admin_user.full_name)
    await send_log(context.bot, log_message, parse_mode=ParseMode.HTML)


async def _approve_wallet_charge(context: ContextTypes.DEFAULT_TYPE, invoice: PendingInvoice, query: Update, admin_user):
    customer_id = invoice.user_id
    amount_to_add = Decimal(invoice.price)
    invoice_id = invoice.invoice_id

    new_balance = await crud_user.increase_wallet_balance(user_id=customer_id, amount=amount_to_add)

    if new_balance is not None:
        await crud_invoice.update_invoice_status(invoice_id, 'approved')
        try:
            # ✨ FIX: Added reply_markup
            await context.bot.send_message(
                customer_id,
                _("financials_payment.wallet_charge_success_customer", 
                  amount=f"{int(amount_to_add):,}", new_balance=f"{int(new_balance):,}"),
                parse_mode=ParseMode.HTML,
                reply_markup=await get_customer_main_menu_keyboard(customer_id)
            )
        except Exception as e:
            LOGGER.error(f"Failed to send wallet charge confirmation to customer {customer_id}: {e}")
        
        final_caption = f"{query.message.caption}{_('financials_payment.admin_log_wallet_charge_success', amount=f'{int(amount_to_add):,}', admin_name=admin_user.full_name)}"
        await query.edit_message_caption(caption=final_caption, parse_mode=ParseMode.HTML)
        
        log_message = _("log.wallet_charge_approved",
                        invoice_id=invoice_id,
                        amount=f"{int(amount_to_add):,}",
                        customer_id=customer_id,
                        admin_name=admin_user.full_name)
        await send_log(context.bot, log_message, parse_mode=ParseMode.HTML)
    else:
        await query.edit_message_caption(caption=f"{query.message.caption}\n\n{_('financials_payment.error_updating_wallet_db')}")


async def _approve_data_top_up(context: ContextTypes.DEFAULT_TYPE, invoice: PendingInvoice, query: Update, admin_user):
    customer_id = invoice.user_id
    plan_details = invoice.plan_details
    marzban_username = plan_details.get('username')
    data_gb_to_add = plan_details.get('volume')
    price = invoice.price
    invoice_id = invoice.invoice_id

    if not all([marzban_username, data_gb_to_add, customer_id]):
        await query.edit_message_caption(caption=f"{query.message.caption}\n\n{_('financials_payment.error_incomplete_top_up_details')}")
        return

    api = await _get_api_for_user(marzban_username)
    if not api:
        await query.edit_message_caption(caption=f"{query.message.caption}\n\n{_('financials_payment.error_user_panel_not_found')}")
        return

    success, message = await marzban_helpers.add_data_to_user(api, marzban_username, data_gb_to_add)

    if success:
        await crud_invoice.update_invoice_status(invoice_id, 'approved')
        
        # پاک کردن هشدارهای حجم بعد از خرید حجم
        try:
            from database.models.user_alert import AlertType
            link = await crud_marzban_link.get_link_with_panel_by_username(marzban_username)
            if link:
                await crud_alert.clear_user_alerts(
                    telegram_id=customer_id,
                    panel_username=marzban_username,
                    panel_id=link.panel_id,
                    alert_types=[AlertType.VOLUME_LOW, AlertType.VOLUME_CRITICAL, AlertType.VOLUME_FINISHED]
                )
                LOGGER.info(f"Cleared volume alerts for {marzban_username} after data top-up")
        except Exception as e:
            LOGGER.warning(f"Failed to clear volume alerts for {marzban_username}: {e}")
        
        LOGGER.info(f"Admin {admin_user.id} approved data top-up for '{marzban_username}' (Invoice #{invoice_id}).")
        
        try:
            # ✨ FIX: Added reply_markup
            await context.bot.send_message(
                customer_id, 
                _("financials_payment.data_top_up_customer_success", id=f"<code>{invoice_id}</code>", gb=f"<b>{data_gb_to_add}</b>"), 
                parse_mode=ParseMode.HTML,
                reply_markup=await get_customer_main_menu_keyboard(customer_id)
            )
        except Exception as e:
            LOGGER.error(f"Failed to send data top-up confirmation to customer {customer_id}: {e}")

        final_caption = f"{query.message.caption}{_('financials_payment.admin_log_data_top_up_success', username=f'<code>{marzban_username}</code>', admin_name=admin_user.full_name)}"
        await query.edit_message_caption(caption=final_caption, parse_mode=ParseMode.HTML)
        
        log_message = _("log.data_topup_approved",
                        invoice_id=invoice_id,
                        username=f"<code>{marzban_username}</code>",
                        volume=data_gb_to_add,
                        price=f"{int(price):,}",
                        customer_id=customer_id,
                        admin_name=admin_user.full_name)
        await send_log(context.bot, log_message, parse_mode=ParseMode.HTML)
    else:
        LOGGER.error(f"Failed to add data for '{marzban_username}' via API. Reason: {message}")
        await query.edit_message_caption(caption=f"{query.message.caption}\n\n{_('financials_payment.error_marzban_connection', error=message)}")


async def _approve_legacy(context: ContextTypes.DEFAULT_TYPE, invoice: PendingInvoice, query: Update, admin_user):
    LOGGER.warning(f"Approving invoice #{invoice.invoice_id} using legacy method.")
    await _approve_manual_invoice(context, invoice, query, admin_user)
async def _notify_other_admins(context: ContextTypes.DEFAULT_TYPE, invoice: PendingInvoice, acting_admin_id: int, action: str, admin_name: str) -> None:
    """Update invoice messages for all other admins after approval/rejection."""
    try:
        admin_message_ids = invoice.admin_message_ids
        if not admin_message_ids:
            return

        if action == "approved":
            status_text = _("support_panel.invoice_approved_by", admin_name=admin_name)
        else:
            status_text = _("support_panel.invoice_rejected_by", admin_name=admin_name)

        for admin_id_str, message_id in admin_message_ids.items():
            admin_id = int(admin_id_str)
            if admin_id == acting_admin_id:
                continue
            try:
                await context.bot.edit_message_caption(
                    chat_id=admin_id,
                    message_id=message_id,
                    caption=status_text,
                    parse_mode=ParseMode.HTML
                )
            except Exception as e:
                LOGGER.warning(f"Failed to update invoice message for admin {admin_id}: {e}")
    except Exception as e:
        LOGGER.error(f"Error in _notify_other_admins for invoice #{invoice.invoice_id}: {e}", exc_info=True)

async def _process_commission(context: ContextTypes.DEFAULT_TYPE, invoice: PendingInvoice) -> None:
    """Calculate and pay commission to the support admin who created the user."""
    try:
        plan_details = invoice.plan_details
        marzban_username = plan_details.get('username')
        if not marzban_username:
            return

        # Find the support admin who created this user
        creator_admin_id = await crud_bot_managed_user.get_owner_of_user(marzban_username)
        if not creator_admin_id:
            return

        # Skip if creator is a super admin
        from config import config
        if creator_admin_id in config.AUTHORIZED_USER_IDS:
            return

        # Skip if the payer is the support admin themselves
        if invoice.user_id == creator_admin_id:
            return

        # Get commission rate from admin's personal settings
        from database.crud import admin as crud_admin
        admin_data = await crud_admin.get_admin_by_user_id(creator_admin_id)
        commission_rate = admin_data.commission_rate if admin_data and admin_data.commission_rate is not None else 0
        if commission_rate <= 0:
            return

        # Calculate commission
        total_price = float(invoice.price)
        commission_amount = int(total_price * commission_rate / 100)
        if commission_amount <= 0:
            return

        # Add commission to support admin's wallet
        await crud_user.increase_wallet_balance(creator_admin_id, Decimal(commission_amount))

        # Notify support admin
        notification = _("support_panel.commission.earned",
                         invoice_id=invoice.invoice_id,
                         price=f"{int(total_price):,}",
                         rate=commission_rate,
                         amount=f"{commission_amount:,}")
        try:
            await context.bot.send_message(
                chat_id=creator_admin_id,
                text=notification,
                parse_mode=ParseMode.HTML
            )
        except Exception as e:
            LOGGER.warning(f"Failed to send commission notification to admin {creator_admin_id}: {e}")

        LOGGER.info(f"Commission {commission_amount} ({commission_rate}%) paid to admin {creator_admin_id} for invoice #{invoice.invoice_id}.")

    except Exception as e:
        LOGGER.error(f"Error processing commission for invoice #{invoice.invoice_id}: {e}", exc_info=True)

async def approve_payment(update: Update, context: ContextTypes.DEFAULT_TYPE, auto_approved: bool = False) -> None:
    query = update.callback_query
    admin_user = update.effective_user
    if query.message:
        await query.answer(_("financials_payment.processing_approval"))

    try:
        invoice_id = int(query.data.split('_')[-1])
    except (IndexError, ValueError):
        if query.message:
            await query.edit_message_caption(caption=f"{query.message.caption}\n\n{_('financials_payment.error_invalid_invoice_number')}")
        return
    if not auto_approved:
        job_name = f"auto_approve_{invoice_id}"
        current_jobs = context.job_queue.get_jobs_by_name(job_name)
        if current_jobs:
            for job in current_jobs:
                job.schedule_removal()
            LOGGER.info(f"Manual approval by {admin_user.full_name}: Removed scheduled auto-approve job for invoice #{invoice_id}.")
    invoice = await crud_invoice.get_pending_invoice_by_id(invoice_id)
    if not invoice or invoice.status != 'pending':
        if query.message:
            await query.edit_message_caption(caption=f"{query.message.caption}\n\n{_('financials_payment.invoice_already_processed')}")
        return

    if invoice.from_wallet_amount > 0:
        new_balance = await crud_user.decrease_wallet_balance(user_id=invoice.user_id, amount=invoice.from_wallet_amount)
        if new_balance is None:
            if query and query.message:
                await query.edit_message_caption(caption=f"{query.message.caption}\n\n{_('financials_payment.error_insufficient_funds_on_approval')}")
            return

    plan_details = invoice.plan_details
    invoice_type = plan_details.get("invoice_type")

    if invoice_type == "WALLET_CHARGE":
        await _approve_wallet_charge(context, invoice, query, admin_user)
    elif invoice_type == "MANUAL_INVOICE":
        await _approve_manual_invoice(context, invoice, query, admin_user)
    elif invoice_type == "DATA_TOP_UP":
        await _approve_data_top_up(context, invoice, query, admin_user)
    elif invoice_type in ["NEW_USER_CUSTOM", "NEW_USER_UNLIMITED", "NEW_USER_PRESET"]:
        await _approve_new_user_creation(context, invoice, query, admin_user)
    elif invoice_type == "RENEWAL":
        # Check if panel changed (upgrade to different server)
        new_panel_id = plan_details.get('panel_id')
        username_for_check = plan_details.get('username')
        LOGGER.info(f"[RENEWAL] username={username_for_check}, new_panel_id={new_panel_id}")
        if new_panel_id:
            link = await crud_marzban_link.get_link_with_panel_by_username(username_for_check)
            LOGGER.info(f"[RENEWAL] link found: {link is not None}, current_panel_id={link.panel_id if link else 'N/A'}")
            if link and link.panel_id != new_panel_id:
                LOGGER.info(f"[RENEWAL] Panel changed: {link.panel_id} -> {new_panel_id}, routing to _approve_new_user_creation")
                plan_details['is_upgrade'] = True
                await _approve_new_user_creation(context, invoice, query, admin_user)
            else:
                LOGGER.info(f"[RENEWAL] Same panel, routing to _approve_renewal")
                await _approve_renewal(context, invoice, query, admin_user)
        else:
            LOGGER.info(f"[RENEWAL] No panel_id in plan_details, routing to _approve_renewal")
            await _approve_renewal(context, invoice, query, admin_user)
    else:
        await _approve_legacy(context, invoice, query, admin_user)

    # --- Process commission for support admin ---
    await _process_commission(context, invoice)
    # --- End commission ---

    # --- Notify other admins about approval ---
    await _notify_other_admins(context, invoice, admin_user.id, "approved", admin_user.full_name)
    # --- End notify ---

    if not auto_approved:
        try:
            from config import config
            if admin_user.id in config.AUTHORIZED_USER_IDS:
                from shared.keyboards import get_admin_main_menu_keyboard
                reply_markup = get_admin_main_menu_keyboard()
            else:
                from modules.support_panel.actions import show_support_menu
                await show_support_menu(update, context)
                return

            await context.bot.send_message(
                chat_id=admin_user.id,
                text="✅ عملیات با موفقیت انجام شد.\nبازگشت به منوی اصلی:",
                reply_markup=reply_markup
            )
        except Exception:
            pass
    # -----------------------------------------------


async def reject_payment(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    admin_user = update.effective_user
    await query.answer(_("financials_payment.processing_rejection"))

    try:
        invoice_id = int(query.data.split('_')[-1])
    except (IndexError, ValueError):
        if query.message:
            await query.edit_message_caption(caption=f"{query.message.caption}\n\n{_('errors.internal_error')}")
        return
    job_name = f"auto_approve_{invoice_id}"
    current_jobs = context.job_queue.get_jobs_by_name(job_name)
    if current_jobs:
            for job in current_jobs:
                job.schedule_removal()
            LOGGER.info(f"Manual rejection by {admin_user.full_name}: Removed scheduled auto-approve job for invoice #{invoice_id}.")
            
    invoice = await crud_invoice.get_pending_invoice_by_id(invoice_id)
    if not invoice or invoice.status != 'pending':
        if query.message:
            await query.edit_message_caption(caption=f"{query.message.caption}\n\n{_('financials_payment.invoice_already_processed')}")
        return

    await crud_invoice.update_invoice_status(invoice.invoice_id, 'rejected')
    LOGGER.info(f"Admin {admin_user.id} rejected payment for invoice #{invoice.invoice_id}.")
    
    try:
        await context.bot.send_message(invoice.user_id, _("financials_payment.payment_rejected_customer_message", id=invoice.invoice_id), parse_mode=ParseMode.HTML)
    except Exception as e:
        LOGGER.error(f"Failed to send rejection notification to customer {invoice.user_id}: {e}")

    final_caption = f"{query.message.caption}{_('financials_payment.admin_log_payment_rejected', admin_name=admin_user.full_name)}"
    await query.edit_message_caption(caption=final_caption, parse_mode=ParseMode.HTML)

    log_message = _("log.payment_rejected",
                    invoice_id=invoice.invoice_id,
                    customer_id=invoice.user_id,
                    admin_name=admin_user.full_name)
    await send_log(context.bot, log_message, parse_mode=ParseMode.HTML)
    
    # --- Notify other admins about rejection ---
    await _notify_other_admins(context, invoice, admin_user.id, "rejected", admin_user.full_name)
    # --- End notify ---

    # --- Return to correct menu ---
    try:
        from config import config
        if admin_user.id not in config.AUTHORIZED_USER_IDS:
            from modules.support_panel.actions import show_support_menu
            await show_support_menu(update, context)
    except Exception:
        pass
    # --- End menu ---

async def confirm_manual_payment(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await approve_payment(update, context)
