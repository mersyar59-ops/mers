# --- START OF FILE database/crud/duration_tier.py ---
import logging
from typing import List, Optional, Dict, Any

from sqlalchemy import select, delete, update

from ..engine import get_session
from ..models.duration_tier import DurationTier

LOGGER = logging.getLogger(__name__)


async def get_all_duration_tiers() -> List[DurationTier]:
    async with get_session() as session:
        stmt = select(DurationTier).order_by(DurationTier.day_limit.asc())
        result = await session.execute(stmt)
        return list(result.scalars().all())


async def get_duration_tier_by_id(tier_id: int) -> Optional[DurationTier]:
    async with get_session() as session:
        return await session.get(DurationTier, tier_id)


async def add_duration_tier(tier_data: Dict[str, Any]) -> Optional[DurationTier]:
    async with get_session() as session:
        try:
            new_tier = DurationTier(**tier_data)
            session.add(new_tier)
            await session.commit()
            await session.refresh(new_tier)
            return new_tier
        except Exception as e:
            await session.rollback()
            LOGGER.error(f"Failed to add duration tier: {e}", exc_info=True)
            return None


async def update_duration_tier(tier_id: int, update_data: Dict[str, Any]) -> bool:
    async with get_session() as session:
        try:
            stmt = update(DurationTier).where(DurationTier.id == tier_id).values(**update_data)
            result = await session.execute(stmt)
            await session.commit()
            return result.rowcount > 0
        except Exception as e:
            await session.rollback()
            LOGGER.error(f"Failed to update duration tier {tier_id}: {e}", exc_info=True)
            return False


async def delete_duration_tier(tier_id: int) -> bool:
    async with get_session() as session:
        try:
            stmt = delete(DurationTier).where(DurationTier.id == tier_id)
            result = await session.execute(stmt)
            await session.commit()
            return result.rowcount > 0
        except Exception as e:
            await session.rollback()
            LOGGER.error(f"Failed to delete duration tier {tier_id}: {e}", exc_info=True)
            return False


def calculate_duration_price(duration_days: int, tiers: List[DurationTier], fallback_price: int = 1000) -> int:
    """محاسبه قیمت پلکانی زمانی"""
    if not tiers:
        return duration_days * fallback_price
    
    total_price = 0
    remaining_days = duration_days
    last_limit = 0
    
    for tier in tiers:
        if remaining_days <= 0:
            break
        days_in_tier = min(remaining_days, tier.day_limit - last_limit)
        if days_in_tier > 0:
            total_price += days_in_tier * tier.price_per_day
            remaining_days -= days_in_tier
        last_limit = tier.day_limit
    
    if remaining_days > 0 and tiers:
        total_price += remaining_days * tiers[-1].price_per_day
    
    return total_price

# --- END OF FILE database/crud/duration_tier.py ---