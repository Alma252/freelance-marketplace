-- =============================================================================
-- Marketplace Freelance  |  Migration 008: hiring workflow & contracts
-- Final project, sections 3.1 - 3.3. Run AFTER 007:
--   psql -d lab_freelance -v ON_ERROR_STOP=1 -f database/migrations/008_hiring_workflow.sql
-- Safe to run more than once. No existing row or column is removed.
--
--   proposals.shortlisted_at : the employer's shortlist
--   conversations            : one private conversation per (project, freelancer)
--   messages.conversation_id : every message belongs to a conversation
--   offers                   : final terms the employer sends for a proposal
--   contracts                : created when an offer is accepted; one per project
--
-- Offer status machine
--     pending  -> accepted | declined   (the freelancer decides)
--     pending  -> withdrawn             (the employer takes it back)
--     pending  -> voided                (its proposal stopped being pending)
--     accepted, declined, withdrawn, voided : final states
-- =============================================================================

BEGIN;

-- ------------------------------------------------------------------ shortlist
ALTER TABLE proposals ADD COLUMN IF NOT EXISTS shortlisted_at TIMESTAMPTZ;  -- NULL = not shortlisted

-- -------------------------------------------------------------- conversations
CREATE TABLE IF NOT EXISTS conversations (
    id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    project_id    BIGINT      NOT NULL REFERENCES projects (id),
    freelancer_id BIGINT      NOT NULL REFERENCES users (id),
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT conversations_one_per_freelancer UNIQUE (project_id, freelancer_id),
    -- target of the composite foreign key of messages (see below)
    CONSTRAINT conversations_id_project_unique UNIQUE (id, project_id)
);
CREATE INDEX IF NOT EXISTS conversations_freelancer_idx ON conversations (freelancer_id);

-- existing workspaces keep their message history: it becomes the conversation
-- of the project with its accepted freelancer
INSERT INTO conversations (project_id, freelancer_id)
SELECT project_id, freelancer_id FROM proposals WHERE status = 'accepted'
ON CONFLICT (project_id, freelancer_id) DO NOTHING;

ALTER TABLE messages ADD COLUMN IF NOT EXISTS conversation_id BIGINT;

UPDATE messages m
   SET conversation_id = c.id
  FROM conversations c
  JOIN proposals p ON p.project_id = c.project_id
                  AND p.freelancer_id = c.freelancer_id
                  AND p.status = 'accepted'
 WHERE m.conversation_id IS NULL
   AND c.project_id = m.project_id;

ALTER TABLE messages ALTER COLUMN conversation_id SET NOT NULL;

-- messages.project_id always equals the project of the conversation
ALTER TABLE messages DROP CONSTRAINT IF EXISTS messages_conversation_fk;
ALTER TABLE messages ADD CONSTRAINT messages_conversation_fk
    FOREIGN KEY (conversation_id, project_id) REFERENCES conversations (id, project_id);

CREATE INDEX IF NOT EXISTS messages_conversation_created_idx
    ON messages (conversation_id, created_at, id);

CREATE OR REPLACE FUNCTION conversations_validate()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    -- only freelancers who sent a proposal can be talked to
    IF NOT EXISTS (SELECT 1 FROM proposals
                   WHERE project_id = NEW.project_id
                     AND freelancer_id = NEW.freelancer_id) THEN
        RAISE EXCEPTION 'User % sent no proposal for project %', NEW.freelancer_id, NEW.project_id
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_conversations_validate ON conversations;
CREATE TRIGGER trg_conversations_validate
    BEFORE INSERT ON conversations
    FOR EACH ROW EXECUTE FUNCTION conversations_validate();

DROP TRIGGER IF EXISTS trg_conversations_no_update ON conversations;
CREATE TRIGGER trg_conversations_no_update
    BEFORE UPDATE ON conversations
    FOR EACH ROW EXECUTE FUNCTION history_no_update();

DROP TRIGGER IF EXISTS trg_conversations_no_delete ON conversations;
CREATE TRIGGER trg_conversations_no_delete
    BEFORE DELETE ON conversations
    FOR EACH ROW EXECUTE FUNCTION history_no_delete();

-- Who may write, and when:
--   * only the employer and the freelancer of the conversation
--   * before the contract: project open AND the proposal still pending
--   * during the contract: only with the accepted freelancer
CREATE OR REPLACE FUNCTION messages_validate()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    v_employer        BIGINT;
    v_status          project_status;
    v_freelancer      BIGINT;
    v_proposal_status proposal_status;
