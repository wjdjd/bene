"""
handlers/start.py — /start command and main menu callbacks.
"""

import logging
from aiogram import Router, F
from aiogram.types import Message, CallbackQuery
from aiogram.filters import CommandStart, Command
from sqlalchemy.ext.asyncio import AsyncSession

from database.repository import get_or_create_user, get_user_by_telegram_id
from utils.keyboards import start_keyboard, profile_keyboard, vip_keyboard
from config import settings

logger = logging.getLogger(__name__)
router = Router(name="start")

START_TEXT = """
🎬 <b>Social Media Video Downloader</b>

Salom, <b>{name}</b>! 👋

Men quyidagi platformalardan videolarni yuklab beraman:

🎵 <b>TikTok</b>
📸 <b>Instagram</b> (Reels, Post)
▶️ <b>YouTube</b> (Shorts, Video)
👤 <b>Facebook</b>

<b>Ishlatish juda oson:</b>
Menga video linkini yuboring, men tez yuklab beraman! ⚡

{limit_info}
"""

LIMIT_INFO_FREE = "⚠️ Kunlik limit: <b>{used}/{limit}</b> ta video\n💎 VIP oling — cheksiz yuklab oling!"
LIMIT_INFO_VIP = "💎 VIP foydalanuvchi — <b>cheksiz</b> yuklash!"


@router.message(CommandStart())
async def cmd_start(message: Message, session: AsyncSession) -> None:
    user, is_new = await get_or_create_user(
        session=session,
        telegram_id=message.from_user.id,
        username=message.from_user.username,
        full_name=message.from_user.full_name,
    )

    if user.is_banned:
        await message.answer("🚫 Siz bloklangansiz.")
        return

    from services.redis_service import get_user_downloads_today
    used = await get_user_downloads_today(message.from_user.id)
    limit = settings.VIP_DAILY_LIMIT if user.is_vip else settings.FREE_DAILY_LIMIT

    if user.is_vip:
        limit_info = LIMIT_INFO_VIP
    else:
        limit_info = LIMIT_INFO_FREE.format(used=used, limit=limit)

    text = START_TEXT.format(
        name=message.from_user.first_name,
        limit_info=limit_info,
    )

    await message.answer(
        text,
        reply_markup=start_keyboard(),
        parse_mode="HTML",
    )


@router.callback_query(F.data == "back_to_start")
async def back_to_start(callback: CallbackQuery, session: AsyncSession) -> None:
    user = await get_user_by_telegram_id(session, callback.from_user.id)
    from services.redis_service import get_user_downloads_today
    used = await get_user_downloads_today(callback.from_user.id)
    limit = settings.VIP_DAILY_LIMIT if user.is_vip else settings.FREE_DAILY_LIMIT

    if user.is_vip:
        limit_info = LIMIT_INFO_VIP
    else:
        limit_info = LIMIT_INFO_FREE.format(used=used, limit=limit)

    text = START_TEXT.format(
        name=callback.from_user.first_name,
        limit_info=limit_info,
    )
    await callback.message.edit_text(
        text, reply_markup=start_keyboard(), parse_mode="HTML"
    )
    await callback.answer()


@router.callback_query(F.data == "help")
async def help_callback(callback: CallbackQuery) -> None:
    help_text = """
📖 <b>Qo'llanma</b>

<b>Qanday ishlatish kerak?</b>

1️⃣ Kerakli video linkini nusxalang
2️⃣ Menga yuboring
3️⃣ ⏳ Kuting — men yuklab beraman!

<b>Qo'llab-quvvatlanadigan platformalar:</b>
• 🎵 TikTok (vm.tiktok.com, vt.tiktok.com)
• 📸 Instagram (Reels, Post, IGTV)
• ▶️ YouTube (Shorts, oddiy video)
• 👤 Facebook (video postlar)

<b>Cheklovlar:</b>
• Max hajm: {max_mb}MB
• Bepul: kuniga {free} ta video
• VIP: cheksiz

<b>Muammo bo'lsa:</b>
• Xususiy (private) videolar yuklanmaydi
• Juda uzun videolar yuklanmasligi mumkin
"""
    await callback.message.edit_text(
        help_text.format(
            max_mb=settings.MAX_VIDEO_SIZE_MB,
            free=settings.FREE_DAILY_LIMIT,
        ),
        reply_markup=vip_keyboard() if True else None,
        parse_mode="HTML",
    )
    await callback.answer()


@router.callback_query(F.data == "profile")
async def profile_callback(callback: CallbackQuery, session: AsyncSession) -> None:
    user = await get_user_by_telegram_id(session, callback.from_user.id)
    if not user:
        await callback.answer("Xatolik yuz berdi", show_alert=True)
        return

    from services.redis_service import get_user_downloads_today
    from database.repository import count_user_downloads_today
    used_today = await get_user_downloads_today(callback.from_user.id)
    limit = settings.VIP_DAILY_LIMIT if user.is_vip else settings.FREE_DAILY_LIMIT
    vip_badge = "💎 VIP" if user.is_vip else "👤 Oddiy"

    text = f"""
👤 <b>Profilim</b>

🆔 ID: <code>{user.telegram_id}</code>
📛 Ism: {user.full_name}
🏷 Status: {vip_badge}

📊 Bugungi yuklamalar: <b>{used_today}/{limit}</b>
📅 Ro'yxatdan o'tgan: {user.created_at.strftime('%d.%m.%Y')}
"""
    await callback.message.edit_text(
        text,
        reply_markup=profile_keyboard(user.is_vip),
        parse_mode="HTML",
    )
    await callback.answer()


@router.callback_query(F.data == "get_vip")
async def get_vip_callback(callback: CallbackQuery) -> None:
    text = """
💎 <b>VIP obuna</b>

<b>VIP afzalliklari:</b>
✅ Cheksiz yuklamalar (kuniga)
✅ Tez yuklash navbati
✅ Reklama yo'q
✅ Premium qo'llab-quvvatlash

<b>Narx:</b> Adminlar bilan bog'laning

💬 Admin: @admin_username
"""
    await callback.message.edit_text(
        text,
        reply_markup=vip_keyboard(),
        parse_mode="HTML",
    )
    await callback.answer()
