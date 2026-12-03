-- Migration 005: deliveries and revision requests (assignment 5)
--   psql -d lab_freelance -v ON_ERROR_STOP=1 -f database/migrations/005_deliveries.sql
-- Safe to run more than once.
BEGIN;

DO $$
BEGIN
    CREATE TYPE delivery_status AS ENUM ('pending_review', 'approved', 'revision_requested');
EXCEPTION WHEN duplicate_object THEN NULL;
END
$$;

CREATE TABLE IF NOT EXISTS deliveries (
    id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    project_id    BIGINT          NOT NULL REFERENCES projects (id),
    freelancer_id BIGINT          NOT NULL REFERENCES users (id),
    version_no    INTEGER         NOT NULL CHECK (version_no >= 1),
    title         VARCHAR(200)    NOT NULL,
    description   TEXT            NOT NULL,
    result_url    VARCHAR(500),
    file_path     VARCHAR(500),   -- relative path inside PRIVATE_MEDIA_ROOT (never public)
    file_name     VARCHAR(255),   -- original file name, for display / download
    file_size     BIGINT,
    status        delivery_status NOT NULL DEFAULT 'pending_review',
    submitted_at  TIMESTAMPTZ     NOT NULL DEFAULT now(),
    reviewed_at   TIMESTAMPTZ,
    CONSTRAINT deliveries_version_unique UNIQUE (project_id, version_no),
    CONSTRAINT deliveries_title_not_blank CHECK (char_length(btrim(title)) > 0),
    CONSTRAINT deliveries_description_not_blank CHECK (char_length(btrim(description)) > 0),
    CONSTRAINT deliveries_has_result CHECK (result_url IS NOT NULL OR file_path IS NOT NULL),
    CONSTRAINT deliveries_url_scheme CHECK (result_url IS NULL OR result_url ~* '^https?://'),
    CONSTRAINT deliveries_file_consistent CHECK (
        (file_path IS NULL) = (file_name IS NULL) AND (file_path IS NULL) = (file_size IS NULL)
    ),
    CONSTRAINT deliveries_file_size_positive CHECK (file_size IS NULL OR file_size > 0),
    CONSTRAINT deliveries_review_time CHECK ((status = 'pending_review') = (reviewed_at IS NULL))
);

-- at most one delivery waits for the employer's decision at any time
CREATE UNIQUE INDEX IF NOT EXISTS deliveries_one_pending_per_project
    ON deliveries (project_id) WHERE status = 'pending_review';

CREATE TABLE IF NOT EXISTS revision_requests (
    id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    delivery_id BIGINT      NOT NULL UNIQUE REFERENCES deliveries (id),
    employer_id BIGINT      NOT NULL REFERENCES users (id),
    description TEXT        NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT revision_description_not_blank CHECK (char_length(btrim(description)) > 0)
);

-- ---------------------------------------------------------------- deliveries
CREATE OR REPLACE FUNCTION deliveries_validate()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    v_status     project_status;
    v_freelancer BIGINT;
    v_last       INTEGER;
