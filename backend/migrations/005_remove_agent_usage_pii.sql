-- =============================================================================
-- Migration 005: Remove personal/identifying data from agent_usage_events
--
-- agent_usage_events must only ever store anonymous, aggregate usage facts.
-- user_id (linked account) and client_id (per-install machine id) are dropped;
-- neither is written by the API anymore (see record_agent_usage()).
-- =============================================================================

DROP INDEX IF EXISTS idx_agent_usage_client_id;
DROP INDEX IF EXISTS ix_agent_usage_events_client_id;
DROP INDEX IF EXISTS ix_agent_usage_events_user_id;

ALTER TABLE agent_usage_events DROP COLUMN IF EXISTS client_id;
ALTER TABLE agent_usage_events DROP COLUMN IF EXISTS user_id;
