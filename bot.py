# FILE: bot.py (UPDATED WITH APScheduler)

import logging
import logging.handlers
import sys
import os
import argparse
import asyncio
import platform
from telegram import Update
from telegram.ext import (
    Application, ApplicationBuilder, ContextTypes, MessageHandler,
    CallbackQueryHandler, filters, TypeHandler
)
from telegram.ext import CommandHandler
from config import config
from shared.translator import init_translator
from core.panel_api.marzban import close_marzban_client
from database import engine as db_engine

# ==========================================
# ًں”§ WINDOWS FIX
# ==========================================
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
# ==========================================

init_translator()

LOG_FILE = "bot.log"
LOGGER = logging.getLogger(__name__)


def setup_logging():
    if logging.getLogger().hasHandlers():
        return
    log_formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')
    file_handler = logging.handlers.RotatingFileHandler(LOG_FILE, maxBytes=5*1024*1024, backupCount=5, encoding='utf-8')
    file_handler.setFormatter(log_formatter)
    file_handler.setLevel(logging.DEBUG)
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(log_formatter)
    console_handler.setLevel(logging.INFO)
    root_logger = logging.getLogger()
    root_logger.setLevel(logging.DEBUG)
    root_logger.addHandler(file_handler)
    root_logger.addHandler(console_handler)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("telegram.ext").setLevel(logging.DEBUG)
    logging.getLogger("apscheduler").setLevel(logging.INFO)
    LOGGER.info("Logging configured successfully.")


async def debug_update_logger(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    try:
        if update and hasattr(update, 'to_json'):
            LOGGER.debug(f"Update received: {update.to_json()}")
        else:
            LOGGER.debug(f"Update received (no to_json method): {update}")
    except Exception as e:
        LOGGER.error(f"Error in debug_update_logger: {e}")


async def update_user_activity(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Update user's last activity timestamp on every interaction."""
    try:
        from database.crud import user as crud_user
        user = getattr(update, 'effective_user', None)
        if user:
            LOGGER.info(f"[ACTIVITY] Updating for user {user.id}")  # ✅ INFO نه DEBUG
            result = await crud_user.update_last_activity(user.id)
            if result:
                LOGGER.info(f"[ACTIVITY] Success for user {user.id}")
            else:
                LOGGER.warning(f"[ACTIVITY] User {user.id} not found")
    except Exception as e:
        LOGGER.error(f"[ACTIVITY] Error: {e}")


async def post_shutdown(application: Application):
    LOGGER.info("Shutdown signal received. Closing resources...")
    
    # طھظˆظ‚ظپ APScheduler
    try:
        from modules.jobs import get_scheduler
        scheduler = get_scheduler()
        if scheduler:
            await scheduler.stop()
            LOGGER.info("APScheduler stopped gracefully.")
    except Exception as e:
        LOGGER.warning(f"Error stopping scheduler: {e}")
    

    
    await close_marzban_client()
    LOGGER.info("HTTPX client closed gracefully.")
    await db_engine.close_db()
    LOGGER.info("Database engine (SQLAlchemy) closed gracefully.")


async def heartbeat(context: ContextTypes.DEFAULT_TYPE):
    LOGGER.info("â‌¤ï¸ڈ Heartbeat: Bot is alive and the JobQueue is running.")


async def post_init(application: Application):
    """
    طھط§ط¨ط¹ ط±ط§ظ‡â€Œط§ظ†ط¯ط§ط²غŒ ط§ظˆظ„غŒظ‡
    """
    try:
        await db_engine.init_db()
        LOGGER.info("Database connection initialized successfully.")
    except Exception as e:
        LOGGER.critical(f"ًں”¥ FATAL ERROR: Could not connect to database! Reason: {e}")
        sys.exit(1)

    # ط³طھ ع©ط±ط¯ظ† admin_id ط¨ط±ط§غŒ jobs
    if config.AUTHORIZED_USER_IDS:
        admin_id_for_jobs = config.AUTHORIZED_USER_IDS[0]
        application.bot_data['admin_id_for_jobs'] = admin_id_for_jobs
        LOGGER.info(f"Admin ID for jobs set to: {admin_id_for_jobs}")
    else:
        LOGGER.warning("No AUTHORIZED_USER_IDS found. Daily jobs will not have a target admin.")

    # ط±ط§ظ‡â€Œط§ظ†ط¯ط§ط²غŒ APScheduler
    try:
        from modules.jobs import init_scheduler
        await init_scheduler(application)
        LOGGER.info("âœ… APScheduler initialized successfully.")
    except Exception as e:
        LOGGER.error(f"â‌Œ Failed to initialize APScheduler: {e}", exc_info=True)


    LOGGER.info("Registering all application handlers...")

    # ط§غŒظ…ظ¾ظˆط±طھ ع©ط±ط¯ظ† ظ…ط§عکظˆظ„â€Œظ‡ط§
    from modules.general import handler as general_handler
    from modules.marzban import handler as marzban_handler
    from modules.customer import handler as customer_handler
    from modules.bot_settings import handler as bot_settings_handler
    from modules.reminder import handler as reminder_handler
    from modules.guides import handler as guides_handler
    from modules.financials import handler as financials_handler
    from modules.payment import handler as payment_handler
    from modules.broadcaster import handler as broadcaster_handler
    from modules.panel_manager import handler as panel_manager_handler
    from modules.stats import handler as stats_handler
    from modules.search import handler as search_handler
    from modules import support_panel
    from modules import customer_chat
    from modules.admin_manager import handler as admin_manager_handler

    # ط«ط¨طھ ظ‡ظ†ط¯ظ„ط±ظ‡ط§
    general_handler.register_gatekeeper(application)
    application.add_handler(TypeHandler(Update, update_user_activity), group=-3)
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, debug_update_logger), group=-1)
    application.add_handler(CallbackQueryHandler(debug_update_logger), group=-1)

    panel_manager_handler.register(application)
    search_handler.register(application)
    admin_manager_handler.register(application)
    marzban_handler.register(application)
    bot_settings_handler.register(application)
    customer_handler.register(application)
    financials_handler.register(application)
    broadcaster_handler.register(application)
    guides_handler.register(application)

    general_handler.register_commands(application)
    payment_handler.register(application)
    reminder_handler.register(application)
    stats_handler.register(application)
    support_panel.handler.register(application)
    customer_chat.handler.register(application)

    from shared.callbacks import main_menu_fallback
    application.add_handler(CommandHandler("cancel", main_menu_fallback), group=1)
    # Global error handler: catches any exception and resets to main menu
    async def global_error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
        from modules.general.actions import send_main_menu
        LOGGER.error(f"Exception while handling update: {context.error}")
        
        if update and hasattr(update, 'effective_user') and update.effective_user:
            try:
                context.user_data.clear()
                if hasattr(update, 'callback_query') and update.callback_query:
                    await update.callback_query.answer("⚠️ خطایی رخ داد. به منوی اصلی برگشتید.", show_alert=True)
                await send_main_menu(update, context)
            except Exception as e:
                LOGGER.error(f"Error in error handler: {e}")

    application.add_error_handler(global_error_handler)
    
    LOGGER.info("All handlers registered successfully.")


