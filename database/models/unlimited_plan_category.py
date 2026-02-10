# --- START OF FILE database/models/unlimited_plan_category.py ---

from sqlalchemy import Integer, String, Boolean, Table, ForeignKey, Column
from sqlalchemy.orm import Mapped, mapped_column, relationship
from typing import List

from . import Base

# Association table Many-to-Many
unlimited_plan_category_link = Table(
    'unlimited_plan_category_link',
    Base.metadata,
    Column('plan_id', Integer, ForeignKey('unlimited_plans.id', ondelete='CASCADE'), primary_key=True),
    Column('category_id', Integer, ForeignKey('unlimited_plan_categories.id', ondelete='CASCADE'), primary_key=True)
)


class UnlimitedPlanCategory(Base):
    __tablename__ = "unlimited_plan_categories"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    icon: Mapped[str] = mapped_column(String(10), nullable=True, default="💎")
    display_order: Mapped[int] = mapped_column(Integer, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    # Relationship to plans
    plans: Mapped[List["UnlimitedPlan"]] = relationship(
        "UnlimitedPlan",
        secondary=unlimited_plan_category_link,
        back_populates="categories",
        lazy="selectin"
    )

    def __repr__(self) -> str:
        return f"<UnlimitedPlanCategory(id={self.id}, name={self.name})>"

# --- END OF FILE database/models/unlimited_plan_category.py ---