-- =============================================================================
-- Marketplace Freelance  |  Migration 014: wallet and escrow (simulated payment)
-- Optional features, section 10. Run AFTER 013. Safe to run more than once.
--
-- Money can only move in two ways:
--   1. a row in wallet_transactions (append-only ledger); its trigger is the only
--      thing that may change a balance, and a balance can never become negative
--   2. the status of an escrow; its triggers write the ledger rows
--        new row (held)   -> the amount leaves the employer's wallet
--        held -> released -> it arrives in the freelancer's wallet
--        held -> refunded -> it returns to the employer
-- Completing a project releases its escrow, cancelling it refunds the escrow.
-- =============================================================================

BEGIN;

CREATE TABLE IF NOT EXISTS wallets (
    user_id BIGINT PRIMARY KEY REFERENCES users (id),
    balance NUMERIC(14,2) NOT NULL DEFAULT 0,
    CONSTRAINT wallets_balance_not_negative CHECK (balance >= 0)
);

CREATE TABLE IF NOT EXISTS escrows (
    id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    contract_id BIGINT        NOT NULL REFERENCES contracts (id),
    amount      NUMERIC(14,2) NOT NULL,
    status      VARCHAR(10)   NOT NULL DEFAULT 'held',
    created_at  TIMESTAMPTZ   NOT NULL DEFAULT now(),
    closed_at   TIMESTAMPTZ,
    CONSTRAINT escrows_once            UNIQUE (contract_id),
    CONSTRAINT escrows_status          CHECK (status IN ('held', 'released', 'refunded')),
    CONSTRAINT escrows_amount_positive CHECK (amount > 0)
);

CREATE TABLE IF NOT EXISTS wallet_transactions (
    id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id       BIGINT        NOT NULL REFERENCES users (id),
    kind          VARCHAR(10)   NOT NULL,
    amount        NUMERIC(14,2) NOT NULL,          -- signed: + comes in, - goes out
    balance_after NUMERIC(14,2) NOT NULL,          -- set by the trigger
    contract_id   BIGINT        REFERENCES contracts (id),
    created_at    TIMESTAMPTZ   NOT NULL DEFAULT now(),
    CONSTRAINT wallet_transactions_kind CHECK (
           (kind = 'deposit'  AND amount > 0 AND contract_id IS NULL)
        OR (kind = 'withdraw' AND amount < 0 AND contract_id IS NULL)
        OR (kind = 'hold'     AND amount < 0 AND contract_id IS NOT NULL)
        OR (kind IN ('release', 'refund') AND amount > 0 AND contract_id IS NOT NULL))
);
CREATE INDEX IF NOT EXISTS wallet_transactions_user_idx
    ON wallet_transactions (user_id, id DESC);

-- ---------------------------------------------------------------- the ledger
CREATE OR REPLACE FUNCTION wallet_transactions_apply()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    IF is_admin(NEW.user_id) THEN
        RAISE EXCEPTION 'An admin has no wallet' USING ERRCODE = 'check_violation';
    END IF;
    INSERT INTO wallets (user_id) VALUES (NEW.user_id) ON CONFLICT (user_id) DO NOTHING;
    UPDATE wallets SET balance = balance + NEW.amount
     WHERE user_id = NEW.user_id
    RETURNING balance INTO NEW.balance_after;      -- CHECK refuses a negative balance
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS wallet_transactions_apply ON wallet_transactions;
CREATE TRIGGER wallet_transactions_apply
    BEFORE INSERT ON wallet_transactions
    FOR EACH ROW EXECUTE FUNCTION wallet_transactions_apply();

DROP TRIGGER IF EXISTS wallet_transactions_no_change ON wallet_transactions;
CREATE TRIGGER wallet_transactions_no_change
    BEFORE UPDATE OR DELETE ON wallet_transactions
    FOR EACH ROW EXECUTE FUNCTION history_no_delete();

CREATE OR REPLACE FUNCTION wallets_guard()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    -- depth 1 = a direct statement; the ledger trigger runs one level deeper
    IF pg_trigger_depth() < 2 THEN
        RAISE EXCEPTION 'A balance changes only through wallet_transactions'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS wallets_guard ON wallets;
CREATE TRIGGER wallets_guard
    BEFORE INSERT OR UPDATE ON wallets
    FOR EACH ROW EXECUTE FUNCTION wallets_guard();

