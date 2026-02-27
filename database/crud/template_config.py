# database/crud/template_config.py
import logging
from typing import Dict, Any, Optional

from sqlalchemy import select, delete
from sqlalchemy.exc import IntegrityError

from ..engine import get_session
from ..models.template_config import TemplateConfig

LOGGER = logging.getLogger(__name__)


async def load_template_config(panel_id: int) -> Optional[TemplateConfig]:
    """
    Loads the template config for a specific panel from the database.
    """
    async with get_session() as session:
        result = await session.execute(
            select(TemplateConfig).where(TemplateConfig.panel_id == panel_id)
        )
        return result.scalar_one_or_none()


async def save_template_config(panel_id: int, config_data: Dict[str, Any]) -> bool:
    """
    Saves or updates the template config for a specific panel.
    """
    async with get_session() as session:
        try:
            # Delete existing template for this panel
            await session.execute(
                delete(TemplateConfig).where(TemplateConfig.panel_id == panel_id)
            )

            # Insert new template configuration
            new_config = TemplateConfig(
                panel_id=panel_id,
                template_username=config_data["template_username"],
                proxies=config_data.get("proxies"),
                inbounds=config_data.get("inbounds"),
                xui_inbound_id=config_data.get("xui_inbound_id"),  # ✅ اضافه شد
            )
            session.add(new_config)
            
            await session.commit()
            LOGGER.info(f"Successfully saved template config for panel_id: {panel_id}")
            return True
        except IntegrityError as e:
            await session.rollback()
            LOGGER.error(f"IntegrityError saving template for panel_id {panel_id}: {e}")
            return False
        except Exception as e:
            await session.rollback()
            LOGGER.error(f"Failed to save template config for panel_id {panel_id}: {e}", exc_info=True)
            return False
async def delete_template_config(panel_id: int) -> bool:
    """
    Deletes the template config for a specific panel.
    """
    async with get_session() as session:
        try:
            result = await session.execute(
                delete(TemplateConfig).where(TemplateConfig.panel_id == panel_id)
            )
            await session.commit()
            if result.rowcount > 0:
                LOGGER.info(f"Successfully deleted template config for panel_id: {panel_id}")
                return True
            else:
                LOGGER.warning(f"No template config found for panel_id: {panel_id}")
                return False
        except Exception as e:
            await session.rollback()
            LOGGER.error(f"Failed to delete template config for panel_id {panel_id}: {e}", exc_info=True)
            return False