-- =============================================================================
-- Marketplace Freelance  |  Migration 015: disputes
-- Optional features, section 10. Run AFTER 014. Safe to run more than once.
--
--   open -> withdrawn   (the person who opened it)
--   open -> resolved    (an admin): outcome 'freelancer' completes the project,
--                        outcome 'employer' cancels it; migration 014 moves the money
-- While a dispute is open the status of the project cannot change.
-- =============================================================================

BEGIN;

CREATE TABLE IF NOT EXISTS disputes (
    id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    project_id  BIGINT      NOT NULL REFERENCES projects (id),
    opened_by   BIGINT      NOT NULL REFERENCES users (id),
    reason      TEXT        NOT NULL,
    status      VARCHAR(10) NOT NULL DEFAULT 'open',
    outcome     VARCHAR(10),
    admin_note  TEXT        NOT NULL DEFAULT '',
    resolved_by BIGINT      REFERENCES users (id),
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    closed_at   TIMESTAMPTZ,
    CONSTRAINT disputes_status CHECK (status IN ('open', 'resolved', 'withdrawn')),
    CONSTRAINT disputes_reason_len CHECK (char_length(btrim(reason)) BETWEEN 10 AND 3000),
    CONSTRAINT disputes_resolution CHECK (
           (status = 'resolved' AND outcome IN ('freelancer', 'employer')
                AND resolved_by IS NOT NULL AND btrim(admin_note) <> '')
        OR (status <> 'resolved' AND outcome IS NULL AND resolved_by IS NULL))
);
CREATE UNIQUE INDEX IF NOT EXISTS disputes_one_open_per_project
    ON disputes (project_id) WHERE status = 'open';

CREATE OR REPLACE FUNCTION disputes_validate()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.status <> 'open' THEN
            RAISE EXCEPTION 'A new dispute must be open' USING ERRCODE = 'check_violation';
        END IF;
        IF NOT EXISTS (
            SELECT 1 FROM projects p
              JOIN proposals pr ON pr.project_id = p.id AND pr.status = 'accepted'
             WHERE p.id = NEW.project_id
               AND p.status IN ('in_progress', 'submitted', 'requested_revision')
               AND NEW.opened_by IN (p.employer_id, pr.freelancer_id)) THEN
            RAISE EXCEPTION 'Only the two parties of a running contract can open a dispute'
                USING ERRCODE = 'check_violation';
        END IF;
    ELSE
        IF OLD.status <> 'open'
           OR (NEW.project_id, NEW.opened_by, NEW.reason, NEW.created_at)
              IS DISTINCT FROM (OLD.project_id, OLD.opened_by, OLD.reason, OLD.created_at) THEN
            RAISE EXCEPTION 'A closed dispute and the text of a dispute cannot be changed'
                USING ERRCODE = 'check_violation';
        END IF;
        IF NEW.status = 'resolved' AND NOT is_admin(NEW.resolved_by) THEN
            RAISE EXCEPTION 'Only an admin can resolve a dispute' USING ERRCODE = 'check_violation';
        END IF;
        IF NEW.status <> 'open' THEN
            NEW.closed_at := now();
        END IF;
    END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS disputes_validate ON disputes;
CREATE TRIGGER disputes_validate
    BEFORE INSERT OR UPDATE ON disputes
    FOR EACH ROW EXECUTE FUNCTION disputes_validate();

DROP TRIGGER IF EXISTS disputes_no_delete ON disputes;
CREATE TRIGGER disputes_no_delete
    BEFORE DELETE ON disputes
    FOR EACH ROW EXECUTE FUNCTION history_no_delete();

-- the project is frozen while a dispute is open
CREATE OR REPLACE FUNCTION projects_frozen_by_dispute()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    IF EXISTS (SELECT 1 FROM disputes WHERE project_id = NEW.id AND status = 'open') THEN
        RAISE EXCEPTION 'The project has an open dispute' USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS projects_frozen_by_dispute ON projects;
