-- =============================================================================
-- Marketplace Freelance  |  Migration 012: saved (favourite) projects
-- Optional features, section 10. Run AFTER 011. Safe to run more than once.
--
-- A user keeps a private list of open projects of other people.
-- =============================================================================

BEGIN;

CREATE TABLE IF NOT EXISTS saved_projects (
    id         BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id    BIGINT      NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    project_id BIGINT      NOT NULL REFERENCES projects (id) ON DELETE CASCADE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT saved_projects_once UNIQUE (user_id, project_id)
);
CREATE INDEX IF NOT EXISTS saved_projects_project_idx ON saved_projects (project_id);

CREATE OR REPLACE FUNCTION saved_projects_validate()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    IF is_admin(NEW.user_id) THEN
        RAISE EXCEPTION 'Admin accounts do not save projects' USING ERRCODE = 'check_violation';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM projects
                   WHERE id = NEW.project_id AND status = 'open' AND employer_id <> NEW.user_id) THEN
        RAISE EXCEPTION 'Only an open project of somebody else can be saved'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS saved_projects_validate ON saved_projects;
CREATE TRIGGER saved_projects_validate
    BEFORE INSERT ON saved_projects
    FOR EACH ROW EXECUTE FUNCTION saved_projects_validate();

COMMIT;
