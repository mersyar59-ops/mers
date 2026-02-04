# --- START OF FILE database/models/duration_tier.py ---
from sqlalchemy import Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from . import Base


class DurationTier(Base):
    __tablename__ = "duration_pricing_tiers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tier_name: Mapped[str] = mapped_column(String(100), nullable=False)
    day_limit: Mapped[int] = mapped_column(Integer, nullable=False, unique=True)
    price_per_day: Mapped[int] = mapped_column(Integer, nullable=False)

    def __repr__(self) -> str:
        return f"<DurationTier(id={self.id}, day_limit={self.day_limit}, price={self.price_per_day})>"

# --- END OF FILE database/models/duration_tier.py ---