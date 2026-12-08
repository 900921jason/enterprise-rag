"""Async engine for the API, sync engine for Celery workers."""

from collections.abc import AsyncIterator

from sqlalchemy import create_engine
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings

engine = create_async_engine(get_settings().database_url, pool_pre_ping=True, pool_size=10, max_overflow=20)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False)

_sync_engine = None
_SyncSession = None


def sync_session():
    """Session factory for Celery tasks (created lazily, once per process)."""
    global _sync_engine, _SyncSession
    if _SyncSession is None:
        _sync_engine = create_engine(get_settings().sync_database_url, pool_pre_ping=True, pool_size=5)
        _SyncSession = sessionmaker(_sync_engine, expire_on_commit=False)
    return _SyncSession()


async def get_db() -> AsyncIterator[AsyncSession]:
    async with SessionLocal() as session:
        yield session
