-- =============================================================================
-- Migration 004: Add git-backed catalog storage
-- =============================================================================

ALTER TABLE agents ADD COLUMN IF NOT EXISTS source_kind VARCHAR(50);
ALTER TABLE agents ADD COLUMN IF NOT EXISTS source_git_path VARCHAR(500);
CREATE INDEX IF NOT EXISTS idx_agents_source_kind ON agents(source_kind);
CREATE INDEX IF NOT EXISTS idx_agents_source_git_path ON agents(source_git_path);

CREATE TABLE IF NOT EXISTS catalog_items (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    kind VARCHAR(50) NOT NULL,
    name VARCHAR(255) NOT NULL,
    slug VARCHAR(255) NOT NULL,
    description TEXT,
    tags TEXT,
    git_path VARCHAR(500) NOT NULL,
    branch VARCHAR(255) DEFAULT 'main',
    author_name VARCHAR(255),
    author_email VARCHAR(255),
    last_commit_sha VARCHAR(80),
    last_commit_at TIMESTAMP WITH TIME ZONE,
    metadata_json TEXT,
    like_count INTEGER DEFAULT 0,
    comment_count INTEGER DEFAULT 0,
    is_active BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_catalog_item_kind_path UNIQUE(kind, git_path)
);

CREATE INDEX IF NOT EXISTS idx_catalog_items_kind ON catalog_items(kind);
CREATE INDEX IF NOT EXISTS idx_catalog_items_git_path ON catalog_items(git_path);

ALTER TABLE catalog_items ADD COLUMN IF NOT EXISTS like_count INTEGER DEFAULT 0;
ALTER TABLE catalog_items ADD COLUMN IF NOT EXISTS comment_count INTEGER DEFAULT 0;
ALTER TABLE catalog_items ADD COLUMN IF NOT EXISTS description TEXT;
ALTER TABLE catalog_items ADD COLUMN IF NOT EXISTS tags TEXT;

CREATE TABLE IF NOT EXISTS catalog_item_likes (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    catalog_item_id UUID NOT NULL REFERENCES catalog_items(id) ON DELETE CASCADE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_catalog_item_like UNIQUE(user_id, catalog_item_id)
);

CREATE TABLE IF NOT EXISTS catalog_item_comments (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    catalog_item_id UUID NOT NULL REFERENCES catalog_items(id) ON DELETE CASCADE,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    content TEXT NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_catalog_item_likes_user_id ON catalog_item_likes(user_id);
CREATE INDEX IF NOT EXISTS idx_catalog_item_likes_item_id ON catalog_item_likes(catalog_item_id);
CREATE INDEX IF NOT EXISTS idx_catalog_item_comments_item_id ON catalog_item_comments(catalog_item_id);

INSERT INTO schema_migrations (version) VALUES ('004') ON CONFLICT DO NOTHING;