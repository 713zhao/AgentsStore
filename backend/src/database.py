"""
Database configuration and connection management.

storage_backend options (set via STORAGE_BACKEND env var or config):
  "json"       — no DB, all data in JSON files under backend/data/  (default)
  "sqlite"     — SQLite file at SQLITE_PATH (zero-config, great for local dev)
  "postgresql" — PostgreSQL at DATABASE_URL (production)
"""
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.orm import sessionmaker, declarative_base
from sqlalchemy import text
from .config import settings

# Base class for ORM models
Base = declarative_base()

# Resolved async database URL (computed once at import time)
def _resolve_db_url() -> str:
    backend = settings.storage_backend.lower()
    if backend == "sqlite":
        import os
        path = settings.sqlite_path
        # Ensure data directory exists
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        return f"sqlite+aiosqlite:///{path}"
    elif backend == "postgresql":
        url = settings.database_url
        if "://" in url and "+asyncpg" not in url:
            url = "postgresql+asyncpg://" + url.split("://", 1)[1]
        return url
    return ""   # json mode — no URL needed

DATABASE_URL = _resolve_db_url()

# Create async engine (deferred creation to avoid requiring drivers at import time)
engine = None
async_session = None


def init_db():
    """Initialize database engine (called during app startup)."""
    global engine, async_session

    if settings.storage_backend.lower() == "json":
        return  # JSON mode — no DB engine needed

    try:
        is_sqlite = settings.storage_backend.lower() == "sqlite"
        engine_kwargs = dict(echo=settings.debug)
        if is_sqlite:
            # SQLite does not support pool_size / max_overflow
            engine_kwargs["connect_args"] = {"check_same_thread": False}
        else:
            engine_kwargs["pool_size"] = 20
            engine_kwargs["max_overflow"] = 0

        engine = create_async_engine(DATABASE_URL, **engine_kwargs)
        async_session = sessionmaker(
            engine,
            class_=AsyncSession,
            expire_on_commit=False,
            autoflush=False,
        )
    except Exception as exc:
        if settings.debug:
            from .logging_config import logger
            logger.warning(f"Database connection failed: {exc}")
        else:
            raise RuntimeError(f"Failed to initialize database: {exc}")


async def create_tables():
    """Create all ORM tables (used for SQLite auto-migration on startup)."""
    if engine is None:
        return
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        if settings.storage_backend.lower() == "sqlite":
            columns = await conn.execute(text("PRAGMA table_info(agents)"))
            existing = {row[1] for row in columns.fetchall()}
            if "source_kind" not in existing:
                await conn.execute(text("ALTER TABLE agents ADD COLUMN source_kind VARCHAR(50)"))
            if "source_git_path" not in existing:
                await conn.execute(text("ALTER TABLE agents ADD COLUMN source_git_path VARCHAR(500)"))
            if "source_branch" not in existing:
                await conn.execute(text("ALTER TABLE agents ADD COLUMN source_branch VARCHAR(255)"))
            if "maturity_status" not in existing:
                await conn.execute(text("ALTER TABLE agents ADD COLUMN maturity_status VARCHAR(50) DEFAULT 'new'"))
            await conn.execute(text("CREATE INDEX IF NOT EXISTS idx_agents_source_kind ON agents(source_kind)"))
            await conn.execute(text("CREATE INDEX IF NOT EXISTS idx_agents_source_git_path ON agents(source_git_path)"))
            await conn.execute(text("CREATE INDEX IF NOT EXISTS idx_agents_source_branch ON agents(source_branch)"))
            await conn.execute(text("CREATE INDEX IF NOT EXISTS idx_agents_maturity_status ON agents(maturity_status)"))
            catalog_columns = await conn.execute(text("PRAGMA table_info(catalog_items)"))
            existing_catalog = {row[1] for row in catalog_columns.fetchall()}
            if "description" not in existing_catalog:
                await conn.execute(text("ALTER TABLE catalog_items ADD COLUMN description TEXT"))
            if "tags" not in existing_catalog:
                await conn.execute(text("ALTER TABLE catalog_items ADD COLUMN tags TEXT"))
            if "like_count" not in existing_catalog:
                await conn.execute(text("ALTER TABLE catalog_items ADD COLUMN like_count INTEGER DEFAULT 0"))
            if "comment_count" not in existing_catalog:
                await conn.execute(text("ALTER TABLE catalog_items ADD COLUMN comment_count INTEGER DEFAULT 0"))
            # Privacy: agent_usage_events must never retain personal/identifying data.
            # Older DBs may still have user_id/client_id columns from before this was
            # enforced — drop them (and their indexes) so no PII lingers on disk.
            usage_columns = await conn.execute(text("PRAGMA table_info(agent_usage_events)"))
            existing_usage = {row[1] for row in usage_columns.fetchall()}
            for pii_column in ("user_id", "client_id"):
                if pii_column in existing_usage:
                    await conn.execute(text(f"DROP INDEX IF EXISTS idx_agent_usage_{pii_column}"))
                    await conn.execute(text(f"DROP INDEX IF EXISTS ix_agent_usage_events_{pii_column}"))
                    try:
                        await conn.execute(text(f"ALTER TABLE agent_usage_events DROP COLUMN {pii_column}"))
                    except Exception as exc:
                        if settings.debug:
                            from .logging_config import logger
                            logger.warning(f"Could not drop legacy PII column agent_usage_events.{pii_column}: {exc}")


async def get_db():
    """FastAPI dependency — yields an AsyncSession or None (json mode)."""
    if async_session is None:
        if settings.storage_backend.lower() == "json":
            yield None
            return
        raise RuntimeError("Database not initialized. Call init_db() on startup.")
    async with async_session() as session:
        try:
            yield session
        finally:
            await session.close()

