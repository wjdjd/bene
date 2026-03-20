# 🎬 Social Media Video Downloader Bot

Production-level Telegram bot — TikTok, Instagram, YouTube, Facebook videolarini yuklab beradi.

## 📦 Texnologiyalar

- **Python 3.11+**
- **Aiogram 3** — async Telegram framework
- **PostgreSQL** — foydalanuvchilar va statistika
- **Redis** — cache va rate limiting
- **yt-dlp** — video yuklash engine
- **FFmpeg** — video konvertatsiya

---

## 🚀 Tez ishga tushirish (Local)

### 1. Kerakli narsalar

```bash
# Python 3.11+
python --version

# Docker & Docker Compose
docker --version
docker compose version

# FFmpeg (local ishlatish uchun)
sudo apt install ffmpeg   # Ubuntu/Debian
brew install ffmpeg        # macOS
```

### 2. Loyihani clone qiling

```bash
git clone <your-repo-url>
cd social_downloader_bot
```

### 3. `.env` faylini sozlang

```bash
cp .env.example .env
nano .env   # yoki VSCode bilan oching
```

Kerakli o'zgaruvchilar:

```env
BOT_TOKEN=your_bot_token_here          # @BotFather dan oling
ADMIN_IDS=123456789                     # Sizning Telegram ID
DATABASE_URL=postgresql+asyncpg://botuser:botpassword@postgres:5432/social_downloader
REDIS_URL=redis://redis:6379/0
```

### 4. Docker bilan ishga tushiring

```bash
docker compose up --build -d
```

Bot ishlayapti! Loglarni ko'rish:

```bash
docker compose logs -f bot
```

### 5. Ma'lumotlar bazasini tekshirish (ixtiyoriy)

```bash
docker compose exec postgres psql -U botuser -d social_downloader
\dt   # barcha tablelarni ko'rsatadi
\q    # chiqish
```

---

## 🚂 Railway Deploy

### 1-qadam: Railway loyiha yarating

1. [railway.app](https://railway.app) ga kiring
2. **New Project** → **Deploy from GitHub repo**
3. Reponi tanlang

### 2-qadam: PostgreSQL qo'shing

Railway dashboard da:
1. **+ New** → **Database** → **PostgreSQL**
2. PostgreSQL yaratilgach, **Variables** bo'limidan `DATABASE_URL` ni nusxalang

### 3-qadam: Redis qo'shing

1. **+ New** → **Database** → **Redis**
2. **Variables** dan `REDIS_URL` ni nusxalang

### 4-qadam: Environment Variables sozlang

Bot service → **Variables** bo'limiga o'ting va quyidagilarni qo'shing:

| Variable | Value |
|----------|-------|
| `BOT_TOKEN` | BotFather dan olgan token |
| `ADMIN_IDS` | `123456789` (sizning ID) |
| `DATABASE_URL` | PostgreSQL dan nusxalangan |
| `REDIS_URL` | Redis dan nusxalangan |
| `MAX_VIDEO_SIZE_MB` | `50` |
| `FREE_DAILY_LIMIT` | `5` |
| `REQUIRED_CHANNEL` | `@your_channel` (ixtiyoriy) |

### 5-qadam: Deploy!

Railway avtomatik build qiladi. Loglarni **Deployments** bo'limida ko'ring.

---

## 📁 Loyiha strukturasi

```
social_downloader_bot/
├── main.py                  # Entry point
├── config.py                # Barcha sozlamalar
├── requirements.txt
├── Dockerfile
├── docker-compose.yml
├── railway.toml
│
├── handlers/
│   ├── start.py             # /start, profile, help
│   ├── download.py          # Asosiy yuklab berish handler
│   └── admin.py             # Admin panel
│
├── services/
│   ├── downloader.py        # yt-dlp engine
│   ├── redis_service.py     # Cache, rate limit, lock
│   └── subscription.py     # Kanal obuna tekshiruvi
│
├── database/
│   ├── models.py            # SQLAlchemy ORM models
│   ├── connection.py        # DB ulanish va session
│   └── repository.py       # Barcha DB so'rovlar
│
├── middlewares/
│   └── middlewares.py      # AntiFlood, DbSession
│
├── utils/
│   ├── keyboards.py         # Inline keyboard builders
│   ├── helpers.py           # Format, extract URL, etc.
│   └── logger.py            # Logging konfiguratsiya
│
└── alembic/                 # DB migratsiyalar
    └── env.py
```

---

## ⚡ Arxitektura — qanday ishlaydi

```
User sends link
      │
      ▼
AntiFlood middleware (Redis, 2s window)
      │
      ▼
detect_platform() → TikTok/Instagram/YouTube/Facebook
      │
      ▼
Channel subscription check (if configured)
      │
      ▼
Daily limit check (Redis counter, resets at midnight)
      │
      ▼
mark_user_downloading() → prevent concurrent downloads
      │
      ▼
get_cached_download() → cache HIT? → send instantly
      │ MISS
      ▼
extract_video_info() via yt-dlp (thread executor)
      │
      ├─→ direct URL available? → URLInputFile (no disk!)
      │
      └─→ no direct URL → download to /tmp → FSInputFile → delete
      │
      ▼
set_cached_download() → cache for 3 hours
      │
      ▼
increment_user_downloads() → Redis counter
      │
      ▼
update DB record (status=success)
      │
      ▼
clear_user_downloading() → release lock
```

---

## 🔧 Sozlamalar

### VIP berish (Admin panel orqali)

```
/admin → 👑 VIP berish → User ID yozing
```

### Majburiy kanal obunasi

`.env` da:
```env
REQUIRED_CHANNEL=@your_channel
REQUIRED_CHANNEL_ID=-1001234567890
```

Channel ID ni olish: `@userinfobot` ga kanalingizni forward qiling.

### Proxy (Anti-ban uchun)

```env
PROXY_URL=socks5://user:pass@host:port
```

---

## 🛡 Xavfsizlik xususiyatlari

- **AntiFlood**: har 2 sekundda 1 ta xabar
- **Concurrent lock**: 1 user bir vaqtda 1 ta yuklab ola oladi
- **Daily limit**: bepul userlarga kuniga 5 ta
- **File cleanup**: temp fayllar darhol o'chiriladi
- **Error handling**: bot hech qachon crash bo'lmaydi

---

## 📊 Admin buyruqlari

| Buyruq | Tavsif |
|--------|--------|
| `/admin` | Admin panelni ochish |
| Statistika | Jami va bugungi foydalanuvchilar/yuklamalar |
| Broadcast | Hamma userlarga xabar yuborish |
| VIP berish | Userga VIP status berish |
| Ban | Userni bloklash |

---

## 🐛 Muammolarni hal qilish

**Bot javob bermayapti:**
```bash
docker compose logs bot | tail -50
```

**DB ulanish xatosi:**
```bash
docker compose exec bot python -c "from database.connection import init_db; import asyncio; asyncio.run(init_db())"
```

**Redis xatosi:**
```bash
docker compose exec redis redis-cli ping
# PONG bo'lishi kerak
```

---

## 📝 Litsenziya

MIT — o'zgartiring, tarqating, foydalaning.
