import os

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import declarative_base

# Use SQLite as the bootstrap fallback so local imports and first Render deploys
# can start without a separately provisioned database URL.
DEFAULT_DATABASE_URL = "sqlite+aiosqlite:///./otdzen.db"

Base = declarative_base()

_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None


def normalize_database_url(raw_url: str) -> str:
    if raw_url.startswith("postgresql+asyncpg://") or raw_url.startswith("sqlite+aiosqlite://"):
        return raw_url

    if raw_url.startswith("postgres://"):
        return raw_url.replace("postgres://", "postgresql+asyncpg://", 1)

    if raw_url.startswith("postgresql://"):
        return raw_url.replace("postgresql://", "postgresql+asyncpg://", 1)

    if raw_url.startswith("sqlite:///"):
        return raw_url.replace("sqlite:///", "sqlite+aiosqlite:///", 1)

    return raw_url


def get_database_url() -> str:
    return normalize_database_url(os.getenv("DATABASE_URL", DEFAULT_DATABASE_URL))


# Compatibility for existing Alembic/runtime imports that expect a module-level URL.
DATABASE_URL = get_database_url()


def get_engine() -> AsyncEngine:
    global _engine, _session_factory

    if _engine is None:
        _engine = create_async_engine(get_database_url(), echo=False)
        _session_factory = async_sessionmaker(
            bind=_engine,
            class_=AsyncSession,
            expire_on_commit=False,
        )

    return _engine


def AsyncSessionLocal() -> AsyncSession:
    global _session_factory

    if _session_factory is None:
        get_engine()

    assert _session_factory is not None
    return _session_factory()


async def get_db():
    async with AsyncSessionLocal() as session:
        yield session
