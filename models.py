"""
database/models.py — SQLAlchemy ORM models
Users, downloads, and statistics tables.
"""

from datetime import datetime
from sqlalchemy import (
    Column, Integer, BigInteger, String, Boolean,
    DateTime, Text, ForeignKey, Index
)
from sqlalchemy.orm import DeclarativeBase, relationship
from sqlalchemy.sql import func


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, autoincrement=True)
    telegram_id = Column(BigInteger, unique=True, nullable=False, index=True)
    username = Column(String(64), nullable=True)
    full_name = Column(String(256), nullable=False)
    language_code = Column(String(8), default="uz")
    is_vip = Column(Boolean, default=False)
    is_banned = Column(Boolean, default=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    last_active = Column(DateTime(timezone=True), onupdate=func.now())

    downloads = relationship("Download", back_populates="user")

    def __repr__(self):
        return f"<User {self.telegram_id} ({self.full_name})>"


class Download(Base):
    __tablename__ = "downloads"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    platform = Column(String(32), nullable=False)   # tiktok, instagram, youtube, facebook
    url = Column(Text, nullable=False)
    title = Column(String(512), nullable=True)
    file_size_bytes = Column(BigInteger, nullable=True)
    status = Column(String(16), default="pending")  # pending, success, failed
    error_message = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    user = relationship("User", back_populates="downloads")

    __table_args__ = (
        Index("ix_downloads_user_date", "user_id", "created_at"),
    )

    def __repr__(self):
        return f"<Download {self.platform} by user_id={self.user_id}>"


class BroadcastMessage(Base):
    __tablename__ = "broadcast_messages"

    id = Column(Integer, primary_key=True, autoincrement=True)
    admin_id = Column(BigInteger, nullable=False)
    text = Column(Text, nullable=False)
    sent_count = Column(Integer, default=0)
    failed_count = Column(Integer, default=0)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
