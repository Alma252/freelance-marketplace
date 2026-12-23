-- =============================================================================
-- Marketplace Freelance  |  Migration 018: vectors for semantic project search
-- Optional features, section 10. Run AFTER 017. Safe to run more than once.
--
-- One vector per project, made by an embedding model from its public text.
-- `content_hash` says whether the project or the model changed since then.
-- The table is only a cache: it can be emptied at any time and is filled again.
-- =============================================================================

BEGIN;

CREATE TABLE IF NOT EXISTS project_embeddings (
    project_id   BIGINT       PRIMARY KEY REFERENCES projects (id) ON DELETE CASCADE,
    model        VARCHAR(100) NOT NULL,
    content_hash CHAR(64)     NOT NULL,
    vector       JSONB        NOT NULL,
    updated_at   TIMESTAMPTZ  NOT NULL DEFAULT now(),
    CONSTRAINT project_embeddings_vector CHECK (jsonb_typeof(vector) = 'array' AND vector <> '[]')
);

COMMIT;
