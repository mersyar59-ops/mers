# FILE: modules/jobs/webhook/server.py

import logging
import asyncio
from aiohttp import web
from typing import Optional

LOGGER = logging.getLogger(__name__)

_runner: Optional[web.AppRunner] = None
_application = None


async def start_webhook_server(bot_application, port: int = 8082):
    """راه‌اندازی سرور Webhook جداگانه"""
    global _runner, _application
    _application = bot_application
    
    app = web.Application()
    
    # روت‌ها
    app.router.add_post('/webhook/marzban', handle_marzban)
    app.router.add_post('/webhook/marzban/{panel_id}', handle_marzban)
    app.router.add_post('/webhook/pasargad', handle_pasargad)
    app.router.add_post('/webhook/pasargad/{panel_id}', handle_pasargad)
    app.router.add_get('/webhook/health', health_check)
    
    _runner = web.AppRunner(app)
    await _runner.setup()
    
    site = web.TCPSite(_runner, '0.0.0.0', port)
    await site.start()
    
    LOGGER.info(f"✅ Webhook server started on port {port}")


async def stop_webhook_server():
    """توقف سرور Webhook"""
    global _runner
    if _runner:
        await _runner.cleanup()
        LOGGER.info("Webhook server stopped")


async def health_check(request: web.Request) -> web.Response:
    """بررسی سلامت سرور"""
    return web.json_response({'status': 'ok'})


async def handle_marzban(request: web.Request) -> web.Response:
    """هندلر Webhook مرزبان"""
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
    """هندلر Webhook پاسارگاد"""
    from .pasargad import process_pasargad_webhook
    
    try:
        panel_id = request.match_info.get('panel_id')
        signature = request.headers.get('X-Webhook-Secret', '')
        data = await request.json()
        
        # اگر داده لیست است، اولین آیتم را بگیر
        if isinstance(data, list):
            data = data[0] if len(data) > 0 else {}

        LOGGER.info(f"📥 Marzban webhook: {data.get('action', 'unknown')}")
        
        await process_pasargad_webhook(data, _application, panel_id, signature)
        
        return web.json_response({'status': 'ok'})
        
    except Exception as e:
        LOGGER.error(f"❌ Pasargad webhook error: {e}")
        return web.json_response({'status': 'error', 'message': str(e)}, status=500)