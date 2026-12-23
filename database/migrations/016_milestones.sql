-- =============================================================================
-- Marketplace Freelance  |  Migration 016: milestones
-- Optional features, section 10. Run AFTER 015. Safe to run more than once.
--
-- An offer may split its amount into 2 to 5 milestones. They are delivered and
-- approved one after the other; each approval pays that part out of the escrow.
--   escrows.released_amount = what the freelancer has already received
--   what is left (amount - released_amount) is released or refunded at the end
-- =============================================================================

BEGIN;

CREATE TABLE IF NOT EXISTS milestones (
    id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    offer_id    BIGINT        NOT NULL REFERENCES offers (id),
    position    SMALLINT      NOT NULL,
    title       VARCHAR(150)  NOT NULL,
    amount      NUMERIC(12,2) NOT NULL,
    paid_at     TIMESTAMPTZ,
    delivery_id BIGINT        REFERENCES deliveries (id),
    CONSTRAINT milestones_order    UNIQUE (offer_id, position),
    CONSTRAINT milestones_position CHECK (position BETWEEN 1 AND 5),
    CONSTRAINT milestones_title    CHECK (btrim(title) <> ''),
    CONSTRAINT milestones_amount   CHECK (amount > 0),
    CONSTRAINT milestones_paid     CHECK ((paid_at IS NULL) = (delivery_id IS NULL)),
    CONSTRAINT milestones_delivery UNIQUE (delivery_id)
);

ALTER TABLE escrows ADD COLUMN IF NOT EXISTS released_amount NUMERIC(14,2) NOT NULL DEFAULT 0;
ALTER TABLE escrows DROP CONSTRAINT IF EXISTS escrows_released_range;
ALTER TABLE escrows ADD CONSTRAINT escrows_released_range
    CHECK (released_amount >= 0 AND released_amount <= amount);

CREATE OR REPLACE FUNCTION milestones_validate()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.paid_at IS NOT NULL OR NOT EXISTS (
            SELECT 1 FROM offers o
              JOIN proposals pr ON pr.id = o.proposal_id
              JOIN projects p   ON p.id = pr.project_id
             WHERE o.id = NEW.offer_id AND o.status = 'pending' AND p.pricing_type = 'fixed') THEN
            RAISE EXCEPTION 'Milestones belong to a new offer of a fixed price project'
                USING ERRCODE = 'check_violation';
        END IF;
    ELSE
        IF (NEW.offer_id, NEW.position, NEW.title, NEW.amount)
               IS DISTINCT FROM (OLD.offer_id, OLD.position, OLD.title, OLD.amount)
           OR OLD.paid_at IS NOT NULL THEN
            RAISE EXCEPTION 'A milestone can only be marked as paid, once'
                USING ERRCODE = 'check_violation';
        END IF;
        IF NOT EXISTS (
               SELECT 1 FROM deliveries d JOIN contracts c ON c.project_id = d.project_id
                WHERE d.id = NEW.delivery_id AND d.status = 'approved' AND c.offer_id = NEW.offer_id)
           OR EXISTS (SELECT 1 FROM milestones
                       WHERE offer_id = NEW.offer_id AND position < NEW.position AND paid_at IS NULL) THEN
            RAISE EXCEPTION 'A milestone is paid for an approved delivery, in order'
                USING ERRCODE = 'check_violation';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS milestones_validate ON milestones;
CREATE TRIGGER milestones_validate
    BEFORE INSERT OR UPDATE ON milestones
    FOR EACH ROW EXECUTE FUNCTION milestones_validate();

DROP TRIGGER IF EXISTS milestones_no_delete ON milestones;
CREATE TRIGGER milestones_no_delete
    BEFORE DELETE ON milestones
    FOR EACH ROW EXECUTE FUNCTION history_no_delete();

-- checked at COMMIT, when all rows of the offer are there
CREATE OR REPLACE FUNCTION milestones_match_offer()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    IF (SELECT count(*) < 2 OR sum(m.amount) <> max(o.amount)
          FROM milestones m JOIN offers o ON o.id = m.offer_id
         WHERE m.offer_id = NEW.offer_id) THEN
        RAISE EXCEPTION 'An offer has at least two milestones that add up to its amount'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NULL;
END;
$$;

DROP TRIGGER IF EXISTS milestones_match_offer ON milestones;
CREATE CONSTRAINT TRIGGER milestones_match_offer
    AFTER INSERT ON milestones DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW EXECUTE FUNCTION milestones_match_offer();

CREATE OR REPLACE FUNCTION milestones_pay()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    -- nothing to pay if the escrow was already refunded
    UPDATE escrows e SET released_amount = e.released_amount + NEW.amount
      FROM contracts c
     WHERE c.id = e.contract_id AND c.offer_id = NEW.offer_id AND e.status = 'held';
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS milestones_pay ON milestones;
CREATE TRIGGER milestones_pay
    AFTER UPDATE OF paid_at ON milestones
    FOR EACH ROW EXECUTE FUNCTION milestones_pay();

-- --------------------------------------------- escrow with partial payments
CREATE OR REPLACE FUNCTION escrows_validate()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    v_amount NUMERIC;
    v_status TEXT;
    v_paid   NUMERIC;
