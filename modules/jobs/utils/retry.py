# FILE: modules/jobs/utils/retry.py

import asyncio
import logging
from functools import wraps
from typing import Type, Tuple

LOGGER = logging.getLogger(__name__)


def retry_async(
    max_retries: int = 3,
    backoff: float = 2.0,
    exceptions: Tuple[Type[Exception], ...] = (Exception,)
):
    """Decorator برای retry خودکار توابع async"""
    def decorator(func):
        @wraps(func)
        async def wrapper(*args, **kwargs):
            last_exception = None
            
            for attempt in range(max_retries):
                try:
                    return await func(*args, **kwargs)
                except exceptions as e:
                    last_exception = e
                    
                    if attempt == max_retries - 1:
                        LOGGER.error(f"[Retry] {func.__name__} failed after {max_retries} attempts: {e}")
                        raise
                    
                    wait_time = backoff ** attempt
                    LOGGER.warning(f"[Retry] {func.__name__} attempt {attempt + 1}/{max_retries} failed. Retrying in {wait_time}s...")
                    await asyncio.sleep(wait_time)
            
            raise last_exception
        return wrapper
    return decorator
