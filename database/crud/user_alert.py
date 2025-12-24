"""عملیات CRUD برای هشدارهای کاربران"""

from datetime import datetime, timedelta
from typing import Optional, List
from sqlalchemy import select, and_, delete
from sqlalchemy.ext.asyncio import AsyncSession

from database.models.user_alert import UserAlert, AlertType
from database.engine import get_async_session


async def was_alert_sent(
    telegram_id: int,
    panel_username: str,
    panel_id: int,
    alert_type: AlertType,
    hours: int = 24,
    session: Optional[AsyncSession] = None
) -> bool:
    """
    آیا این هشدار در X ساعت گذشته ارسال شده؟
    """
    async def _check(s: AsyncSession) -> bool:
        cutoff_time = datetime.now() - timedelta(hours=hours)
        
        stmt = select(UserAlert).where(
            and_(
                UserAlert.telegram_id == telegram_id,
                UserAlert.panel_username == panel_username,
                UserAlert.panel_id == panel_id,
                UserAlert.alert_type == alert_type,
                UserAlert.sent_at >= cutoff_time
            )
        )
        
        result = await s.execute(stmt)
        return result.scalar_one_or_none() is not None
    
    if session:
        return await _check(session)
    
    async with get_async_session() as s:
        return await _check(s)


async def record_alert(
    telegram_id: int,
    panel_username: str,
    panel_id: int,
    alert_type: AlertType,
    value: Optional[str] = None,
    session: Optional[AsyncSession] = None
) -> UserAlert:
    """
    ثبت هشدار ارسال شده
    """
    async def _record(s: AsyncSession) -> UserAlert:
        alert = UserAlert(
            telegram_id=telegram_id,
            panel_username=panel_username,
            panel_id=panel_id,
            alert_type=alert_type,
            value_at_alert=value
        )
        
        s.add(alert)
        await s.commit()
        await s.refresh(alert)
        return alert
    
    if session:
        return await _record(session)
    
    async with get_async_session() as s:
        return await _record(s)


async def clear_user_alerts(
    telegram_id: int,
    panel_username: str,
    panel_id: int,
    alert_types: Optional[List[AlertType]] = None,
    session: Optional[AsyncSession] = None
) -> int:
    """
    پاک کردن هشدارها برای کاربر (بعد از شارژ/تمدید)
    """
    async def _clear(s: AsyncSession) -> int:
        conditions = [
            UserAlert.telegram_id == telegram_id,
            UserAlert.panel_username == panel_username,
            UserAlert.panel_id == panel_id
        ]
        
        if alert_types:
            conditions.append(UserAlert.alert_type.in_(alert_types))
        
        stmt = delete(UserAlert).where(and_(*conditions))
        result = await s.execute(stmt)
        await s.commit()
        return result.rowcount
    
    if session:
        return await _clear(session)
    
    async with get_async_session() as s:
        return await _clear(s)


async def cleanup_old_alerts(days: int = 7, session: Optional[AsyncSession] = None) -> int:
    """
    پاک کردن هشدارهای قدیمی‌تر از X روز
    """
    async def _cleanup(s: AsyncSession) -> int:
        cutoff_time = datetime.now() - timedelta(days=days)
        
        stmt = delete(UserAlert).where(UserAlert.sent_at < cutoff_time)
        result = await s.execute(stmt)
        await s.commit()
        return result.rowcount
    
    if session:
        return await _cleanup(session)
    
    async with get_async_session() as s:
        return await _cleanup(s)