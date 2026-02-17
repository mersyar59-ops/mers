# --- START OF FILE database/crud/unlimited_plan_category.py ---

import logging
from typing import List, Optional, Dict, Any

from sqlalchemy import select, delete, update
from sqlalchemy.orm import selectinload

from ..engine import get_session
from ..models.unlimited_plan_category import UnlimitedPlanCategory

LOGGER = logging.getLogger(__name__)


async def get_all_categories() -> List[UnlimitedPlanCategory]:
    async with get_session() as session:
        stmt = select(UnlimitedPlanCategory).order_by(
            UnlimitedPlanCategory.display_order.asc(),
            UnlimitedPlanCategory.id.asc()
        )
        result = await session.execute(stmt)
        return list(result.scalars().all())


async def get_active_categories() -> List[UnlimitedPlanCategory]:
    async with get_session() as session:
        stmt = (
            select(UnlimitedPlanCategory)
            .where(UnlimitedPlanCategory.is_active == True)
            .order_by(UnlimitedPlanCategory.display_order.asc(), UnlimitedPlanCategory.id.asc())
        )
        result = await session.execute(stmt)
        return list(result.scalars().all())


async def get_categories_with_plans(panel_id: Optional[int] = None) -> List[UnlimitedPlanCategory]:
    async with get_session() as session:
        stmt = (
            select(UnlimitedPlanCategory)
            .options(
                selectinload(UnlimitedPlanCategory.plans),
                selectinload(UnlimitedPlanCategory.panel)
            )
            .where(UnlimitedPlanCategory.is_active == True)
            .order_by(UnlimitedPlanCategory.display_order.asc(), UnlimitedPlanCategory.id.asc())
        )

        # Filter by panel if specified
        if panel_id is not None:
            stmt = stmt.where(UnlimitedPlanCategory.panel_id == panel_id)

        result = await session.execute(stmt)
        categories = list(result.scalars().all())
        # Only return categories that have active plans
        return [c for c in categories if any(p.is_active for p in c.plans)]


async def get_category_by_id(cat_id: int) -> Optional[UnlimitedPlanCategory]:
    async with get_session() as session:
        stmt = (
            select(UnlimitedPlanCategory)
            .options(selectinload(UnlimitedPlanCategory.plans))
            .where(UnlimitedPlanCategory.id == cat_id)
        )
        result = await session.execute(stmt)
        return result.scalar_one_or_none()


async def create_category(data: Dict[str, Any]) -> Optional[UnlimitedPlanCategory]:
    async with get_session() as session:
        try:
            cat = UnlimitedPlanCategory(**data)
            session.add(cat)
            await session.commit()
            await session.refresh(cat)
            return cat
        except Exception as e:
            await session.rollback()
            LOGGER.error(f"Failed to create unlimited plan category: {e}", exc_info=True)
            return None


async def update_category(cat_id: int, data: Dict[str, Any]) -> bool:
    async with get_session() as session:
        try:
            stmt = update(UnlimitedPlanCategory).where(UnlimitedPlanCategory.id == cat_id).values(**data)
            result = await session.execute(stmt)
            await session.commit()
            return result.rowcount > 0
        except Exception as e:
            await session.rollback()
            LOGGER.error(f"Failed to update unlimited plan category {cat_id}: {e}", exc_info=True)
            return False


async def delete_category(cat_id: int) -> bool:
    async with get_session() as session:
        try:
            stmt = delete(UnlimitedPlanCategory).where(UnlimitedPlanCategory.id == cat_id)
            result = await session.execute(stmt)
            await session.commit()
            return result.rowcount > 0
        except Exception as e:
            await session.rollback()
            LOGGER.error(f"Failed to delete unlimited plan category {cat_id}: {e}", exc_info=True)
            return False


async def add_plan_to_category(plan_id: int, category_id: int) -> bool:
    async with get_session() as session:
        try:
            from ..models.unlimited_plan_category import unlimited_plan_category_link
            stmt = unlimited_plan_category_link.insert().values(plan_id=plan_id, category_id=category_id)
            await session.execute(stmt)
            await session.commit()
            return True
        except Exception as e:
            await session.rollback()
            LOGGER.error(f"Failed to add plan {plan_id} to category {category_id}: {e}", exc_info=True)
            return False


async def remove_plan_from_category(plan_id: int, category_id: int) -> bool:
    async with get_session() as session:
        try:
            from ..models.unlimited_plan_category import unlimited_plan_category_link
            stmt = delete(unlimited_plan_category_link).where(
                unlimited_plan_category_link.c.plan_id == plan_id,
                unlimited_plan_category_link.c.category_id == category_id
            )
            await session.execute(stmt)
            await session.commit()
            return True
        except Exception as e:
            await session.rollback()
            LOGGER.error(f"Failed to remove plan {plan_id} from category {category_id}: {e}", exc_info=True)
            return False

# --- END OF FILE database/crud/unlimited_plan_category.py ---