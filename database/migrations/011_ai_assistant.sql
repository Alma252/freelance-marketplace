-- =============================================================================
-- Marketplace Freelance  |  Migration 011: AI assistant
-- Final project, section 7. Run AFTER 010. Safe to run more than once.
--
-- Conversations are private to their owner, who may delete them.
-- ai_messages.data holds the structured part of an answer: a project draft or the
-- ids of the suggested projects (the text of the model is never used as a link).
-- =============================================================================

BEGIN;

CREATE TABLE IF NOT EXISTS ai_conversations (
    id         BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id    BIGINT       NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    title      VARCHAR(120) NOT NULL,
    created_at TIMESTAMPTZ  NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ  NOT NULL DEFAULT now(),
    CONSTRAINT ai_conversations_title_not_blank CHECK (btrim(title) <> '')
);
CREATE INDEX IF NOT EXISTS ai_conversations_user_idx ON ai_conversations (user_id, updated_at DESC);

CREATE TABLE IF NOT EXISTS ai_messages (
    id              BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    conversation_id BIGINT      NOT NULL REFERENCES ai_conversations (id) ON DELETE CASCADE,
    role            VARCHAR(10) NOT NULL,
    task            VARCHAR(10) NOT NULL,
    content         TEXT        NOT NULL,
    project_id      BIGINT      REFERENCES projects (id) ON DELETE SET NULL,
    data            JSONB,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT ai_messages_role    CHECK (role IN ('user', 'assistant')),
    CONSTRAINT ai_messages_task    CHECK (task IN ('chat', 'draft', 'suggest', 'analyze', 'proposal')),
    CONSTRAINT ai_messages_content CHECK (btrim(content) <> '')
);
CREATE INDEX IF NOT EXISTS ai_messages_conversation_idx ON ai_messages (conversation_id, id);

COMMIT;
