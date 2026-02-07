# --- START OF FILE database/models/preset_plan.py ---
from sqlalchemy import Integer, String, Boolean
from sqlalchemy.orm import Mapped, mapped_column, relationship
from typing import List, TYPE_CHECKING

from . import Base

if TYPE_CHECKING:
    from .preset_category import PresetCategory


class PresetPlan(Base):
    __tablename__ = "preset_plans"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    volume_gb: Mapped[int] = mapped_column(Integer, nullable=False)
    duration_days: Mapped[int] = mapped_column(Integer, nullable=False)
    price: Mapped[int] = mapped_column(Integer, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    display_order: Mapped[int] = mapped_column(Integer, default=0)

    # Relationship to categories
    categories: Mapped[List["PresetCategory"]] = relationship(
        "PresetCategory",
        secondary="preset_plan_categories",
        back_populates="plans",
        lazy="selectin"
    )

    def __repr__(self) -> str:
        return f"<PresetPlan(id={self.id}, name={self.name}, {self.volume_gb}GB/{self.duration_days}days)>"

# --- END OF FILE database/models/preset_plan.py ---