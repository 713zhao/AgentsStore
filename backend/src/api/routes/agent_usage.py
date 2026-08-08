"""
Agent usage stats — records how long/how many credits a custom chat agent
(e.g. "Router", "GTest") was used for, reported by the AAP VS Code extension
at the end of each chat session:

  POST /api/agent-usage             - record one usage session
  GET  /api/agent-usage/summary     - public per-agent totals (everyone, summed); optional
                                       ?period=daily|monthly|yearly scopes to today/this
                                       month/this year (UTC), omitted = all-time
  GET  /api/agent-usage/timeseries  - public usage-over-time curve
  POST /api/agent-usage/install-ping   - anonymous "new install" ping, sent at most once
                                          per AAP install ever (see `record_install_ping()`)
  POST /api/agent-usage/daily-active   - anonymous daily-active heartbeat, sent at most
                                          once per calendar day per install (see
                                          `record_daily_active()`)
  GET  /api/agent-usage/daily-active   - public daily-active counts + total install count

PRIVACY: no personal or identifying information is ever persisted here — no user
account id, no per-install/client id, no IP address. Only anonymous, aggregate
usage facts (agent name, duration, credits) are stored. If an older AAP install
still sends a user/client identifier, it is accepted (so the request doesn't
fail) but discarded before writing the row — see `record_agent_usage()`. The
install-ping and daily-active pings are similarly anonymous by construction: the
former carries no payload at all, and the latter's id is a client-rotated,
day-scoped random value that the server additionally HMACs before storage (see
`_hash_daily_id()`) so even that id is never persisted in its original form.

DEBUG-ONLY diagnostics: when `settings.debug` is true, each incoming report is
additionally appended to a local, temporary log file (`backend/data/debug_logs/
agent_usage_debug.log`, gitignored) to help verify the AAP extension is sending
correct data during development. This includes the caller's IP address for that
purpose only — it is NEVER written to the database, and the log file never
exists / is never written to in a non-debug deployment.
"""
import bisect
import hashlib
import hmac
import json
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from ...config import settings
from ...database import get_db
from ...models import AgentInstallEvent, AgentUsageEvent, CatalogItem, DailyActiveUser

router = APIRouter()

_debug_usage_logger = None


def _get_debug_usage_logger():
    """Lazily creates a dedicated file logger for DEBUG-only usage-report diagnostics.
    Only ever called when `settings.debug` is true; the log file is not created at all
    in normal/production operation."""
    global _debug_usage_logger
    if _debug_usage_logger is not None:
        return _debug_usage_logger
    import logging
    import os
    log_dir = os.path.join("backend", "data", "debug_logs")
    os.makedirs(log_dir, exist_ok=True)
    handler = logging.FileHandler(os.path.join(log_dir, "agent_usage_debug.log"), encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
    log = logging.getLogger("agent_usage_debug")
    log.setLevel(logging.INFO)
    log.propagate = False
    if not log.handlers:
        log.addHandler(handler)
    _debug_usage_logger = log
    return log


def _debug_log_usage_report(request: Request, body: "RecordAgentUsageRequest") -> None:
    """DEBUG MODE ONLY: appends the raw incoming report (plus caller IP) to a local,
    temporary log file so developers can verify the AAP extension is reporting usage
    correctly. Never touches the database and is a no-op unless `settings.debug` is true."""
    if not settings.debug:
        return
    try:
        client_ip = request.client.host if request.client else "unknown"
        _get_debug_usage_logger().info(
            "ip=%s agent_name=%r duration_seconds=%s credits=%s credit_source=%r",
            client_ip, body.agent_name, body.duration_seconds, body.credits, body.credit_source,
        )
    except Exception:
        pass  # diagnostics must never break the actual usage-recording request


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
    # NOTE: older AAP installs may still send `user_id`/`client_id` in this payload.
    # They are intentionally NOT declared as fields here, so Pydantic silently drops
    # them (default `extra="ignore"`) instead of erroring — nothing identifying is
    # ever stored.


class AgentUsageTotals(BaseModel):
    agent_name: str
    total_seconds: int
    total_credits: float
    session_count: int


@router.post("/", status_code=status.HTTP_201_CREATED)
async def record_agent_usage(
    body: RecordAgentUsageRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """Records one usage session for an agent, anonymously — no user/account or per-install
    identifier is stored. Never requires authentication."""
    if db is None:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Statistics storage is not available (json storage_backend has no DB).")
    _debug_log_usage_report(request, body)
    event = AgentUsageEvent(
        agent_name=body.agent_name.strip(),
        duration_seconds=body.duration_seconds,
        credits=body.credits,
        credit_source=body.credit_source,
    )
    db.add(event)
    await db.commit()
    return {"recorded": True}


async def _aggregate(
    db: AsyncSession,
    since: Optional[datetime] = None,
    until: Optional[datetime] = None,
) -> list[AgentUsageTotals]:
    query = select(
        AgentUsageEvent.agent_name,
        func.sum(AgentUsageEvent.duration_seconds).label("total_seconds"),
        func.sum(AgentUsageEvent.credits).label("total_credits"),
        func.count(AgentUsageEvent.id).label("session_count"),
    ).group_by(AgentUsageEvent.agent_name)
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
        )
        for row in result.all()
    ]


