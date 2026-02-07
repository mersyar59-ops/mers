# --- START OF FILE database/models/preset_category.py ---
from sqlalchemy import Integer, String, Boolean, Table, ForeignKey, Column
from sqlalchemy.orm import Mapped, mapped_column, relationship
from typing import List

from . import Base

# جدول واسط Many-to-Many
preset_plan_categories = Table(
    'preset_plan_categories',
    Base.metadata,
    Column('plan_id', Integer, ForeignKey('preset_plans.id', ondelete='CASCADE'), primary_key=True),
    Column('category_id', Integer, ForeignKey('preset_categories.id', ondelete='CASCADE'), primary_key=True)
)


class PresetCategory(Base):
    __tablename__ = "preset_categories"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    icon: Mapped[str] = mapped_column(String(10), nullable=True, default="📁")
    display_order: Mapped[int] = mapped_column(Integer, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    # Relationship to plans
    plans: Mapped[List["PresetPlan"]] = relationship(
        "PresetPlan",
        secondary=preset_plan_categories,
        back_populates="categories",
        lazy="selectin"
    )

    def __repr__(self) -> str:
        return f"<PresetCategory(id={self.id}, name={self.name})>"

# --- END OF FILE database/models/preset_category.py ---