"""
utils/keyboards.py — Inline keyboard builders.
"""

from aiogram.types import InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder
from config import settings


def start_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="📖 Qo'llanma", callback_data="help")
    builder.button(text="👤 Profilim", callback_data="profile")
    builder.button(text="📊 Statistika", callback_data="stats")
    builder.button(text="💎 VIP olish", callback_data="get_vip")
    builder.adjust(2)
    return builder.as_markup()


def subscription_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    if settings.REQUIRED_CHANNEL:
        builder.button(
            text="📢 Kanalga obuna bo'lish",
            url=f"https://t.me/{settings.REQUIRED_CHANNEL.lstrip('@')}",
        )
    builder.button(text="✅ Obunani tekshirish", callback_data="check_subscription")
    builder.adjust(1)
    return builder.as_markup()


def profile_keyboard(is_vip: bool) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    if not is_vip:
        builder.button(text="💎 VIP sotib olish", callback_data="get_vip")
    builder.button(text="🔙 Orqaga", callback_data="back_to_start")
    builder.adjust(1)
    return builder.as_markup()


def admin_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="📊 Statistika",        callback_data="admin_stats")
    builder.button(text="📢 Broadcast",          callback_data="admin_broadcast")
    builder.button(text="💎 VIP berish (30 kun)", callback_data="admin_give_vip")
    builder.button(text="🚫 Ban",                callback_data="admin_ban_user")
    builder.button(text="📋 Kanal tekshiruv",    callback_data="admin_channel_check")
    builder.adjust(2, 2, 1)
    return builder.as_markup()


def back_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="🔙 Orqaga", callback_data="back_to_start")
    return builder.as_markup()


def vip_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="💎 VIP olish", callback_data="get_vip")
    builder.button(text="🔙 Orqaga",   callback_data="back_to_start")
    builder.adjust(1)
    return builder.as_markup()
