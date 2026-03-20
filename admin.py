"""
handlers/admin.py — Admin panel:
  - Parol bilan kirish
  - Oylik VIP obuna (30 kun)
  - Broadcast (hamma userlarga xabar)
  - Kanal obuna tekshiruvi
  - Statistika
"""

import asyncio
import logging
from datetime import datetime, timedelta, timezone

from aiogram import Router, F
from aiogram.types import Message, CallbackQuery
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from database.repository import (
    get_stats, get_all_user_ids, set_vip, ban_user,
    get_user_by_telegram_id,
)
from utils.keyboards import admin_keyboard, back_keyboard

logger = logging.getLogger(__name__)
router = Router(name="admin")

# Admin session (xotirada, bot restart bo'lsa tozalanadi)
_admin_sessions: set[int] = set()


class AdminStates(StatesGroup):
    waiting_password   = State()
    waiting_broadcast  = State()
    waiting_vip_id     = State()
    waiting_ban_id     = State()
    waiting_unvip_id   = State()


def _is_admin(uid: int) -> bool:
    return uid in _admin_sessions or uid in settings.ADMIN_IDS


# ─────────────────────────────────────────────────────────────
# PAROL BILAN KIRISH
# ─────────────────────────────────────────────────────────────

@router.message(Command("admin"))
async def cmd_admin(message: Message, state: FSMContext) -> None:
    if _is_admin(message.from_user.id):
        await _show_panel(message)
        return
    await message.answer("🔐 <b>Admin paroli:</b>", parse_mode="HTML")
    await state.set_state(AdminStates.waiting_password)


@router.message(AdminStates.waiting_password)
async def check_password(message: Message, state: FSMContext) -> None:
    await state.clear()
    entered = (message.text or "").strip()
    try:
        await message.delete()
    except Exception:
        pass

    if entered == settings.ADMIN_PASSWORD:
        _admin_sessions.add(message.from_user.id)
        await message.answer(
            "✅ <b>Xush kelibsiz, Admin!</b>",
            reply_markup=admin_keyboard(),
            parse_mode="HTML",
        )
    else:
        await message.answer("❌ Noto'g'ri parol.")


async def _show_panel(message: Message) -> None:
    await message.answer(
        "👑 <b>Admin Panel</b>\n\nQuyidagi amallardan birini tanlang:",
        reply_markup=admin_keyboard(),
        parse_mode="HTML",
    )


# ─────────────────────────────────────────────────────────────
# STATISTIKA
# ─────────────────────────────────────────────────────────────

@router.callback_query(F.data == "admin_stats")
async def admin_stats(callback: CallbackQuery, session: AsyncSession) -> None:
    if not _is_admin(callback.from_user.id):
        await callback.answer("🚫 Ruxsat yo'q.", show_alert=True)
        return

    stats = await get_stats(session)
    now = datetime.now(timezone.utc).strftime("%d.%m.%Y %H:%M UTC")

    text = (
        f"📊 <b>Bot Statistikasi</b>\n"
        f"<i>🕐 {now}</i>\n\n"
        f"👥 Jami foydalanuvchilar: <b>{stats['total_users']}</b>\n"
        f"🆕 Bugun yangilar: <b>{stats['new_today']}</b>\n"
        f"💎 VIP foydalanuvchilar: <b>{stats['vip_count']}</b>\n\n"
        f"📥 Jami yuklamalar: <b>{stats['total_downloads']}</b>\n"
        f"📥 Bugungi yuklamalar: <b>{stats['downloads_today']}</b>"
    )
    await callback.message.edit_text(text, reply_markup=admin_keyboard(), parse_mode="HTML")
    await callback.answer()


# ─────────────────────────────────────────────────────────────
# BROADCAST
# ─────────────────────────────────────────────────────────────

@router.callback_query(F.data == "admin_broadcast")
async def admin_broadcast_start(callback: CallbackQuery, state: FSMContext) -> None:
    if not _is_admin(callback.from_user.id):
        await callback.answer("🚫", show_alert=True)
        return
    await callback.message.edit_text(
        "📢 <b>Broadcast</b>\n\n"
        "Hamma foydalanuvchilarga yuboriladigan xabarni yozing.\n"
        "HTML format qo'llab-quvvatlanadi.",
        reply_markup=back_keyboard(),
        parse_mode="HTML",
    )
    await state.set_state(AdminStates.waiting_broadcast)
    await callback.answer()


@router.message(AdminStates.waiting_broadcast)
async def admin_broadcast_send(message: Message, state: FSMContext, session: AsyncSession) -> None:
    if not _is_admin(message.from_user.id):
        return
    await state.clear()

    user_ids = await get_all_user_ids(session)
    total = len(user_ids)
    text = message.text or message.caption or ""

    progress = await message.answer(
        f"📤 Yuborilmoqda...\n0 / {total}"
    )
    sent, failed = 0, 0

    for i, uid in enumerate(user_ids, 1):
        try:
            await message.bot.send_message(uid, text, parse_mode="HTML")
            sent += 1
        except Exception:
            failed += 1
        # Progress har 25 ta userda yangilanadi
        if i % 25 == 0 or i == total:
            try:
                await progress.edit_text(
                    f"📤 Yuborilmoqda...\n{i} / {total}"
                )
            except Exception:
                pass
        await asyncio.sleep(0.04)   # Telegram flood limit

    await progress.edit_text(
        f"✅ <b>Broadcast tugadi!</b>\n\n"
        f"✅ Yuborildi: <b>{sent}</b>\n"
        f"❌ Xatolik: <b>{failed}</b>\n"
        f"📊 Jami: <b>{total}</b>",
        parse_mode="HTML",
    )


