# --- START OF FILE modules/stats/actions.py ---
import time
import logging
import subprocess
from telegram import Update
from telegram.ext import ContextTypes
from telegram.constants import ParseMode

from database.crud import user as crud_user
from shared.auth import admin_only

LOGGER = logging.getLogger(__name__)

def _get_bot_version() -> str:
    from pathlib import Path
    from shared.translator import _
    
    try:
        version_file = Path(__file__).parent.parent.parent / "VERSION"
        if version_file.exists():
            version = version_file.read_text().strip()
            if version:
                return version
    except Exception as e:
        LOGGER.debug(f"Could not read VERSION file: {e}")
    
    try:
        git_command = ["git", "describe", "--tags", "--abbrev=0"]
        result = subprocess.run(
            git_command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, check=True
        )
        return result.stdout.strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
        LOGGER.warning("Could not automatically determine bot version from Git tag.")
        return _("stats.version_not_available")

async def _calculate_ping(context: ContextTypes.DEFAULT_TYPE) -> float:
    start_time = time.monotonic()
    try:
        await context.bot.get_me()
        end_time = time.monotonic()
        return (end_time - start_time) * 1000
    except Exception as e:
        LOGGER.error(f"Could not calculate ping: {e}")
        return -1

@admin_only
async def show_stats(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    from shared.translator import _
    message = await update.message.reply_text(_("stats.gathering"))

    total_users = await crud_user.get_total_users_count()

    ping_ms = await _calculate_ping(context)
    ping_text = _("stats.ping_ms", ms=ping_ms) if ping_ms != -1 else _("stats.ping_failed")
    
    bot_version = _get_bot_version()

    stats_text = _("stats.title")
    stats_text += _("stats.version", version=f"`{bot_version}`")
    stats_text += _("stats.total_users", count=total_users)
    stats_text += _("stats.ping_to_telegram", ping=ping_text)

    await message.edit_text(stats_text, parse_mode=ParseMode.MARKDOWN)

# --- END OF FILE modules/stats/actions.py ---
