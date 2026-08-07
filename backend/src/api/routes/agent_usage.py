"""
Agent usage stats — records how long/how many credits a custom chat agent
(e.g. "Router", "GTest") was used for, reported by the AAP VS Code extension
at the end of each chat session:

  POST /api/agent-usage             - record one usage session
  GET  /api/agent-usage/summary     - public per-agent totals (everyone, summed); optional
                                       ?period=daily|monthly|yearly scopes to today/this
                                       month/this year (UTC), omitted = all-time
  GET  /api/agent-usage/me          - the calling (authenticated) user's own per-agent totals;
                                       also accepts ?period=daily|monthly|yearly
  POST /api/agent-usage/link-token  - mint a long-lived token to paste into AAP, so future
                                       usage reports get attributed to the calling account
"""
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select, func, cast, String
from sqlalchemy.ext.asyncio import AsyncSession

from ...database import get_db
from ...models import AgentUsageEvent, CatalogItem
from ...security.jwt_handler import create_access_token, decode_access_token

router = APIRouter()


def _optional_user_id(request: Request) -> Optional[uuid.UUID]:
    """Best-effort JWT decode — usage is recorded whether or not the AAP install has an AgentStore account linked, so a missing/invalid token is not an error here (unlike the other routes' `_require_user_id`)."""
    auth = request.headers.get("Authorization", "")
    if not auth.startswith("Bearer "):
        return None
    try:
        payload = decode_access_token(auth.split(" ", 1)[1])
        sub = payload.get("sub")
        return uuid.UUID(sub) if sub else None
    except Exception:
        return None


def _require_user_id(request: Request) -> uuid.UUID:
    user_id = _optional_user_id(request)
    if user_id is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user_id


