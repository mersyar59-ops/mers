# database/crud/discount_code.py
import logging
from datetime import datetime
from typing import Optional, List

from sqlalchemy import select, update, delete
from sqlalchemy.ext.asyncio import AsyncSession

from ..engine import get_session
from ..models.discount_code import DiscountCode, DiscountType

LOGGER = logging.getLogger(__name__)


async def create_discount_code(
    code: str,
    discount_type: DiscountType,
    discount_value: int,
    max_uses: Optional[int] = None,
    expires_at: Optional[datetime] = None,
    specific_user_id: Optional[int] = None
) -> Optional[DiscountCode]:
    """ساخت کد تخفیف جدید"""
    async with get_session() as session:
        try:
            discount = DiscountCode(
                code=code.upper(),
                discount_type=discount_type,
                discount_value=discount_value,
                max_uses=max_uses,
                expires_at=expires_at,
                specific_user_id=specific_user_id
            )
            session.add(discount)
            await session.commit()
            await session.refresh(discount)
            return discount
        except Exception as e:
            LOGGER.error(f"Error creating discount code: {e}")
            return None


async def get_discount_by_code(code: str) -> Optional[DiscountCode]:
    """دریافت کد تخفیف با کد"""
    async with get_session() as session:
        stmt = select(DiscountCode).where(DiscountCode.code == code.upper())
        result = await session.execute(stmt)
        return result.scalar_one_or_none()


async def get_all_discount_codes() -> List[DiscountCode]:
    """دریافت همه کدهای تخفیف"""
    async with get_session() as session:
        stmt = select(DiscountCode).order_by(DiscountCode.created_at.desc())
        result = await session.execute(stmt)
        return list(result.scalars().all())


async def get_active_discount_codes() -> List[DiscountCode]:
    """دریافت کدهای تخفیف فعال"""
    async with get_session() as session:
        stmt = select(DiscountCode).where(DiscountCode.is_active == True)
        result = await session.execute(stmt)
        return list(result.scalars().all())


async def validate_discount_code(code: str, user_id: int) -> tuple:
    """
    اعتبارسنجی کد تخفیف
    Returns: (is_valid: bool, discount: DiscountCode or None, error_message: str)
    """
    discount = await get_discount_by_code(code)
    
    if not discount:
        return False, None, "کد تخفیف یافت نشد"
    
    if not discount.is_active:
        return False, None, "کد تخفیف غیرفعال است"
    
    # چک تاریخ انقضا
    if discount.expires_at and datetime.utcnow() > discount.expires_at:
        return False, None, "کد تخفیف منقضی شده"
    
    # چک تعداد استفاده
    if discount.max_uses and discount.used_count >= discount.max_uses:
        return False, None, "ظرفیت استفاده از این کد تمام شده"
    
    # چک کاربر خاص
    if discount.specific_user_id and discount.specific_user_id != user_id:
        return False, None, "این کد تخفیف برای شما نیست"
    
    return True, discount, ""


async def use_discount_code(code: str) -> bool:
    """افزایش تعداد استفاده از کد تخفیف"""
    async with get_session() as session:
        try:
            stmt = (
                update(DiscountCode)
                .where(DiscountCode.code == code.upper())
                .values(used_count=DiscountCode.used_count + 1)
            )
            await session.execute(stmt)
            await session.commit()
            return True
        except Exception as e:
            LOGGER.error(f"Error using discount code: {e}")
            return False


async def calculate_discount(original_price: int, discount: DiscountCode) -> int:
    """محاسبه قیمت نهایی با تخفیف"""
    if discount.discount_type == DiscountType.PERCENT:
        discount_amount = int(original_price * discount.discount_value / 100)
    else:  # FIXED
        discount_amount = discount.discount_value
    
    final_price = max(0, original_price - discount_amount)
    return final_price


async def toggle_discount_code(code: str) -> Optional[bool]:
    """فعال/غیرفعال کردن کد تخفیف"""
    async with get_session() as session:
        try:
            discount = await get_discount_by_code(code)
            if not discount:
                return None
            
            new_status = not discount.is_active
            stmt = (
                update(DiscountCode)
                .where(DiscountCode.code == code.upper())
                .values(is_active=new_status)
            )
            await session.execute(stmt)
            await session.commit()
            return new_status
        except Exception as e:
            LOGGER.error(f"Error toggling discount code: {e}")
            return None


async def delete_discount_code(code: str) -> bool:
    """حذف کد تخفیف"""
    async with get_session() as session:
        try:
            stmt = delete(DiscountCode).where(DiscountCode.code == code.upper())
            result = await session.execute(stmt)
            await session.commit()
            return result.rowcount > 0
        except Exception as e:
            LOGGER.error(f"Error deleting discount code: {e}")
            return False


async def update_discount_code(
    code: str,
    discount_type: Optional[DiscountType] = None,
    discount_value: Optional[int] = None,
    max_uses: Optional[int] = None,
    expires_at: Optional[datetime] = None,
    specific_user_id: Optional[int] = None
) -> bool:
    """ویرایش کد تخفیف"""
    async with get_session() as session:
        try:
            values = {}
            if discount_type is not None:
                values['discount_type'] = discount_type
            if discount_value is not None:
                values['discount_value'] = discount_value
            if max_uses is not None:
                values['max_uses'] = max_uses
            if expires_at is not None:
                values['expires_at'] = expires_at
            if specific_user_id is not None:
                values['specific_user_id'] = specific_user_id
            
            if not values:
                return False
            
            stmt = (
                update(DiscountCode)
                .where(DiscountCode.code == code.upper())
                .values(**values)
            )
            await session.execute(stmt)
            await session.commit()
            return True
        except Exception as e:
            LOGGER.error(f"Error updating discount code: {e}")
            return False