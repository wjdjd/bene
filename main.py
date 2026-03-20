"""
main.py — Bot entry point. Wires everything together.
"""

import asyncio
import logging
import os

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.redis import RedisStorage

from config import settings
from database.connection import init_db, close_db
from services.redis_service import init_redis, close_redis
from middlewares import DbSessionMiddleware, AntiFloodMiddleware
from handlers import start_router, download_router, admin_router
from utils.logger import setup_logging

logger = logging.getLogger(__name__)


async def on_startup(bot: Bot) -> None:
    """Called when bot starts."""
    await init_redis()
    await init_db()
    os.makedirs(settings.TEMP_DIR, exist_ok=True)
    me = await bot.get_me()
    logger.info(f"🚀 Bot started: @{me.username} (ID: {me.id})")


async def on_shutdown(bot: Bot) -> None:
    """Called when bot shuts down."""
    await close_db()
    await close_redis()
    logger.info("👋 Bot stopped gracefully")


async def main() -> None:
    setup_logging()
    logger.info("⚙️  Initializing bot...")

    # Bot instance
    bot = Bot(
        token=settings.BOT_TOKEN,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )

    # FSM storage backed by Redis
    storage = RedisStorage.from_url(settings.REDIS_URL)

    # Dispatcher
    dp = Dispatcher(storage=storage)

    # ── Middlewares (order matters) ───────────────────────
    dp.message.middleware(AntiFloodMiddleware())
    dp.message.middleware(DbSessionMiddleware())
    dp.callback_query.middleware(DbSessionMiddleware())

    # ── Routers ───────────────────────────────────────────
    dp.include_router(start_router)
    dp.include_router(admin_router)   # admin before download to catch /admin
    dp.include_router(download_router)

    # ── Lifecycle hooks ───────────────────────────────────
    dp.startup.register(on_startup)
    dp.shutdown.register(on_shutdown)

    # ── Start polling ─────────────────────────────────────
    logger.info("🔄 Starting polling...")
    await dp.start_polling(
        bot,
        allowed_updates=dp.resolve_used_update_types(),
        drop_pending_updates=True,
    )


if __name__ == "__main__":
    asyncio.run(main())
