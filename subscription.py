"""
services/subscription.py — Mandatory channel subscription check.
If REQUIRED_CHANNEL is configured, users must subscribe before using the bot.
"""

import logging
from aiogram import Bot
from aiogram.exceptions import TelegramForbiddenError, TelegramBadRequest
from config import settings

logger = logging.getLogger(__name__)


async def is_subscribed(bot: Bot, user_id: int) -> bool:
    """
    Check if user is subscribed to the required channel.
    Returns True if no channel is configured (subscription not required).
    """
    if not settings.REQUIRED_CHANNEL_ID:
        return True

    try:
        member = await bot.get_chat_member(
            chat_id=settings.REQUIRED_CHANNEL_ID,
            user_id=user_id,
        )
        return member.status in ("member", "administrator", "creator")
    except (TelegramForbiddenError, TelegramBadRequest) as e:
        logger.warning(f"Subscription check error: {e}")
        # If we can't check, allow the user
        return True
    except Exception as e:
        logger.error(f"Unexpected subscription check error: {e}")
        return True
