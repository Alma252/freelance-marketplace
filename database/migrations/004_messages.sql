-- Migration 004: project messages (assignment 5)
--   psql -d lab_freelance -v ON_ERROR_STOP=1 -f database/migrations/004_messages.sql
-- Safe to run more than once.
BEGIN;

CREATE TABLE IF NOT EXISTS messages (
    id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    project_id  BIGINT      NOT NULL REFERENCES projects (id),
    sender_id   BIGINT      NOT NULL REFERENCES users (id),
    body        TEXT        NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    read_at     TIMESTAMPTZ,            -- NULL = not read yet by the other party
    CONSTRAINT messages_body_not_blank CHECK (char_length(btrim(body)) > 0),
    CONSTRAINT messages_body_max_len   CHECK (char_length(body) <= 2000)
);

CREATE INDEX IF NOT EXISTS messages_project_created_idx ON messages (project_id, created_at, id);
CREATE INDEX IF NOT EXISTS messages_unread_idx ON messages (project_id) WHERE read_at IS NULL;

CREATE OR REPLACE FUNCTION messages_validate()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    v_employer   BIGINT;
    v_status     project_status;
    v_freelancer BIGINT;
BEGIN
    IF TG_OP = 'INSERT' THEN
        SELECT employer_id, status INTO v_employer, v_status
          FROM projects WHERE id = NEW.project_id;
        SELECT freelancer_id INTO v_freelancer
          FROM proposals WHERE project_id = NEW.project_id AND status = 'accepted';

        IF v_freelancer IS NULL THEN
            RAISE EXCEPTION 'Project % has no workspace (no accepted proposal)', NEW.project_id
                USING ERRCODE = 'check_violation';
        END IF;
        IF NEW.sender_id NOT IN (v_employer, v_freelancer) THEN
            RAISE EXCEPTION 'User % is not a participant of project %', NEW.sender_id, NEW.project_id
                USING ERRCODE = 'check_violation';
        END IF;
        IF v_status NOT IN ('in_progress', 'submitted', 'requested_revision') THEN
            RAISE EXCEPTION 'Messages cannot be sent while the project is %', v_status
                USING ERRCODE = 'check_violation';
        END IF;
        IF NEW.read_at IS NOT NULL THEN
            RAISE EXCEPTION 'A new message must be unread'
                USING ERRCODE = 'check_violation';
        END IF;
    ELSE  -- UPDATE: only read_at may change, and only once
        IF NEW.project_id <> OLD.project_id
           OR NEW.sender_id <> OLD.sender_id
           OR NEW.body IS DISTINCT FROM OLD.body
           OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
            RAISE EXCEPTION 'A sent message cannot be edited'
                USING ERRCODE = 'check_violation';
        END IF;
        IF OLD.read_at IS NOT NULL AND NEW.read_at IS DISTINCT FROM OLD.read_at THEN
            RAISE EXCEPTION 'read_at cannot be changed once set'
                USING ERRCODE = 'check_violation';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_messages_validate ON messages;
CREATE TRIGGER trg_messages_validate
    BEFORE INSERT OR UPDATE ON messages
    FOR EACH ROW EXECUTE FUNCTION messages_validate();

CREATE OR REPLACE FUNCTION messages_no_delete()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION 'Messages cannot be deleted' USING ERRCODE = 'check_violation';
END;
$$;

DROP TRIGGER IF EXISTS trg_messages_no_delete ON messages;
CREATE TRIGGER trg_messages_no_delete
    BEFORE DELETE ON messages
    FOR EACH ROW EXECUTE FUNCTION messages_no_delete();

COMMIT;