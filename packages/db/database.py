import os

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import declarative_base

# Use SQLite as the bootstrap fallback so local imports and first Render deploys
# can start without a separately provisioned database URL.
DEFAULT_DATABASE_URL = "sqlite+aiosqlite:///./otdzen.db"

Base = declarative_base()

_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None


def get_database_url() -> str:
    return os.getenv("DATABASE_URL", DEFAULT_DATABASE_URL)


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
