"""
config.py — Centralized configuration.
Barcha maxfiy ma'lumotlar .env fayldan o'qiladi (python-dotenv).
"""

from pydantic_settings import BaseSettings
from pydantic import Field
from typing import Optional, List
from functools import lru_cache


class Settings(BaseSettings):
    # ── Bot ──────────────────────────────────────────────
    BOT_TOKEN: str
    API_ID: int = 0
    API_HASH: str = ""
    ADMIN_IDS: List[int] = Field(default_factory=list)
    ADMIN_PASSWORD: str = "admin123"

    # ── Database ─────────────────────────────────────────
    DATABASE_URL: str

    # ── Redis ────────────────────────────────────────────
    REDIS_URL: str = "redis://localhost:6379/0"

    # ── Download ─────────────────────────────────────────
    MAX_VIDEO_SIZE_MB: int = 50
    DOWNLOAD_TIMEOUT: int = 60
    MAX_CONCURRENT_DOWNLOADS: int = 10
    TEMP_DIR: str = "/tmp/social_downloads"

    # ── Limits ───────────────────────────────────────────
    FREE_DAILY_LIMIT: int = 5
    VIP_DAILY_LIMIT: int = 999999

    # ── Channel ──────────────────────────────────────────
    REQUIRED_CHANNEL: Optional[str] = None
    REQUIRED_CHANNEL_ID: Optional[int] = None

    # ── Proxy ────────────────────────────────────────────
    PROXY_URL: Optional[str] = None

    # ── App ──────────────────────────────────────────────
    DEBUG: bool = False
    LOG_LEVEL: str = "INFO"

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8"}

    @property
    def max_video_size_bytes(self) -> int:
        return self.MAX_VIDEO_SIZE_MB * 1024 * 1024

    def is_admin(self, user_id: int) -> bool:
        return user_id in self.ADMIN_IDS


@lru_cache()
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
