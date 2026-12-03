-- psql -d lab_freelance -v ON_ERROR_STOP=1 -f database/tests_deliveries.sql
-- Expected last line: NOTICE:  deliveries tests passed
BEGIN;

CREATE FUNCTION pg_temp.expect_fail(q text) RETURNS void
LANGUAGE plpgsql AS $$
BEGIN
    BEGIN
        EXECUTE q;
    EXCEPTION WHEN check_violation OR unique_violation THEN
        RETURN;
    END;
    RAISE EXCEPTION 'expected a violation but the statement succeeded: %', q;
END;
$$;

DO $$
DECLARE
    emp bigint; fl bigint; other bigint;
    p bigint; pr bigint; p2 bigint; pr2 bigint;
    d1 bigint; d2 bigint; d3 bigint; rr bigint;
BEGIN
    INSERT INTO users (first_name, last_name, email, password_hash)
    VALUES ('T', 'Emp', 'dl_emp@example.com', repeat('x', 30)) RETURNING id INTO emp;
    INSERT INTO users (first_name, last_name, email, password_hash)
    VALUES ('T', 'Fl', 'dl_fl@example.com', repeat('x', 30)) RETURNING id INTO fl;
    INSERT INTO users (first_name, last_name, email, password_hash)
    VALUES ('T', 'Other', 'dl_other@example.com', repeat('x', 30)) RETURNING id INTO other;

    INSERT INTO projects (employer_id, title, description, pricing_type, budget, status)
    VALUES (emp, 'dl', 'd', 'fixed', 100, 'open') RETURNING id INTO p;

    -- no workspace yet
    PERFORM pg_temp.expect_fail(format(
        'INSERT INTO deliveries (project_id, freelancer_id, version_no, title, description, result_url)
         VALUES (%s, %s, 1, %L, %L, %L)', p, fl, 't', 'd', 'https://x.example'));

    INSERT INTO proposals (project_id, freelancer_id, amount, cover_letter, estimated_days)
    VALUES (p, fl, 100, 'x', 3) RETURNING id INTO pr;
    UPDATE proposals SET status = 'accepted' WHERE id = pr;

    -- wrong freelancer, wrong version, nothing delivered, bad url, inconsistent file columns
    PERFORM pg_temp.expect_fail(format(
        'INSERT INTO deliveries (project_id, freelancer_id, version_no, title, description, result_url)
         VALUES (%s, %s, 1, %L, %L, %L)', p, other, 't', 'd', 'https://x.example'));
    PERFORM pg_temp.expect_fail(format(
        'INSERT INTO deliveries (project_id, freelancer_id, version_no, title, description, result_url)
         VALUES (%s, %s, 3, %L, %L, %L)', p, fl, 't', 'd', 'https://x.example'));
    PERFORM pg_temp.expect_fail(format(
        'INSERT INTO deliveries (project_id, freelancer_id, version_no, title, description)
         VALUES (%s, %s, 1, %L, %L)', p, fl, 't', 'd'));
    PERFORM pg_temp.expect_fail(format(
        'INSERT INTO deliveries (project_id, freelancer_id, version_no, title, description, result_url)
         VALUES (%s, %s, 1, %L, %L, %L)', p, fl, 't', 'd', 'javascript:alert(1)'));
    PERFORM pg_temp.expect_fail(format(
        'INSERT INTO deliveries (project_id, freelancer_id, version_no, title, description, file_path)
         VALUES (%s, %s, 1, %L, %L, %L)', p, fl, 't', 'd', 'a/b.zip'));

    -- version 1
    INSERT INTO deliveries (project_id, freelancer_id, version_no, title, description, result_url)
    VALUES (p, fl, 1, 'v1', 'first', 'https://x.example/1') RETURNING id INTO d1;
    UPDATE projects SET status = 'submitted' WHERE id = p;

    -- only one pending delivery, and the freelancer cannot deliver while submitted
    PERFORM pg_temp.expect_fail(format(
        'INSERT INTO deliveries (project_id, freelancer_id, version_no, title, description, result_url)
         VALUES (%s, %s, 2, %L, %L, %L)', p, fl, 't', 'd', 'https://x.example'));

    -- immutability of the submitted work
    PERFORM pg_temp.expect_fail(format('UPDATE deliveries SET title = ''changed'' WHERE id = %s', d1));
    PERFORM pg_temp.expect_fail(format('UPDATE deliveries SET reviewed_at = now() WHERE id = %s', d1));
    PERFORM pg_temp.expect_fail(format('DELETE FROM deliveries WHERE id = %s', d1));

    -- employer asks for a revision: delivery first, then the request, then the project
    UPDATE deliveries SET status = 'revision_requested', reviewed_at = now() WHERE id = d1;
    PERFORM pg_temp.expect_fail(format(
        'INSERT INTO revision_requests (delivery_id, employer_id, description) VALUES (%s, %s, %L)', d1, other, 'fix'));
    PERFORM pg_temp.expect_fail(format(
        'INSERT INTO revision_requests (delivery_id, employer_id, description) VALUES (%s, %s, %L)', d1, emp, '  '));
    INSERT INTO revision_requests (delivery_id, employer_id, description)
    VALUES (d1, emp, 'please fix the logo') RETURNING id INTO rr;
    PERFORM pg_temp.expect_fail(format(
        'INSERT INTO revision_requests (delivery_id, employer_id, description) VALUES (%s, %s, %L)', d1, emp, 'again'));
    PERFORM pg_temp.expect_fail(format('UPDATE revision_requests SET description = ''x'' WHERE id = %s', rr));
    PERFORM pg_temp.expect_fail(format('DELETE FROM revision_requests WHERE id = %s', rr));
    PERFORM pg_temp.expect_fail(format('UPDATE deliveries SET status = ''pending_review'', reviewed_at = NULL WHERE id = %s', d1));
    UPDATE projects SET status = 'requested_revision' WHERE id = p;

    -- version 2 and approval
    INSERT INTO deliveries (project_id, freelancer_id, version_no, title, description, result_url)
    VALUES (p, fl, 2, 'v2', 'fixed', 'https://x.example/2') RETURNING id INTO d2;
    UPDATE projects SET status = 'submitted' WHERE id = p;
    UPDATE deliveries SET status = 'approved', reviewed_at = now() WHERE id = d2;
    UPDATE projects SET status = 'completed' WHERE id = p;

    -- completed: no more deliveries, approved delivery is final
    PERFORM pg_temp.expect_fail(format(
        'INSERT INTO deliveries (project_id, freelancer_id, version_no, title, description, result_url)
         VALUES (%s, %s, 3, %L, %L, %L)', p, fl, 't', 'd', 'https://x.example'));
    PERFORM pg_temp.expect_fail(format('UPDATE deliveries SET status = ''revision_requested'' WHERE id = %s', d2));

    -- a delivery cannot be reviewed while the project is not "submitted"
    INSERT INTO projects (employer_id, title, description, pricing_type, budget, status)
    VALUES (emp, 'dl2', 'd', 'fixed', 100, 'open') RETURNING id INTO p2;
    INSERT INTO proposals (project_id, freelancer_id, amount, cover_letter, estimated_days)
    VALUES (p2, fl, 100, 'x', 3) RETURNING id INTO pr2;
    UPDATE proposals SET status = 'accepted' WHERE id = pr2;
    INSERT INTO deliveries (project_id, freelancer_id, version_no, title, description, result_url)
    VALUES (p2, fl, 1, 'v1', 'x', 'https://x.example') RETURNING id INTO d3;
    PERFORM pg_temp.expect_fail(format(
        'UPDATE deliveries SET status = ''approved'', reviewed_at = now() WHERE id = %s', d3));

    RAISE NOTICE 'deliveries tests passed';
END;
$$;

ROLLBACK;