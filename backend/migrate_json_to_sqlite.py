"""
One-shot migration: JSON files → SQLite

Run from the backend/ directory:
    python migrate_json_to_sqlite.py

What it does:
  1. Creates (or reuses) the SQLite database at ./data/agents.db
  2. Creates all tables (idempotent via CREATE IF NOT EXISTS)
  3. Imports users from data/mock_users.json
  4. Imports agents from data/mock_agents.json
  5. Imports likes  from data/mock_likes.json  (as UserAgentInteraction rows)
"""
import asyncio
import json
import os
import sys
import uuid
from datetime import datetime, timezone

# Make sure we can import from src/
sys.path.insert(0, os.path.dirname(__file__))

# Force sqlite backend before importing anything from the app
os.environ.setdefault("STORAGE_BACKEND", "sqlite")
os.environ.setdefault("SQLITE_PATH", "./data/agents.db")

from src.config import settings  # noqa: E402  (must come after env vars)

# Override at runtime in case .env file has different value
settings.storage_backend = "sqlite"
settings.sqlite_path = "./data/agents.db"

from src.database import init_db, create_tables, async_session as _session_factory  # noqa: E402
from src.models import User, Agent, UserAgentInteraction  # noqa: E402

DATA_DIR = os.path.join(os.path.dirname(__file__), "data")


def _load(filename: str, default):
    path = os.path.join(DATA_DIR, filename)
    if not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _parse_dt(value) -> datetime:
    if not value:
        return datetime.now(timezone.utc)
    if isinstance(value, datetime):
        return value
    try:
        return datetime.fromisoformat(value)
    except Exception:
        return datetime.now(timezone.utc)


async def migrate():
    print("=== JSON → SQLite Migration ===")
    print(f"Target: {settings.sqlite_path}\n")

    # 1. Initialize engine and create tables
    init_db()
    await create_tables()
    print("✓ Tables created / verified")

    raw_users = _load("mock_users.json", {})
    raw_agents = _load("mock_agents.json", {})
    raw_likes = _load("mock_likes.json", {})  # {agent_id: [user_id, ...]}

    from src.database import async_session as session_factory  # re-import post-init

    async with session_factory() as session:
        # ── 2. Users ──────────────────────────────────────────────────────────
        user_ids_inserted = 0
        user_ids_skipped = 0
        for uid, u in raw_users.items():
            from sqlalchemy import select
            existing = await session.execute(
                select(User).where(User.id == uuid.UUID(uid))
            )
            if existing.scalar_one_or_none() is not None:
                user_ids_skipped += 1
                continue
            user = User(
                id=uuid.UUID(uid),
                email=u.get("email", f"{uid}@unknown.local"),
                password_hash=u.get("password_hash", ""),
                username=u.get("username"),
                is_maintainer=u.get("is_maintainer", False),
                is_active=u.get("is_active", True),
                created_at=_parse_dt(u.get("created_at")),
                updated_at=_parse_dt(u.get("created_at")),
            )
            session.add(user)
            user_ids_inserted += 1
        await session.flush()
        print(f"✓ Users  — inserted: {user_ids_inserted}, skipped (already exist): {user_ids_skipped}")

        # ── 3. Agents ─────────────────────────────────────────────────────────
        agent_ids_inserted = 0
        agent_ids_skipped = 0
        for aid, a in raw_agents.items():
            from sqlalchemy import select as sel
            existing = await session.execute(
                sel(Agent).where(Agent.id == uuid.UUID(aid))
            )
            if existing.scalar_one_or_none() is not None:
                agent_ids_skipped += 1
                continue

            contributors = a.get("contributors", [])
            attached_files = a.get("attached_files", [])

            # Fix slug — replace / which SQLite may query differently
            slug = a.get("slug", a["name"].lower().replace(" ", "-"))

            agent = Agent(
                id=uuid.UUID(aid),
                name=a["name"],
                slug=slug,
                description=a.get("description", ""),
                manual=a.get("manual", ""),
                author_id=uuid.UUID(str(a["author_id"])),
                category=a.get("category"),
                repository_url=a.get("repository_url"),
                license=a.get("license", "MIT"),
                contributors=json.dumps(contributors),
                attached_files=json.dumps(attached_files),
                like_count=a.get("like_count", 0),
                comment_count=a.get("comment_count", 0),
                is_active=a.get("is_active", True),
                created_at=_parse_dt(a.get("created_at")),
                updated_at=_parse_dt(a.get("updated_at")),
            )
            session.add(agent)
            agent_ids_inserted += 1
        await session.flush()
        print(f"✓ Agents — inserted: {agent_ids_inserted}, skipped (already exist): {agent_ids_skipped}")

        # ── 4. Likes (UserAgentInteraction) ───────────────────────────────────
        likes_inserted = 0
        likes_skipped = 0
        for agent_id_str, user_id_list in raw_likes.items():
            for user_id_str in user_id_list:
                from sqlalchemy import select as sel2, and_
                try:
                    a_id = uuid.UUID(agent_id_str)
                    u_id = uuid.UUID(user_id_str)
                except ValueError:
                    continue
                existing = await session.execute(
                    sel2(UserAgentInteraction).where(
                        and_(
                            UserAgentInteraction.user_id == u_id,
                            UserAgentInteraction.agent_id == a_id,
                        )
                    )
                )
                if existing.scalar_one_or_none() is not None:
                    likes_skipped += 1
                    continue
                interaction = UserAgentInteraction(
                    id=uuid.uuid4(),
                    user_id=u_id,
                    agent_id=a_id,
                    is_favorite=True,
                )
                session.add(interaction)
                likes_inserted += 1
        await session.commit()
        print(f"✓ Likes  — inserted: {likes_inserted}, skipped (already exist): {likes_skipped}")

    print("\n=== Migration complete ✓ ===")
    print(f"SQLite database: {os.path.abspath(settings.sqlite_path)}")


if __name__ == "__main__":
    asyncio.run(migrate())
