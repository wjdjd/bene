"""
database/connection.py — Async PostgreSQL engine and session factory.
Uses SQLAlchemy 2.x with asyncpg driver.
"""

from sqlalchemy.ext.asyncio import (
    AsyncSession, create_async_engine, async_sessionmaker
)
from sqlalchemy.pool import NullPool
from contextlib import asynccontextmanager
from config import settings
from database.models import Base
import logging

logger = logging.getLogger(__name__)

# Create async engine
engine = create_async_engine(
    settings.DATABASE_URL,
    echo=settings.DEBUG,
    pool_pre_ping=True,
    pool_size=10,
    max_overflow=20,
    # NullPool is recommended for serverless/Railway deployments
    # poolclass=NullPool,  # Uncomment for serverless
)

# Session factory
AsyncSessionLocal = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autocommit=False,
    autoflush=False,
)


async def init_db() -> None:
    """Create all tables on startup."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    logger.info("✅ Database tables initialized")


async def close_db() -> None:
    """Close engine on shutdown."""
    await engine.dispose()
    logger.info("🔌 Database connection closed")


@asynccontextmanager
async def get_session() -> AsyncSession:
    """Async context manager for database sessions."""
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()
