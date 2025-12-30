# database/models/discount_code.py
from datetime import datetime
from typing import Optional
from sqlalchemy import Integer, String, Boolean, BigInteger, DateTime, Enum
from sqlalchemy.orm import Mapped, mapped_column
import enum

from . import Base


class DiscountType(enum.Enum):
    PERCENT = "PERCENT"
    FIXED = "FIXED"


class DiscountCode(Base):
    __tablename__ = "discount_codes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    
    # نوع و مقدار تخفیف
    discount_type: Mapped[DiscountType] = mapped_column(Enum(DiscountType), nullable=False)
    discount_value: Mapped[int] = mapped_column(Integer, nullable=False)  # درصد یا مبلغ (تومان)
    
    # محدودیت استفاده
    max_uses: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)  # None = نامحدود
    used_count: Mapped[int] = mapped_column(Integer, default=0)
    
    # تاریخ انقضا
    expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)  # None = بدون انقضا
    
    # مختص کاربر خاص
    specific_user_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)  # None = همه
    
    # وضعیت
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    def __repr__(self) -> str:
        return f"<DiscountCode(code='{self.code}', type={self.discount_type.value}, value={self.discount_value})>"