# ─────────────────────────────────────────────────────────────
# OYLIK VIP (30 kun)
# ─────────────────────────────────────────────────────────────

@router.callback_query(F.data == "admin_give_vip")
async def admin_give_vip_start(callback: CallbackQuery, state: FSMContext) -> None:
    if not _is_admin(callback.from_user.id):
        await callback.answer("🚫", show_alert=True)
        return
    await callback.message.edit_text(
        "💎 <b>Oylik VIP berish</b>\n\n"
        "VIP bermoqchi bo'lgan foydalanuvchi <b>Telegram ID</b>sini yuboring:\n\n"
        "<i>Misol: 123456789</i>",
        reply_markup=back_keyboard(),
        parse_mode="HTML",
    )
    await state.set_state(AdminStates.waiting_vip_id)
    await callback.answer()


@router.message(AdminStates.waiting_vip_id)
async def admin_give_vip_confirm(message: Message, state: FSMContext, session: AsyncSession) -> None:
    if not _is_admin(message.from_user.id):
        return
    await state.clear()
    try:
        target_id = int(message.text.strip())
        success = await set_vip(session, target_id, True)
        if success:
            expiry = (datetime.now(timezone.utc) + timedelta(days=30)).strftime("%d.%m.%Y")
            await message.answer(
                f"✅ <b>{target_id}</b> ga 30 kunlik VIP berildi!\n"
                f"📅 Muddati: <b>{expiry}</b>",
                parse_mode="HTML",
            )
            try:
                await message.bot.send_message(
                    target_id,
                    "🎉 <b>Tabriklaymiz!</b>\n\n"
                    "💎 Sizga <b>1 oylik VIP obuna</b> berildi!\n"
                    "✅ Endi cheksiz video yuklab olishingiz mumkin!\n\n"
                    f"📅 Muddati: <b>{expiry}</b> gacha",
                    parse_mode="HTML",
                )
            except Exception:
                pass
        else:
            await message.answer("❌ Bu ID ga ega foydalanuvchi topilmadi.")
    except ValueError:
        await message.answer("❌ Noto'g'ri ID format. Faqat raqam kiriting.")


# ─────────────────────────────────────────────────────────────
# BAN
# ─────────────────────────────────────────────────────────────

@router.callback_query(F.data == "admin_ban_user")
async def admin_ban_start(callback: CallbackQuery, state: FSMContext) -> None:
    if not _is_admin(callback.from_user.id):
        await callback.answer("🚫", show_alert=True)
        return
    await callback.message.edit_text(
        "🚫 <b>Foydalanuvchi bloklash</b>\n\n"
        "Ban qilmoqchi bo'lgan foydalanuvchi <b>Telegram ID</b>sini yuboring:",
        reply_markup=back_keyboard(),
        parse_mode="HTML",
    )
    await state.set_state(AdminStates.waiting_ban_id)
    await callback.answer()


@router.message(AdminStates.waiting_ban_id)
async def admin_ban_confirm(message: Message, state: FSMContext, session: AsyncSession) -> None:
    if not _is_admin(message.from_user.id):
        return
    await state.clear()
    try:
        target_id = int(message.text.strip())
        await ban_user(session, target_id, ban=True)
        await message.answer(f"✅ <b>{target_id}</b> bloklandi.", parse_mode="HTML")
    except ValueError:
        await message.answer("❌ Noto'g'ri ID format.")


# ─────────────────────────────────────────────────────────────
# KANAL OBUNA TEKSHIRUVI
# ─────────────────────────────────────────────────────────────

@router.callback_query(F.data == "admin_channel_check")
async def admin_channel_check(callback: CallbackQuery, session: AsyncSession) -> None:
    if not _is_admin(callback.from_user.id):
        await callback.answer("🚫", show_alert=True)
        return

    channel = settings.REQUIRED_CHANNEL or "Sozlanmagan"
    channel_id = settings.REQUIRED_CHANNEL_ID or "—"

    # Kanalga a'zolar sonini olishga urinish
    member_count = "—"
    if settings.REQUIRED_CHANNEL_ID:
        try:
            count = await callback.bot.get_chat_member_count(settings.REQUIRED_CHANNEL_ID)
            member_count = f"{count:,}"
        except Exception:
            member_count = "Aniqlab bo'lmadi"

    text = (
        f"📊 <b>Kanal Obuna Holati</b>\n\n"
        f"📢 Kanal: <code>{channel}</code>\n"
        f"🆔 ID: <code>{channel_id}</code>\n"
        f"👥 A'zolar: <b>{member_count}</b>\n\n"
        f"{'✅ Majburiy obuna yoqilgan' if settings.REQUIRED_CHANNEL_ID else '❌ Majburiy obuna o'chirilgan'}\n\n"
        f"<i>O'zgartirish uchun .env faylida\n"
        f"REQUIRED_CHANNEL va REQUIRED_CHANNEL_ID ni o'zgartiring.</i>"
    )
    await callback.message.edit_text(text, reply_markup=admin_keyboard(), parse_mode="HTML")
    await callback.answer()
