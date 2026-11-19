-- Runs once, on first init of an empty data volume (docker-entrypoint-initdb.d).
-- To re-run: docker compose down -v && docker compose up -d --wait db

-- Dev database (created by POSTGRES_DB): enable pgvector.
\connect trail
CREATE EXTENSION IF NOT EXISTS vector;

-- Test database used by pytest (TEST_DATABASE_URL).
CREATE DATABASE trail_test OWNER trail;
\connect trail_test
CREATE EXTENSION IF NOT EXISTS vector;
