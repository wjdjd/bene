"""
services/downloader.py — Core video download engine.
Uses yt-dlp to extract video URLs without saving to disk.
Videos are streamed directly from the source URL to Telegram.
"""

import asyncio
import logging
import os
import re
import tempfile
from dataclasses import dataclass
from enum import Enum
from typing import Optional
from urllib.parse import urlparse

import yt_dlp
from config import settings

logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────────────────────
# Platform detection
# ─────────────────────────────────────────────────────────────

class Platform(str, Enum):
    TIKTOK = "tiktok"
    INSTAGRAM = "instagram"
    YOUTUBE = "youtube"
    FACEBOOK = "facebook"
    UNKNOWN = "unknown"


PLATFORM_PATTERNS = {
    Platform.TIKTOK: [
        r"tiktok\.com",
        r"vm\.tiktok\.com",
        r"vt\.tiktok\.com",
    ],
    Platform.INSTAGRAM: [
        r"instagram\.com/(p|reel|reels|tv)/",
        r"instagr\.am/",
    ],
    Platform.YOUTUBE: [
        r"youtube\.com/shorts/",
        r"youtu\.be/",
        r"youtube\.com/watch",
    ],
    Platform.FACEBOOK: [
        r"facebook\.com",
        r"fb\.com",
        r"fb\.watch",
        r"m\.facebook\.com",
    ],
}


def detect_platform(url: str) -> Platform:
    """Detect social media platform from URL."""
    for platform, patterns in PLATFORM_PATTERNS.items():
        if any(re.search(p, url, re.IGNORECASE) for p in patterns):
            return platform
    return Platform.UNKNOWN


def is_valid_url(url: str) -> bool:
    """Basic URL validation."""
    try:
        result = urlparse(url.strip())
        return all([result.scheme in ("http", "https"), result.netloc])
    except Exception:
        return False


# ─────────────────────────────────────────────────────────────
# Download info dataclass
# ─────────────────────────────────────────────────────────────

@dataclass
class VideoInfo:
    title: str
    platform: Platform
    direct_url: Optional[str]       # Stream URL if available
    thumbnail_url: Optional[str]
    duration: Optional[int]         # seconds
    file_size: Optional[int]        # bytes
    uploader: Optional[str]
    # If no direct URL — we download to temp file
    temp_file_path: Optional[str] = None


# ─────────────────────────────────────────────────────────────
# yt-dlp configuration factory
# ─────────────────────────────────────────────────────────────

def _build_ydl_opts(download: bool = False, output_path: str = None) -> dict:
    """Build yt-dlp options optimized for speed and low memory usage."""
    opts = {
        # ── Format selection: best video+audio ≤ 50MB ─────
        "format": (
            "bestvideo[ext=mp4][filesize<?50M]+bestaudio[ext=m4a]/"
            "bestvideo[filesize<?50M]+bestaudio/"
            "best[filesize<?50M]/"
            "best"
        ),
        # ── Network ───────────────────────────────────────
        "socket_timeout": settings.DOWNLOAD_TIMEOUT,
        "retries": 3,
        "fragment_retries": 3,
        # ── Output ────────────────────────────────────────
        "quiet": not settings.DEBUG,
        "no_warnings": not settings.DEBUG,
        "noplaylist": True,
        # ── Metadata only (no download by default) ────────
        "skip_download": not download,
        # ── Headers to avoid blocks ───────────────────────
        "http_headers": {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            ),
        },
        # ── Merge output format ───────────────────────────
        "merge_output_format": "mp4",
        # ── Postprocessors ────────────────────────────────
        "postprocessors": [],
    }

    if download and output_path:
        opts["outtmpl"] = output_path

    # Optional proxy
    if settings.PROXY_URL:
        opts["proxy"] = settings.PROXY_URL

    return opts


# ─────────────────────────────────────────────────────────────
# Core extractor (runs in thread pool — yt-dlp is sync)
# ─────────────────────────────────────────────────────────────

def _extract_info_sync(url: str) -> dict:
    """Synchronous yt-dlp info extraction. Runs in thread executor."""
    with yt_dlp.YoutubeDL(_build_ydl_opts(download=False)) as ydl:
        return ydl.extract_info(url, download=False)


def _download_to_file_sync(url: str, output_path: str) -> str:
    """Download video to temp file. Returns actual file path."""
    with yt_dlp.YoutubeDL(_build_ydl_opts(download=True, output_path=output_path)) as ydl:
        info = ydl.extract_info(url, download=True)
        return ydl.prepare_filename(info)


# ─────────────────────────────────────────────────────────────
# Public async API
# ─────────────────────────────────────────────────────────────

