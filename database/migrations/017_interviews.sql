-- =============================================================================
-- Marketplace Freelance  |  Migration 017: interview scheduling
-- Optional features, section 10. Run AFTER 016. Safe to run more than once.
--
-- The employer of an open project offers 1-3 times for a pending proposal.
--   proposed  -> scheduled (the freelancer picks one time)
--   proposed  -> declined | cancelled
--   scheduled -> cancelled
-- Nobody can have two interviews at the same time. When the proposal stops being
-- pending (rejected, withdrawn, accepted), its coming interviews are cancelled.
-- =============================================================================

BEGIN;

CREATE TABLE IF NOT EXISTS interviews (
    id               BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    proposal_id      BIGINT       NOT NULL REFERENCES proposals (id),
    location         VARCHAR(300) NOT NULL,          -- meeting link, phone number, ...
    note             TEXT         NOT NULL DEFAULT '',
    duration_minutes SMALLINT     NOT NULL,
    status           VARCHAR(10)  NOT NULL DEFAULT 'proposed',
    starts_at        TIMESTAMPTZ,                    -- the time the freelancer picked
    created_at       TIMESTAMPTZ  NOT NULL DEFAULT now(),
    responded_at     TIMESTAMPTZ,
    CONSTRAINT interviews_status    CHECK (status IN ('proposed', 'scheduled', 'declined', 'cancelled')),
    CONSTRAINT interviews_duration  CHECK (duration_minutes IN (15, 30, 45, 60)),
    CONSTRAINT interviews_location  CHECK (btrim(location) <> ''),
    CONSTRAINT interviews_note_len  CHECK (char_length(note) <= 1000),
    CONSTRAINT interviews_has_time  CHECK (status <> 'scheduled' OR starts_at IS NOT NULL)
);
CREATE INDEX IF NOT EXISTS interviews_proposal_idx ON interviews (proposal_id);
CREATE UNIQUE INDEX IF NOT EXISTS interviews_one_waiting
    ON interviews (proposal_id) WHERE status = 'proposed';

CREATE TABLE IF NOT EXISTS interview_slots (
    id           BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    interview_id BIGINT      NOT NULL REFERENCES interviews (id),
    starts_at    TIMESTAMPTZ NOT NULL,
    CONSTRAINT interview_slots_once UNIQUE (interview_id, starts_at)
);

CREATE OR REPLACE FUNCTION interviews_validate()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    v_employer   BIGINT;
    v_freelancer BIGINT;
    v_open       BOOLEAN;