BEGIN
    IF TG_OP = 'INSERT' THEN
        SELECT status INTO v_status FROM projects WHERE id = NEW.project_id;
        SELECT freelancer_id INTO v_freelancer
          FROM proposals WHERE project_id = NEW.project_id AND status = 'accepted';

        IF v_freelancer IS NULL OR NEW.freelancer_id <> v_freelancer THEN
            RAISE EXCEPTION 'Only the accepted freelancer can deliver work for project %', NEW.project_id
                USING ERRCODE = 'check_violation';
        END IF;
        IF v_status NOT IN ('in_progress', 'requested_revision') THEN
            RAISE EXCEPTION 'Work cannot be delivered while the project is %', v_status
                USING ERRCODE = 'check_violation';
        END IF;
        IF NEW.status <> 'pending_review' THEN
            RAISE EXCEPTION 'A new delivery must be pending_review'
                USING ERRCODE = 'check_violation';
        END IF;
        SELECT COALESCE(max(version_no), 0) INTO v_last
          FROM deliveries WHERE project_id = NEW.project_id;
        IF NEW.version_no <> v_last + 1 THEN
            RAISE EXCEPTION 'Delivery version must be % (got %)', v_last + 1, NEW.version_no
                USING ERRCODE = 'check_violation';
        END IF;
    ELSE  -- UPDATE: only the review (status + reviewed_at) may change
        IF NEW.project_id    <> OLD.project_id
           OR NEW.freelancer_id <> OLD.freelancer_id
           OR NEW.version_no    <> OLD.version_no
           OR NEW.title         IS DISTINCT FROM OLD.title
           OR NEW.description   IS DISTINCT FROM OLD.description
           OR NEW.result_url    IS DISTINCT FROM OLD.result_url
           OR NEW.file_path     IS DISTINCT FROM OLD.file_path
           OR NEW.file_name     IS DISTINCT FROM OLD.file_name
           OR NEW.file_size     IS DISTINCT FROM OLD.file_size
           OR NEW.submitted_at  IS DISTINCT FROM OLD.submitted_at THEN
            RAISE EXCEPTION 'A delivery cannot be edited after it was submitted'
                USING ERRCODE = 'check_violation';
        END IF;

        IF NEW.status <> OLD.status THEN
            IF NOT (OLD.status = 'pending_review'
                    AND NEW.status IN ('approved', 'revision_requested')) THEN
                RAISE EXCEPTION 'Illegal delivery status change: % -> %', OLD.status, NEW.status
                    USING ERRCODE = 'check_violation';
            END IF;
            SELECT status INTO v_status FROM projects WHERE id = OLD.project_id;
            IF v_status <> 'submitted' THEN
                RAISE EXCEPTION 'A delivery can only be reviewed while the project is submitted (is %)', v_status
                    USING ERRCODE = 'check_violation';
            END IF;
        ELSIF NEW.reviewed_at IS DISTINCT FROM OLD.reviewed_at THEN
            RAISE EXCEPTION 'reviewed_at can only change together with the status'
                USING ERRCODE = 'check_violation';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_deliveries_validate ON deliveries;
CREATE TRIGGER trg_deliveries_validate
    BEFORE INSERT OR UPDATE ON deliveries
    FOR EACH ROW EXECUTE FUNCTION deliveries_validate();

-- ---------------------------------------------------------- revision_requests
CREATE OR REPLACE FUNCTION revision_requests_validate()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    v_delivery_status delivery_status;
    v_project         BIGINT;
    v_employer        BIGINT;
    v_project_status  project_status;
BEGIN
    SELECT status, project_id INTO v_delivery_status, v_project
      FROM deliveries WHERE id = NEW.delivery_id;
    IF v_delivery_status IS DISTINCT FROM 'revision_requested' THEN
        RAISE EXCEPTION 'A revision can only be requested for a delivery marked revision_requested'
            USING ERRCODE = 'check_violation';
    END IF;
    SELECT employer_id, status INTO v_employer, v_project_status
      FROM projects WHERE id = v_project;
    IF NEW.employer_id <> v_employer THEN
        RAISE EXCEPTION 'Only the project owner can request a revision'
            USING ERRCODE = 'check_violation';
    END IF;
    IF v_project_status <> 'submitted' THEN
        RAISE EXCEPTION 'A revision can only be requested while the project is submitted'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_revision_requests_validate ON revision_requests;
CREATE TRIGGER trg_revision_requests_validate
    BEFORE INSERT ON revision_requests
    FOR EACH ROW EXECUTE FUNCTION revision_requests_validate();

-- ------------------------------------------------------ history is permanent
CREATE OR REPLACE FUNCTION history_no_delete()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION 'Rows of % cannot be deleted', TG_TABLE_NAME USING ERRCODE = 'check_violation';
END;
$$;

CREATE OR REPLACE FUNCTION history_no_update()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION 'Rows of % cannot be changed', TG_TABLE_NAME USING ERRCODE = 'check_violation';
END;
$$;

DROP TRIGGER IF EXISTS trg_deliveries_no_delete ON deliveries;
CREATE TRIGGER trg_deliveries_no_delete
    BEFORE DELETE ON deliveries
    FOR EACH ROW EXECUTE FUNCTION history_no_delete();

DROP TRIGGER IF EXISTS trg_revision_requests_no_delete ON revision_requests;
CREATE TRIGGER trg_revision_requests_no_delete
    BEFORE DELETE ON revision_requests
    FOR EACH ROW EXECUTE FUNCTION history_no_delete();

DROP TRIGGER IF EXISTS trg_revision_requests_no_update ON revision_requests;
CREATE TRIGGER trg_revision_requests_no_update
    BEFORE UPDATE ON revision_requests
    FOR EACH ROW EXECUTE FUNCTION history_no_update();

COMMIT;