# --- START OF FILE database/crud/bot_managed_user.py ---
import logging
from typing import List

from sqlalchemy import select, delete, union
from sqlalchemy.dialects.mysql import insert as mysql_insert

from ..engine import get_session
from ..models.bot_managed_user import BotManagedUser
from ..models.marzban_link import MarzbanTelegramLink

LOGGER = logging.getLogger(__name__)


async def get_all_managed_users() -> List[str]:
    """Retrieves a list of all usernames managed by the bot."""
    async with get_session() as session:
        stmt = select(BotManagedUser.marzban_username)
        result = await session.execute(stmt)
        return list(result.scalars().all())


async def add_to_managed_list(marzban_username: str, created_by_admin_id: int = None, volume_gb: int = None, duration_days: int = None, price: int = 0) -> bool:
    """Adds a username to the bot-managed list with creator ID and pricing info."""
    stmt = mysql_insert(BotManagedUser).values(
        marzban_username=marzban_username,
        created_by_admin_id=created_by_admin_id,
        volume_gb=volume_gb,
        duration_days=duration_days,
        price=price
    ).prefix_with("IGNORE")
    
    async with get_session() as session:
        try:
            await session.execute(stmt)
            await session.commit()
            return True
        except Exception as e:
            await session.rollback()
            LOGGER.error(f"Failed to add '{marzban_username}' to managed list: {e}", exc_info=True)
            return False


async def remove_from_managed_list(marzban_username: str) -> bool:
    """Removes a username from the bot-managed list."""
    async with get_session() as session:
        try:
            stmt = delete(BotManagedUser).where(BotManagedUser.marzban_username == marzban_username)
            result = await session.execute(stmt)
            await session.commit()
            return result.rowcount > 0
        except Exception as e:
            await session.rollback()
            LOGGER.error(f"Failed to remove '{marzban_username}' from managed list: {e}", exc_info=True)
            return False
        
async def get_users_created_by(admin_id: int) -> List[str]:
    """
    Retrieves all related users created by this admin.
    Fixed: Avoids UNION to prevent collation mismatch.
    """
    async with get_session() as session:
        # Step 1: Get users directly created by this admin
        created_stmt = select(BotManagedUser.marzban_username).where(
            BotManagedUser.created_by_admin_id == admin_id
        )
        created_result = await session.execute(created_stmt)
        created_users = set(created_result.scalars().all())
        
        if not created_users:
            return []
        
        # Step 2: Get customer IDs who own these users
        customers_stmt = select(MarzbanTelegramLink.telegram_user_id).where(
            MarzbanTelegramLink.marzban_username.in_(created_users)
        )
        customers_result = await session.execute(customers_stmt)
        customer_ids = set(customers_result.scalars().all())
        
        if not customer_ids:
            return list(created_users)
        
        # Step 3: Get all usernames belonging to these customers
        siblings_stmt = select(MarzbanTelegramLink.marzban_username).where(
            MarzbanTelegramLink.telegram_user_id.in_(customer_ids)
        )
        siblings_result = await session.execute(siblings_stmt)
        sibling_users = set(siblings_result.scalars().all())
        
        # Combine both sets
        all_users = created_users.union(sibling_users)
        return list(all_users)
    

async def get_owner_of_user(marzban_username: str) -> int | None:
    """
    Returns the telegram ID of the admin who created this user.
    Returns None if not found or created by system.
    """
    async with get_session() as session:
        stmt = select(BotManagedUser.created_by_admin_id).where(BotManagedUser.marzban_username == marzban_username)
        result = await session.execute(stmt)
        return result.scalar_one_or_none()


async def get_unsettled_by_admin(admin_id: int) -> list:
    """Returns all unsettled services created by this admin."""
    async with get_session() as session:
        stmt = select(BotManagedUser).where(
            BotManagedUser.created_by_admin_id == admin_id,
            BotManagedUser.is_settled == 0,
            BotManagedUser.price > 0
        )
        result = await session.execute(stmt)
        return list(result.scalars().all())


async def get_total_debt(admin_id: int) -> int:
    """Returns total unsettled debt for an admin."""
    from sqlalchemy import func as sa_func
    async with get_session() as session:
        stmt = select(sa_func.coalesce(sa_func.sum(BotManagedUser.price), 0)).where(
            BotManagedUser.created_by_admin_id == admin_id,
            BotManagedUser.is_settled == 0,
            BotManagedUser.price > 0
        )
        result = await session.execute(stmt)
        return int(result.scalar())


async def settle_admin_debt(admin_id: int) -> int:
    """Marks all unsettled services as settled. Returns count."""
    from sqlalchemy import update
    async with get_session() as session:
        try:
            stmt = update(BotManagedUser).where(
                BotManagedUser.created_by_admin_id == admin_id,
                BotManagedUser.is_settled == 0,
                BotManagedUser.price > 0
            ).values(is_settled=1)
            result = await session.execute(stmt)
            await session.commit()
            return result.rowcount
        except Exception as e:
            await session.rollback()
            LOGGER.error(f"Failed to settle debt for admin {admin_id}: {e}", exc_info=True)
            return 0


async def cleanup_old_records(days: int = 30) -> int:
    """Removes records older than specified days."""
    from datetime import datetime, timedelta
    from sqlalchemy import delete as sa_delete

    async with get_session() as session:
        try:
            cutoff = datetime.utcnow() - timedelta(days=days)
            stmt = sa_delete(BotManagedUser).where(
                BotManagedUser.created_at < cutoff
            )
            result = await session.execute(stmt)
            await session.commit()
            LOGGER.info(f"Cleaned up {result.rowcount} old bot_managed_user records.")
            return result.rowcount
        except Exception as e:
            await session.rollback()
            LOGGER.error(f"Failed to cleanup old records: {e}", exc_info=True)
            return 0

# --- END OF FILE database/crud/bot_managed_user.py ---