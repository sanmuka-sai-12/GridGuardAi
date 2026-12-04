-- GridGuardAI Phase 1 PostgreSQL Role & Schema Least-Privilege Migration
-- Review carefully BEFORE applying. Pass passwords via psql -v variables; never hardcode secrets.
-- Example execution (only AFTER approval):
--   psql -v ON_ERROR_STOP=1 -v runtime_pw=... -v ingest_pw=... -v readonly_pw=... -v migrator_pw=... -f security/sql/001_roles_and_schema_privileges.sql

BEGIN;

-- 1. Create least-privilege roles idempotently (no SUPERUSER, no CREATEDB, no CREATEROLE, no BYPASSRLS)
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gridguard_runtime') THEN
        CREATE ROLE gridguard_runtime LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS NOREPLICATION;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gridguard_ingest') THEN
        CREATE ROLE gridguard_ingest LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS NOREPLICATION;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gridguard_readonly') THEN
        CREATE ROLE gridguard_readonly LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS NOREPLICATION;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gridguard_migrator') THEN
        CREATE ROLE gridguard_migrator LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS NOREPLICATION;
    END IF;
END
$$;

ALTER ROLE gridguard_runtime WITH PASSWORD :'runtime_pw';
ALTER ROLE gridguard_ingest WITH PASSWORD :'ingest_pw';
ALTER ROLE gridguard_readonly WITH PASSWORD :'readonly_pw';
ALTER ROLE gridguard_migrator WITH PASSWORD :'migrator_pw';

-- 2. Harden database & PUBLIC privileges
REVOKE ALL ON DATABASE gridguard FROM PUBLIC;
GRANT CONNECT ON DATABASE gridguard TO gridguard_runtime, gridguard_ingest, gridguard_readonly, gridguard_migrator;
-- Only migrator (and admin) can create schemas in gridguard for Alembic DDL
GRANT CREATE ON DATABASE gridguard TO gridguard_migrator;

REVOKE CREATE ON SCHEMA public FROM PUBLIC;
REVOKE ALL ON SCHEMA catalog, energy, gridguard, metadata, pipeline, quality FROM PUBLIC;

-- 3. Transfer schema, table, and sequence ownership to dedicated DDL migrator role
ALTER SCHEMA catalog OWNER TO gridguard_migrator;
ALTER SCHEMA energy OWNER TO gridguard_migrator;
ALTER SCHEMA gridguard OWNER TO gridguard_migrator;
ALTER SCHEMA metadata OWNER TO gridguard_migrator;
ALTER SCHEMA pipeline OWNER TO gridguard_migrator;
ALTER SCHEMA quality OWNER TO gridguard_migrator;

ALTER TABLE catalog.column_dictionaries OWNER TO gridguard_migrator;
ALTER TABLE catalog.dataset_schemas OWNER TO gridguard_migrator;
ALTER TABLE catalog.units OWNER TO gridguard_migrator;
ALTER TABLE energy.equipment_references OWNER TO gridguard_migrator;
ALTER TABLE energy.published_operational_summaries OWNER TO gridguard_migrator;
ALTER TABLE gridguard.optimization_results OWNER TO gridguard_migrator;
ALTER TABLE gridguard.scenarios OWNER TO gridguard_migrator;
ALTER TABLE gridguard.simulation_records OWNER TO gridguard_migrator;
ALTER TABLE metadata.logical_datasets OWNER TO gridguard_migrator;
ALTER TABLE metadata.source_files OWNER TO gridguard_migrator;
ALTER TABLE pipeline.execution_logs OWNER TO gridguard_migrator;
ALTER TABLE pipeline.pipeline_runs OWNER TO gridguard_migrator;
ALTER TABLE pipeline.task_runs OWNER TO gridguard_migrator;
ALTER TABLE quality.duplicate_groups OWNER TO gridguard_migrator;
ALTER TABLE quality.profiling_summaries OWNER TO gridguard_migrator;
ALTER TABLE quality.quarantine_summaries OWNER TO gridguard_migrator;
ALTER TABLE quality.validation_results OWNER TO gridguard_migrator;
ALTER TABLE public.alembic_version OWNER TO gridguard_migrator;

