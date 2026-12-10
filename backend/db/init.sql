-- Idempotent schema init. Safe to run repeatedly. Destructive statements are forbidden.
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS vault_assets (
    id BIGSERIAL PRIMARY KEY,
    drive_file_id TEXT UNIQUE,
    s3_key TEXT NOT NULL,
    source_type TEXT NOT NULL DEFAULT 'photo',
    taken_at TIMESTAMPTZ,
    width INTEGER,
    height INTEGER,
    phash TEXT,
    sharpness DOUBLE PRECISION,
    tags JSONB NOT NULL DEFAULT '[]'::jsonb,
    mood TEXT,
    age_label TEXT,
    face_bbox JSONB,
    caption TEXT,
    embedding vector(768),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
ALTER TABLE vault_assets ADD COLUMN IF NOT EXISTS source_type TEXT NOT NULL DEFAULT 'photo';
ALTER TABLE vault_assets ADD COLUMN IF NOT EXISTS tags JSONB NOT NULL DEFAULT '[]'::jsonb;
ALTER TABLE vault_assets ADD COLUMN IF NOT EXISTS embedding vector(768);
ALTER TABLE vault_assets ADD COLUMN IF NOT EXISTS phash TEXT;
ALTER TABLE vault_assets ADD COLUMN IF NOT EXISTS face_bbox JSONB;
ALTER TABLE vault_assets ADD COLUMN IF NOT EXISTS caption TEXT;
CREATE INDEX IF NOT EXISTS idx_vault_assets_phash ON vault_assets (phash);
CREATE INDEX IF NOT EXISTS idx_vault_assets_taken_at ON vault_assets (taken_at);
CREATE INDEX IF NOT EXISTS idx_vault_assets_source_type ON vault_assets (source_type);

CREATE TABLE IF NOT EXISTS ignored_hashes (
    id BIGSERIAL PRIMARY KEY,
    phash TEXT NOT NULL,
    drive_file_id TEXT,
    reason TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_ignored_hashes_phash ON ignored_hashes (phash);

CREATE TABLE IF NOT EXISTS sessions (
    id UUID PRIMARY KEY,
    vertical TEXT NOT NULL,
    prompt TEXT NOT NULL,
    current_version INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS session_versions (
    id BIGSERIAL PRIMARY KEY,
    session_id UUID NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    version INTEGER NOT NULL,
    feedback TEXT,
    feedback_kind TEXT,
    spec JSONB NOT NULL DEFAULT '{}'::jsonb,
    output_s3_key TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (session_id, version)
);