def main() -> None:
    setup_logging()
    
    parser = argparse.ArgumentParser(description="Mersyar Telegram Bot")
    parser.add_argument("--port", type=int, help="Port to run the webhook on.")
    args = parser.parse_args()

    LOGGER.info("===================================")
    LOGGER.info("ًںڑ€ Starting bot...")

    from shared.db_persistence import MySQLPersistence
    persistence = MySQLPersistence()

    application = (
        ApplicationBuilder()
        .token(config.TELEGRAM_BOT_TOKEN)
        .persistence(persistence)
        .connect_timeout(30)
        .read_timeout(30)
        .post_init(post_init)
        .post_shutdown(post_shutdown)
        .build()
    )

    # ظپظ‚ط· heartbeat ط¨ط§ PTB JobQueue
    # ط¨ظ‚غŒظ‡ ط¬ط§ط¨â€Œظ‡ط§ ط¨ط§ APScheduler ظ…ط¯غŒط±غŒطھ ظ…غŒâ€Œط´ظˆظ†ط¯
    if application.job_queue:
        application.job_queue.run_repeating(heartbeat, interval=3600, first=10, name="heartbeat")
        LOGGER.info("â‌¤ï¸ڈ Heartbeat job scheduled with PTB JobQueue.")

    # --- Webhook / Polling Setup ---
    BOT_DOMAIN = os.getenv("BOT_DOMAIN")
    WEBHOOK_SECRET_TOKEN = os.getenv("WEBHOOK_SECRET_TOKEN")
    
    if args.port:
        PORT = args.port
    else:
        PORT = int(os.getenv("BOT_PORT", 8081))

    if not all([BOT_DOMAIN, WEBHOOK_SECRET_TOKEN]):
        LOGGER.info("Starting in polling mode.")
        application.run_polling(drop_pending_updates=True)
    else:
        webhook_url = f"https://{BOT_DOMAIN}/{WEBHOOK_SECRET_TOKEN}"
        LOGGER.info(f"Starting in webhook mode on port {PORT}. URL: {webhook_url}")
        application.run_webhook(
            listen="0.0.0.0",
            port=PORT,
            url_path=WEBHOOK_SECRET_TOKEN,
            webhook_url=webhook_url,
            secret_token=WEBHOOK_SECRET_TOKEN,
            allowed_updates=Update.ALL_TYPES
        )


if __name__ == '__main__':
    try:
        main()
    except Exception as e:
        logging.critical("A critical error occurred in the main execution block.", exc_info=True)

