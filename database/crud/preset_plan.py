# --- START OF FILE database/crud/preset_plan.py ---
import logging
from typing import List, Optional, Dict, Any

from sqlalchemy import select, delete, update
from sqlalchemy.orm import selectinload

from ..engine import get_session
from ..models.preset_plan import PresetPlan
from ..models.preset_category import PresetCategory, preset_plan_categories

LOGGER = logging.getLogger(__name__)


async def get_active_preset_plans() -> List[PresetPlan]:
    """دریافت پلن‌های فعال برای نمایش به مشتری"""
    async with get_session() as session:
        stmt = (
            select(PresetPlan)
            .options(selectinload(PresetPlan.categories))
            .where(PresetPlan.is_active == True)
            .order_by(PresetPlan.display_order.asc())
        )
        result = await session.execute(stmt)
        return list(result.scalars().all())


async def get_all_preset_plans() -> List[PresetPlan]:
    """دریافت همه پلن‌ها برای پنل ادمین"""
    async with get_session() as session:
        stmt = (
            select(PresetPlan)
            .options(selectinload(PresetPlan.categories))
            .order_by(PresetPlan.display_order.asc())
        )
        result = await session.execute(stmt)
        return list(result.scalars().all())


async def get_preset_plan_by_id(plan_id: int) -> Optional[PresetPlan]:
    """دریافت پلن با ID"""
    async with get_session() as session:
        stmt = (
            select(PresetPlan)
            .options(selectinload(PresetPlan.categories))
            .where(PresetPlan.id == plan_id)
        )
        result = await session.execute(stmt)
        return result.scalar_one_or_none()

async def add_preset_plan(plan_data: Dict[str, Any], category_ids: List[int] = None) -> Optional[PresetPlan]:
    """افزودن پلن جدید با دسته‌ها"""
    async with get_session() as session:
        try:
            new_plan = PresetPlan(**plan_data)
            session.add(new_plan)
            await session.flush()
            
            # اضافه کردن به جدول واسط مستقیم
            if category_ids:
                for cat_id in category_ids:
                    await session.execute(
                        preset_plan_categories.insert().values(
                            plan_id=new_plan.id,
                            category_id=cat_id
                        )
                    )
            
            await session.commit()
            await session.refresh(new_plan)
            return new_plan
        except Exception as e:
            await session.rollback()
            LOGGER.error(f"Failed to add preset plan: {e}", exc_info=True)
            return None
async def update_preset_plan(plan_id: int, update_data: Dict[str, Any], category_ids: List[int] = None) -> bool:
    """ویرایش پلن با دسته‌ها"""
    async with get_session() as session:
        try:
            plan = await session.get(PresetPlan, plan_id)
            
            if not plan:
                return False
            
            # آپدیت فیلدها
            for key, value in update_data.items():
                if hasattr(plan, key):
                    setattr(plan, key, value)
            
            # آپدیت دسته‌ها
            if category_ids is not None:
                # حذف دسته‌های قبلی
                await session.execute(
                    preset_plan_categories.delete().where(
                        preset_plan_categories.c.plan_id == plan_id
                    )
                )
                
                # اضافه کردن دسته‌های جدید
                for cat_id in category_ids:
                    await session.execute(
                        preset_plan_categories.insert().values(
                            plan_id=plan_id,
                            category_id=cat_id
                        )
                    )
            
            await session.commit()
            return True
        except Exception as e:
            await session.rollback()
            LOGGER.error(f"Failed to update preset plan {plan_id}: {e}", exc_info=True)
            return False


async def delete_preset_plan(plan_id: int) -> bool:
    """حذف پلن"""
    async with get_session() as session:
        try:
            stmt = delete(PresetPlan).where(PresetPlan.id == plan_id)
            result = await session.execute(stmt)
            await session.commit()
            return result.rowcount > 0
        except Exception as e:
            await session.rollback()
            LOGGER.error(f"Failed to delete preset plan {plan_id}: {e}", exc_info=True)
            return False


async def toggle_preset_plan(plan_id: int) -> Optional[bool]:
    """تغییر وضعیت فعال/غیرفعال"""
    async with get_session() as session:
        try:
            plan = await session.get(PresetPlan, plan_id)
            if not plan:
                return None
            plan.is_active = not plan.is_active
            await session.commit()
            return plan.is_active
        except Exception as e:
            await session.rollback()
            LOGGER.error(f"Failed to toggle preset plan {plan_id}: {e}", exc_info=True)
            return None

async def move_plan_up(plan_id: int) -> bool:
    """جابجایی پلن به بالا"""
    async with get_session() as session:
        try:
            plan = await session.get(PresetPlan, plan_id)
            if not plan or plan.display_order <= 1:
                return False

            # پیدا کردن پلن بالایی
            stmt = (
                select(PresetPlan)
                .where(PresetPlan.display_order < plan.display_order)
                .order_by(PresetPlan.display_order.desc())
                .limit(1)
            )
            result = await session.execute(stmt)
            upper_plan = result.scalar_one_or_none()

            if not upper_plan:
                return False

            # جابجایی
            plan.display_order, upper_plan.display_order = upper_plan.display_order, plan.display_order
            await session.commit()
            return True
        except Exception:
            await session.rollback()
            return False


async def move_plan_down(plan_id: int) -> bool:
    """جابجایی پلن به پایین"""
    async with get_session() as session:
        try:
            plan = await session.get(PresetPlan, plan_id)
            if not plan:
                return False

            # پیدا کردن پلن پایینی
            stmt = (
                select(PresetPlan)
                .where(PresetPlan.display_order > plan.display_order)
                .order_by(PresetPlan.display_order.asc())
                .limit(1)
            )
            result = await session.execute(stmt)
            lower_plan = result.scalar_one_or_none()

            if not lower_plan:
                return False

            # جابجایی
            plan.display_order, lower_plan.display_order = lower_plan.display_order, plan.display_order
            await session.commit()
            return True
        except Exception:
            await session.rollback()
            return False
# --- END OF FILE database/crud/preset_plan.py ---