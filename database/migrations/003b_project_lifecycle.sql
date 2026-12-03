-- =============================================================================
-- Marketplace Freelance  |  Migration 003b: project lifecycle rules
-- Assignment 5. Run AFTER 003a:
--   psql -d lab_freelance -v ON_ERROR_STOP=1 -f database/migrations/003b_project_lifecycle.sql
-- Safe to run more than once (CREATE OR REPLACE).
--
-- Allowed project status transitions
--     draft              -> open | cancelled
--     open               -> in_progress | cancelled
--     in_progress        -> submitted | cancelled
--     submitted          -> completed | requested_revision | cancelled
--     requested_revision -> submitted | cancelled
--     completed, cancelled : final states
-- Extra rules
--     * in_progress / submitted / requested_revision / completed are only
--       reachable while an accepted proposal exists
--     * the content of a project (title, description, pricing, budget, deadline)
--       can only change while the project is draft or open
-- =============================================================================

BEGIN;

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
