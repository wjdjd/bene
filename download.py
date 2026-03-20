"""
handlers/download.py — Main video download handler.

Flow:
1. User sends a link
2. Detect platform
3. Check subscription + daily limit
4. Check Redis cache
5. Extract video info via yt-dlp
6. Try direct URL → if too large / fails → download to temp
7. Send video to user
8. Delete temp file immediately
9. Update DB stats
"""

import asyncio
import logging
import os
from aiogram import Router, F
from aiogram.types import Message, URLInputFile, FSInputFile, CallbackQuery
from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from database.repository import (
    get_or_create_user, create_download_record,
    update_download_status, count_user_downloads_today,
)
from services.downloader import (
    detect_platform, extract_video_info, download_video_to_temp,
    DownloadError, Platform,
)
from services.redis_service import (
    get_cached_download, set_cached_download,
    increment_user_downloads, get_user_downloads_today,
    mark_user_downloading, clear_user_downloading,
)
from services.subscription import is_subscribed
from utils.helpers import (
    extract_url_from_text, format_size, format_duration,
    safe_delete_file, truncate, PLATFORM_EMOJIS, PLATFORM_NAMES,
)
from utils.keyboards import subscription_keyboard

logger = logging.getLogger(__name__)
router = Router(name="download")

# Semaphore: max concurrent downloads globally
_download_semaphore = asyncio.Semaphore(settings.MAX_CONCURRENT_DOWNLOADS)


@router.message(F.text)
async def handle_message(message: Message, session: AsyncSession) -> None:
    """Entry point: handles any text message that may contain a URL."""
    url = extract_url_from_text(message.text or "")
    if not url:
        # Not a URL — ignore (other handlers may process it)
        return

    platform = detect_platform(url)
    if platform == Platform.UNKNOWN:
        await message.reply(
            "❓ Bu platforma qo'llab-quvvatlanmaydi.\n\n"
            "Quyidagilardan birini yuboring:\n"
            "🎵 TikTok  📸 Instagram  ▶️ YouTube  👤 Facebook"
        )
        return

    # ── Get / create user ──────────────────────────────────
    user, _ = await get_or_create_user(
        session=session,
        telegram_id=message.from_user.id,
        username=message.from_user.username,
        full_name=message.from_user.full_name,
    )

    if user.is_banned:
        await message.reply("🚫 Siz bloklangansiz.")
        return

    # ── Channel subscription check ────────────────────────
    if settings.REQUIRED_CHANNEL_ID:
        subscribed = await is_subscribed(message.bot, message.from_user.id)
        if not subscribed:
            await message.reply(
                f"📢 <b>Botdan foydalanish uchun kanalga obuna bo'ling!</b>\n\n"
                f"Kanal: {settings.REQUIRED_CHANNEL}",
                reply_markup=subscription_keyboard(),
                parse_mode="HTML",
            )
            return

    # ── Daily limit check ─────────────────────────────────
    limit = settings.VIP_DAILY_LIMIT if user.is_vip else settings.FREE_DAILY_LIMIT
    used = await get_user_downloads_today(message.from_user.id)

    if used >= limit:
        await message.reply(
            f"⚠️ <b>Kunlik limitingiz tugadi!</b>\n\n"
            f"Bugun: {used}/{limit} ta video yuklandingiz.\n"
            f"💎 VIP oling — cheksiz yuklab oling!",
            parse_mode="HTML",
        )
        return

    # ── Prevent concurrent downloads from same user ───────
    lock_acquired = await mark_user_downloading(message.from_user.id)
    if not lock_acquired:
        await message.reply("⏳ Hali oldingi so'rovingiz bajarilmoqda. Kuting...")
        return

    # ── Progress message ──────────────────────────────────
    emoji = PLATFORM_EMOJIS[platform]
    platform_name = PLATFORM_NAMES[platform]
    progress_msg = await message.reply(
        f"{emoji} <b>{platform_name}</b> dan yuklanmoqda...\n"
        f"⏳ Iltimos kuting...",
        parse_mode="HTML",
    )

    # ── Create DB record ──────────────────────────────────
    dl_record = await create_download_record(
        session=session,
        user_id=user.id,
        platform=platform.value,
        url=url,
    )

    temp_file = None
    try:
        async with _download_semaphore:
            await _process_download(
                message=message,
                progress_msg=progress_msg,
                url=url,
                platform=platform,
                user_id=message.from_user.id,
                dl_record_id=dl_record.id,
                session=session,
            )
    finally:
        await clear_user_downloading(message.from_user.id)
        if temp_file:
            safe_delete_file(temp_file)


