"""
Database configuration and connection management
"""
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.orm import sessionmaker, declarative_base
from .config import settings

# Database URL for async SQLAlchemy (asyncpg driver)
_url = settings.database_url
if "://" in _url and not "+asyncpg" in _url:
    # Normalize any postgresql:// or postgresql+psycopg:// to postgresql+asyncpg://
    _proto = _url.split("://", 1)
    DATABASE_URL = "postgresql+asyncpg://" + _proto[1]
else:
    DATABASE_URL = _url

# Base class for ORM models
Base = declarative_base()

# Create async engine (deferred creation to avoid requiring libpq at import time)
engine = None
async_session = None


def init_db():
    """Initialize database connection (call during app startup)"""
    global engine, async_session
    try:
        engine = create_async_engine(
            DATABASE_URL,
            echo=settings.debug,
            pool_size=20,
            max_overflow=0,
        )
        async_session = sessionmaker(
            engine, 
            class_=AsyncSession, 
            expire_on_commit=False,
            autoflush=False,
        )
    except Exception as e:
        if settings.debug:
            # In development mode, log the error but continue
            from .logging_config import logger
            logger.warning(f"Database connection failed (development mode): {e}")
        else:
            raise RuntimeError(f"Failed to initialize database: {e}")


async def get_db():
    """Dependency for FastAPI to get database session"""
    if async_session is None:
        if settings.debug:
            # Dev mode: no DB — route handlers must check for None and use mock services
            yield None
            return
        raise RuntimeError("Database not initialized. Call init_db() on startup.")
    async with async_session() as session:
        try:
            yield session
        finally:
            await session.close()
