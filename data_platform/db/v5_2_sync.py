"""PostgreSQL synchronization helpers for GridGuardAI v5.2 remediation tables."""

from __future__ import annotations

import logging
from typing import Any

from data_platform.db.postgres_sync import _pg_transaction
from data_platform.db.release_a_models import (
    FeatureAuditResultRecord,
    FeatureExclusionRegistryRecord,
    RemediationRunRecord,
    SolarCorrectionEventRecord,
    SolarInvestigationResultRecord,
    TransformationRegistryRecord,
)
from data_platform.db.release_a_sync import _upsert_batches


def sync_v5_2_remediation_pg(
    *,
    solar_events: list[dict[str, Any]],
    solar_investigations: list[dict[str, Any]],
    feature_exclusions: list[dict[str, Any]],
    feature_audits: list[dict[str, Any]],
    remediation_runs: list[dict[str, Any]],
    transform_updates: list[dict[str, Any]],
    database_url: str | None = None,
    required: bool = False,
    logger: logging.Logger | None = None,
) -> dict[str, int] | None:
    """Persist v5.2 solar, NASA feature audit, remediation run, and transformation status records."""
    with _pg_transaction(database_url, required=required, logger=logger, operation="sync_v5_2_remediation") as session:
        if session is None:
            return None
        sc = _upsert_batches(session, SolarCorrectionEventRecord, ["event_id"], solar_events)
        si = _upsert_batches(session, SolarInvestigationResultRecord, ["investigation_id"], solar_investigations)
        fe = _upsert_batches(session, FeatureExclusionRegistryRecord, ["exclusion_id"], feature_exclusions)
        fa = _upsert_batches(session, FeatureAuditResultRecord, ["audit_id"], feature_audits)
        rr = _upsert_batches(session, RemediationRunRecord, ["remediation_run_id"], remediation_runs)
        tr = _upsert_batches(session, TransformationRegistryRecord, ["transform_id"], transform_updates)
        return {
            "solar_correction_events": sc,
            "solar_investigation_results": si,
            "feature_exclusion_registry": fe,
            "feature_audit_results": fa,
            "remediation_runs": rr,
            "transformation_registry_upserted": tr,
        }