-- 4. Revoke prior implicit defaults across schemas
REVOKE ALL ON ALL TABLES IN SCHEMA catalog, energy, gridguard, metadata, pipeline, quality FROM PUBLIC, gridguard_runtime, gridguard_ingest, gridguard_readonly;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA catalog, energy, gridguard, metadata, pipeline, quality FROM PUBLIC, gridguard_runtime, gridguard_ingest, gridguard_readonly;
REVOKE ALL ON TABLE public.alembic_version FROM PUBLIC, gridguard_runtime, gridguard_ingest, gridguard_readonly;

-- 5. Schema USAGE grants
GRANT USAGE, CREATE ON SCHEMA catalog, energy, gridguard, metadata, pipeline, quality TO gridguard_migrator;
GRANT ALL PRIVILEGES ON ALL TABLES IN SCHEMA catalog, energy, gridguard, metadata, pipeline, quality TO gridguard_migrator;
GRANT ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA catalog, energy, gridguard, metadata, pipeline, quality TO gridguard_migrator;
GRANT USAGE ON SCHEMA public TO gridguard_migrator;
GRANT ALL PRIVILEGES ON TABLE public.alembic_version TO gridguard_migrator;

-- 6. gridguard_runtime: required DML across operational pipeline schemas (NO DELETE, NO TRUNCATE, NO DDL)
GRANT USAGE ON SCHEMA catalog, energy, gridguard, metadata, pipeline, quality TO gridguard_runtime;
GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA catalog, energy, gridguard, metadata, pipeline, quality TO gridguard_runtime;
GRANT USAGE, SELECT, UPDATE ON ALL SEQUENCES IN SCHEMA catalog, energy, gridguard, metadata, pipeline, quality TO gridguard_runtime;
GRANT USAGE ON SCHEMA public TO gridguard_runtime;
GRANT SELECT ON TABLE public.alembic_version TO gridguard_runtime;

-- 7. gridguard_ingest: discovery/ingestion/profiling/validation/cleaning metadata only (NO energy/gridguard writes)
GRANT USAGE ON SCHEMA metadata, quality, catalog, pipeline TO gridguard_ingest;
GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA metadata, quality, catalog, pipeline TO gridguard_ingest;
GRANT USAGE, SELECT, UPDATE ON ALL SEQUENCES IN SCHEMA metadata, quality, catalog, pipeline TO gridguard_ingest;

-- 8. gridguard_readonly: SELECT-only across all six schemas + alembic_version
GRANT USAGE ON SCHEMA catalog, energy, gridguard, metadata, pipeline, quality, public TO gridguard_readonly;
GRANT SELECT ON ALL TABLES IN SCHEMA catalog, energy, gridguard, metadata, pipeline, quality TO gridguard_readonly;
GRANT SELECT ON TABLE public.alembic_version TO gridguard_readonly;

-- 9. Default privileges for future tables & sequences created by gridguard_migrator
ALTER DEFAULT PRIVILEGES FOR ROLE gridguard_migrator IN SCHEMA catalog, energy, gridguard, metadata, pipeline, quality
    GRANT SELECT, INSERT, UPDATE ON TABLES TO gridguard_runtime;
ALTER DEFAULT PRIVILEGES FOR ROLE gridguard_migrator IN SCHEMA catalog, energy, gridguard, metadata, pipeline, quality
    GRANT USAGE, SELECT, UPDATE ON SEQUENCES TO gridguard_runtime;

ALTER DEFAULT PRIVILEGES FOR ROLE gridguard_migrator IN SCHEMA metadata, quality, catalog, pipeline
    GRANT SELECT, INSERT, UPDATE ON TABLES TO gridguard_ingest;
ALTER DEFAULT PRIVILEGES FOR ROLE gridguard_migrator IN SCHEMA metadata, quality, catalog, pipeline
    GRANT USAGE, SELECT, UPDATE ON SEQUENCES TO gridguard_ingest;

ALTER DEFAULT PRIVILEGES FOR ROLE gridguard_migrator IN SCHEMA catalog, energy, gridguard, metadata, pipeline, quality
    GRANT SELECT ON TABLES TO gridguard_readonly;

COMMIT;
