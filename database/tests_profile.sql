-- psql -d lab_freelance -v ON_ERROR_STOP=1 -f database/tests_profile.sql
-- Expected last line: NOTICE:  profile tests passed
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
    u bigint; u2 bigint; adm bigint; prof bigint; prof2 bigint; item bigint; i int;
BEGIN
    INSERT INTO users (first_name, last_name, email, password_hash)
    VALUES ('T', 'Pf', 'pf_user@example.com', repeat('x', 30)) RETURNING id INTO u;
    INSERT INTO users (first_name, last_name, email, password_hash)
    VALUES ('T', 'Pf2', 'pf_user2@example.com', repeat('x', 30)) RETURNING id INTO u2;
    INSERT INTO users (first_name, last_name, email, password_hash)
    VALUES ('T', 'Adm', 'pf_admin@example.com', repeat('x', 30)) RETURNING id INTO adm;
    INSERT INTO admins (user_id, granted_at) VALUES (adm, now());

    INSERT INTO profiles_user (user_id) VALUES (u) RETURNING id INTO prof;
    INSERT INTO profiles_user (user_id) VALUES (u2) RETURNING id INTO prof2;
    PERFORM pg_temp.expect_fail(format('INSERT INTO profiles_user (user_id) VALUES (%s)', adm));

    -- new profile columns
    ASSERT (SELECT availability FROM profiles_user WHERE id = prof) = 'available', 'default availability';
    PERFORM pg_temp.expect_fail(format('UPDATE profiles_user SET availability = ''sometimes'' WHERE id = %s', prof));
    PERFORM pg_temp.expect_fail(format('UPDATE profiles_user SET hourly_rate = 0 WHERE id = %s', prof));
    PERFORM pg_temp.expect_fail(format('UPDATE profiles_user SET hourly_rate = -5 WHERE id = %s', prof));
    UPDATE profiles_user SET hourly_rate = 250000, availability = 'limited' WHERE id = prof;

    -- portfolio
    INSERT INTO portfolio_items (profile_id, title, description, project_url)
    VALUES (prof, 'Shop', 'An online shop', 'https://example.com') RETURNING id INTO item;
    INSERT INTO portfolio_items (profile_id, title) VALUES (prof, 'Only a title');
    PERFORM pg_temp.expect_fail(format(
        'INSERT INTO portfolio_items (profile_id, title, project_url) VALUES (%s, %L, %L)',
        prof, 't', 'javascript:alert(1)'));
    PERFORM pg_temp.expect_fail(format(
        'INSERT INTO portfolio_items (profile_id, title) VALUES (%s, %L)', prof, '   '));

    -- work history
    INSERT INTO work_experiences (profile_id, position, company, start_year, start_month)
    VALUES (prof, 'Dev', 'Acme', 2020, 3);
    INSERT INTO work_experiences (profile_id, position, company, start_year, start_month, end_year, end_month)
    VALUES (prof, 'Intern', 'Beta', 2018, 1, 2019, 12);
    PERFORM pg_temp.expect_fail(format(      -- ends before it starts
        'INSERT INTO work_experiences (profile_id, position, company, start_year, start_month, end_year, end_month)
         VALUES (%s, %L, %L, 2020, 5, 2020, 4)', prof, 'p', 'c'));
    PERFORM pg_temp.expect_fail(format(      -- end year without end month
        'INSERT INTO work_experiences (profile_id, position, company, start_year, start_month, end_year)
         VALUES (%s, %L, %L, 2020, 5, 2021)', prof, 'p', 'c'));
    PERFORM pg_temp.expect_fail(format(      -- month 13
        'INSERT INTO work_experiences (profile_id, position, company, start_year, start_month)
         VALUES (%s, %L, %L, 2020, 13)', prof, 'p', 'c'));

    -- education
    INSERT INTO educations (profile_id, school, degree, start_year, end_year) VALUES (prof, 'Uni', 'BSc', 2015, 2019);
    INSERT INTO educations (profile_id, school, degree, start_year) VALUES (prof, 'Uni', 'MSc', 2023);
    PERFORM pg_temp.expect_fail(format(
        'INSERT INTO educations (profile_id, school, degree, start_year, end_year) VALUES (%s, %L, %L, 2020, 2019)',
        prof, 's', 'd'));

    -- certificates
    INSERT INTO certificates (profile_id, title, issuer, issued_date, expires_date)
    VALUES (prof, 'AWS', 'Amazon', '2022-01-01', '2025-01-01');
    PERFORM pg_temp.expect_fail(format(
        'INSERT INTO certificates (profile_id, title, issuer, issued_date, expires_date) VALUES (%s, %L, %L, %L, %L)',
        prof, 'n', 'i', '2022-01-01', '2021-01-01'));
    PERFORM pg_temp.expect_fail(format(
        'INSERT INTO certificates (profile_id, title, issuer, issued_date, credential_url) VALUES (%s, %L, %L, %L, %L)',
        prof, 'n', 'i', '2022-01-01', 'ftp://x'));

    -- an item cannot move to another profile
    PERFORM pg_temp.expect_fail(format('UPDATE portfolio_items SET profile_id = %s WHERE id = %s', prof2, item));

    -- per-profile limit (20 certificates; one exists already)
    FOR i IN 1..19 LOOP
        INSERT INTO certificates (profile_id, title, issuer, issued_date)
        VALUES (prof, 'c' || i, 'issuer', '2020-01-01');
    END LOOP;
    PERFORM pg_temp.expect_fail(format(
        'INSERT INTO certificates (profile_id, title, issuer, issued_date) VALUES (%s, %L, %L, %L)',
        prof, 'one too many', 'i', '2020-01-01'));

    RAISE NOTICE 'profile tests passed';
END;
$$;

ROLLBACK;