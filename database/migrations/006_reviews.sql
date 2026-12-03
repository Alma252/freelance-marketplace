-- Migration 006: reviews and ratings (assignment 5). Run AFTER 005.
--   psql -d lab_freelance -v ON_ERROR_STOP=1 -f database/migrations/006_reviews.sql
-- Safe to run more than once.
BEGIN;

CREATE TABLE IF NOT EXISTS reviews (
    id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    project_id  BIGINT      NOT NULL REFERENCES projects (id),
    reviewer_id BIGINT      NOT NULL REFERENCES users (id),
    reviewee_id BIGINT      NOT NULL REFERENCES users (id),
    rating      SMALLINT    NOT NULL,
    comment     TEXT        NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT reviews_one_per_reviewer UNIQUE (project_id, reviewer_id),
    CONSTRAINT reviews_rating_range CHECK (rating BETWEEN 1 AND 5),
    CONSTRAINT reviews_not_self CHECK (reviewer_id <> reviewee_id),
    CONSTRAINT reviews_comment_not_blank CHECK (char_length(btrim(comment)) > 0),
    CONSTRAINT reviews_comment_max_len CHECK (char_length(comment) <= 2000)
);

CREATE INDEX IF NOT EXISTS reviews_reviewee_idx ON reviews (reviewee_id, created_at DESC);

CREATE OR REPLACE FUNCTION reviews_validate()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    v_employer   BIGINT;
    v_status     project_status;
    v_freelancer BIGINT;
BEGIN
    SELECT employer_id, status INTO v_employer, v_status
      FROM projects WHERE id = NEW.project_id;
    SELECT freelancer_id INTO v_freelancer
      FROM proposals WHERE project_id = NEW.project_id AND status = 'accepted';

    IF v_status IS DISTINCT FROM 'completed' THEN
        RAISE EXCEPTION 'Reviews are only allowed for completed projects (project % is %)',
            NEW.project_id, v_status
            USING ERRCODE = 'check_violation';
    END IF;

    -- the two parties of the project review each other, nobody else
    IF NOT (   (NEW.reviewer_id = v_employer   AND NEW.reviewee_id = v_freelancer)
            OR (NEW.reviewer_id = v_freelancer AND NEW.reviewee_id = v_employer)) THEN
        RAISE EXCEPTION 'A review must be written by one party of the project about the other'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_reviews_validate ON reviews;
CREATE TRIGGER trg_reviews_validate
    BEFORE INSERT ON reviews
    FOR EACH ROW EXECUTE FUNCTION reviews_validate();

DROP TRIGGER IF EXISTS trg_reviews_no_update ON reviews;
CREATE TRIGGER trg_reviews_no_update
    BEFORE UPDATE ON reviews
    FOR EACH ROW EXECUTE FUNCTION history_no_update();

DROP TRIGGER IF EXISTS trg_reviews_no_delete ON reviews;
CREATE TRIGGER trg_reviews_no_delete
    BEFORE DELETE ON reviews
    FOR EACH ROW EXECUTE FUNCTION history_no_delete();

COMMIT;