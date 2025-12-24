"""مدل ذخیره هشدارهای ارسال شده به کاربران"""

from sqlalchemy import Column, Integer, BigInteger, String, DateTime, Enum as SQLEnum, Index
from sqlalchemy.sql import func
from enum import Enum

from .base import Base


class AlertType(str, Enum):
    """انواع هشدار"""
    VOLUME_LOW = "VOLUME_LOW"
    VOLUME_CRITICAL = "VOLUME_CRITICAL"
    VOLUME_FINISHED = "VOLUME_FINISHED"
    TIME_LOW = "TIME_LOW"
    TIME_CRITICAL = "TIME_CRITICAL"
    TIME_EXPIRED = "TIME_EXPIRED"


class UserAlert(Base):
    """جدول هشدارهای کاربران"""
    
    __tablename__ = "user_alerts"
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    telegram_id = Column(BigInteger, nullable=False, index=True)
    panel_username = Column(String(255), nullable=False)
    panel_id = Column(Integer, nullable=False)
    alert_type = Column(SQLEnum(AlertType), nullable=False)
    sent_at = Column(DateTime, server_default=func.now(), nullable=False)
    value_at_alert = Column(String(50), nullable=True)
    
    __table_args__ = (
        Index('ix_user_alerts_lookup', 'telegram_id', 'panel_username', 'panel_id', 'alert_type'),
    )
    
    def __repr__(self):
        return f"<UserAlert {self.telegram_id}:{self.alert_type.value}>"