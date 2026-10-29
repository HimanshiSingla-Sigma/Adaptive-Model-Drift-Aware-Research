-- AMDA: private schema for the MLflow tracking and model registry tables (2026-10-29).
-- Run once, after 20261029_production_hardening.sql. Idempotent; creates nothing but the empty schema.
--
-- MLflow creates and migrates its own tables in this schema the first time the backend starts with
--   MLFLOW_TRACKING_URI=postgresql://...?options=-csearch_path%3Dmlflow
-- The schema is not exposed through Supabase's REST API (only `public` is), and the public roles get no access:
-- only the database user in that URI (the backend) reads and writes it.

CREATE SCHEMA IF NOT EXISTS mlflow;

REVOKE ALL ON SCHEMA mlflow FROM PUBLIC, anon, authenticated;
ALTER DEFAULT PRIVILEGES IN SCHEMA mlflow REVOKE ALL ON TABLES FROM PUBLIC, anon, authenticated;
ALTER DEFAULT PRIVILEGES IN SCHEMA mlflow REVOKE ALL ON SEQUENCES FROM PUBLIC, anon, authenticated;
