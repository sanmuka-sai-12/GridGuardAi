-- GridGuardAI Phase 1 PostgreSQL Role & Privilege Rollback Script
-- Restores object ownership back to gridguard_admin and removes added roles cleanly.

BEGIN;

ALTER SCHEMA catalog OWNER TO gridguard_admin;
ALTER SCHEMA energy OWNER TO gridguard_admin;
ALTER SCHEMA gridguard OWNER TO gridguard_admin;
ALTER SCHEMA metadata OWNER TO gridguard_admin;
ALTER SCHEMA pipeline OWNER TO gridguard_admin;
ALTER SCHEMA quality OWNER TO gridguard_admin;

ALTER TABLE catalog.column_dictionaries OWNER TO gridguard_admin;
ALTER TABLE catalog.dataset_schemas OWNER TO gridguard_admin;
ALTER TABLE catalog.units OWNER TO gridguard_admin;
ALTER TABLE energy.equipment_references OWNER TO gridguard_admin;
ALTER TABLE energy.published_operational_summaries OWNER TO gridguard_admin;
ALTER TABLE gridguard.optimization_results OWNER TO gridguard_admin;
ALTER TABLE gridguard.scenarios OWNER TO gridguard_admin;
ALTER TABLE gridguard.simulation_records OWNER TO gridguard_admin;
ALTER TABLE metadata.logical_datasets OWNER TO gridguard_admin;
ALTER TABLE metadata.source_files OWNER TO gridguard_admin;
ALTER TABLE pipeline.execution_logs OWNER TO gridguard_admin;
ALTER TABLE pipeline.pipeline_runs OWNER TO gridguard_admin;
ALTER TABLE pipeline.task_runs OWNER TO gridguard_admin;
ALTER TABLE quality.duplicate_groups OWNER TO gridguard_admin;
ALTER TABLE quality.profiling_summaries OWNER TO gridguard_admin;
ALTER TABLE quality.quarantine_summaries OWNER TO gridguard_admin;
ALTER TABLE quality.validation_results OWNER TO gridguard_admin;
ALTER TABLE public.alembic_version OWNER TO gridguard_admin;

ALTER DEFAULT PRIVILEGES FOR ROLE gridguard_migrator IN SCHEMA catalog, energy, gridguard, metadata, pipeline, quality
    REVOKE ALL ON TABLES FROM gridguard_runtime, gridguard_ingest, gridguard_readonly;
ALTER DEFAULT PRIVILEGES FOR ROLE gridguard_migrator IN SCHEMA catalog, energy, gridguard, metadata, pipeline, quality
    REVOKE ALL ON SEQUENCES FROM gridguard_runtime, gridguard_ingest;

REVOKE ALL ON ALL TABLES IN SCHEMA catalog, energy, gridguard, metadata, pipeline, quality FROM gridguard_runtime, gridguard_ingest, gridguard_readonly, gridguard_migrator;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA catalog, energy, gridguard, metadata, pipeline, quality FROM gridguard_runtime, gridguard_ingest, gridguard_readonly, gridguard_migrator;
REVOKE ALL ON TABLE public.alembic_version FROM gridguard_runtime, gridguard_ingest, gridguard_readonly, gridguard_migrator;
REVOKE ALL ON SCHEMA catalog, energy, gridguard, metadata, pipeline, quality, public FROM gridguard_runtime, gridguard_ingest, gridguard_readonly, gridguard_migrator;
REVOKE ALL ON DATABASE gridguard FROM gridguard_runtime, gridguard_ingest, gridguard_readonly, gridguard_migrator;

DROP ROLE IF EXISTS gridguard_runtime;
DROP ROLE IF EXISTS gridguard_ingest;
DROP ROLE IF EXISTS gridguard_readonly;
DROP ROLE IF EXISTS gridguard_migrator;

COMMIT;
