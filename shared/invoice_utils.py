# shared/invoice_utils.py
"""
تابع مشترک ساخت فاکتور برای همه بخش‌ها
"""

from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from database.crud import financial_setting as crud_financial
from database.crud import bot_setting as crud_bot_setting

def round_price(price) -> int:
    """گرد کردن قیمت به نزدیک‌ترین ۵,۰۰۰ تومان"""
    if not price:
        return 0
    return round(int(price) / 5000) * 5000
async def build_invoice_text(
    invoice_id: str,
    username: str = None,
    panel_name: str = None,
    volume_gb: int = None,
    duration_days: int = None,
    price: int = 0,
    original_price: int = None,
    paid_from_wallet: int = 0,
    payable_amount: int = 0,
    is_unlimited: bool = False,
    discount_code: str = None,
    discount_amount: int = 0,
    show_card_info: bool = True
) -> str:
    """ساخت متن فاکتور - مشترک برای همه بخش‌ها"""
    
    if original_price is None:
        original_price = price
    
    text = "🧾 *فاکتور خرید*\n"
    text += "━━━━━━━━━━━━━━━━━━━━\n\n"
    text += f"📄 شماره فاکتور: `{invoice_id}`\n\n"
    
    if username:
        text += f"👤 نام کاربری: `{username}`\n"
    if panel_name:
        text += f"🌐 سرور: *{panel_name}*\n"
    
    if is_unlimited:
        text += f"📦 حجم: *نامحدود*\n"
    elif volume_gb is not None:
        text += f"📦 حجم: *{volume_gb} GB*\n"
    
    if duration_days:
        text += f"⏳ مدت: *{duration_days} روز*\n"
    
    text += f"\n💰 قیمت: *{round_price(original_price):,} تومان*\n"
    
    if discount_code and discount_amount > 0:
        text += f"🏷 تخفیف ({discount_code}): *-{discount_amount:,} تومان*\n"
    
    if paid_from_wallet > 0:
        text += f"💳 کسر از کیف پول: *-{paid_from_wallet:,} تومان*\n"
    
    text += f"✅ قابل پرداخت: *{round_price(payable_amount):,} تومان*\n"
    
    # اطلاعات کارت
    if show_card_info and payable_amount > 0:
        financial_settings = await crud_financial.load_financial_settings()
        if financial_settings and financial_settings.card_number:
            text += "\n━━━━━━━━━━━━━━━━━━━━\n"
            text += "💳 *اطلاعات واریز:*\n"
            text += f"▪️ شماره کارت: `{financial_settings.card_number}`\n"
            text += f"▪️ به نام: *{financial_settings.card_holder}*\n"
    
    return text


async def build_invoice_keyboard(
    invoice_id: str,
    price: int,
    has_sufficient_funds: bool,
    show_discount: bool = True,
    has_discount: bool = False,
    discount_callback: str = "apply_discount",
    receipt_callback: str = "send_receipt_now",
    cancel_callback: str = "cancel",
    cancel_text: str = "🔙 بازگشت"
) -> InlineKeyboardMarkup:
    """ساخت کیبورد فاکتور - مشترک برای همه بخش‌ها"""
    
    keyboard_rows = []
    
    # دکمه کد تخفیف
    if show_discount and not has_discount:
        bot_settings = await crud_bot_setting.load_bot_settings()
        if bot_settings.get('is_discount_enabled', True):
            keyboard_rows.append([
                InlineKeyboardButton("🏷 اعمال کد تخفیف", callback_data=discount_callback)
            ])
    
    # دکمه پرداخت
    if has_sufficient_funds:
        keyboard_rows.append([
            InlineKeyboardButton(
                f"💳 پرداخت از کیف پول ({price:,}ت)",
                callback_data=f"wallet_pay_{invoice_id}"
            )
        ])
    else:
        keyboard_rows.append([
            InlineKeyboardButton("📤 ارسال رسید", callback_data=receipt_callback)
        ])
    
    # دکمه انصراف
    keyboard_rows.append([
        InlineKeyboardButton(cancel_text, callback_data=cancel_callback)
    ])
    
    return InlineKeyboardMarkup(keyboard_rows)