-- psql -d lab_freelance -v ON_ERROR_STOP=1 -f database/tests_messages.sql
-- Expected last line: NOTICE:  messages tests passed
BEGIN;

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
    emp bigint; fl bigint; other bigint; p bigint; pr bigint; m bigint;
BEGIN
    INSERT INTO users (first_name, last_name, email, password_hash)
    VALUES ('T', 'Emp', 'ms_emp@example.com', repeat('x', 30)) RETURNING id INTO emp;
    INSERT INTO users (first_name, last_name, email, password_hash)
    VALUES ('T', 'Fl', 'ms_fl@example.com', repeat('x', 30)) RETURNING id INTO fl;
    INSERT INTO users (first_name, last_name, email, password_hash)
    VALUES ('T', 'Other', 'ms_other@example.com', repeat('x', 30)) RETURNING id INTO other;

    INSERT INTO projects (employer_id, title, description, pricing_type, budget, status)
    VALUES (emp, 'ms', 'd', 'fixed', 100, 'open') RETURNING id INTO p;

    -- no accepted proposal yet -> no workspace -> no messages
    PERFORM pg_temp.expect_fail(format(
        'INSERT INTO messages (project_id, sender_id, body) VALUES (%s, %s, %L)', p, emp, 'hi'));

    INSERT INTO proposals (project_id, freelancer_id, amount, cover_letter, estimated_days)
    VALUES (p, fl, 100, 'x', 3) RETURNING id INTO pr;
    UPDATE proposals SET status = 'accepted' WHERE id = pr;

    -- both participants can write
    INSERT INTO messages (project_id, sender_id, body) VALUES (p, emp, 'hello') RETURNING id INTO m;
    INSERT INTO messages (project_id, sender_id, body) VALUES (p, fl, 'hi back');

    -- outsider, blank body, too long
    PERFORM pg_temp.expect_fail(format(
        'INSERT INTO messages (project_id, sender_id, body) VALUES (%s, %s, %L)', p, other, 'x'));
    PERFORM pg_temp.expect_fail(format(
        'INSERT INTO messages (project_id, sender_id, body) VALUES (%s, %s, %L)', p, emp, '   '));
    PERFORM pg_temp.expect_fail(format(
        'INSERT INTO messages (project_id, sender_id, body) VALUES (%s, %s, %L)', p, emp, repeat('a', 2001)));

    -- immutability
    PERFORM pg_temp.expect_fail(format('UPDATE messages SET body = ''edited'' WHERE id = %s', m));
    PERFORM pg_temp.expect_fail(format('UPDATE messages SET sender_id = %s WHERE id = %s', fl, m));
    PERFORM pg_temp.expect_fail(format('DELETE FROM messages WHERE id = %s', m));

    -- read_at: NULL -> value is allowed once, then frozen
    UPDATE messages SET read_at = now() WHERE id = m;
    PERFORM pg_temp.expect_fail(format('UPDATE messages SET read_at = NULL WHERE id = %s', m));

    -- still allowed while submitted, closed once completed
    UPDATE projects SET status = 'submitted' WHERE id = p;
    INSERT INTO messages (project_id, sender_id, body) VALUES (p, emp, 'still open');
    UPDATE projects SET status = 'completed' WHERE id = p;
    PERFORM pg_temp.expect_fail(format(
        'INSERT INTO messages (project_id, sender_id, body) VALUES (%s, %s, %L)', p, emp, 'too late'));

    RAISE NOTICE 'messages tests passed';
END;
$$;

ROLLBACK;