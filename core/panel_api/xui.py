# FILE: core/panel_api/xui.py
"""
X-UI Panel API Implementation (Alireza0 version)
https://github.com/alireza0/x-ui
"""

import logging
import json
import uuid
from datetime import datetime, timedelta
from typing import Dict, Any, Optional, Tuple, List
import httpx

from .base import PanelAPI

LOGGER = logging.getLogger(__name__)


class XUIPanel(PanelAPI):
    """
    Implementation of the PanelAPI interface for X-UI panel (Alireza0 fork).
    """

    def __init__(self, credentials: Dict[str, Any]):
        super().__init__(credentials)
        self.session: Optional[httpx.AsyncClient] = None
        self._logged_in: bool = False
        self.sub_port: Optional[int] = credentials.get('sub_port')
        self.sub_path: Optional[str] = credentials.get('sub_path')

    # ═══════════════════════════════════════════════════════════
    # 🔐 Authentication
    # ═══════════════════════════════════════════════════════════

    async def _get_session(self) -> httpx.AsyncClient:
        """Get or create HTTP session."""
        if self.session is None or self.session.is_closed:
            self.session = httpx.AsyncClient(
                timeout=30,
                verify=False,
                follow_redirects=True
            )
        return self.session

    async def _login(self) -> bool:
        """Login to X-UI panel and get session cookie."""
        if self._logged_in and self.session:
            return True

        session = await self._get_session()
        login_url = f"{self.api_url.rstrip('/')}/login"
        payload = {"username": self.username, "password": self.password}

        try:
            response = await session.post(login_url, data=payload)
            
            try:
                data = response.json()
                if data.get("success"):
                    self._logged_in = True
                    LOGGER.info(f"Successfully logged into X-UI panel at {self.api_url}")
                    return True
            except json.JSONDecodeError:
                pass

            if "x-ui" in session.cookies:
                self._logged_in = True
                return True

            LOGGER.error(f"X-UI login failed for {self.api_url}")
            return False

        except Exception as e:
            LOGGER.error(f"X-UI login error: {e}", exc_info=True)
            return False

    async def _get_token(self) -> Optional[str]:
        """Compatibility method. Returns 'session_active' if logged in."""
        if await self._login():
            return "session_active"
        return None

    async def _request(
        self,
        method: str,
        endpoint: str,
        data: Optional[Dict] = None,
        json_data: Optional[Dict] = None
    ) -> Dict[str, Any]:
        """Make authenticated request to X-UI API."""
        if not await self._login():
            return {"success": False, "msg": "Login failed"}

        session = await self._get_session()
        url = f"{self.api_url.rstrip('/')}{endpoint}"

        try:
            response = await session.request(
                method=method,
                url=url,
                data=data,
                json=json_data
            )

            if response.status_code == 401:
                self._logged_in = False
                if await self._login():
                    return await self._request(method, endpoint, data, json_data)
                return {"success": False, "msg": "Authentication failed"}

            try:
                return response.json()
            except json.JSONDecodeError:
                return {"success": False, "msg": response.text}

        except Exception as e:
            LOGGER.error(f"X-UI request error: {e}", exc_info=True)
            return {"success": False, "msg": str(e)}

    async def close(self):
        """Close the HTTP session."""
        if self.session and not self.session.is_closed:
            await self.session.aclose()
            self.session = None
            self._logged_in = False

    # ═══════════════════════════════════════════════════════════
    # 📥 Inbound Helpers
    # ═══════════════════════════════════════════════════════════

    async def _get_inbounds(self) -> List[Dict[str, Any]]:
        """Get all inbounds from X-UI."""
        result = await self._request("GET", "/xui/API/inbounds")
        if result.get("success"):
            return result.get("obj", [])
        return []

    async def _find_client_in_inbounds(
        self, 
        username: str
    ) -> Optional[Tuple[Dict, Dict, int]]:
        """Find a client by email/username in all inbounds."""
        inbounds = await self._get_inbounds()

        for inbound in inbounds:
            try:
                settings = json.loads(inbound.get("settings", "{}"))
                clients = settings.get("clients", [])

                for client in clients:
                    if client.get("email") == username:
                        return (client, inbound, inbound["id"])
            except json.JSONDecodeError:
                continue

        return None

    # ═══════════════════════════════════════════════════════════
    # 👤 User Management
    # ═══════════════════════════════════════════════════════════

    async def get_all_users(self) -> Optional[List[Dict[str, Any]]]:
        """Get all clients from all inbounds."""
        if not await self._login():
            return None

        try:
            inbounds = await self._get_inbounds()
            all_clients = []

            for inbound in inbounds:
                client_stats = inbound.get("clientStats", [])

                for client in client_stats:
                    expire_timestamp = client.get("expiryTime", 0)
                    if expire_timestamp > 0:
                        expire_timestamp //= 1000

                    status = "active" if client.get("enable") else "disabled"

                    standardized_user = {
                        "username": client.get("email", ""),
                        "status": status,
                        "used_traffic": client.get("up", 0) + client.get("down", 0),
                        "data_limit": client.get("total", 0),
                        "expire": expire_timestamp,
                        "xui_id": client.get("id"),
                        "xui_inbound_id": client.get("inboundId"),
                        "up": client.get("up", 0),
                        "down": client.get("down", 0),
                    }
                    all_clients.append(standardized_user)

            return all_clients

        except Exception as e:
            LOGGER.error(f"Error getting X-UI users: {e}", exc_info=True)
            return None

    async def get_user_data(self, username: str) -> Optional[Dict[str, Any]]:
        """Get data for a single user by email/username."""
        if not await self._login():
            return None

        result = await self._find_client_in_inbounds(username)
        if not result:
            return None

        client, inbound, inbound_id = result

        traffic_stats = {}
        for stat in inbound.get("clientStats", []):
            if stat.get("email") == username:
                traffic_stats = stat
                break

        expire_timestamp = client.get("expiryTime", 0)
        if expire_timestamp > 0:
            expire_timestamp //= 1000

        sub_id = client.get("subId", "")
        
        return {
            "username": username,
            "status": "active" if client.get("enable", True) else "disabled",
            "used_traffic": traffic_stats.get("up", 0) + traffic_stats.get("down", 0),
            "data_limit": traffic_stats.get("total", 0),
            "expire": expire_timestamp,
            "uuid": client.get("id"),
            "inbound_id": inbound_id,
            "inbound_remark": inbound.get("remark", ""),
            "protocol": inbound.get("protocol", ""),
            "sub_id": sub_id,
            "subscription_url": self.get_subscription_url(sub_id) if sub_id else "",
            "up": traffic_stats.get("up", 0),
            "down": traffic_stats.get("down", 0),
            "limit_ip": client.get("limitIp", 0),
            "tg_id": client.get("tgId", ""),
        }

    async def create_user(self, payload: Dict[str, Any]) -> Tuple[bool, Any]:
        """Create a new user in X-UI panel."""
        inbound_id = payload.get("inbound_id")
        if not inbound_id:
            return False, "inbound_id is required"

        username = payload.get("username")
        if not username:
            return False, "username is required"

        client_uuid = str(uuid.uuid4())

        expire_days = payload.get("expire_days", 0)
        if expire_days > 0:
            expire_time = int((datetime.now() + timedelta(days=expire_days)).timestamp() * 1000)
        else:
            expire_time = 0

        data_limit = payload.get("data_limit", 0)
        if payload.get("data_limit_gb"):
            data_limit = int(payload["data_limit_gb"] * 1024 * 1024 * 1024)

        sub_id = payload.get("sub_id", uuid.uuid4().hex[:16])

        client_config = {
            "id": inbound_id,
            "settings": json.dumps({
                "clients": [{
                    "id": client_uuid,
                    "email": username,
                    "enable": payload.get("enable", True),
                    "flow": payload.get("flow", ""),
                    "totalGB": data_limit,
                    "expiryTime": expire_time,
                    "limitIp": payload.get("limit_ip", 0),
                    "tgId": payload.get("tg_id", ""),
                    "subId": sub_id,
                    "reset": payload.get("reset", 0),
                }]
            })
        }

        result = await self._request("POST", "/xui/API/inbounds/addClient", json_data=client_config)

        if result.get("success"):
            return True, {
                "username": username,
                "uuid": client_uuid,
                "sub_id": sub_id,
                "inbound_id": inbound_id,
            }

        return False, result.get("msg", "Unknown error")

    async def delete_user(self, username: str) -> Tuple[bool, str]:
        """Delete a user from X-UI panel."""
        result = await self._find_client_in_inbounds(username)
        if not result:
            return False, "User not found"

        client, inbound, inbound_id = result
        client_uuid = client.get("id")

        delete_result = await self._request(
            "POST",
            f"/xui/API/inbounds/{inbound_id}/delClient/{client_uuid}"
        )

        if delete_result.get("success"):
            return True, f"User {username} deleted successfully"

        return False, delete_result.get("msg", "Delete failed")

    async def modify_user(self, username: str, settings: Dict[str, Any]) -> Tuple[bool, str]:
        """Modify an existing user."""
        result = await self._find_client_in_inbounds(username)
        if not result:
            return False, "User not found"

        client, inbound, inbound_id = result
        client_uuid = client.get("id")

        updated_client = {
            "id": client_uuid,
            "email": username,
            "enable": settings.get("enable", client.get("enable", True)),
            "flow": settings.get("flow", client.get("flow", "")),
            "limitIp": settings.get("limit_ip", client.get("limitIp", 0)),
            "tgId": settings.get("tg_id", client.get("tgId", "")),
            "subId": client.get("subId", ""),
            "reset": settings.get("reset", client.get("reset", 0)),
        }

        if "data_limit" in settings:
            updated_client["totalGB"] = settings["data_limit"]
        elif "data_limit_gb" in settings:
            updated_client["totalGB"] = int(settings["data_limit_gb"] * 1024 * 1024 * 1024)
        else:
            updated_client["totalGB"] = client.get("totalGB", 0)

        if "expire_days" in settings and settings["expire_days"] > 0:
            updated_client["expiryTime"] = int(
                (datetime.now() + timedelta(days=settings["expire_days"])).timestamp() * 1000
            )
        elif "expire_timestamp" in settings:
            updated_client["expiryTime"] = settings["expire_timestamp"]
        elif "expire" in settings:
            # ✅ FIX: پشتیبانی از فرمت expire (timestamp ثانیه‌ای)
            updated_client["expiryTime"] = int(settings["expire"] * 1000)
        else:
            updated_client["expiryTime"] = client.get("expiryTime", 0)

        update_config = {
            "id": inbound_id,
            "settings": json.dumps({"clients": [updated_client]})
        }

        update_result = await self._request(
            "POST",
            f"/xui/API/inbounds/updateClient/{client_uuid}",
            json_data=update_config
        )

        if update_result.get("success"):
            if settings.get("reset_traffic"):
                await self.reset_user_traffic(username)
            return True, f"User {username} updated successfully"

        return False, update_result.get("msg", "Update failed")

    async def reset_user_traffic(self, username: str) -> Tuple[bool, str]:
        """Reset traffic for a user."""
        result = await self._find_client_in_inbounds(username)
        if not result:
            return False, "User not found"

        client, inbound, inbound_id = result

        reset_result = await self._request(
            "POST",
            f"/xui/API/inbounds/{inbound_id}/resetClientTraffic/{username}"
        )

        if reset_result.get("success"):
            return True, f"Traffic reset for {username}"

        return False, reset_result.get("msg", "Reset failed")

    async def revoke_subscription(self, username: str) -> Tuple[bool, Any]:
        """Revoke/regenerate subscription for a user."""
        result = await self._find_client_in_inbounds(username)
        if not result:
            return False, "User not found"

        new_sub_id = uuid.uuid4().hex[:16]
        success, msg = await self.modify_user(username, {"sub_id": new_sub_id})

        if success:
            return True, {"new_sub_id": new_sub_id}

        return False, msg

    # ═══════════════════════════════════════════════════════════
    # 📊 Additional Methods
    # ═══════════════════════════════════════════════════════════

    async def get_inbounds(self) -> List[Dict[str, Any]]:
        """Get all inbounds (public method)."""
        return await self._get_inbounds()

    async def get_server_status(self) -> Dict[str, Any]:
        """Get server status (CPU, RAM, etc.)."""
        result = await self._request("GET", "/server/status")

        if result.get("success"):
            obj = result.get("obj", {})
            return {
                "success": True,
                "cpu": obj.get("cpu", 0),
                "mem": obj.get("mem", {}),
                "disk": obj.get("disk", {}),
                "xray_state": obj.get("xray", {}).get("state", "unknown"),
                "uptime": obj.get("uptime", 0),
                "net_traffic": obj.get("netTraffic", {}),
            }

        return {"success": False, "msg": result.get("msg", "Unknown error")}

    async def get_online_clients(self) -> List[str]:
        """Get list of online client emails."""
        result = await self._request("POST", "/xui/API/inbounds/onlines")

        if result.get("success"):
            return result.get("obj", [])

        return []

    async def enable_user(self, username: str) -> Tuple[bool, str]:
        """Enable a user."""
        return await self.modify_user(username, {"enable": True})

    async def disable_user(self, username: str) -> Tuple[bool, str]:
        """Disable a user."""
        return await self.modify_user(username, {"enable": False})

    def get_subscription_url(self, sub_id: str) -> str:
        """Generate subscription URL for a client."""
        import re
        
        match = re.match(r'https?://([^:/]+)', self.api_url)
        if match:
            host = match.group(1)
            port = self.sub_port or 2096
            path = self.sub_path or "sub"
            return f"http://{host}:{port}/{path}/{sub_id}"
        
        return f"{self.api_url.rstrip('/')}/sub/{sub_id}"

    @staticmethod
    def format_bytes(size: int) -> str:
        """Format bytes to human readable string."""
        for unit in ['B', 'KB', 'MB', 'GB', 'TB']:
            if size < 1024:
                return f"{size:.2f} {unit}"
            size /= 1024
        return f"{size:.2f} PB"

    async def __aenter__(self):
        await self._login()
        return self

    async def __aexit__(self, *args):
        await self.close()