BEGIN
    IF TG_OP = 'INSERT' THEN
        SELECT p.employer_id, p.status, c.freelancer_id
          INTO v_employer, v_status, v_freelancer
          FROM conversations c JOIN projects p ON p.id = c.project_id
         WHERE c.id = NEW.conversation_id;

        IF v_freelancer IS NULL THEN
            RAISE EXCEPTION 'A message must belong to a conversation'
                USING ERRCODE = 'check_violation';
        END IF;
        IF NEW.sender_id NOT IN (v_employer, v_freelancer) THEN
            RAISE EXCEPTION 'User % is not a participant of conversation %', NEW.sender_id, NEW.conversation_id
                USING ERRCODE = 'check_violation';
        END IF;

        SELECT status INTO v_proposal_status
          FROM proposals
         WHERE project_id = NEW.project_id AND freelancer_id = v_freelancer;

        IF NOT (   (v_status = 'open' AND v_proposal_status = 'pending')
                OR (v_status IN ('in_progress', 'submitted', 'requested_revision')
                    AND v_proposal_status = 'accepted')) THEN
            RAISE EXCEPTION 'Messages cannot be sent while the project is % and the proposal is %',
                v_status, v_proposal_status
                USING ERRCODE = 'check_violation';
        END IF;
        IF NEW.read_at IS NOT NULL THEN
            RAISE EXCEPTION 'A new message must be unread'
                USING ERRCODE = 'check_violation';
        END IF;
    ELSE  -- UPDATE: only read_at may change, and only once
        IF NEW.project_id <> OLD.project_id
           OR NEW.conversation_id <> OLD.conversation_id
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

-- --------------------------------------------------------- offers & contracts
DO $$
BEGIN
    CREATE TYPE offer_status AS ENUM ('pending', 'accepted', 'declined', 'withdrawn', 'voided');
EXCEPTION WHEN duplicate_object THEN NULL;
END
$$;

CREATE TABLE IF NOT EXISTS offers (
    id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    proposal_id   BIGINT         NOT NULL REFERENCES proposals (id),
    amount        NUMERIC(12, 2) NOT NULL,   -- total price (fixed) or hourly rate (hourly)
    duration_days INTEGER,                   -- NULL only for contracts older than this migration
    terms         TEXT           NOT NULL,
    status        offer_status   NOT NULL DEFAULT 'pending',
    created_at    TIMESTAMPTZ    NOT NULL DEFAULT now(),
    responded_at  TIMESTAMPTZ,
    CONSTRAINT offers_amount_positive   CHECK (amount > 0),
    CONSTRAINT offers_duration_positive CHECK (duration_days IS NULL OR duration_days > 0),
    CONSTRAINT offers_terms_not_blank   CHECK (btrim(terms) <> ''),
    CONSTRAINT offers_terms_max_len     CHECK (char_length(terms) <= 5000),
    CONSTRAINT offers_response_time     CHECK ((status = 'pending') = (responded_at IS NULL))
);
CREATE INDEX IF NOT EXISTS offers_proposal_idx ON offers (proposal_id, created_at DESC);
-- at most one open offer and one accepted offer per proposal
CREATE UNIQUE INDEX IF NOT EXISTS offers_one_pending_per_proposal
    ON offers (proposal_id) WHERE status = 'pending';
CREATE UNIQUE INDEX IF NOT EXISTS offers_one_accepted_per_proposal
    ON offers (proposal_id) WHERE status = 'accepted';

CREATE TABLE IF NOT EXISTS contracts (
    id         BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    project_id BIGINT      NOT NULL REFERENCES projects (id),
    offer_id   BIGINT      NOT NULL REFERENCES offers (id),   -- the agreed terms
    signed_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    due_date   DATE,                                          -- signing day + duration_days
    CONSTRAINT contracts_one_per_project UNIQUE (project_id),
    CONSTRAINT contracts_one_per_offer   UNIQUE (offer_id)
);

-- projects that started before offers existed get their contract from the
-- accepted proposal (triggers are dropped first so a re-run behaves the same)
DROP TRIGGER IF EXISTS trg_offers_validate ON offers;
DROP TRIGGER IF EXISTS trg_contracts_validate ON contracts;

INSERT INTO offers (proposal_id, amount, duration_days, terms, status, created_at, responded_at)
SELECT p.id, p.amount, p.estimated_days,
       'ثبت خودکار از روی پیشنهاد پذیرفته‌شده (پیش از راه‌اندازی بخش قرارداد).',
       'accepted', p.updated_at, p.updated_at
  FROM proposals p
 WHERE p.status = 'accepted'
   AND NOT EXISTS (SELECT 1 FROM offers o WHERE o.proposal_id = p.id AND o.status = 'accepted');

INSERT INTO contracts (project_id, offer_id, signed_at, due_date)
SELECT p.project_id, o.id, o.responded_at, (o.responded_at::date + o.duration_days)
  FROM offers o JOIN proposals p ON p.id = o.proposal_id
 WHERE o.status = 'accepted'
