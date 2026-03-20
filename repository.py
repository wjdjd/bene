"""
database/repository.py — Data access layer (Repository pattern).
All DB queries go through here — handlers never touch SQL directly.
"""

from datetime import datetime, date, timezone
from typing import Optional
from sqlalchemy import select, func, and_, update
from sqlalchemy.ext.asyncio import AsyncSession
from database.models import User, Download, BroadcastMessage
import logging

logger = logging.getLogger(__name__)


# ──────────────────────────────────────────────────────────────
# USER REPOSITORY
# ──────────────────────────────────────────────────────────────

async def get_or_create_user(
    session: AsyncSession,
    telegram_id: int,
    username: Optional[str],
    full_name: str,
    language_code: str = "uz"
) -> tuple[User, bool]:
    """Get existing user or create a new one. Returns (user, created)."""
    result = await session.execute(
        select(User).where(User.telegram_id == telegram_id)
    )
    user = result.scalar_one_or_none()

    if user:
        # Update info on every interaction
        user.username = username
        user.full_name = full_name
        user.last_active = datetime.now(timezone.utc)
        return user, False

    user = User(
        telegram_id=telegram_id,
        username=username,
        full_name=full_name,
        language_code=language_code,
    )
    session.add(user)
    await session.flush()
    logger.info(f"👤 New user registered: {telegram_id} ({full_name})")
    return user, True


async def get_user_by_telegram_id(
    session: AsyncSession, telegram_id: int
) -> Optional[User]:
    result = await session.execute(
        select(User).where(User.telegram_id == telegram_id)
    )
    return result.scalar_one_or_none()


async def set_vip(session: AsyncSession, telegram_id: int, is_vip: bool) -> bool:
    result = await session.execute(
        update(User)
        .where(User.telegram_id == telegram_id)
        .values(is_vip=is_vip)
        .returning(User.id)
    )
    return result.scalar_one_or_none() is not None


async def ban_user(session: AsyncSession, telegram_id: int, ban: bool = True) -> None:
    await session.execute(
        update(User)
        .where(User.telegram_id == telegram_id)
        .values(is_banned=ban)
    )


async def get_all_user_ids(session: AsyncSession) -> list[int]:
    result = await session.execute(select(User.telegram_id).where(User.is_banned == False))
    return [row[0] for row in result.fetchall()]


# ──────────────────────────────────────────────────────────────
# DOWNLOAD REPOSITORY
# ──────────────────────────────────────────────────────────────

async def count_user_downloads_today(
    session: AsyncSession, user_id: int
) -> int:
    """Count successful downloads for a user today (UTC)."""
    today_start = datetime.combine(date.today(), datetime.min.time()).replace(
        tzinfo=timezone.utc
    )
    result = await session.execute(
        select(func.count(Download.id)).where(
            and_(
                Download.user_id == user_id,
                Download.status == "success",
                Download.created_at >= today_start,
            )
        )
    )
    return result.scalar_one() or 0


async def create_download_record(
    session: AsyncSession,
    user_id: int,
    platform: str,
    url: str,
) -> Download:
    dl = Download(user_id=user_id, platform=platform, url=url, status="pending")
    session.add(dl)
    await session.flush()
    return dl


async def update_download_status(
    session: AsyncSession,
    download_id: int,
    status: str,
    title: str = None,
    file_size_bytes: int = None,
    error_message: str = None,
) -> None:
    values = {"status": status}
    if title:
        values["title"] = title
    if file_size_bytes:
        values["file_size_bytes"] = file_size_bytes
    if error_message:
        values["error_message"] = error_message
    await session.execute(
        update(Download).where(Download.id == download_id).values(**values)
    )


# ──────────────────────────────────────────────────────────────
# STATISTICS
# ──────────────────────────────────────────────────────────────

async def get_stats(session: AsyncSession) -> dict:
    """Return bot-wide statistics for admin panel."""
    today_start = datetime.combine(date.today(), datetime.min.time()).replace(
        tzinfo=timezone.utc
    )

    total_users = (await session.execute(select(func.count(User.id)))).scalar_one()
    new_today = (await session.execute(
        select(func.count(User.id)).where(User.created_at >= today_start)
    )).scalar_one()
    total_downloads = (await session.execute(
        select(func.count(Download.id)).where(Download.status == "success")
    )).scalar_one()
    downloads_today = (await session.execute(
        select(func.count(Download.id)).where(
            and_(Download.status == "success", Download.created_at >= today_start)
        )
    )).scalar_one()
    vip_count = (await session.execute(
        select(func.count(User.id)).where(User.is_vip == True)
    )).scalar_one()

    return {
        "total_users": total_users,
        "new_today": new_today,
        "total_downloads": total_downloads,
        "downloads_today": downloads_today,
        "vip_count": vip_count,
    }
