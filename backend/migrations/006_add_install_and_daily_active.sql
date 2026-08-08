-- Migration 006: Anonymous install-count and daily-active-count tracking
--
-- Neither table stores any personal or persistently-identifying information:
--   * agent_install_events is just a timestamp per install, sent at most once per
--     AAP install ever (enforced client-side via a local flag) — COUNT(*) is the
--     public "unique installs" metric.
--   * daily_active_users stores only (day, id_hash) where id_hash is an HMAC of a
--     client-generated id that is rotated every calendar day and never reused, so
--     it cannot correlate one day's activity with another. See
--     backend/src/api/routes/agent_usage.py for the hashing logic.

CREATE TABLE IF NOT EXISTS agent_install_events (
    id UUID PRIMARY KEY,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_agent_install_events_created_at ON agent_install_events(created_at);

CREATE TABLE IF NOT EXISTS daily_active_users (
    day DATE NOT NULL,
    id_hash VARCHAR(64) NOT NULL,
    PRIMARY KEY (day, id_hash)
);