async def _process_download(
    message: Message,
    progress_msg,
    url: str,
    platform: Platform,
    user_id: int,
    dl_record_id: int,
    session: AsyncSession,
) -> None:
    """Core download logic — separated for clarity."""
    emoji = PLATFORM_EMOJIS[platform]
    temp_file = None

    try:
        # ── 1. Check Redis cache ──────────────────────────
        cached = await get_cached_download(url)
        if cached:
            logger.info(f"🎯 Cache hit! Serving cached video to {user_id}")
            await progress_msg.edit_text(
                f"{emoji} Cache'dan yuklanmoqda... ⚡"
            )

        # ── 2. Extract video info ─────────────────────────
        if not cached:
            await progress_msg.edit_text(
                f"{emoji} Video ma'lumotlari olinmoqda..."
            )

        video_info = await extract_video_info(url)

        # ── 3. Decide: direct URL or download to temp ─────
        sent_as = "direct"

        if video_info.direct_url and (
            not video_info.file_size
            or video_info.file_size <= settings.max_video_size_bytes
        ):
            # Strategy A: Send via direct URL (fastest, no disk usage)
            await progress_msg.edit_text(
                f"{emoji} Video yuborilmoqda... 📤"
            )
            try:
                await _send_via_direct_url(message, video_info)
            except Exception as e:
                logger.warning(f"Direct URL failed ({e}), falling back to download")
                sent_as = "download"
        else:
            sent_as = "download"

        if sent_as == "download":
            # Strategy B: Download to temp file, send, delete
            await progress_msg.edit_text(
                f"{emoji} Video yuklanmoqda... ⬇️"
            )
            temp_file, video_info = await download_video_to_temp(url)
            video_info.temp_file_path = temp_file

            await progress_msg.edit_text(
                f"{emoji} Video yuborilmoqda... 📤"
            )
            await _send_from_file(message, video_info, temp_file)

        # ── 4. Cache for next requests ────────────────────
        if video_info.direct_url and not cached:
            await set_cached_download(url, {
                "direct_url": video_info.direct_url,
                "title": video_info.title,
                "thumbnail_url": video_info.thumbnail_url,
                "duration": video_info.duration,
                "uploader": video_info.uploader,
            })

        # ── 5. Update stats ───────────────────────────────
        await increment_user_downloads(user_id)
        await update_download_status(
            session=session,
            download_id=dl_record_id,
            status="success",
            title=video_info.title,
            file_size_bytes=video_info.file_size,
        )
        await session.commit()

        # ── 6. Delete progress message ────────────────────
        try:
            await progress_msg.delete()
        except Exception:
            pass

    except DownloadError as e:
        logger.warning(f"Download error for user {user_id}: {e}")
        await progress_msg.edit_text(f"❌ <b>Xatolik:</b> {e}", parse_mode="HTML")
        await update_download_status(
            session=session,
            download_id=dl_record_id,
            status="failed",
            error_message=str(e),
        )
        await session.commit()

    except Exception as e:
        logger.exception(f"Unexpected error for user {user_id}: {e}")
        await progress_msg.edit_text(
            "❌ Kutilmagan xatolik yuz berdi. Iltimos qayta urinib ko'ring."
        )
        await update_download_status(
            session=session,
            download_id=dl_record_id,
            status="failed",
            error_message=str(e)[:500],
        )
        await session.commit()

    finally:
        if temp_file:
            safe_delete_file(temp_file)


async def _send_via_direct_url(message: Message, info) -> None:
    """Send video using a direct URL (streams from source, no disk)."""
    caption = _build_caption(info)
    video = URLInputFile(info.direct_url, filename="video.mp4")
    await message.answer_video(
        video=video,
        caption=caption,
        parse_mode="HTML",
        supports_streaming=True,
    )


async def _send_from_file(message: Message, info, file_path: str) -> None:
    """Send video from a local temp file."""
    caption = _build_caption(info)
    video = FSInputFile(file_path, filename="video.mp4")
    await message.answer_video(
        video=video,
        caption=caption,
        parse_mode="HTML",
        supports_streaming=True,
    )


def _build_caption(info) -> str:
    """Build a nice video caption."""
    emoji = PLATFORM_EMOJIS[info.platform]
    platform_name = PLATFORM_NAMES[info.platform]
    title = truncate(info.title, 150)
    parts = [f"{emoji} <b>{platform_name}</b>", f"📌 {title}"]

    if info.uploader:
        parts.append(f"👤 {truncate(info.uploader, 50)}")
    if info.duration:
        parts.append(f"⏱ {format_duration(info.duration)}")
    if info.file_size:
        parts.append(f"📦 {format_size(info.file_size)}")

    parts.append("\n🤖 @YourBotUsername")
    return "\n".join(parts)


# ── Subscription check callback ───────────────────────────────

@router.callback_query(F.data == "check_subscription")
async def check_subscription(callback: CallbackQuery) -> None:
    subscribed = await is_subscribed(callback.bot, callback.from_user.id)
    if subscribed:
        await callback.message.edit_text(
            "✅ <b>Rahmat! Endi botdan foydalanishingiz mumkin.</b>\n\n"
            "Video linkini yuboring 👇",
            parse_mode="HTML",
        )
    else:
        await callback.answer(
            "❌ Siz hali obuna bo'lmadingiz!",
            show_alert=True,
        )