ON CONFLICT DO NOTHING;

CREATE OR REPLACE FUNCTION offers_validate()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    v_proposal_status proposal_status;
    v_project_status  project_status;
BEGIN
    SELECT pr.status, p.status INTO v_proposal_status, v_project_status
      FROM proposals pr JOIN projects p ON p.id = pr.project_id
     WHERE pr.id = NEW.proposal_id;

    IF TG_OP = 'INSERT' THEN
        IF NEW.status <> 'pending' THEN
            RAISE EXCEPTION 'A new offer must be pending' USING ERRCODE = 'check_violation';
        END IF;
        IF NEW.duration_days IS NULL THEN
            RAISE EXCEPTION 'An offer needs a duration' USING ERRCODE = 'check_violation';
        END IF;
        IF v_project_status <> 'open' OR v_proposal_status <> 'pending' THEN
            RAISE EXCEPTION 'An offer needs an open project and a pending proposal (they are % and %)',
                v_project_status, v_proposal_status
                USING ERRCODE = 'check_violation';
        END IF;
    ELSE  -- UPDATE: the terms are frozen, only the answer may change
        IF NEW.proposal_id <> OLD.proposal_id
           OR NEW.amount        IS DISTINCT FROM OLD.amount
           OR NEW.duration_days IS DISTINCT FROM OLD.duration_days
           OR NEW.terms         IS DISTINCT FROM OLD.terms
           OR NEW.created_at    IS DISTINCT FROM OLD.created_at THEN
            RAISE EXCEPTION 'The terms of an offer cannot be edited' USING ERRCODE = 'check_violation';
        END IF;
        IF OLD.status <> 'pending' THEN
            RAISE EXCEPTION 'Offer % is already % and cannot change', OLD.id, OLD.status
                USING ERRCODE = 'check_violation';
        END IF;
        IF NEW.status = 'accepted'
           AND (v_project_status <> 'open' OR v_proposal_status <> 'pending') THEN
            RAISE EXCEPTION 'An offer can only be accepted while its project is open and its proposal is pending'
                USING ERRCODE = 'check_violation';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_offers_validate
    BEFORE INSERT OR UPDATE ON offers
    FOR EACH ROW EXECUTE FUNCTION offers_validate();

DROP TRIGGER IF EXISTS trg_offers_no_delete ON offers;
CREATE TRIGGER trg_offers_no_delete
    BEFORE DELETE ON offers
    FOR EACH ROW EXECUTE FUNCTION history_no_delete();

-- A proposal that is accepted, rejected or withdrawn cannot keep an open offer.
-- Together with the older triggers this covers every case: accepting one
-- freelancer or cancelling the project rejects the other proposals, and each
-- rejected proposal voids its own offer here.
CREATE OR REPLACE FUNCTION proposals_void_offers()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    IF OLD.status = 'pending' AND NEW.status <> 'pending' THEN
        UPDATE offers SET status = 'voided', responded_at = now()
         WHERE proposal_id = NEW.id AND status = 'pending';
    END IF;
    RETURN NULL;
END;
$$;

DROP TRIGGER IF EXISTS trg_proposals_void_offers ON proposals;
CREATE TRIGGER trg_proposals_void_offers
    AFTER UPDATE OF status ON proposals
    FOR EACH ROW EXECUTE FUNCTION proposals_void_offers();

CREATE OR REPLACE FUNCTION contracts_validate()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    v_project         BIGINT;
    v_offer_status    offer_status;
    v_proposal_status proposal_status;
BEGIN
    SELECT pr.project_id, o.status, pr.status
      INTO v_project, v_offer_status, v_proposal_status
      FROM offers o JOIN proposals pr ON pr.id = o.proposal_id
     WHERE o.id = NEW.offer_id;

    IF v_project IS DISTINCT FROM NEW.project_id THEN
        RAISE EXCEPTION 'The offer of a contract must belong to the same project'
            USING ERRCODE = 'check_violation';
    END IF;
    IF v_offer_status <> 'accepted' OR v_proposal_status <> 'accepted' THEN
        RAISE EXCEPTION 'A contract needs an accepted offer and an accepted proposal'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_contracts_validate
    BEFORE INSERT ON contracts
    FOR EACH ROW EXECUTE FUNCTION contracts_validate();

DROP TRIGGER IF EXISTS trg_contracts_no_update ON contracts;
CREATE TRIGGER trg_contracts_no_update
    BEFORE UPDATE ON contracts
    FOR EACH ROW EXECUTE FUNCTION history_no_update();

DROP TRIGGER IF EXISTS trg_contracts_no_delete ON contracts;
CREATE TRIGGER trg_contracts_no_delete
    BEFORE DELETE ON contracts
    FOR EACH ROW EXECUTE FUNCTION history_no_delete();

COMMIT;
