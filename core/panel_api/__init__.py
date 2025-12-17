# FILE: core/panel_api/__init__.py
"""
Panel API Factory Module

این ماژول برای ساخت API مناسب بر اساس نوع پنل استفاده می‌شود.
"""

from typing import Dict, Any, Optional
from .base import PanelAPI
from .marzban import MarzbanPanel
from .xui import XUIPanel
from .sanaei import SanaeiPanel
from .pasarguard import PasarGuardPanel



def get_panel_api(panel_type: str, credentials: Dict[str, Any]) -> Optional[PanelAPI]:
    """
    Factory function to create appropriate panel API instance.
    
    Args:
        panel_type: نوع پنل (MARZBAN, ALIREZA, SANAEI, PASARGUARD, ...)
        credentials: اطلاعات اتصال شامل api_url, username, password, ...
    
    Returns:
        PanelAPI instance یا None اگر نوع پشتیبانی نشود
    """
    ptype = panel_type.upper()
    
    if ptype == "MARZBAN":
        return MarzbanPanel(credentials)
    
    elif ptype in ["XUI", "X-UI", "ALIREZA", "SANAEI"]:
        return XUIPanel(credentials)
    
    elif ptype == "PASARGUARD":
        return PasarGuardPanel(credentials)
    
    elif ptype == "MARZNESHIN":
        # TODO: پیاده‌سازی در آینده
        return None
    
    return None


__all__ = [
    'PanelAPI',
    'MarzbanPanel', 
    'XUIPanel',
    'PasarGuardPanel',
    'get_panel_api',
]