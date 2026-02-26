# FILE: database/crud/user_session.py

import logging
from typing import Optional, Dict, Any
from sqlalchemy import select, delete
from sqlalchemy.dialects.mysql import insert

from database.engine import get_session
from database.models.user_session import UserSession

LOGGER = logging.getLogger(__name__)


async def get_session_data(user_id: int) -> Optional[UserSession]:
    """Get user session from database."""
    async with get_session() as session:
        result = await session.execute(
            select(UserSession).where(UserSession.user_id == user_id)
        )
        return result.scalar_one_or_none()


async def save_session_data(
    user_id: int,
    current_module: str = None,
    current_state: str = None,
    selected_panel_id: int = None,
    selected_panel_name: str = None,
    selected_username: str = None,
    extra_data: Dict[str, Any] = None
) -> None:
    """Save or update user session in database."""
    async with get_session() as session:
        stmt = insert(UserSession).values(
            user_id=user_id,
            current_module=current_module,
            current_state=current_state,
            selected_panel_id=selected_panel_id,
            selected_panel_name=selected_panel_name,
            selected_username=selected_username,
            extra_data=extra_data
        ).on_duplicate_key_update(
            current_module=current_module,
            current_state=current_state,
            selected_panel_id=selected_panel_id,
            selected_panel_name=selected_panel_name,
            selected_username=selected_username,
            extra_data=extra_data
        )
        await session.execute(stmt)
        await session.commit()


async def update_panel_selection(user_id: int, panel_id: int, panel_name: str) -> None:
    """Quick update for panel selection."""
    await save_session_data(
        user_id=user_id,
        current_module='marzban',
        current_state='USER_MENU',
        selected_panel_id=panel_id,
        selected_panel_name=panel_name
    )


async def clear_session(user_id: int) -> None:
    """Clear user session (on /start or logout)."""
    async with get_session() as session:
        await session.execute(
            delete(UserSession).where(UserSession.user_id == user_id)
        )
        await session.commit()


async def get_selected_panel(user_id: int) -> tuple[Optional[int], Optional[str]]:
    """Get selected panel for user."""
    data = await get_session_data(user_id)
    if data:
        return data.selected_panel_id, data.selected_panel_name
    return None, None