-- -------------------------------------------------------------------- escrow
CREATE OR REPLACE FUNCTION escrows_validate()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    v_amount NUMERIC;
    v_status TEXT;
BEGIN
    SELECT o.amount, p.status::TEXT INTO v_amount, v_status
      FROM contracts c
      JOIN offers o   ON o.id = c.offer_id
      JOIN projects p ON p.id = c.project_id
     WHERE c.id = NEW.contract_id;

    IF TG_OP = 'INSERT' THEN
        IF NEW.status <> 'held' OR NEW.amount IS DISTINCT FROM v_amount THEN
            RAISE EXCEPTION 'A new escrow holds exactly the amount of the contract'
                USING ERRCODE = 'check_violation';
        END IF;
    ELSE
        IF OLD.status <> 'held' OR NEW.status NOT IN ('released', 'refunded')
           OR (NEW.contract_id, NEW.amount, NEW.created_at)
              IS DISTINCT FROM (OLD.contract_id, OLD.amount, OLD.created_at) THEN
            RAISE EXCEPTION 'A held escrow can only be released or refunded, once'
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

DROP TRIGGER IF EXISTS escrows_validate ON escrows;
CREATE TRIGGER escrows_validate
    BEFORE INSERT OR UPDATE ON escrows
    FOR EACH ROW EXECUTE FUNCTION escrows_validate();

DROP TRIGGER IF EXISTS escrows_no_delete ON escrows;
CREATE TRIGGER escrows_no_delete
    BEFORE DELETE ON escrows
    FOR EACH ROW EXECUTE FUNCTION history_no_delete();

CREATE OR REPLACE FUNCTION escrows_move_money()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    v_employer   BIGINT;
    v_freelancer BIGINT;
BEGIN
    SELECT p.employer_id, pr.freelancer_id INTO v_employer, v_freelancer
      FROM contracts c
      JOIN projects p   ON p.id = c.project_id
      JOIN offers o     ON o.id = c.offer_id
      JOIN proposals pr ON pr.id = o.proposal_id
     WHERE c.id = NEW.contract_id;

    INSERT INTO wallet_transactions (user_id, kind, amount, contract_id)
    VALUES (
        CASE WHEN NEW.status = 'released' THEN v_freelancer ELSE v_employer END,
        CASE NEW.status WHEN 'held' THEN 'hold' WHEN 'released' THEN 'release' ELSE 'refund' END,
        CASE WHEN NEW.status = 'held' THEN -NEW.amount ELSE NEW.amount END,
        NEW.contract_id);
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS escrows_move_money ON escrows;
CREATE TRIGGER escrows_move_money
    AFTER INSERT OR UPDATE ON escrows
    FOR EACH ROW EXECUTE FUNCTION escrows_move_money();

-- ------------------------------------------------- the project decides the money
CREATE OR REPLACE FUNCTION projects_protect_escrow()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    -- work has been handed in: the employer cannot cancel and take the money back
    IF EXISTS (SELECT 1 FROM escrows e JOIN contracts c ON c.id = e.contract_id
                WHERE c.project_id = NEW.id AND e.status = 'held')
       AND EXISTS (SELECT 1 FROM deliveries WHERE project_id = NEW.id) THEN
        RAISE EXCEPTION 'Work was delivered while money is held: the project cannot be cancelled'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS projects_protect_escrow ON projects;
CREATE TRIGGER projects_protect_escrow
    BEFORE UPDATE OF status ON projects
    FOR EACH ROW WHEN (NEW.status = 'cancelled' AND OLD.status <> 'cancelled')
    EXECUTE FUNCTION projects_protect_escrow();

CREATE OR REPLACE FUNCTION projects_close_escrow()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    UPDATE escrows e
       SET status = CASE WHEN NEW.status = 'completed' THEN 'released' ELSE 'refunded' END
      FROM contracts c
     WHERE c.id = e.contract_id AND c.project_id = NEW.id AND e.status = 'held';
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS projects_close_escrow ON projects;
CREATE TRIGGER projects_close_escrow
    AFTER UPDATE OF status ON projects
    FOR EACH ROW WHEN (NEW.status IN ('completed', 'cancelled') AND OLD.status <> NEW.status)
    EXECUTE FUNCTION projects_close_escrow();

COMMIT;