async def _known_main_agents(db: AsyncSession) -> list[tuple[str, set[str]]]:
    """Every agent on the catalog's `main` branch (the agents that actually exist in the
    ai4dev repo main branch), returned as (canonical_name, aliases) per agent:

    - canonical_name is the agent's frontmatter `name:` (its display name, e.g.
      "JIRA Ticket Analyzer" - what AAP reports as the used agent) when known, otherwise the
      filename-derived catalog name (e.g. "jira").
    - aliases is every name that should be treated as this agent: both the catalog name and
      the frontmatter display name.

    Used to (a) filter the usage table down to only main-branch agents - dropping
    stale/renamed/personal-branch agents that reported usage but no longer live in main - and
    (b) seed a 0 row for a main agent nobody has used yet."""
    result = await db.execute(
        select(CatalogItem.name, CatalogItem.metadata_json).where(
            CatalogItem.kind == "agents",
            CatalogItem.is_active == True,  # noqa: E712
            func.lower(CatalogItem.branch) == settings.git_catalog_main_branch.lower(),
        )
    )
    agents: list[tuple[str, set[str]]] = []
    for name, metadata_json in result.all():
        display_name = None
        if metadata_json:
            try:
                meta = json.loads(metadata_json)
                if isinstance(meta, dict):
                    display_name = meta.get("display_name")
            except (ValueError, TypeError):
                display_name = None
        aliases = {n for n in (name, display_name) if n}
        if not aliases:
            continue
        agents.append((display_name or name, aliases))
    return agents


def _ensure_utc(dt: Optional[datetime]) -> Optional[datetime]:
    """SQLite has no native tz support, so datetimes read back from it come out tz-naive
    even though every row is written via `utcnow()` (always UTC) - normalize to tz-aware
    UTC so these values can be safely compared against `datetime.now(timezone.utc)`-based
    bucket boundaries (Postgres already returns tz-aware values here, so this is a no-op
    there)."""
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _month_bounds(dt: datetime) -> tuple[datetime, datetime]:
    """Returns [start-of-month, start-of-next-month) for the UTC month containing `dt`."""
    start = dt.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    next_start = start.replace(year=start.year + 1, month=1) if start.month == 12 else start.replace(month=start.month + 1)
    return start, next_start


