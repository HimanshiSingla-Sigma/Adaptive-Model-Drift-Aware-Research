-- AMDA: dedicated database user for MLflow (2026-10-29). Run after 20261029_mlflow_schema.sql.
--
-- Why: Supabase's connection pooler ignores the `options=-csearch_path=...` part of a connection string, so MLflow
-- connected as `postgres` would create its tables in `public` (one of them is named model_versions, like AMDA's own
-- table). A per-role search_path is applied by Postgres itself, so this user always works inside schema `mlflow`,
-- and it has no privileges on AMDA's tables.
--
-- Before running: replace CHANGE_ME_STRONG_PASSWORD with a long random password (letters and digits only avoids
-- URL-encoding). Do not commit the real password; it goes only into MLFLOW_TRACKING_URI in .env:
--   postgresql://mlflow_user.<project-ref>:<password>@aws-0-<region>.pooler.supabase.com:5432/postgres

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'mlflow_user') THEN
    CREATE ROLE mlflow_user LOGIN PASSWORD 'CHANGE_ME_STRONG_PASSWORD';
  END IF;
END $$;

ALTER ROLE mlflow_user SET search_path = mlflow;
GRANT USAGE, CREATE ON SCHEMA mlflow TO mlflow_user;
-- Tables MLflow creates are owned by mlflow_user; the public roles stay locked out of schema mlflow.
REVOKE ALL ON SCHEMA mlflow FROM PUBLIC, anon, authenticated;