BEGIN
    SELECT j.employer_id, p.freelancer_id, (j.status = 'open' AND p.status = 'pending')
      INTO v_employer, v_freelancer, v_open
      FROM proposals p JOIN projects j ON j.id = p.project_id
     WHERE p.id = NEW.proposal_id;

    IF TG_OP = 'INSERT' THEN
        IF NEW.status <> 'proposed' OR NEW.starts_at IS NOT NULL THEN
            RAISE EXCEPTION 'A new interview has no chosen time yet' USING ERRCODE = 'check_violation';
        END IF;
        IF v_open IS NOT TRUE THEN
            RAISE EXCEPTION 'Interviews are only for a pending proposal of an open project'
                USING ERRCODE = 'check_violation';
        END IF;
        IF EXISTS (SELECT 1 FROM interviews
                    WHERE proposal_id = NEW.proposal_id AND status = 'scheduled'
                      AND starts_at + make_interval(mins => duration_minutes) > now()) THEN
            RAISE EXCEPTION 'This proposal already has a coming interview' USING ERRCODE = 'check_violation';
        END IF;
        RETURN NEW;
    END IF;

    IF (NEW.proposal_id, NEW.location, NEW.note, NEW.duration_minutes, NEW.created_at)
       IS DISTINCT FROM (OLD.proposal_id, OLD.location, OLD.note, OLD.duration_minutes, OLD.created_at) THEN
        RAISE EXCEPTION 'The content of an interview cannot be changed' USING ERRCODE = 'check_violation';
    END IF;
    IF NEW.status <> OLD.status AND NOT (
           (OLD.status = 'proposed'  AND NEW.status IN ('scheduled', 'declined', 'cancelled'))
        OR (OLD.status = 'scheduled' AND NEW.status = 'cancelled')) THEN
        RAISE EXCEPTION 'Invalid interview status change: % -> %', OLD.status, NEW.status
            USING ERRCODE = 'check_violation';
    END IF;
    IF NEW.starts_at IS DISTINCT FROM OLD.starts_at
       AND NOT (OLD.status = 'proposed' AND NEW.status = 'scheduled') THEN
        RAISE EXCEPTION 'The time of an interview cannot be moved' USING ERRCODE = 'check_violation';
    END IF;

    IF OLD.status = 'proposed' AND NEW.status = 'scheduled' THEN
        IF v_open IS NOT TRUE THEN
            RAISE EXCEPTION 'The proposal is no longer pending' USING ERRCODE = 'check_violation';
        END IF;
        IF NEW.starts_at <= now() OR NOT EXISTS (
               SELECT 1 FROM interview_slots
                WHERE interview_id = NEW.id AND starts_at = NEW.starts_at) THEN
            RAISE EXCEPTION 'Choose one of the offered times in the future' USING ERRCODE = 'check_violation';
        END IF;
        -- two acceptances for the same person wait for each other here
        PERFORM 1 FROM users WHERE id IN (v_employer, v_freelancer)
          ORDER BY id FOR NO KEY UPDATE;
        IF EXISTS (
            SELECT 1 FROM interviews i
              JOIN proposals p ON p.id = i.proposal_id
              JOIN projects j ON j.id = p.project_id
             WHERE i.id <> NEW.id AND i.status = 'scheduled'
               AND (p.freelancer_id IN (v_employer, v_freelancer)
                    OR j.employer_id IN (v_employer, v_freelancer))
               AND i.starts_at < NEW.starts_at + make_interval(mins => NEW.duration_minutes)
               AND i.starts_at + make_interval(mins => i.duration_minutes) > NEW.starts_at) THEN
            RAISE EXCEPTION 'This time overlaps another interview' USING ERRCODE = 'check_violation';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS interviews_validate ON interviews;
CREATE TRIGGER interviews_validate
    BEFORE INSERT OR UPDATE ON interviews
    FOR EACH ROW EXECUTE FUNCTION interviews_validate();

-- the offered times are written once, together with their interview
CREATE OR REPLACE FUNCTION interview_slots_validate()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    IF TG_OP <> 'INSERT' THEN
        RAISE EXCEPTION 'Offered times cannot be changed or deleted' USING ERRCODE = 'check_violation';
    END IF;
    IF NEW.starts_at <= now()
       OR NOT EXISTS (SELECT 1 FROM interviews WHERE id = NEW.interview_id AND status = 'proposed')
       OR (SELECT count(*) FROM interview_slots WHERE interview_id = NEW.interview_id) >= 3 THEN
        RAISE EXCEPTION 'At most 3 future times for a waiting interview' USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS interview_slots_validate ON interview_slots;
CREATE TRIGGER interview_slots_validate
    BEFORE INSERT OR UPDATE OR DELETE ON interview_slots
    FOR EACH ROW EXECUTE FUNCTION interview_slots_validate();

CREATE OR REPLACE FUNCTION proposals_cancel_interviews()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    UPDATE interviews SET status = 'cancelled', responded_at = now()
     WHERE proposal_id = NEW.id
       AND (status = 'proposed' OR (status = 'scheduled' AND starts_at > now()));
    RETURN NULL;
END;
$$;

DROP TRIGGER IF EXISTS proposals_cancel_interviews ON proposals;
CREATE TRIGGER proposals_cancel_interviews
    AFTER UPDATE OF status ON proposals
    FOR EACH ROW WHEN (OLD.status = 'pending' AND NEW.status <> 'pending')
    EXECUTE FUNCTION proposals_cancel_interviews();

COMMIT;