def _trend_buckets(scale: str, earliest: Optional[datetime]) -> list[tuple[datetime, datetime, str]]:
    """Builds the ordered list of (bucket_start, bucket_end, label) windows for a usage-trend
    curve at the given scale (all UTC, half-open [start, end) windows):
      - "week":  current ISO week (Mon-Sun), one bucket per day, label = short weekday+date.
      - "month": current calendar month, one bucket per day, label = day-of-month.
      - "year":  current calendar year, one bucket per month, label = short month name.
      - "all":   every calendar month from the earliest recorded event through the current
                 month, label = "YYYY-MM". Empty if there is no `earliest` (no events yet)."""
    now = datetime.now(timezone.utc)
    buckets: list[tuple[datetime, datetime, str]] = []
    if scale == "week":
        start_of_week = (now - timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
        for i in range(7):
            day_start = start_of_week + timedelta(days=i)
            buckets.append((day_start, day_start + timedelta(days=1), day_start.strftime("%a %m/%d")))
    elif scale == "month":
        start_of_month, next_month = _month_bounds(now)
        days_in_month = (next_month - start_of_month).days
        for i in range(days_in_month):
            day_start = start_of_month + timedelta(days=i)
            buckets.append((day_start, day_start + timedelta(days=1), str(day_start.day)))
    elif scale == "year":
        start_of_year = now.replace(month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
        for m in range(1, 13):
            month_start = start_of_year.replace(month=m)
            _, month_end = _month_bounds(month_start)
            buckets.append((month_start, month_end, month_start.strftime("%b")))
    else:  # "all"
        if earliest is None:
            return []
        cur, _ = _month_bounds(earliest)
        last_month_start, _ = _month_bounds(now)
        while cur <= last_month_start:
            _, cur_end = _month_bounds(cur)
            buckets.append((cur, cur_end, cur.strftime("%b %Y")))
            cur = cur_end
    return buckets


class UsageTrendAgentSeries(BaseModel):
    agent_name: str
    hours: list[float]


class UsageTrendResponse(BaseModel):
    scale: str
    labels: list[str]
    total_hours: list[float]
    agents: list[UsageTrendAgentSeries]


@router.get("/timeseries", response_model=UsageTrendResponse)
async def get_agent_usage_timeseries(
    db: AsyncSession = Depends(get_db),
    scale: str = Query("week", pattern="^(week|month|year|all)$"),
):
    """Public: usage-over-time curve data for the statistics page — total hours (all agents
    combined) plus one series per agent, bucketed at the requested scale (see
    `_trend_buckets`). Agents are ordered by total hours across the window, descending."""
    empty = UsageTrendResponse(scale=scale, labels=[], total_hours=[], agents=[])
    if db is None:
        return empty
    earliest: Optional[datetime] = None
    if scale == "all":
        earliest = _ensure_utc((await db.execute(select(func.min(AgentUsageEvent.created_at)))).scalar())
    buckets = _trend_buckets(scale, earliest)
    if not buckets:
        return empty

    range_start, range_end = buckets[0][0], buckets[-1][1]
    result = await db.execute(
        select(AgentUsageEvent.agent_name, AgentUsageEvent.duration_seconds, AgentUsageEvent.created_at)
        .where(AgentUsageEvent.created_at >= range_start, AgentUsageEvent.created_at < range_end)
    )
    bucket_starts = [b[0] for b in buckets]
    n = len(buckets)
    total_seconds = [0.0] * n
    per_agent_seconds: dict[str, list[float]] = {}
    for agent_name, duration_seconds, created_at in result.all():
        created_at = _ensure_utc(created_at)
        idx = bisect.bisect_right(bucket_starts, created_at) - 1
        if idx < 0 or idx >= n or created_at >= buckets[idx][1]:
            continue
        total_seconds[idx] += duration_seconds or 0
        per_agent_seconds.setdefault(agent_name, [0.0] * n)[idx] += duration_seconds or 0

    labels = [b[2] for b in buckets]
    total_hours = [round(s / 3600, 2) for s in total_seconds]
    agents = [
        UsageTrendAgentSeries(agent_name=name, hours=[round(s / 3600, 2) for s in seconds])
        for name, seconds in sorted(per_agent_seconds.items(), key=lambda kv: -sum(kv[1]))
    ]
    return UsageTrendResponse(scale=scale, labels=labels, total_hours=total_hours, agents=agents)


@router.get("/summary")
async def get_agent_usage_summary(
    db: AsyncSession = Depends(get_db),
    period: Optional[str] = Query(None, pattern="^(daily|monthly|yearly)$"),
    start: Optional[str] = Query(None, description="Inclusive start date YYYY-MM-DD (UTC); overrides period"),
    end: Optional[str] = Query(None, description="Inclusive end date YYYY-MM-DD (UTC); overrides period"),
):
    """Public: per-agent totals summed across all anonymous usage reports. A `start`/`end`
    date range (YYYY-MM-DD, inclusive) takes precedence when given; otherwise optional
    `period=daily|monthly|yearly` scopes the totals to today/this month/this year (UTC); with
    neither it means all-time. Only agents that currently exist in the ai4dev repo main branch
    are tracked here (see `_known_main_agents`): stale/renamed/personal-branch agents that
    reported usage but no longer live in main are dropped, usage reported under an agent's
    display name or filename is folded into one canonical row, and a main-branch agent with no
    usage yet still appears as a 0 row."""
    if db is None:
        return {"agents": [], "total_seconds": 0, "total_credits": 0, "total_sessions": 0, "period": period, "start": start, "end": end}
    if start or end:
        try:
            since, until = _date_range_bounds(start, end)
        except ValueError:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="start/end must be YYYY-MM-DD dates")
    else:
        since, until = _period_since(period), None
    aggregated = await _aggregate(db, since=since, until=until)
    main_agents = await _known_main_agents(db)
    # Map every alias (filename name + frontmatter display name, case-insensitive) to its
    # canonical display name, so usage reported under either form lands on one row.
    alias_to_canonical: dict[str, str] = {}
    for canonical, aliases in main_agents:
        for alias in aliases:
            alias_to_canonical[alias.lower()] = canonical
    # Keep only usage belonging to a main-branch agent, merged by canonical name.
    merged: dict[str, AgentUsageTotals] = {}
    for a in aggregated:
        canonical = alias_to_canonical.get(a.agent_name.lower())
        if canonical is None:
            continue
        existing = merged.get(canonical)
        if existing is None:
            merged[canonical] = AgentUsageTotals(
                agent_name=canonical,
                total_seconds=a.total_seconds,
                total_credits=a.total_credits,
                session_count=a.session_count,
            )
        else:
            existing.total_seconds += a.total_seconds
            existing.total_credits += a.total_credits
            existing.session_count += a.session_count
    # A main agent with no usage in the window still shows as a 0 row.
    for canonical, _aliases in main_agents:
        merged.setdefault(canonical, AgentUsageTotals(agent_name=canonical, total_seconds=0, total_credits=0, session_count=0))
    agents = sorted(merged.values(), key=lambda t: t.total_seconds, reverse=True)
    return {
        "agents": [a.model_dump() for a in agents],
        "total_seconds": sum(a.total_seconds for a in agents),
        "total_credits": sum(a.total_credits for a in agents),
        "total_sessions": sum(a.session_count for a in agents),
        "period": period,
        "start": start,
        "end": end,
    }


@router.post("/install-ping", status_code=status.HTTP_201_CREATED)
async def record_install_ping(db: AsyncSession = Depends(get_db)):
    """Anonymous, no-body ping meant to be sent at most once per AAP install, ever.
    "Once ever" is enforced entirely client-side (a local flag in the extension's own
    globalState) — nothing in this request could identify the install, so the server
    has no way to de-duplicate and doesn't try to. COUNT(*) on `agent_install_events`
    is the public "unique installs" metric (see `get_daily_active_summary`)."""
    if db is None:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Statistics storage is not available (json storage_backend has no DB).")
    db.add(AgentInstallEvent())
    await db.commit()
    return {"recorded": True}


def _hash_daily_id(daily_id: str, day: date) -> str:
    """HMAC-SHA256 of the client's already day-scoped, already-random daily id, keyed
    with the server's own secret. Defense-in-depth only: the id is regenerated by the
    client every calendar day and never reused, so this hash can never be reversed to
    anything identifying, nor correlated across days — the client sends a brand-new id
    tomorrow regardless. Including `day` in the hashed message means the same raw id
    (which should never happen, since the client rotates it daily) would still hash
    differently per day."""
    key = settings.jwt_secret_key.encode("utf-8")
    message = f"{day.isoformat()}:{daily_id}".encode("utf-8")
    return hmac.new(key, message, hashlib.sha256).hexdigest()


class DailyActiveRequest(BaseModel):
    daily_id: str = Field(..., min_length=8, max_length=128)
    # NOTE: `daily_id` must be a value the AAP extension regenerates every calendar
    # day and never persists across days (see aap.telemetry.dailyActiveEnabled) — it
    # is hashed with a server secret before storage (see `_hash_daily_id`) and is
    # never written to the database in its original form.


@router.post("/daily-active", status_code=status.HTTP_201_CREATED)
async def record_daily_active(body: DailyActiveRequest, db: AsyncSession = Depends(get_db)):
    """Anonymous daily-active heartbeat. Safe to call more than once for the same
    `daily_id` on the same day — `(day, id_hash)` is the table's primary key, so
    repeats are a no-op. Opt-out is entirely client-side (the extension simply stops
    calling this endpoint when disabled); there is nothing to opt out of server-side
    since nothing identifying is ever received or stored."""
    if db is None:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Statistics storage is not available (json storage_backend has no DB).")
    today = datetime.now(timezone.utc).date()
    id_hash = _hash_daily_id(body.daily_id, today)
    existing = await db.execute(
        select(DailyActiveUser).where(DailyActiveUser.day == today, DailyActiveUser.id_hash == id_hash)
    )
    if existing.scalar_one_or_none() is None:
        db.add(DailyActiveUser(day=today, id_hash=id_hash))
        await db.commit()
    return {"recorded": True}


@router.get("/daily-active")
async def get_daily_active_summary(
    db: AsyncSession = Depends(get_db),
    days: int = Query(30, ge=1, le=365, description="How many trailing days (including today, UTC) to return"),
):
    """Public: distinct-anonymous-id count per day for the trailing `days` days, plus
    the all-time total install-ping count. Backs a "daily active" / "total installs"
    display on the Statistics page."""
    if db is None:
        return {"daily": [], "total_installs": 0}
    since = datetime.now(timezone.utc).date() - timedelta(days=days - 1)
    result = await db.execute(
        select(DailyActiveUser.day, func.count(DailyActiveUser.id_hash))
        .where(DailyActiveUser.day >= since)
        .group_by(DailyActiveUser.day)
        .order_by(DailyActiveUser.day)
    )
    daily = [{"day": d.isoformat(), "count": int(c)} for d, c in result.all()]
    total_installs = (await db.execute(select(func.count(AgentInstallEvent.id)))).scalar() or 0
    return {"daily": daily, "total_installs": int(total_installs)}
