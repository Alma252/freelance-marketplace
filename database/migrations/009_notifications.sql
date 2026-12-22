-- =============================================================================
-- Marketplace Freelance  |  Migration 009: in-app notifications + e-mail queue
-- Final project, section 6. Run AFTER 008. Safe to run more than once.
--
-- A notification is written in the same transaction as the event it reports.
-- `email_status` makes the table an e-mail queue as well: `manage.py run_automations`
-- sends the pending ones, so a web request never waits for the mail server.
-- =============================================================================

BEGIN;

CREATE TABLE IF NOT EXISTS notifications (
    id             BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id        BIGINT       NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    kind           VARCHAR(40)  NOT NULL,
    title          VARCHAR(200) NOT NULL,
    body           TEXT         NOT NULL DEFAULT '',
    url            VARCHAR(500) NOT NULL DEFAULT '',    -- path inside the site
    dedupe_key     VARCHAR(100),                        -- set by automations: "send this only once"
    created_at     TIMESTAMPTZ  NOT NULL DEFAULT now(),
    read_at        TIMESTAMPTZ,
    email_status   VARCHAR(10)  NOT NULL DEFAULT 'none',
    email_attempts SMALLINT     NOT NULL DEFAULT 0,
    emailed_at     TIMESTAMPTZ,
    CONSTRAINT notifications_title_not_blank CHECK (btrim(title) <> ''),
    CONSTRAINT notifications_local_url       CHECK (url = '' OR url ~ '^/([^/]|$)'),
    CONSTRAINT notifications_email_status    CHECK (email_status IN ('none', 'pending', 'sent', 'failed')),
    CONSTRAINT notifications_emailed_at      CHECK ((email_status = 'sent') = (emailed_at IS NOT NULL)),
    CONSTRAINT notifications_dedupe          UNIQUE (user_id, dedupe_key)
);

CREATE INDEX IF NOT EXISTS notifications_user_idx   ON notifications (user_id, created_at DESC, id DESC);
CREATE INDEX IF NOT EXISTS notifications_unread_idx ON notifications (user_id) WHERE read_at IS NULL;
CREATE INDEX IF NOT EXISTS notifications_queue_idx  ON notifications (id) WHERE email_status = 'pending';

COMMIT;
