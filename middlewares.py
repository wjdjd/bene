"""
middlewares/antiflood.py — Anti-spam & anti-flood middleware.
middlewares/db_session.py — Injects AsyncSession into handler data.
"""

import logging
from typing import Any, Awaitable, Callable, Dict

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject, Message

from database.connection import AsyncSessionLocal
from services.redis_service import check_spam

logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────────────────────
# Database session middleware
# ─────────────────────────────────────────────────────────────

class DbSessionMiddleware(BaseMiddleware):
    """
    Opens a DB session before each handler, closes after.
    Injects `session` into handler's `data` dict.
    """

    async def __call__(
        self,
        handler: Callable[[TelegramObject, Dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: Dict[str, Any],
    ) -> Any:
        async with AsyncSessionLocal() as session:
            data["session"] = session
            try:
                result = await handler(event, data)
                await session.commit()
                return result
            except Exception:
                await session.rollback()
                raise
            finally:
                await session.close()


# ─────────────────────────────────────────────────────────────
# Anti-flood middleware
# ─────────────────────────────────────────────────────────────

class AntiFloodMiddleware(BaseMiddleware):
    """
    Rate-limits users: 1 message per WINDOW_SECONDS.
    Silently drops extra messages (no reply to spammer).
    """

    WINDOW_SECONDS = 2  # Allow 1 message per 2 seconds

    async def __call__(
        self,
        handler: Callable[[TelegramObject, Dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: Dict[str, Any],
    ) -> Any:
        # Only rate-limit Message events
        if not isinstance(event, Message):
            return await handler(event, data)

        user = event.from_user
        if not user:
            return await handler(event, data)

        is_spam = await check_spam(user.id, window_seconds=self.WINDOW_SECONDS)
        if is_spam:
            logger.debug(f"🚫 Anti-flood: dropped message from {user.id}")
            return  # silently drop

        return await handler(event, data)
