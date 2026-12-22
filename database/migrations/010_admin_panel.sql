-- =============================================================================
-- Marketplace Freelance  |  Migration 010: violation reports + account history
-- Final project, section 5. Run AFTER 009. Safe to run more than once.
--
--   reports             : a user reports another user OR a project
--                         open -> resolved | dismissed   (final, decided by an admin)
--   user_status_changes : who activated / deactivated / blocked an account, and why
-- =============================================================================

BEGIN;

CREATE TABLE IF NOT EXISTS reports (
    id             BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    reporter_id    BIGINT      NOT NULL REFERENCES users (id),
    target_user_id BIGINT      REFERENCES users (id),
    project_id     BIGINT      REFERENCES projects (id),
    reason         VARCHAR(20) NOT NULL,
    description    TEXT        NOT NULL,
    status         VARCHAR(10) NOT NULL DEFAULT 'open',
    admin_note     TEXT        NOT NULL DEFAULT '',
    handled_by     BIGINT      REFERENCES admins (user_id),
    handled_at     TIMESTAMPTZ,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT reports_one_target       CHECK (num_nonnulls(target_user_id, project_id) = 1),
    CONSTRAINT reports_not_self         CHECK (target_user_id IS DISTINCT FROM reporter_id),
    CONSTRAINT reports_reason           CHECK (reason IN ('fraud', 'spam', 'abuse', 'inappropriate', 'other')),
    CONSTRAINT reports_status           CHECK (status IN ('open', 'resolved', 'dismissed')),
    CONSTRAINT reports_description_len  CHECK (btrim(description) <> '' AND char_length(description) <= 2000),
    CONSTRAINT reports_handled          CHECK (
        (status = 'open') = (handled_by IS NULL) AND (status = 'open') = (handled_at IS NULL)
    )
);

CREATE INDEX IF NOT EXISTS reports_status_idx  ON reports (status, created_at DESC);
CREATE INDEX IF NOT EXISTS reports_user_idx    ON reports (target_user_id);
CREATE INDEX IF NOT EXISTS reports_project_idx ON reports (project_id);
-- one open report per reporter and target
CREATE UNIQUE INDEX IF NOT EXISTS reports_one_open_per_user
    ON reports (reporter_id, target_user_id) WHERE status = 'open' AND target_user_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS reports_one_open_per_project
    ON reports (reporter_id, project_id) WHERE status = 'open' AND project_id IS NOT NULL;

CREATE OR REPLACE FUNCTION reports_validate()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.status <> 'open' THEN
            RAISE EXCEPTION 'A new report must be open' USING ERRCODE = 'check_violation';
        END IF;
        IF is_admin(NEW.reporter_id) OR is_admin(NEW.target_user_id) THEN
            RAISE EXCEPTION 'Admin accounts neither send nor receive reports'
                USING ERRCODE = 'check_violation';
        END IF;
        IF EXISTS (SELECT 1 FROM projects
                   WHERE id = NEW.project_id
                     AND (employer_id = NEW.reporter_id OR status = 'draft')) THEN
            RAISE EXCEPTION 'A user cannot report his/her own project or a draft'
                USING ERRCODE = 'check_violation';
        END IF;
    ELSE
        IF OLD.status <> 'open' THEN
            RAISE EXCEPTION 'Report % is already closed', OLD.id USING ERRCODE = 'check_violation';
        END IF;
        IF (NEW.reporter_id, NEW.target_user_id, NEW.project_id, NEW.reason, NEW.description, NEW.created_at)
           IS DISTINCT FROM
           (OLD.reporter_id, OLD.target_user_id, OLD.project_id, OLD.reason, OLD.description, OLD.created_at) THEN
            RAISE EXCEPTION 'The content of a report cannot be changed'
                USING ERRCODE = 'check_violation';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_reports_validate ON reports;
CREATE TRIGGER trg_reports_validate
    BEFORE INSERT OR UPDATE ON reports
    FOR EACH ROW EXECUTE FUNCTION reports_validate();

DROP TRIGGER IF EXISTS trg_reports_no_delete ON reports;
CREATE TRIGGER trg_reports_no_delete
    BEFORE DELETE ON reports
    FOR EACH ROW EXECUTE FUNCTION history_no_delete();

CREATE TABLE IF NOT EXISTS user_status_changes (
    id         BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id    BIGINT      NOT NULL REFERENCES users (id),
    admin_id   BIGINT      NOT NULL REFERENCES admins (user_id),
    old_status user_status NOT NULL,
    new_status user_status NOT NULL,
    reason     TEXT        NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT user_status_changes_differs CHECK (old_status <> new_status)
);
CREATE INDEX IF NOT EXISTS user_status_changes_user_idx
    ON user_status_changes (user_id, created_at DESC);

DROP TRIGGER IF EXISTS trg_user_status_changes_no_update ON user_status_changes;
CREATE TRIGGER trg_user_status_changes_no_update
    BEFORE UPDATE ON user_status_changes
    FOR EACH ROW EXECUTE FUNCTION history_no_update();

DROP TRIGGER IF EXISTS trg_user_status_changes_no_delete ON user_status_changes;
CREATE TRIGGER trg_user_status_changes_no_delete
    BEFORE DELETE ON user_status_changes
    FOR EACH ROW EXECUTE FUNCTION history_no_delete();

COMMIT;