BEGIN
    SELECT o.amount, p.status::TEXT,
           (SELECT COALESCE(sum(amount), 0) FROM milestones
             WHERE offer_id = o.id AND paid_at IS NOT NULL)
      INTO v_amount, v_status, v_paid
      FROM contracts c
      JOIN offers o   ON o.id = c.offer_id
      JOIN projects p ON p.id = c.project_id
     WHERE c.id = NEW.contract_id;

    IF TG_OP = 'INSERT' THEN
        IF NEW.status <> 'held' OR NEW.released_amount <> 0
           OR NEW.amount IS DISTINCT FROM v_amount THEN
            RAISE EXCEPTION 'A new escrow holds exactly the amount of the contract'
                USING ERRCODE = 'check_violation';
        END IF;
        RETURN NEW;
    END IF;

    IF OLD.status <> 'held'
       OR (NEW.contract_id, NEW.amount, NEW.created_at)
          IS DISTINCT FROM (OLD.contract_id, OLD.amount, OLD.created_at) THEN
        RAISE EXCEPTION 'A closed escrow and the amount of an escrow cannot be changed'
            USING ERRCODE = 'check_violation';
    END IF;
    IF NEW.status = 'held' THEN
        -- a partial payment: exactly the milestones approved so far
        IF NEW.released_amount <= OLD.released_amount OR NEW.released_amount <> v_paid THEN
            RAISE EXCEPTION 'A partial payment follows an approved milestone'
                USING ERRCODE = 'check_violation';
        END IF;
    ELSE
        IF NEW.released_amount <> OLD.released_amount THEN
            RAISE EXCEPTION 'Closing an escrow does not change what was already paid'
                USING ERRCODE = 'check_violation';
        END IF;
        IF NEW.status = 'released' AND v_status <> 'completed' THEN
            RAISE EXCEPTION 'Money is released only for a completed project'
                USING ERRCODE = 'check_violation';
        END IF;
        NEW.closed_at := now();
    END IF;
    RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION escrows_move_money()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    v_employer   BIGINT;
    v_freelancer BIGINT;
    v_user       BIGINT;
    v_kind       TEXT;
    v_money      NUMERIC;
BEGIN
    SELECT p.employer_id, pr.freelancer_id INTO v_employer, v_freelancer
      FROM contracts c
      JOIN projects p   ON p.id = c.project_id
      JOIN offers o     ON o.id = c.offer_id
      JOIN proposals pr ON pr.id = o.proposal_id
     WHERE c.id = NEW.contract_id;

    IF TG_OP = 'INSERT' THEN
        v_user := v_employer;   v_kind := 'hold';    v_money := -NEW.amount;
    ELSIF NEW.status = 'held' THEN
        v_user := v_freelancer; v_kind := 'release';
        v_money := NEW.released_amount - OLD.released_amount;
    ELSIF NEW.status = 'released' THEN
        v_user := v_freelancer; v_kind := 'release'; v_money := NEW.amount - NEW.released_amount;
    ELSE
        v_user := v_employer;   v_kind := 'refund';  v_money := NEW.amount - NEW.released_amount;
    END IF;

    IF v_money <> 0 THEN
        INSERT INTO wallet_transactions (user_id, kind, amount, contract_id)
        VALUES (v_user, v_kind, v_money, NEW.contract_id);
    END IF;
    RETURN NEW;
END;
$$;

-- only work that is still waiting for an answer blocks a cancellation
CREATE OR REPLACE FUNCTION projects_protect_escrow()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    IF EXISTS (SELECT 1 FROM escrows e JOIN contracts c ON c.id = e.contract_id
                WHERE c.project_id = NEW.id AND e.status = 'held')
       AND (SELECT status FROM deliveries WHERE project_id = NEW.id
             ORDER BY version_no DESC LIMIT 1) <> 'approved'
       AND NOT EXISTS (SELECT 1 FROM disputes WHERE project_id = NEW.id
                       AND status = 'resolved' AND outcome = 'employer') THEN
        RAISE EXCEPTION 'Work was delivered while money is held: the project cannot be cancelled'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

-- a project is not complete while a milestone is open (unless an admin ruled so)
CREATE OR REPLACE FUNCTION projects_complete_milestones()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    IF EXISTS (SELECT 1 FROM contracts c JOIN milestones m ON m.offer_id = c.offer_id
                WHERE c.project_id = NEW.id AND m.paid_at IS NULL)
       AND NOT EXISTS (SELECT 1 FROM disputes WHERE project_id = NEW.id
                       AND status = 'resolved' AND outcome = 'freelancer') THEN
        RAISE EXCEPTION 'The project still has unpaid milestones' USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS projects_complete_milestones ON projects;
CREATE TRIGGER projects_complete_milestones
    BEFORE UPDATE OF status ON projects
    FOR EACH ROW WHEN (NEW.status = 'completed' AND OLD.status <> 'completed')
    EXECUTE FUNCTION projects_complete_milestones();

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
                -- a milestone was approved and others are left (migration 016)
                OR (OLD.status = 'submitted' AND NEW.status = 'in_progress'
                    AND EXISTS (SELECT 1 FROM contracts c JOIN milestones m ON m.offer_id = c.offer_id
                                 WHERE c.project_id = OLD.id AND m.paid_at IS NULL)
                    AND (SELECT status FROM deliveries WHERE project_id = OLD.id
                          ORDER BY version_no DESC LIMIT 1) = 'approved')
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