def _period_since(period: Optional[str]) -> Optional[datetime]:
    """Maps a 'daily'/'monthly'/'yearly' report period to its UTC start-of-window
    cutoff (start of today/this month/this year). None (or any other value,
    e.g. 'all') means no cutoff — the existing all-time behavior."""
    if not period:
        return None
    now = datetime.now(timezone.utc)
    if period == "daily":
        return now.replace(hour=0, minute=0, second=0, microsecond=0)
    if period == "monthly":
        return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    if period == "yearly":
        return now.replace(month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
    return None


def _date_range_bounds(start: Optional[str], end: Optional[str]) -> tuple[Optional[datetime], Optional[datetime]]:
    """Parses inclusive `start`/`end` calendar dates (YYYY-MM-DD, UTC) into a
    half-open [since, until) datetime window. `end` is inclusive of the whole day,
    so `until` is the start of the day *after* `end`. Either bound may be omitted.
    Raises ValueError on a malformed date string."""
    since = until = None
    if start:
        since = datetime.strptime(start, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    if end:
        end_day = datetime.strptime(end, "%Y-%m-%d").replace(tzinfo=timezone.utc)
        until = end_day + timedelta(days=1)
    return since, until


class RecordAgentUsageRequest(BaseModel):
    agent_name: str = Field(..., min_length=1, max_length=255)
    duration_seconds: int = Field(..., ge=0)
    credits: float = Field(0, ge=0)
    credit_source: str = Field("estimated", pattern="^(estimated|copilot_premium)$")
    client_id: Optional[str] = Field(None, max_length=128)


class AgentUsageTotals(BaseModel):
    agent_name: str
    total_seconds: int
    total_credits: float
    session_count: int
    user_count: int


class ClientUsageTotals(BaseModel):
    client_id: Optional[str]
    total_seconds: int
    total_credits: float
    session_count: int
    agent_count: int


@router.post("/", status_code=status.HTTP_201_CREATED)
async def record_agent_usage(
    body: RecordAgentUsageRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """Records one usage session for an agent. Never requires authentication — an Authorization header is honored (attributing the session to that user) if present, but its absence just means the session is counted anonymously in the public totals."""
    if db is None:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Statistics storage is not available (json storage_backend has no DB).")
    user_id = _optional_user_id(request)
    event = AgentUsageEvent(
        user_id=user_id,
        agent_name=body.agent_name.strip(),
        duration_seconds=body.duration_seconds,
        credits=body.credits,
        credit_source=body.credit_source,
        client_id=(body.client_id or "").strip() or None,
    )
    db.add(event)
    await db.commit()
    return {"recorded": True}


async def _aggregate(
    db: AsyncSession,
    user_id: Optional[uuid.UUID],
    since: Optional[datetime] = None,
    until: Optional[datetime] = None,
) -> list[AgentUsageTotals]:
    query = select(
        AgentUsageEvent.agent_name,
        func.sum(AgentUsageEvent.duration_seconds).label("total_seconds"),
        func.sum(AgentUsageEvent.credits).label("total_credits"),
        func.count(AgentUsageEvent.id).label("session_count"),
        # Distinct "users" without requiring login: prefer the linked account (user_id) when
        # present, otherwise fall back to the anonymous per-install client_id (VS Code
        # machineId) so unlinked AAP installs still count as a distinct user. Cast user_id
        # (UUID) to text so COALESCE's two branches share a type on Postgres; SQLite is
        # untyped and unaffected. Only events with neither field (very old/legacy rows) are
        # excluded, matching COUNT(DISTINCT ...)'s NULL-ignoring behavior.
        func.count(func.distinct(func.coalesce(cast(AgentUsageEvent.user_id, String), AgentUsageEvent.client_id))).label("user_count"),
    ).group_by(AgentUsageEvent.agent_name)
    if user_id is not None:
        query = query.where(AgentUsageEvent.user_id == user_id)
    if since is not None:
        query = query.where(AgentUsageEvent.created_at >= since)
    if until is not None:
        query = query.where(AgentUsageEvent.created_at < until)
    result = await db.execute(query.order_by(func.sum(AgentUsageEvent.duration_seconds).desc()))
    return [
        AgentUsageTotals(
            agent_name=row.agent_name,
            total_seconds=int(row.total_seconds or 0),
            total_credits=float(row.total_credits or 0),
            session_count=int(row.session_count or 0),
            user_count=int(row.user_count or 0),
        )
        for row in result.all()
    ]


async def _known_agent_names(db: AsyncSession) -> list[str]:
    """Every agent currently published in the store's catalog (the same set shown on the
    Discover > Agents tab) — used so a published agent nobody has used yet still shows up
    in the usage table as a 0 row instead of just being absent."""
    result = await db.execute(
        select(CatalogItem.name).where(CatalogItem.kind == "agents", CatalogItem.is_active == True)  # noqa: E712
    )
    return [row[0] for row in result.all()]


async def _aggregate_by_client(
    db: AsyncSession,
    since: Optional[datetime] = None,
    until: Optional[datetime] = None,
) -> list[ClientUsageTotals]:
    """Per-install totals grouped by the anonymous client_id (VS Code machineId) — the
    'usage by user' view that needs no sign-in. Events with no client_id (older/anonymous
    reports) collapse into a single None bucket the frontend labels as unknown."""
    query = select(
        AgentUsageEvent.client_id,
        func.sum(AgentUsageEvent.duration_seconds).label("total_seconds"),
        func.sum(AgentUsageEvent.credits).label("total_credits"),
        func.count(AgentUsageEvent.id).label("session_count"),
        func.count(func.distinct(AgentUsageEvent.agent_name)).label("agent_count"),
    ).group_by(AgentUsageEvent.client_id)
    if since is not None:
        query = query.where(AgentUsageEvent.created_at >= since)
    if until is not None:
        query = query.where(AgentUsageEvent.created_at < until)
    result = await db.execute(query.order_by(func.sum(AgentUsageEvent.duration_seconds).desc()))
    return [
        ClientUsageTotals(
            client_id=row.client_id,
            total_seconds=int(row.total_seconds or 0),
            total_credits=float(row.total_credits or 0),
            session_count=int(row.session_count or 0),
            agent_count=int(row.agent_count or 0),
        )
        for row in result.all()
    ]


@router.get("/summary")
async def get_agent_usage_summary(
    db: AsyncSession = Depends(get_db),
    period: Optional[str] = Query(None, pattern="^(daily|monthly|yearly)$"),
    start: Optional[str] = Query(None, description="Inclusive start date YYYY-MM-DD (UTC); overrides period"),
    end: Optional[str] = Query(None, description="Inclusive end date YYYY-MM-DD (UTC); overrides period"),
):
    """Public: per-agent totals summed across every user (anonymous + linked accounts alike).
    A `start`/`end` date range (YYYY-MM-DD, inclusive) takes precedence when given; otherwise
    optional `period=daily|monthly|yearly` scopes the totals to today/this month/this year
    (UTC); with neither it means all-time. Published agents with no usage yet still appear as
    a 0 row (see `_known_agent_names`)."""
    if db is None:
        return {"agents": [], "total_seconds": 0, "total_credits": 0, "total_sessions": 0, "period": period, "start": start, "end": end}
    if start or end:
        try:
            since, until = _date_range_bounds(start, end)
        except ValueError:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="start/end must be YYYY-MM-DD dates")
    else:
        since, until = _period_since(period), None
    agents = await _aggregate(db, user_id=None, since=since, until=until)
    seen = {a.agent_name for a in agents}
    for name in await _known_agent_names(db):
        if name not in seen:
            agents.append(AgentUsageTotals(agent_name=name, total_seconds=0, total_credits=0, session_count=0, user_count=0))
            seen.add(name)
    return {
        "agents": [a.model_dump() for a in agents],
        "total_seconds": sum(a.total_seconds for a in agents),
        "total_credits": sum(a.total_credits for a in agents),
        "total_sessions": sum(a.session_count for a in agents),
        "period": period,
        "start": start,
        "end": end,
    }


@router.get("/by-user")
async def get_agent_usage_by_user(
    db: AsyncSession = Depends(get_db),
    period: Optional[str] = Query(None, pattern="^(daily|monthly|yearly)$"),
    start: Optional[str] = Query(None, description="Inclusive start date YYYY-MM-DD (UTC); overrides period"),
    end: Optional[str] = Query(None, description="Inclusive end date YYYY-MM-DD (UTC); overrides period"),
):
    """Public: per-install totals grouped by the anonymous client_id sent by each AAP
    install (VS Code machineId) — so usage is attributed per user/machine WITHOUT anyone
    signing in or linking an account. Same period/date-range filters as /summary."""
    if db is None:
        return {"clients": [], "period": period, "start": start, "end": end}
    if start or end:
        try:
            since, until = _date_range_bounds(start, end)
        except ValueError:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="start/end must be YYYY-MM-DD dates")
    else:
        since, until = _period_since(period), None
    clients = await _aggregate_by_client(db, since=since, until=until)
    return {"clients": [c.model_dump() for c in clients], "period": period, "start": start, "end": end}


@router.get("/me")
async def get_my_agent_usage(
    request: Request,
    db: AsyncSession = Depends(get_db),
    period: Optional[str] = Query(None, pattern="^(daily|monthly|yearly)$"),
    start: Optional[str] = Query(None, description="Inclusive start date YYYY-MM-DD (UTC); overrides period"),
    end: Optional[str] = Query(None, description="Inclusive end date YYYY-MM-DD (UTC); overrides period"),
):
    """Requires authentication. Returns only the calling user's own per-agent usage — never shown to other users."""
    user_id = _require_user_id(request)
    if db is None:
        return {"agents": [], "period": period, "start": start, "end": end}
    if start or end:
        try:
            since, until = _date_range_bounds(start, end)
        except ValueError:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="start/end must be YYYY-MM-DD dates")
    else:
        since, until = _period_since(period), None
    agents = await _aggregate(db, user_id=user_id, since=since, until=until)
    return {"agents": [a.model_dump() for a in agents], "period": period, "start": start, "end": end}


class LinkTokenResponse(BaseModel):
    token: str
    expires_at: str


@router.post("/link-token", response_model=LinkTokenResponse)
async def create_agent_usage_link_token(request: Request):
    """Requires authentication (short-lived website login session). Mints a long-lived
    (1 year) token the user pastes into their AAP VS Code extension (`AAP: Link
    AgentStore Account` command) — future `POST /api/agent-usage` reports from that
    install then attribute the session to this account instead of counting anonymously."""
    user_id = _require_user_id(request)
    token, expires_at = create_access_token(user_id, expires_delta=timedelta(days=365))
    return LinkTokenResponse(token=token, expires_at=expires_at.isoformat())