CREATE TRIGGER projects_frozen_by_dispute
    BEFORE UPDATE OF status ON projects
    FOR EACH ROW WHEN (NEW.status <> OLD.status)
    EXECUTE FUNCTION projects_frozen_by_dispute();

-- 014 forbids cancelling delivered work; a ruling for the employer is the exception
CREATE OR REPLACE FUNCTION projects_protect_escrow()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    IF EXISTS (SELECT 1 FROM escrows e JOIN contracts c ON c.id = e.contract_id
                WHERE c.project_id = NEW.id AND e.status = 'held')
       AND EXISTS (SELECT 1 FROM deliveries WHERE project_id = NEW.id)
       AND NOT EXISTS (SELECT 1 FROM disputes WHERE project_id = NEW.id
                       AND status = 'resolved' AND outcome = 'employer') THEN
        RAISE EXCEPTION 'Work was delivered while money is held: the project cannot be cancelled'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION projects_validate()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    IF is_admin(NEW.employer_id) THEN
        RAISE EXCEPTION 'Admin account % cannot create projects', NEW.employer_id
            USING ERRCODE = 'check_violation';
    END IF;

    IF TG_OP = 'INSERT' THEN
        IF NEW.status NOT IN ('draft', 'open') THEN
            RAISE EXCEPTION 'A new project must start as draft or open (got %)', NEW.status
                USING ERRCODE = 'check_violation';
        END IF;
    ELSE  -- UPDATE
        IF NEW.employer_id <> OLD.employer_id THEN
            RAISE EXCEPTION 'The employer of a project cannot be changed'
                USING ERRCODE = 'check_violation';
        END IF;

        IF NEW.pricing_type <> OLD.pricing_type
           AND EXISTS (SELECT 1 FROM proposals WHERE project_id = OLD.id) THEN
            RAISE EXCEPTION 'The pricing type cannot be changed after proposals were received'
                USING ERRCODE = 'check_violation';
        END IF;

        -- content is frozen once the project left draft/open
        IF OLD.status NOT IN ('draft', 'open')
           AND (   NEW.title        IS DISTINCT FROM OLD.title
                OR NEW.description  IS DISTINCT FROM OLD.description
                OR NEW.pricing_type IS DISTINCT FROM OLD.pricing_type
                OR NEW.budget       IS DISTINCT FROM OLD.budget
                OR NEW.deadline     IS DISTINCT FROM OLD.deadline) THEN
            RAISE EXCEPTION 'A % project can no longer be edited', OLD.status
                USING ERRCODE = 'check_violation';
        END IF;

        IF NEW.status <> OLD.status THEN
            IF NOT (
                   (OLD.status = 'draft'              AND NEW.status IN ('open', 'cancelled'))
                OR (OLD.status = 'open'               AND NEW.status IN ('in_progress', 'cancelled'))
                OR (OLD.status = 'in_progress'        AND NEW.status IN ('submitted', 'cancelled'))
                OR (OLD.status = 'submitted'          AND NEW.status IN ('completed', 'requested_revision', 'cancelled'))
                OR (OLD.status = 'requested_revision' AND NEW.status IN ('submitted', 'cancelled'))
                -- an admin ruled for the freelancer (migration 015)
                OR (OLD.status IN ('in_progress', 'requested_revision') AND NEW.status = 'completed'
                    AND EXISTS (SELECT 1 FROM disputes WHERE project_id = OLD.id
                                AND status = 'resolved' AND outcome = 'freelancer'))
            ) THEN
                RAISE EXCEPTION 'Illegal project status change: % -> %', OLD.status, NEW.status
                    USING ERRCODE = 'check_violation';
            END IF;

            IF NEW.status IN ('in_progress', 'submitted', 'requested_revision', 'completed')
               AND NOT EXISTS (SELECT 1 FROM proposals
                               WHERE project_id = NEW.id AND status = 'accepted') THEN
                RAISE EXCEPTION 'A project can be % only if one of its proposals is accepted', NEW.status
                    USING ERRCODE = 'check_violation';
            END IF;
        END IF;
    END IF;

    RETURN NEW;
END;
$$;

COMMIT;
