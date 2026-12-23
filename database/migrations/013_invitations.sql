-- =============================================================================
-- Marketplace Freelance  |  Migration 013: invitations to a project
-- Optional features, section 10. Run AFTER 012. Safe to run more than once.
--
--   pending -> declined            (the freelancer says no)
--   pending | declined -> applied  (the freelancer sends a proposal; set by trigger)
-- One invitation per project and freelancer, so nobody can be invited over and over.
-- =============================================================================

BEGIN;

CREATE TABLE IF NOT EXISTS invitations (
    id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    project_id    BIGINT      NOT NULL REFERENCES projects (id),
    freelancer_id BIGINT      NOT NULL REFERENCES users (id),
    message       TEXT        NOT NULL DEFAULT '',
    status        VARCHAR(10) NOT NULL DEFAULT 'pending',
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    responded_at  TIMESTAMPTZ,
    CONSTRAINT invitations_once        UNIQUE (project_id, freelancer_id),
    CONSTRAINT invitations_status      CHECK (status IN ('pending', 'applied', 'declined')),
    CONSTRAINT invitations_message_len CHECK (char_length(message) <= 1000)
);
CREATE INDEX IF NOT EXISTS invitations_freelancer_idx ON invitations (freelancer_id, created_at DESC);

CREATE OR REPLACE FUNCTION invitations_validate()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.status <> 'pending' THEN
            RAISE EXCEPTION 'A new invitation must be pending' USING ERRCODE = 'check_violation';
        END IF;
        IF NOT EXISTS (SELECT 1 FROM projects
                       WHERE id = NEW.project_id AND status = 'open'
                         AND employer_id <> NEW.freelancer_id) THEN
            RAISE EXCEPTION 'Invitations are only for an open project of somebody else'
                USING ERRCODE = 'check_violation';
        END IF;
        IF is_admin(NEW.freelancer_id)
           OR NOT EXISTS (SELECT 1 FROM users WHERE id = NEW.freelancer_id AND status = 'active') THEN
            RAISE EXCEPTION 'This account cannot be invited' USING ERRCODE = 'check_violation';
        END IF;
        IF EXISTS (SELECT 1 FROM proposals
                   WHERE project_id = NEW.project_id AND freelancer_id = NEW.freelancer_id) THEN
            RAISE EXCEPTION 'This user has already sent a proposal' USING ERRCODE = 'check_violation';
        END IF;
    ELSE
        IF (NEW.project_id, NEW.freelancer_id, NEW.message, NEW.created_at)
           IS DISTINCT FROM (OLD.project_id, OLD.freelancer_id, OLD.message, OLD.created_at) THEN
            RAISE EXCEPTION 'The content of an invitation cannot be changed'
                USING ERRCODE = 'check_violation';
        END IF;
        IF NEW.status <> OLD.status AND NOT (
               (OLD.status = 'pending' AND NEW.status IN ('applied', 'declined'))
            OR (OLD.status = 'declined' AND NEW.status = 'applied')) THEN
            RAISE EXCEPTION 'Invalid invitation status change: % -> %', OLD.status, NEW.status
                USING ERRCODE = 'check_violation';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS invitations_validate ON invitations;
CREATE TRIGGER invitations_validate
    BEFORE INSERT OR UPDATE ON invitations
    FOR EACH ROW EXECUTE FUNCTION invitations_validate();

CREATE OR REPLACE FUNCTION proposals_answer_invitation()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    UPDATE invitations SET status = 'applied', responded_at = now()
     WHERE project_id = NEW.project_id AND freelancer_id = NEW.freelancer_id
       AND status <> 'applied';
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS proposals_answer_invitation ON proposals;
CREATE TRIGGER proposals_answer_invitation
    AFTER INSERT ON proposals
    FOR EACH ROW EXECUTE FUNCTION proposals_answer_invitation();

COMMIT;
