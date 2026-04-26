-- =============================================================================
-- Migration 002: Add contributors column to agents table
-- =============================================================================
-- Stores a JSON array of contributor names/GitHub handles (TEXT column)
ALTER TABLE agents ADD COLUMN IF NOT EXISTS contributors TEXT;
