# --- START OF FILE database/crud/preset_category.py ---
import logging
from typing import List, Optional, Dict, Any

from sqlalchemy import select, delete, update, func
from sqlalchemy.orm import selectinload

from ..engine import get_session
from ..models.preset_category import PresetCategory, preset_plan_categories
from ..models.preset_plan import PresetPlan

LOGGER = logging.getLogger(__name__)


async def get_categories_with_plans(panel_id: Optional[int] = None) -> List[PresetCategory]:
    """
    دریافت دسته‌های فعال که حداقل یک پلن فعال دارند
    اگر panel_id داده شود، فقط دسته‌های آن پنل برگردانده می‌شود
    """
    async with get_session() as session:
        stmt = (
            select(PresetCategory)
            .options(
                selectinload(PresetCategory.plans),
                selectinload(PresetCategory.panel)
            )
            .where(PresetCategory.is_active == True)
            .order_by(PresetCategory.display_order.asc())
        )

        # Filter by panel if specified
        if panel_id is not None:
            stmt = stmt.where(PresetCategory.panel_id == panel_id)

        result = await session.execute(stmt)
        categories = list(result.scalars().all())

        # فقط دسته‌هایی که پلن فعال دارند
        return [
            cat for cat in categories
            if any(plan.is_active for plan in cat.plans)
        ]


async def get_all_categories() -> List[PresetCategory]:
    """دریافت همه دسته‌ها برای پنل ادمین"""
    async with get_session() as session:
        stmt = (
            select(PresetCategory)
            .options(
                selectinload(PresetCategory.plans),
                selectinload(PresetCategory.panel)
            )
            .order_by(PresetCategory.display_order.asc())
        )
        result = await session.execute(stmt)
        return list(result.scalars().all())


async def get_category_by_id(category_id: int) -> Optional[PresetCategory]:
    """دریافت دسته با ID"""
    async with get_session() as session:
        stmt = (
            select(PresetCategory)
            .options(
                selectinload(PresetCategory.plans),
                selectinload(PresetCategory.panel)
            )
            .where(PresetCategory.id == category_id)
        )
        result = await session.execute(stmt)
        return result.scalar_one_or_none()


async def get_active_plans_in_category(category_id: int) -> List[PresetPlan]:
    """دریافت پلن‌های فعال یک دسته"""
    async with get_session() as session:
        stmt = (
            select(PresetPlan)
            .join(preset_plan_categories)
            .where(
                preset_plan_categories.c.category_id == category_id,
                PresetPlan.is_active == True
            )
            .order_by(PresetPlan.display_order.asc())
        )
        result = await session.execute(stmt)
        return list(result.scalars().all())


async def add_category(category_data: Dict[str, Any]) -> Optional[PresetCategory]:
    """افزودن دسته جدید"""
    async with get_session() as session:
        try:
            # تعیین ترتیب نمایش
            max_order = await session.execute(
                select(func.max(PresetCategory.display_order))
            )
            current_max = max_order.scalar() or 0
            category_data['display_order'] = current_max + 1

            new_category = PresetCategory(**category_data)
            session.add(new_category)
            await session.commit()
            await session.refresh(new_category)
            return new_category
        except Exception as e:
            await session.rollback()
            LOGGER.error(f"Failed to add category: {e}", exc_info=True)
            return None


async def update_category(category_id: int, update_data: Dict[str, Any]) -> bool:
    """ویرایش دسته"""
    async with get_session() as session:
        try:
            stmt = (
                update(PresetCategory)
                .where(PresetCategory.id == category_id)
                .values(**update_data)
            )
            result = await session.execute(stmt)
            await session.commit()
            return result.rowcount > 0
        except Exception as e:
            await session.rollback()
            LOGGER.error(f"Failed to update category {category_id}: {e}", exc_info=True)
            return False


async def delete_category(category_id: int) -> bool:
    """حذف دسته"""
    async with get_session() as session:
        try:
            stmt = delete(PresetCategory).where(PresetCategory.id == category_id)
            result = await session.execute(stmt)
            await session.commit()
            return result.rowcount > 0
        except Exception as e:
            await session.rollback()
            LOGGER.error(f"Failed to delete category {category_id}: {e}", exc_info=True)
            return False


async def toggle_category(category_id: int) -> Optional[bool]:
    """تغییر وضعیت فعال/غیرفعال"""
    async with get_session() as session:
        try:
            category = await session.get(PresetCategory, category_id)
            if not category:
                return None
            category.is_active = not category.is_active
            await session.commit()
            return category.is_active
        except Exception as e:
            await session.rollback()
            LOGGER.error(f"Failed to toggle category {category_id}: {e}", exc_info=True)
            return None


async def move_category_up(category_id: int) -> bool:
    """جابجایی دسته به بالا"""
    async with get_session() as session:
        try:
            category = await session.get(PresetCategory, category_id)
            if not category or category.display_order <= 1:
                return False

            # پیدا کردن دسته بالایی
            stmt = (
                select(PresetCategory)
                .where(PresetCategory.display_order < category.display_order)
                .order_by(PresetCategory.display_order.desc())
                .limit(1)
            )
            result = await session.execute(stmt)
            upper_category = result.scalar_one_or_none()

            if upper_category:
                temp = category.display_order
                category.display_order = upper_category.display_order
                upper_category.display_order = temp
                await session.commit()
                return True
            return False
        except Exception as e:
            await session.rollback()
            LOGGER.error(f"Failed to move category up {category_id}: {e}", exc_info=True)
            return False


async def move_category_down(category_id: int) -> bool:
    """جابجایی دسته به پایین"""
    async with get_session() as session:
        try:
            category = await session.get(PresetCategory, category_id)
            if not category:
                return False

            # پیدا کردن دسته پایینی
            stmt = (
                select(PresetCategory)
                .where(PresetCategory.display_order > category.display_order)
                .order_by(PresetCategory.display_order.asc())
                .limit(1)
            )
            result = await session.execute(stmt)
            lower_category = result.scalar_one_or_none()

            if lower_category:
                temp = category.display_order
                category.display_order = lower_category.display_order
                lower_category.display_order = temp
                await session.commit()
                return True
            return False
        except Exception as e:
            await session.rollback()
            LOGGER.error(f"Failed to move category down {category_id}: {e}", exc_info=True)
            return False
# --- END OF FILE database/crud/preset_category.py ---