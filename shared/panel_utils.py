# shared/panel_utils.py

import logging
import asyncio
from typing import List, Dict, Any, Optional
import re
import datetime
from typing import Optional
from core.panel_api.base import PanelAPI
from core.panel_api.marzban import MarzbanPanel
from core.panel_api.pasarguard import PasarGuardPanel  # ← جدید
from database.crud import panel_credential as crud_panel
from database.models.panel_credential import PanelType

LOGGER = logging.getLogger(__name__)

async def _get_api_for_panel(panel_or_id) -> Optional[PanelAPI]:
    """
    Factory to create an API object.
    Accepts either a panel DB object or a panel_id (int).
    """
    # If panel_id is passed, fetch the panel object
    if isinstance(panel_or_id, int):
        panel = await crud_panel.get_panel_by_id(panel_or_id)
        if not panel:
            LOGGER.error(f"Panel with ID {panel_or_id} not found.")
            return None
    else:
        panel = panel_or_id
    
    credentials = {
        'api_url': panel.api_url,
        'username': panel.username,
        'password': panel.password,
        'sub_port': getattr(panel, 'sub_port', None),
        'sub_path': getattr(panel, 'sub_path', None),
    }
    
    if panel.panel_type == PanelType.MARZBAN:
        return MarzbanPanel(credentials)
    
    elif panel.panel_type == PanelType.SANAEI:
        from core.panel_api.sanaei import SanaeiPanel
        return SanaeiPanel(credentials)
    
    elif panel.panel_type == PanelType.ALIREZA:
        from core.panel_api.xui import XUIPanel
        return XUIPanel(credentials)
    
    elif panel.panel_type == PanelType.PASARGUARD:
        return PasarGuardPanel(credentials)
    
    return None


async def get_all_users_from_all_panels() -> List[Dict[str, Any]]:
    """Fetches and aggregates users from all configured panels in parallel."""
    LOGGER.info("[Panel Utils] Starting to fetch users from all panels...")
    
    all_panels = await crud_panel.get_all_panels()
    if not all_panels:
        LOGGER.warning("[Panel Utils] No panels configured in DB. Returning empty list.")
        return []
    
    async def fetch_users_from_panel(panel):
        """Helper coroutine to fetch users from a single panel."""
        LOGGER.info(f"[Panel Utils] -> Fetching users for panel '{panel.name}'...")
        try:
            api = await _get_api_for_panel(panel)
            if not api:
                LOGGER.warning(f"[Panel Utils] -> Could not create API for panel '{panel.name}'. Skipping.")
                return []
            
            users = await api.get_all_users()
            if users:
                LOGGER.info(f"[Panel Utils] -> Successfully fetched {len(users)} users from '{panel.name}'.")
                for user in users:
                    user['panel_name'] = panel.name
                    user['panel_id'] = panel.id
                return users
            else:
                LOGGER.warning(f"[Panel Utils] -> Received no users or an empty list from '{panel.name}'.")
                return []
        except Exception as e:
            LOGGER.error(f"[Panel Utils] -> CRITICAL ERROR while fetching from panel '{panel.name}': {e}", exc_info=True)
            return []
    
    tasks = [fetch_users_from_panel(panel) for panel in all_panels]
    LOGGER.info(f"[Panel Utils] Awaiting {len(tasks)} panel tasks to complete...")
    
    results_of_lists = await asyncio.gather(*tasks)
    aggregated_users = [user for user_list in results_of_lists for user in user_list]
    
    LOGGER.info(f"[Panel Utils] Finished fetching. Aggregated a total of {len(aggregated_users)} users from {len(all_panels)} panel(s).")
    return aggregated_users


async def get_user_data_from_panels(username: str, panel_id: Optional[int] = None) -> Optional[Dict[str, Any]]:
    """
    Finds a specific user.
    If panel_id is provided, it searches only in that panel.
    Otherwise, it searches across all panels.
    """
    if panel_id:
        # Search in a specific panel
        panel = await crud_panel.get_panel_by_id(panel_id)
        if not panel:
            LOGGER.warning(f"get_user_data requested for non-existent panel_id: {panel_id}")
            return None
        
        api = await _get_api_for_panel(panel)
        if not api:
            return None
        
        user_data = await api.get_user_data(username)
        if user_data:
            user_data['panel_name'] = panel.name
            user_data['panel_id'] = panel.id
        return user_data
    else:
        # Search across all panels
        all_panels = await crud_panel.get_all_panels()
        for panel in all_panels:
            api = await _get_api_for_panel(panel)
            if not api:
                continue
            
            user_data = await api.get_user_data(username)
            if user_data:
                user_data['panel_name'] = panel.name
                user_data['panel_id'] = panel.id
                return user_data
        
        return None
# ========== تابع کمکی برای تبدیل امن timestamp ==========



def safe_timestamp_to_datetime(value) -> Optional[datetime.datetime]:
    """
    تبدیل ایمن هر نوع expire که پنل‌ها برگردونن به datetime (naive)
    پشتیبانی از:
    - عدد (timestamp): 1733999999
    - رشته عدد: "1733999999"
    - رشته ISO8601: "2025-12-12T06:21:54Z", "2025-12-12T06:21:54+00:00", "2025-12-12 06:21:54"
    - 0, None, "", "0" → None
    """
    if value in (None, "", 0, "0", "None"):
        return None

    # اگر خودش datetime باشه (بعضی پنل‌ها مستقیم datetime می‌دن)
    if isinstance(value, datetime.datetime):
        if value.tzinfo:
            return value.astimezone(datetime.timezone.utc).replace(tzinfo=None)
        return value

    # اگر عدد یا float
    if isinstance(value, (int, float)):
        try:
            return datetime.datetime.fromtimestamp(value)
        except (ValueError, OSError):
            return None

    # اگر رشته باشه
    if isinstance(value, str):
        value = value.strip()

        # اول تلاش برای تبدیل به عدد
        if value.isdigit() or (value.startswith('-') and value[1:].isdigit()):
            try:
                return datetime.datetime.fromtimestamp(int(value))
            except (ValueError, OSError):
                pass

        # حالا تشخیص فرمت ISO8601 (با T و Z یا +00:00)
        iso_pattern = re.compile(
            r'^(\d{4}-\d{2}-\d{2})[T\s](\d{2}:\d{2}:\d{2})(\.\d+)?([Zz]|([+-]\d{2}:?\d{2}))?$'
        )
        if iso_pattern.match(value):
            try:
                # تبدیل Z به +00:00 و حذف میلی‌ثانیه اگر بود
                cleaned = value.replace('Z', '+00:00')
                if '.' in cleaned:
                    cleaned = cleaned[:cleaned.index('.')] + cleaned[cleaned.index('.')+8:]
                dt = datetime.datetime.fromisoformat(cleaned)
                if dt.tzinfo:
                    dt = dt.astimezone(datetime.timezone.utc).replace(tzinfo=None)
                return dt
            except (ValueError, OSError) as e:
                LOGGER.warning(f"Failed to parse ISO timestamp: {value!r} - {e}")

    # اگر هیچی نشد
    LOGGER.warning(f"Could not convert expire value to datetime: {value!r} (type: {type(value)})")
    return None