async def extract_video_info(url: str) -> VideoInfo:
    """
    Extract video metadata and direct stream URL.
    Tries to get a direct URL first (no download needed).
    Falls back to downloading to temp file if necessary.
    """
    loop = asyncio.get_event_loop()

    logger.info(f"🔍 Extracting info for: {url[:60]}...")

    try:
        info = await asyncio.wait_for(
            loop.run_in_executor(None, _extract_info_sync, url),
            timeout=settings.DOWNLOAD_TIMEOUT,
        )
    except asyncio.TimeoutError:
        raise DownloadError("⏱ Timeout: server javob bermadi")
    except yt_dlp.utils.DownloadError as e:
        err = str(e)
        if "Private" in err or "login" in err.lower():
            raise DownloadError("🔒 Bu video xususiy (private)")
        if "removed" in err.lower() or "deleted" in err.lower():
            raise DownloadError("❌ Video o'chirilgan")
        if "Unsupported URL" in err:
            raise DownloadError("❓ Bu platforma qo'llab-quvvatlanmaydi")
        raise DownloadError(f"Yuklab bo'lmadi: {err[:200]}")

    platform = detect_platform(url)
    title = (info.get("title") or "Video")[:200]
    thumbnail = info.get("thumbnail")
    duration = info.get("duration")
    uploader = info.get("uploader") or info.get("creator")

    # Try to get a direct stream URL
    direct_url = _pick_best_direct_url(info)

    # Calculate file size
    file_size = None
    if direct_url:
        file_size = _get_file_size(info)

    return VideoInfo(
        title=title,
        platform=platform,
        direct_url=direct_url,
        thumbnail_url=thumbnail,
        duration=duration,
        file_size=file_size,
        uploader=uploader,
    )


async def download_video_to_temp(url: str) -> tuple[str, VideoInfo]:
    """
    Download video to a temporary file.
    Returns (file_path, video_info).
    Caller is responsible for deleting the file!
    """
    loop = asyncio.get_event_loop()

    os.makedirs(settings.TEMP_DIR, exist_ok=True)
    tmp_path = os.path.join(settings.TEMP_DIR, f"%(id)s.%(ext)s")

    logger.info(f"⬇️  Downloading to temp: {url[:60]}...")

    try:
        file_path = await asyncio.wait_for(
            loop.run_in_executor(None, _download_to_file_sync, url, tmp_path),
            timeout=settings.DOWNLOAD_TIMEOUT + 30,
        )
    except asyncio.TimeoutError:
        raise DownloadError("⏱ Download timeout")
    except yt_dlp.utils.DownloadError as e:
        raise DownloadError(f"Download xatosi: {str(e)[:200]}")

    # Get info separately for metadata
    info = await extract_video_info(url)
    info.temp_file_path = file_path

    size = os.path.getsize(file_path) if os.path.exists(file_path) else 0
    if size > settings.max_video_size_bytes:
        os.unlink(file_path)
        raise DownloadError(
            f"❌ Video hajmi juda katta ({size // 1024 // 1024}MB > "
            f"{settings.MAX_VIDEO_SIZE_MB}MB)"
        )

    logger.info(f"✅ Downloaded: {file_path} ({size // 1024}KB)")
    return file_path, info


# ─────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────

def _pick_best_direct_url(info: dict) -> Optional[str]:
    """
    Try to get a direct URL from yt-dlp formats.
    Prefer mp4, ≤ 50MB, with audio.
    """
    formats = info.get("formats") or []
    max_bytes = settings.max_video_size_bytes

    # Filter: mp4, has video, has audio (acodec != none), size known & fits
    candidates = [
        f for f in formats
        if (
            f.get("ext") == "mp4"
            and f.get("vcodec") not in (None, "none")
            and f.get("acodec") not in (None, "none")
            and f.get("url")
            and (f.get("filesize") or 0) <= max_bytes
        )
    ]

    if not candidates:
        # Fallback: any format with audio+video
        candidates = [
            f for f in formats
            if (
                f.get("vcodec") not in (None, "none")
                and f.get("acodec") not in (None, "none")
                and f.get("url")
            )
        ]

    if not candidates:
        return None

    # Pick highest quality that fits
    best = max(candidates, key=lambda f: f.get("height") or f.get("tbr") or 0)
    return best.get("url")


def _get_file_size(info: dict) -> Optional[int]:
    for fmt in (info.get("formats") or []):
        if fmt.get("filesize"):
            return fmt["filesize"]
    return info.get("filesize") or info.get("filesize_approx")


# ─────────────────────────────────────────────────────────────
# Custom exception
# ─────────────────────────────────────────────────────────────

class DownloadError(Exception):
    """Raised when a download fails for any expected reason."""
    pass
