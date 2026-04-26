-- =============================================================================
-- Migration 003: Add agent_comments table
-- =============================================================================
-- Stores user feedback/comments on agents.
CREATE TABLE IF NOT EXISTS agent_comments (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    agent_id    UUID NOT NULL REFERENCES agents(id) ON DELETE CASCADE,
    user_id     UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    content     TEXT NOT NULL,
    created_at  TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_comments_agent_id ON agent_comments(agent_id);
CREATE INDEX IF NOT EXISTS idx_comments_user_id  ON agent_comments(user_id);
