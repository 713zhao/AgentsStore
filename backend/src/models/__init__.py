"""
SQLAlchemy ORM Models for VS Code Agent Manager
"""
import uuid
from datetime import datetime, timezone
from sqlalchemy import (
    Column, String, Boolean, Integer, Text, DateTime,
    ForeignKey, UniqueConstraint, Uuid, Float, Date
)
from sqlalchemy.orm import relationship
from ..database import Base


def utcnow():
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id = Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email = Column(String(255), unique=True, nullable=False, index=True)
    password_hash = Column(String(255), nullable=False)
    username = Column(String(100))
    is_maintainer = Column(Boolean, default=False)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    last_login = Column(DateTime(timezone=True), nullable=True)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    # Relationships
    agents = relationship("Agent", back_populates="author", cascade="all, delete-orphan")
    sessions = relationship("Session", back_populates="user", cascade="all, delete-orphan")
    interactions = relationship("UserAgentInteraction", back_populates="user", cascade="all, delete-orphan")
    installations = relationship("InstallationHistory", back_populates="user", cascade="all, delete-orphan")
    comments = relationship("AgentComment", back_populates="author", cascade="all, delete-orphan")
    reset_tokens = relationship("PasswordResetToken", back_populates="user", cascade="all, delete-orphan")

    def __repr__(self):
        return f"<User {self.email}>"


class Agent(Base):
    __tablename__ = "agents"

    id = Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String(255), nullable=False)
    slug = Column(String(255), unique=True, nullable=False, index=True)
    description = Column(Text, nullable=True)
    manual = Column(Text, nullable=True)
    author_id = Column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    category = Column(String(100), index=True)
    repository_url = Column(String(500))
    license = Column(String(100), default="MIT")
    contributors = Column(Text, nullable=True)  # JSON array stored as text
    attached_files = Column(Text, nullable=True)  # JSON array stored as text
    source_kind = Column(String(50), nullable=True, index=True)
    source_git_path = Column(String(500), nullable=True, index=True)
    source_branch = Column(String(255), nullable=True, index=True)
    maturity_status = Column(String(50), nullable=True, default="new", index=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    is_active = Column(Boolean, default=True)
    like_count = Column(Integer, default=0)
    comment_count = Column(Integer, default=0)

    # Relationships
    author = relationship("User", back_populates="agents")
    versions = relationship("AgentVersion", back_populates="agent", cascade="all, delete-orphan")
    interactions = relationship("UserAgentInteraction", back_populates="agent", cascade="all, delete-orphan")
    installations = relationship("InstallationHistory", back_populates="agent", cascade="all, delete-orphan")
    comments = relationship("AgentComment", back_populates="agent", cascade="all, delete-orphan")

    def __repr__(self):
        return f"<Agent {self.name}>"


class CatalogItem(Base):
    __tablename__ = "catalog_items"

    id = Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    kind = Column(String(50), nullable=False, index=True)
    name = Column(String(255), nullable=False)
    slug = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)
    tags = Column(Text, nullable=True)  # JSON array stored as text
    git_path = Column(String(500), nullable=False, index=True)
    branch = Column(String(255), default="main")
    author_name = Column(String(255), nullable=True)
    author_email = Column(String(255), nullable=True)
    last_commit_sha = Column(String(80), nullable=True)
    last_commit_at = Column(DateTime(timezone=True), nullable=True)
    metadata_json = Column(Text, nullable=True)
    like_count = Column(Integer, default=0)
    comment_count = Column(Integer, default=0)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    __table_args__ = (UniqueConstraint("kind", "git_path", name="uq_catalog_item_kind_path"),)

    def __repr__(self):
        return f"<CatalogItem {self.kind}:{self.name}>"


class CatalogItemLike(Base):
    __tablename__ = "catalog_item_likes"

    id = Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    catalog_item_id = Column(Uuid(as_uuid=True), ForeignKey("catalog_items.id", ondelete="CASCADE"), nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)

    __table_args__ = (UniqueConstraint("user_id", "catalog_item_id", name="uq_catalog_item_like"),)


