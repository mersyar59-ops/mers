# FILE: modules/jobs/utils/cache.py

import time
import logging
from typing import Dict, Optional

LOGGER = logging.getLogger(__name__)


class AlertCache:
    """کش برای جلوگیری از ارسال پیام‌های تکراری"""
    
    def __init__(self):
        self._cache: Dict[str, float] = {}
    
    def was_recently_sent(self, key: str, ttl_minutes: int = 60) -> bool:
        """چک می‌کند آیا این هشدار اخیراً ارسال شده"""
        now = time.time()
        ttl_seconds = ttl_minutes * 60
        self._cleanup_expired(ttl_seconds)
        return key in self._cache
    
    def mark_as_sent(self, key: str):
        """علامت‌گذاری به عنوان ارسال شده"""
        self._cache[key] = time.time()
    
    def _cleanup_expired(self, ttl_seconds: int):
        """پاکسازی کش‌های منقضی"""
        now = time.time()
        expired = [k for k, v in self._cache.items() if now - v > ttl_seconds]
        for k in expired:
            del self._cache[k]
    
    def clear(self):
        """پاکسازی کامل"""
        self._cache.clear()


_alert_cache: Optional[AlertCache] = None


def get_alert_cache() -> AlertCache:
    """دریافت instance کش"""
    global _alert_cache
    if _alert_cache is None:
        _alert_cache = AlertCache()
    return _alert_cache
