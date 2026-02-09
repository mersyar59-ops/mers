# shared/helpers.py
"""
توابع کمکی مشترک
"""

SKIP_KEYWORDS = ['/skip', 'skip', 'رد', 'بعدی']
CANCEL_KEYWORDS = ['🔙 بازگشت', 'بازگشت', 'لغو', '/cancel']


def should_skip(text: str) -> bool:
    """آیا کاربر میخواد این مرحله رو رد کنه؟"""
    if not text:
        return False
    return text.strip().lower() in SKIP_KEYWORDS


def should_cancel(text: str) -> bool:
    """آیا کاربر میخواد برگرده؟"""
    if not text:
        return False
    return text.strip() in CANCEL_KEYWORDS