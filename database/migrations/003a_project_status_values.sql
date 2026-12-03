-- =============================================================================
-- Marketplace Freelance  |  Migration 003a: new project statuses
-- Assignment 5 (delivery / revision cycle)
--
-- IMPORTANT: run this file ON ITS OWN and BEFORE 003b. It has no BEGIN/COMMIT on
-- purpose: a new enum value cannot be used until the statement that added it has
-- been committed.
--   psql -d lab_freelance -v ON_ERROR_STOP=1 -f database/migrations/003a_project_status_values.sql
-- Safe to run more than once.
-- If schema.sql is re-run, re-run 002, 003a, 003b (in this order).
-- =============================================================================

ALTER TYPE project_status ADD VALUE IF NOT EXISTS 'submitted'          AFTER 'in_progress';
ALTER TYPE project_status ADD VALUE IF NOT EXISTS 'requested_revision' AFTER 'submitted';
