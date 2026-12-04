-- Migration 007: professional profile (assignment 5, optional feature 7.2)
--   psql -d lab_freelance -v ON_ERROR_STOP=1 -f database/migrations/007_professional_profile.sql
-- Works on top of schema.sql, which already has portfolio_items and certificates
-- (both belong to a profile: profile_id -> profiles_user.id). Safe to run more than once.
BEGIN;

-- ------------------------------------------------------------ profile columns
ALTER TABLE profiles_user
    ADD COLUMN IF NOT EXISTS avatar_path  VARCHAR(500),
    ADD COLUMN IF NOT EXISTS hourly_rate  NUMERIC(12,2)
        CHECK (hourly_rate IS NULL OR hourly_rate > 0),
    ADD COLUMN IF NOT EXISTS availability VARCHAR(20) NOT NULL DEFAULT 'available'
        CHECK (availability IN ('available', 'limited', 'unavailable'));

-- ----------------------------------------- portfolio_items (already exists)
ALTER TABLE portfolio_items ADD COLUMN IF NOT EXISTS image_path VARCHAR(500);

-- NOT VALID: the rules apply to new and changed rows, old (seed) rows are not rejected
ALTER TABLE portfolio_items DROP CONSTRAINT IF EXISTS portfolio_items_url_scheme;
ALTER TABLE portfolio_items ADD CONSTRAINT portfolio_items_url_scheme
    CHECK (project_url IS NULL OR project_url ~* '^https?://') NOT VALID;
ALTER TABLE portfolio_items DROP CONSTRAINT IF EXISTS portfolio_items_description_not_blank;
ALTER TABLE portfolio_items ADD CONSTRAINT portfolio_items_description_not_blank
    CHECK (description IS NULL OR btrim(description) <> '') NOT VALID;

-- ------------------------------------------- certificates (already exists)
ALTER TABLE certificates DROP CONSTRAINT IF EXISTS certificates_url_scheme;
ALTER TABLE certificates ADD CONSTRAINT certificates_url_scheme
    CHECK (credential_url IS NULL OR credential_url ~* '^https?://') NOT VALID;

-- ------------------------------------------------------------ work history
CREATE TABLE IF NOT EXISTS work_experiences (
    id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    profile_id  BIGINT       NOT NULL REFERENCES profiles_user (id) ON DELETE CASCADE,
    position    VARCHAR(150) NOT NULL,
    company     VARCHAR(150) NOT NULL,
    start_year  SMALLINT     NOT NULL,
    start_month SMALLINT     NOT NULL,
    end_year    SMALLINT,                      -- NULL = still working there
    end_month   SMALLINT,
    description TEXT,
    created_at  TIMESTAMPTZ  NOT NULL DEFAULT now(),
    CONSTRAINT work_position_not_blank CHECK (btrim(position) <> ''),
    CONSTRAINT work_company_not_blank CHECK (btrim(company) <> ''),
    CONSTRAINT work_start_valid CHECK (start_year BETWEEN 1950 AND 2100 AND start_month BETWEEN 1 AND 12),
    CONSTRAINT work_end_pair CHECK ((end_year IS NULL) = (end_month IS NULL)),
    CONSTRAINT work_end_valid CHECK (
        end_year IS NULL OR (
            end_year BETWEEN 1950 AND 2100 AND end_month BETWEEN 1 AND 12
            AND end_year * 12 + end_month >= start_year * 12 + start_month
        )
    )
);
CREATE INDEX IF NOT EXISTS work_experiences_profile_idx ON work_experiences (profile_id);

-- --------------------------------------------------------- education history
CREATE TABLE IF NOT EXISTS educations (
    id             BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    profile_id     BIGINT       NOT NULL REFERENCES profiles_user (id) ON DELETE CASCADE,
    school         VARCHAR(150) NOT NULL,
    degree         VARCHAR(150) NOT NULL,
    field_of_study VARCHAR(150),
    start_year     SMALLINT     NOT NULL,
    end_year       SMALLINT,                   -- NULL = still studying
    created_at     TIMESTAMPTZ  NOT NULL DEFAULT now(),
    CONSTRAINT education_school_not_blank CHECK (btrim(school) <> ''),
    CONSTRAINT education_degree_not_blank CHECK (btrim(degree) <> ''),
    CONSTRAINT education_years_valid CHECK (
        start_year BETWEEN 1950 AND 2100
        AND (end_year IS NULL OR (end_year BETWEEN 1950 AND 2100 AND end_year >= start_year))
    )
);
CREATE INDEX IF NOT EXISTS educations_profile_idx ON educations (profile_id);

-- ------------------------------------------- shared rules (4 tables)
-- an item never moves to another profile, and each profile has a maximum number
-- of rows per table (the limit is the trigger argument; admins cannot have a
-- profile at all, see profiles_user_validate)
CREATE OR REPLACE FUNCTION profile_items_validate()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    v_max   INTEGER := TG_ARGV[0]::INTEGER;
    v_count BIGINT;
BEGIN
    IF TG_OP = 'INSERT' THEN
        EXECUTE format('SELECT count(*) FROM %I WHERE profile_id = $1', TG_TABLE_NAME)
           INTO v_count USING NEW.profile_id;
        IF v_count >= v_max THEN
            RAISE EXCEPTION 'At most % rows of % are allowed per profile', v_max, TG_TABLE_NAME
                USING ERRCODE = 'check_violation';
        END IF;
    ELSIF NEW.profile_id <> OLD.profile_id THEN
        RAISE EXCEPTION 'The owner of a profile item cannot be changed'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_portfolio_items_validate ON portfolio_items;
CREATE TRIGGER trg_portfolio_items_validate
    BEFORE INSERT OR UPDATE ON portfolio_items
    FOR EACH ROW EXECUTE FUNCTION profile_items_validate(20);

DROP TRIGGER IF EXISTS trg_work_experiences_validate ON work_experiences;
CREATE TRIGGER trg_work_experiences_validate
    BEFORE INSERT OR UPDATE ON work_experiences
    FOR EACH ROW EXECUTE FUNCTION profile_items_validate(15);

DROP TRIGGER IF EXISTS trg_educations_validate ON educations;
CREATE TRIGGER trg_educations_validate
    BEFORE INSERT OR UPDATE ON educations
    FOR EACH ROW EXECUTE FUNCTION profile_items_validate(10);

DROP TRIGGER IF EXISTS trg_certificates_validate ON certificates;
CREATE TRIGGER trg_certificates_validate
    BEFORE INSERT OR UPDATE ON certificates
    FOR EACH ROW EXECUTE FUNCTION profile_items_validate(20);

COMMIT;