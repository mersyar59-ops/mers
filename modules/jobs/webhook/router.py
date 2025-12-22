# FILE: modules/jobs/webhook/router.py

import logging
from aiohttp import web
from typing import Optional

LOGGER = logging.getLogger(__name__)

_application = None


def setup_webhook_routes(app: web.Application, bot_application):
    """راه‌اندازی همه روت‌های webhook"""
    global _application
    _application = bot_application
    
    # Marzban webhooks
    app.router.add_post('/webhook/marzban', handle_marzban)
    app.router.add_post('/webhook/marzban/{panel_id}', handle_marzban)
    
    # Pasargad webhooks
    app.router.add_post('/webhook/pasargad', handle_pasargad)
    app.router.add_post('/webhook/pasargad/{panel_id}', handle_pasargad)
    
    LOGGER.info("✅ Webhook routes registered: /webhook/marzban, /webhook/pasargad")


async def handle_marzban(request: web.Request) -> web.Response:
    """هندلر webhook مرزبان"""
    from .marzban import process_marzban_webhook
    
    try:
        panel_id = request.match_info.get('panel_id')
        signature = request.headers.get('X-Webhook-Secret', '')
        data = await request.json()
        
        LOGGER.info(f"📥 Marzban webhook: {data.get('action', 'unknown')}")
        
        await process_marzban_webhook(data, _application, panel_id, signature)
        
        return web.json_response({'status': 'ok'})
        
    except Exception as e:
        LOGGER.error(f"❌ Marzban webhook error: {e}")
        return web.json_response({'status': 'error', 'message': str(e)}, status=500)


async def handle_pasargad(request: web.Request) -> web.Response:
    """هندلر webhook پاسارگاد"""
    from .pasargad import process_pasargad_webhook
    
    try:
        panel_id = request.match_info.get('panel_id')
        signature = request.headers.get('X-Webhook-Secret', '')
        data = await request.json()
        
        LOGGER.info(f"📥 Pasargad webhook: {data.get('action', 'unknown')}")
        
        await process_pasargad_webhook(data, _application, panel_id, signature)
        
        return web.json_response({'status': 'ok'})
        
    except Exception as e:
        LOGGER.error(f"❌ Pasargad webhook error: {e}")
        return web.json_response({'status': 'error', 'message': str(e)}, status=500)


def get_application():
    """دریافت application برای استفاده در پردازشگرها"""
    return _application