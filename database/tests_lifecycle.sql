-- =============================================================================
-- Lifecycle tests (assignment 5). Everything runs inside a transaction that is
-- rolled back, so no data is left behind.
--   psql -d lab_freelance -v ON_ERROR_STOP=1 -f database/tests_lifecycle.sql
-- Expected last line: NOTICE:  lifecycle tests passed
-- =============================================================================
BEGIN;

-- runs a statement that MUST fail with a check_violation
CREATE FUNCTION pg_temp.expect_fail(q text) RETURNS void
LANGUAGE plpgsql AS $$
BEGIN
    BEGIN
        EXECUTE q;
    EXCEPTION WHEN check_violation THEN
        RETURN;
    END;
    RAISE EXCEPTION 'expected a check_violation but the statement succeeded: %', q;
END;
$$;

DO $$
DECLARE
    emp bigint; fl bigint; p1 bigint; p2 bigint; pr1 bigint; pr2 bigint;
BEGIN
    INSERT INTO users (first_name, last_name, email, password_hash)
    VALUES ('T', 'Employer', 'lc_emp@example.com', repeat('x', 30)) RETURNING id INTO emp;
    INSERT INTO users (first_name, last_name, email, password_hash)
    VALUES ('T', 'Freelancer', 'lc_fl@example.com', repeat('x', 30)) RETURNING id INTO fl;

    ---------------------------------------------------------------- project 1
    INSERT INTO projects (employer_id, title, description, pricing_type, budget, status)
    VALUES (emp, 'lc1', 'd', 'fixed', 100, 'open') RETURNING id INTO p1;

    -- open cannot jump to submitted / completed
    PERFORM pg_temp.expect_fail(format('UPDATE projects SET status = ''submitted'' WHERE id = %s', p1));
    PERFORM pg_temp.expect_fail(format('UPDATE projects SET status = ''completed'' WHERE id = %s', p1));

    INSERT INTO proposals (project_id, freelancer_id, amount, cover_letter, estimated_days)
    VALUES (p1, fl, 100, 'x', 3) RETURNING id INTO pr1;
    UPDATE proposals SET status = 'accepted' WHERE id = pr1;
    ASSERT (SELECT status::text FROM projects WHERE id = p1) = 'in_progress', 'accept -> in_progress';

    -- in_progress cannot go straight to completed or requested_revision
    PERFORM pg_temp.expect_fail(format('UPDATE projects SET status = ''completed'' WHERE id = %s', p1));
    PERFORM pg_temp.expect_fail(format('UPDATE projects SET status = ''requested_revision'' WHERE id = %s', p1));

    UPDATE projects SET status = 'submitted' WHERE id = p1;
    UPDATE projects SET status = 'requested_revision' WHERE id = p1;
    PERFORM pg_temp.expect_fail(format('UPDATE projects SET status = ''completed'' WHERE id = %s', p1));
    UPDATE projects SET status = 'submitted' WHERE id = p1;
    UPDATE projects SET status = 'completed' WHERE id = p1;

    -- completed is final and frozen
    PERFORM pg_temp.expect_fail(format('UPDATE projects SET status = ''cancelled'' WHERE id = %s', p1));
    PERFORM pg_temp.expect_fail(format('UPDATE projects SET status = ''in_progress'' WHERE id = %s', p1));
    PERFORM pg_temp.expect_fail(format('UPDATE projects SET title = ''changed'' WHERE id = %s', p1));
    PERFORM pg_temp.expect_fail(format('UPDATE projects SET budget = 999 WHERE id = %s', p1));

    ---------------------------------------------------------------- project 2
    INSERT INTO projects (employer_id, title, description, pricing_type, budget, status)
    VALUES (emp, 'lc2', 'd', 'fixed', 100, 'open') RETURNING id INTO p2;
    INSERT INTO proposals (project_id, freelancer_id, amount, cover_letter, estimated_days)
    VALUES (p2, fl, 100, 'x', 3) RETURNING id INTO pr2;
    UPDATE proposals SET status = 'accepted' WHERE id = pr2;
    UPDATE projects SET status = 'submitted' WHERE id = p2;
    UPDATE projects SET status = 'cancelled' WHERE id = p2;   -- employer may cancel
    PERFORM pg_temp.expect_fail(format('UPDATE projects SET status = ''open'' WHERE id = %s', p2));

    RAISE NOTICE 'lifecycle tests passed';
END;
$$;

ROLLBACK;
