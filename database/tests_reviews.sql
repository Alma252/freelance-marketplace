-- psql -d lab_freelance -v ON_ERROR_STOP=1 -f database/tests_reviews.sql
-- Expected last line: NOTICE:  reviews tests passed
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
    p0 bigint; pr0 bigint; p bigint; pr bigint; r1 bigint;
BEGIN
    INSERT INTO users (first_name, last_name, email, password_hash)
    VALUES ('T', 'Emp', 'rv_emp@example.com', repeat('x', 30)) RETURNING id INTO emp;
    INSERT INTO users (first_name, last_name, email, password_hash)
    VALUES ('T', 'Fl', 'rv_fl@example.com', repeat('x', 30)) RETURNING id INTO fl;
    INSERT INTO users (first_name, last_name, email, password_hash)
    VALUES ('T', 'Other', 'rv_other@example.com', repeat('x', 30)) RETURNING id INTO other;

    -- a project that is still in progress cannot be reviewed
    INSERT INTO projects (employer_id, title, description, pricing_type, budget, status)
    VALUES (emp, 'rv0', 'd', 'fixed', 100, 'open') RETURNING id INTO p0;
    INSERT INTO proposals (project_id, freelancer_id, amount, cover_letter, estimated_days)
    VALUES (p0, fl, 100, 'x', 3) RETURNING id INTO pr0;
    UPDATE proposals SET status = 'accepted' WHERE id = pr0;
    PERFORM pg_temp.expect_fail(format(
        'INSERT INTO reviews (project_id, reviewer_id, reviewee_id, rating, comment)
         VALUES (%s, %s, %s, 5, %L)', p0, emp, fl, 'too early'));

    -- a completed project
    INSERT INTO projects (employer_id, title, description, pricing_type, budget, status)
    VALUES (emp, 'rv', 'd', 'fixed', 100, 'open') RETURNING id INTO p;
    INSERT INTO proposals (project_id, freelancer_id, amount, cover_letter, estimated_days)
    VALUES (p, fl, 100, 'x', 3) RETURNING id INTO pr;
    UPDATE proposals SET status = 'accepted' WHERE id = pr;
    UPDATE projects SET status = 'submitted' WHERE id = p;
    UPDATE projects SET status = 'completed' WHERE id = p;

    -- invalid reviews
    PERFORM pg_temp.expect_fail(format(   -- outsider
        'INSERT INTO reviews (project_id, reviewer_id, reviewee_id, rating, comment)
         VALUES (%s, %s, %s, 5, %L)', p, other, fl, 'x'));
    PERFORM pg_temp.expect_fail(format(   -- right reviewer, wrong reviewee
        'INSERT INTO reviews (project_id, reviewer_id, reviewee_id, rating, comment)
         VALUES (%s, %s, %s, 5, %L)', p, emp, other, 'x'));
    PERFORM pg_temp.expect_fail(format(   -- self review
        'INSERT INTO reviews (project_id, reviewer_id, reviewee_id, rating, comment)
         VALUES (%s, %s, %s, 5, %L)', p, emp, emp, 'x'));
    PERFORM pg_temp.expect_fail(format(   -- rating 0
        'INSERT INTO reviews (project_id, reviewer_id, reviewee_id, rating, comment)
         VALUES (%s, %s, %s, 0, %L)', p, emp, fl, 'x'));
    PERFORM pg_temp.expect_fail(format(   -- rating 6
        'INSERT INTO reviews (project_id, reviewer_id, reviewee_id, rating, comment)
         VALUES (%s, %s, %s, 6, %L)', p, emp, fl, 'x'));
    PERFORM pg_temp.expect_fail(format(   -- blank comment
        'INSERT INTO reviews (project_id, reviewer_id, reviewee_id, rating, comment)
         VALUES (%s, %s, %s, 5, %L)', p, emp, fl, '   '));

    -- valid reviews, one from each party
    INSERT INTO reviews (project_id, reviewer_id, reviewee_id, rating, comment)
    VALUES (p, emp, fl, 5, 'great work') RETURNING id INTO r1;
    INSERT INTO reviews (project_id, reviewer_id, reviewee_id, rating, comment)
    VALUES (p, fl, emp, 4, 'clear requirements');

    -- at most one review per reviewer and project
    PERFORM pg_temp.expect_fail(format(
        'INSERT INTO reviews (project_id, reviewer_id, reviewee_id, rating, comment)
         VALUES (%s, %s, %s, 1, %L)', p, emp, fl, 'second try'));

    -- reviews are permanent
    PERFORM pg_temp.expect_fail(format('UPDATE reviews SET rating = 1 WHERE id = %s', r1));
    PERFORM pg_temp.expect_fail(format('DELETE FROM reviews WHERE id = %s', r1));

    ASSERT (SELECT avg(rating) FROM reviews WHERE reviewee_id = fl) = 5, 'average rating';

    RAISE NOTICE 'reviews tests passed';
END;
$$;

ROLLBACK;