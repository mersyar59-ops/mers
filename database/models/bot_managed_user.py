# --- START OF FILE database/models/bot_managed_user.py ---
from sqlalchemy import String, BigInteger, Integer, DateTime
from sqlalchemy.sql import func
from sqlalchemy.orm import Mapped, mapped_column

from . import Base


class BotManagedUser(Base):
    __tablename__ = "bot_managed_users"

    marzban_username: Mapped[str] = mapped_column(String(255), primary_key=True)
    created_by_admin_id: Mapped[int] = mapped_column(BigInteger, nullable=True)
    volume_gb: Mapped[int] = mapped_column(Integer, nullable=True)
    duration_days: Mapped[int] = mapped_column(Integer, nullable=True)
    price: Mapped[int] = mapped_column(Integer, nullable=True, default=0)
    is_settled: Mapped[bool] = mapped_column(Integer, nullable=True, default=0)
    created_at: Mapped[str] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=True)

    def __repr__(self) -> str:
        return f"<BotManagedUser(username='{self.marzban_username}')>"

# --- END OF FILE database/models/bot_managed_user.py ---