class CatalogItemComment(Base):
    __tablename__ = "catalog_item_comments"

    id = Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    catalog_item_id = Column(Uuid(as_uuid=True), ForeignKey("catalog_items.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    content = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class AgentVersion(Base):
    __tablename__ = "agent_versions"

    id = Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    agent_id = Column(Uuid(as_uuid=True), ForeignKey("agents.id", ondelete="CASCADE"), nullable=False, index=True)
    version_number = Column(String(20), nullable=False)
    agent_file_path = Column(String(500))
    skills_file_path = Column(String(500))
    tools_file_path = Column(String(500))
    description = Column(Text)
    manual = Column(Text)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    is_active = Column(Boolean, default=True)

    # Constraints
    __table_args__ = (UniqueConstraint("agent_id", "version_number", name="uq_agent_version"),)

    # Relationships
    agent = relationship("Agent", back_populates="versions")

    def __repr__(self):
        return f"<AgentVersion {self.agent_id}:{self.version_number}>"


class UserAgentInteraction(Base):
    __tablename__ = "user_agent_interactions"

    id = Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    agent_id = Column(Uuid(as_uuid=True), ForeignKey("agents.id", ondelete="CASCADE"), nullable=False, index=True)
    is_favorite = Column(Boolean, default=False)
    installation_scope = Column(String(50))
    installed_at = Column(DateTime(timezone=True), nullable=True)

    # Constraints
    __table_args__ = (UniqueConstraint("user_id", "agent_id", name="uq_user_agent"),)

    # Relationships
    user = relationship("User", back_populates="interactions")
    agent = relationship("Agent", back_populates="interactions")


class InstallationHistory(Base):
    __tablename__ = "installation_history"

    id = Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    agent_id = Column(Uuid(as_uuid=True), ForeignKey("agents.id", ondelete="CASCADE"), nullable=False, index=True)
    version_number = Column(String(20))
    scope = Column(String(50))
    status = Column(String(50), default="pending", index=True)
    error_message = Column(Text)
    installed_at = Column(DateTime(timezone=True), default=utcnow)

    # Relationships
    user = relationship("User", back_populates="installations")
    agent = relationship("Agent", back_populates="installations")


class AgentComment(Base):
    __tablename__ = "agent_comments"

    id = Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    agent_id = Column(Uuid(as_uuid=True), ForeignKey("agents.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    content = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)

    # Relationships
    agent = relationship("Agent", back_populates="comments")
    author = relationship("User", back_populates="comments")

    def __repr__(self):
        return f"<AgentComment {self.id} agent={self.agent_id}>"


class Session(Base):
    __tablename__ = "sessions"

    id = Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    token = Column(String(500), unique=True, nullable=False, index=True)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    is_revoked = Column(Boolean, default=False)

    # Relationships
    user = relationship("User", back_populates="sessions")

    def __repr__(self):
        return f"<Session {self.id} user={self.user_id}>"


class PasswordResetToken(Base):
    __tablename__ = "password_reset_tokens"

    id = Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    token = Column(String(128), unique=True, nullable=False, index=True)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    used_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)

    # Relationships
    user = relationship("User", back_populates="reset_tokens")

    def __repr__(self):
        return f"<PasswordResetToken user={self.user_id}>"


class AgentUsageEvent(Base):
    """
    One reported usage session for a custom chat agent (e.g. "Router", "GTest"),
    sent by the AAP VS Code extension.

    PRIVACY: this table intentionally stores NO personal/identifying information —
    no user id, no per-install/client id, no IP address. Only aggregate, anonymous
    usage facts are persisted. Any such fields present in an incoming report are
    accepted (for backward compatibility with older AAP installs) but discarded
    before the row is written — see `record_agent_usage()` in
    `api/routes/agent_usage.py`.
    """
    __tablename__ = "agent_usage_events"

    id = Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    agent_name = Column(String(255), nullable=False, index=True)
    duration_seconds = Column(Integer, nullable=False, default=0)
    credits = Column(Float, nullable=False, default=0)
    credit_source = Column(String(20), nullable=False, default="estimated")  # "estimated" | "copilot_premium"
    created_at = Column(DateTime(timezone=True), default=utcnow, index=True)

    def __repr__(self):
        return f"<AgentUsageEvent {self.agent_name}>"


class AgentInstallEvent(Base):
    """
    One anonymous "new install" ping from the AAP VS Code extension, sent at most
    once per install ever (the extension enforces "only once" itself, via a local
    flag in its own globalState — never a server-issued or persistent client id).

    PRIVACY: stores nothing but a timestamp. There is no field here that could link
    a row back to a specific install/device/user. COUNT(*) on this table is the
    "unique installs" metric — see `record_install_ping()` in
    `api/routes/agent_usage.py`.
    """
    __tablename__ = "agent_install_events"

    id = Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    created_at = Column(DateTime(timezone=True), default=utcnow, index=True)

    def __repr__(self):
        return f"<AgentInstallEvent {self.created_at}>"


class DailyActiveUser(Base):
    """
    Anonymous daily-active-usage heartbeat. The AAP extension generates a random id
    once per calendar day (opt-out via its `aap.telemetry.dailyActiveEnabled`
    setting, default on) and never reuses that id across days, so the id itself
    cannot correlate one day's activity with another, let alone with a person.

    PRIVACY: the server additionally HMACs the id with a server-side secret before
    ever storing it (see `_hash_daily_id()` in `api/routes/agent_usage.py`), so the
    raw client id is never persisted even transiently. `(day, id_hash)` is the
    primary key, so re-sending the same id on the same day is a no-op — grouping by
    `day` and counting rows is the public "daily active" metric.
    """
    __tablename__ = "daily_active_users"

    day = Column(Date, primary_key=True)
    id_hash = Column(String(64), primary_key=True)

    def __repr__(self):
        return f"<DailyActiveUser day={self.day}>"
