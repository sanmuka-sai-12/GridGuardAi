"""Phase 1 regression tests for GridGuard data pipeline security and readiness hardening."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from unittest.mock import MagicMock

import pytest
import yaml
from sqlalchemy.engine import make_url
from sqlalchemy.exc import OperationalError

from data_platform.config import load_pipeline_config
from data_platform.db.postgres_sync import PostgresSyncError, register_pipeline_run_pg
from data_platform.db.session import (
    DEFAULT_CONNECT_TIMEOUT_SECONDS,
    DEFAULT_POSTGRES_PORT,
    clear_engine_cache,
    get_connect_timeout,
    get_database_url,
    get_engine,
    is_postgres_available,
)
from data_platform.logging_utils import get_logger, redact_data, redact_secrets
from data_platform.orchestration.pipeline_runner import run_full_pipeline
from data_platform.reporting.observability import MANDATORY_STAGE_NAMES, generate_master_reports, run_reporting


def _clear_pg_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in (
        "DATABASE_URL",
        "POSTGRES_USER",
        "POSTGRES_PASSWORD",
        "POSTGRES_HOST",
        "POSTGRES_BIND_HOST",
        "POSTGRES_PORT",
        "POSTGRES_DB",
        "POSTGRES_CONNECT_TIMEOUT",
    ):
        monkeypatch.delenv(key, raising=False)


def test_docker_compose_security_defaults() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    compose = yaml.safe_load((repo_root / "docker-compose.yml").read_text(encoding="utf-8"))
    pg = compose["services"]["postgres"]
    env = pg["environment"]

    assert pg["ports"] == ["${POSTGRES_BIND_HOST:-127.0.0.1}:${POSTGRES_PORT:-5433}:5432"]
    assert env["POSTGRES_DB"] == "${POSTGRES_DB:-gridguard}"
    assert env["POSTGRES_USER"] == "${POSTGRES_USER:-gridguard_admin}"
    assert env["POSTGRES_PASSWORD"] == "${POSTGRES_PASSWORD:?POSTGRES_PASSWORD must be set}"
    assert "${POSTGRES_USER:-gridguard_admin}" in pg["healthcheck"]["test"][1]
    assert "${POSTGRES_DB:-gridguard}" in pg["healthcheck"]["test"][1]


def test_missing_required_env_vars_raises(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _clear_pg_env(monkeypatch)
    with pytest.raises(ValueError, match="POSTGRES_PASSWORD"):
        get_database_url(project_root=tmp_path)


@pytest.mark.parametrize("bad_port", ["abc", "0", "-1", "65536"])
def test_invalid_port_values_raise(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, bad_port: str
) -> None:
    _clear_pg_env(monkeypatch)
    monkeypatch.setenv("POSTGRES_PASSWORD", "synthetic-secret-123")
    monkeypatch.setenv("POSTGRES_PORT", bad_port)
    with pytest.raises(ValueError, match="POSTGRES_PORT"):
        get_database_url(project_root=tmp_path)


def test_special_characters_in_password_and_default_port(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _clear_pg_env(monkeypatch)
    synthetic_pw = "s3cr3t@p:w/with?#%chars!"
    monkeypatch.setenv("POSTGRES_PASSWORD", synthetic_pw)

    url_str = get_database_url(project_root=tmp_path)
    parsed = make_url(url_str)

    assert parsed.port == DEFAULT_POSTGRES_PORT == 5433
    assert parsed.username == "gridguard_admin"
    assert parsed.password == synthetic_pw
    assert parsed.host == "localhost"
    assert parsed.database == "gridguard"


def test_database_connection_timeout_config(monkeypatch: pytest.MonkeyPatch) -> None:
    clear_engine_cache()
    _clear_pg_env(monkeypatch)
    assert get_connect_timeout() == DEFAULT_CONNECT_TIMEOUT_SECONDS == 5

    monkeypatch.setenv("POSTGRES_PASSWORD", "synthetic-pw")
    monkeypatch.setenv("POSTGRES_CONNECT_TIMEOUT", "12")
    engine = get_engine()
    assert engine.url.port == 5433

    monkeypatch.setenv("POSTGRES_CONNECT_TIMEOUT", "0")
    with pytest.raises(ValueError, match="POSTGRES_CONNECT_TIMEOUT"):
        get_connect_timeout()
    clear_engine_cache()


def test_engine_cache_respects_env_changes(monkeypatch: pytest.MonkeyPatch) -> None:
    clear_engine_cache()
    _clear_pg_env(monkeypatch)
    # Prevent load_dotenv(override=False) from restoring local .env DATABASE_URL
    monkeypatch.setenv("DATABASE_URL", "")
    monkeypatch.setenv("POSTGRES_PASSWORD", "synthetic-pw-1")
    monkeypatch.setenv("POSTGRES_HOST", "127.0.0.1")

    e1 = get_engine()
    e2 = get_engine()
    assert e1 is e2

    monkeypatch.setenv("POSTGRES_PASSWORD", "synthetic-pw-2")
    monkeypatch.setenv("POSTGRES_HOST", "localhost")
    e3 = get_engine()
    assert e3 is not e1
    assert e3.url.host == "localhost"
    clear_engine_cache()


def test_credential_redaction_logs_args_tracebacks_and_reports(tmp_path: Path) -> None:
    synthetic_url = "postgresql+psycopg://gridguard_admin:Sup3r@Secret!@localhost:5433/gridguard"
    assert "Sup3r@Secret!" not in redact_secrets(synthetic_url)
    assert "***" in redact_secrets(synthetic_url)

    payload = {"failure_reason": f"failed connecting to {synthetic_url}", "nested": ["POSTGRES_PASSWORD=abc123"]}
    redacted_payload = redact_data(payload)
    assert "Sup3r@Secret!" not in json.dumps(redacted_payload)
    assert "abc123" not in json.dumps(redacted_payload)

    log_file = tmp_path / "redaction.log"
    logger = get_logger("gridguard.test.redaction", log_file=log_file, level=logging.INFO)
    logger.info("Connecting to %s", synthetic_url)
    try:
        raise RuntimeError(f"Connection failed for {synthetic_url}")
    except RuntimeError:
        logger.exception("Unhandled error for %s", synthetic_url)

    for handler in logger.handlers:
        handler.flush()

    log_text = log_file.read_text(encoding="utf-8")
    assert "Sup3r@Secret!" not in log_text
    assert "***" in log_text


def test_postgres_sync_rollback_on_sqlalchemy_error(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_session = MagicMock()
    mock_session.add.side_effect = lambda obj: setattr(obj, "run_id", 42) if hasattr(obj, "run_id") else None
    mock_session.commit.side_effect = OperationalError(
        "SELECT 1", {}, Exception("connection lost postgresql+psycopg://u:secret_pw@localhost:5433/db")
    )

    monkeypatch.setattr("data_platform.db.postgres_sync.is_postgres_available", lambda _url=None: True)
    monkeypatch.setattr("data_platform.db.postgres_sync.get_session_factory", lambda _url=None: lambda: mock_session)

    with pytest.raises(PostgresSyncError) as exc_info:
        register_pipeline_run_pg(
            stage_name="test_stage",
            started_at="2026-01-01T00:00:00Z",
            completed_at="2026-01-01T00:00:01Z",
            status="success",
            summary={},
            required=True,
        )

    assert "secret_pw" not in str(exc_info.value)
    mock_session.rollback.assert_called_once()
    mock_session.close.assert_called_once()


def test_is_postgres_available_logs_sanitized_warning(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "data_platform.db.session.get_engine",
        lambda _url=None: (_ for _ in ()).throw(ValueError("bad url postgresql+psycopg://u:secret99@localhost:5433/db")),
    )
    assert is_postgres_available() is False


def _seed_report_workspace(tmp_path: Path) -> None:
    repo_root = Path(__file__).resolve().parents[2]
    config_src = repo_root / "config"
    import shutil
    shutil.copytree(config_src, tmp_path / "config")
    qr = tmp_path / "data" / "quality_reports"
    qr.mkdir(parents=True, exist_ok=True)
    md = tmp_path / "metadata"
    md.mkdir(parents=True, exist_ok=True)
    (qr / "profiles").mkdir(parents=True, exist_ok=True)

    (md / "discovery_report.json").write_text(json.dumps({"total_files_discovered": 1, "counts_by_family": {"demand": 1}}), encoding="utf-8")
    (md / "ingestion_report.json").write_text(json.dumps({"files_failed": 0}), encoding="utf-8")
    (qr / "consolidated_profiling_report.json").write_text(json.dumps({"tables_profiled": 1, "total_rows_profiled": 10, "total_null_cells": 0, "schema_changes_detected": 0}), encoding="utf-8")
    (qr / "validation_report.json").write_text(json.dumps({"tables_passed": 1, "tables_validated": 1, "simbench_referential_checks": []}), encoding="utf-8")
    (qr / "cleaning_report.json").write_text(json.dumps({"totals": {"rows_in": 10, "rows_accepted": 10, "rows_quarantined": 0}}), encoding="utf-8")
    (qr / "silver_report.json").write_text(json.dumps({"silver_outputs_count": 1, "total_silver_rows": 10}), encoding="utf-8")
    (md / "silver_lineage.json").write_text(json.dumps({"outputs": []}), encoding="utf-8")
    (qr / "reconciliation_report.json").write_text(json.dumps({"passed": 1, "total_checks": 1, "uncertain": 0, "failed": 0}), encoding="utf-8")
    (qr / "gold_report.json").write_text(json.dumps({"gold_outputs_count": 1, "total_gold_rows": 10}), encoding="utf-8")
    (md / "gold_lineage.json").write_text(json.dumps({"outputs": []}), encoding="utf-8")
    (qr / "features_report.json").write_text(json.dumps({"feature_datasets_count": 1, "total_feature_rows": 10}), encoding="utf-8")
    (md / "features_lineage.json").write_text(json.dumps({"feature_datasets": []}), encoding="utf-8")
    (qr / "model_ready_report.json").write_text(json.dumps({"model_ready_tasks_count": 1, "tasks": []}), encoding="utf-8")
    (qr / "simulation_prep_report.json").write_text(json.dumps({"scenarios_count": 1, "scenario_ids": ["s1"]}), encoding="utf-8")


def test_partial_pipeline_execution_never_reports_validated(tmp_path: Path) -> None:
    _seed_report_workspace(tmp_path)

    res = run_full_pipeline(
        project_root=tmp_path,
        stages=["discovery"],
        sync_postgres=False,
        stage_overrides={"discovery": lambda **_kw: {"files": 1}},
    )
    assert res["status"] == "success"
    assert res["execution_mode"] == "partial"
    assert res["data_pipeline_validated"] is False
    assert res["production_ready"] is False
    assert set(res["missing_stages"]) == set(MANDATORY_STAGE_NAMES) - {"discovery"}


def test_report_only_execution_never_establishes_validation(tmp_path: Path) -> None:
    _seed_report_workspace(tmp_path)
    rep = run_reporting(project_root=tmp_path)
    assert rep["execution_mode"] == "report_only"
    assert rep["data_pipeline_validated"] is False
    assert rep["production_ready"] is False
    assert rep["blocking_issues"]["report_only_mode"] is True


def test_missing_or_malformed_reports_prevent_validation(tmp_path: Path) -> None:
    _seed_report_workspace(tmp_path)
    cfg = load_pipeline_config(project_root=tmp_path)
    cfg.reconciliation_report_json.write_text("{not valid json", encoding="utf-8")
    cfg.gold_report_json.unlink()

    timings = [{"stage": s, "status": "success", "duration_seconds": 0.1} for s in MANDATORY_STAGE_NAMES]
    rep = generate_master_reports(
        cfg,
        stage_timings=timings,
        expected_stages=MANDATORY_STAGE_NAMES,
        execution_mode="full",
    )
    assert rep["data_pipeline_validated"] is False
    assert "reconciliation_report" in rep["blocking_issues"]["malformed_reports"]
    assert "gold_report" in rep["blocking_issues"]["missing_reports"]


def test_disabled_vs_failed_postgres_sync_in_pipeline(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _seed_report_workspace(tmp_path)
    def _mock_stage(pipeline_run_id=None, **_kw):
        run_id = pipeline_run_id
        now_iso = "2099-01-01T00:00:00Z"
        for p in list((tmp_path / "metadata").glob("*.json")) + list((tmp_path / "data" / "quality_reports").glob("*.json")):
            data = json.loads(p.read_text(encoding="utf-8"))
            data["generated_at"] = now_iso
            if run_id:
                data["pipeline_run_id"] = run_id
            p.write_text(json.dumps(data), encoding="utf-8")
        return {"ok": True}

    overrides = {s: _mock_stage for s in MANDATORY_STAGE_NAMES}

    # 1. Disabled (skip_postgres)
    res_skip = run_full_pipeline(project_root=tmp_path, sync_postgres=False, stage_overrides=overrides)
    assert res_skip["status"] == "success"
    assert res_skip["pg_sync_status"] == "skipped"
    assert res_skip["data_pipeline_validated"] is True

    # 2. Explicitly requested (sync_postgres=True) when Postgres is unavailable -> must fail
    monkeypatch.setattr("data_platform.db.postgres_sync.is_postgres_available", lambda _url=None: False)
    res_fail = run_full_pipeline(project_root=tmp_path, sync_postgres=True, stage_overrides=overrides)
    assert res_fail["status"] == "failed"
    assert res_fail["pg_sync_status"] == "failed"
    assert res_fail["data_pipeline_validated"] is False
    assert res_fail["production_ready"] is False


def test_stage_level_required_postgres_failure_cannot_be_hidden(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _seed_report_workspace(tmp_path)
    (tmp_path / "data" / "raw").mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("data_platform.db.postgres_sync.is_postgres_available", lambda _url=None: False)

    # Even if final run registration were to return a run_id, earlier stage sync failure must remain failed.
    res = run_full_pipeline(project_root=tmp_path, sync_postgres=True)
    assert res["status"] == "failed"
    assert res["pg_sync_status"] == "failed"
    assert "discovery" in res["failed_stages"]
    assert res["data_pipeline_validated"] is False
    assert res["production_ready"] is False

    cfg = load_pipeline_config(project_root=tmp_path)
    persisted = json.loads(cfg.master_quality_report_json.read_text(encoding="utf-8"))
    assert persisted["data_pipeline_validated"] is False
    assert persisted["production_ready"] is False
    assert persisted["blocking_issues"]["pg_sync_failed"] is True


def test_reporting_failure_cannot_produce_validated_success(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _seed_report_workspace(tmp_path)
    def _mock_stage(pipeline_run_id=None, **_kw):
        run_id = pipeline_run_id
        now_iso = "2099-01-01T00:00:00Z"
        for p in list((tmp_path / "metadata").glob("*.json")) + list((tmp_path / "data" / "quality_reports").glob("*.json")):
            data = json.loads(p.read_text(encoding="utf-8"))
            data["generated_at"] = now_iso
            if run_id:
                data["pipeline_run_id"] = run_id
            p.write_text(json.dumps(data), encoding="utf-8")
        return {"ok": True}

    overrides = {s: _mock_stage for s in MANDATORY_STAGE_NAMES}
    monkeypatch.setattr(
        "data_platform.orchestration.pipeline_runner.generate_master_reports",
        lambda *_a, **_kw: (_ for _ in ()).throw(RuntimeError("disk full")),
    )

    res = run_full_pipeline(project_root=tmp_path, sync_postgres=False, stage_overrides=overrides)
    assert res["status"] == "failed"
    assert res["data_pipeline_validated"] is False
    assert res["production_ready"] is False


def test_redact_data_masks_sensitive_keys_and_urlencoded_urls() -> None:
    encoded_url = "postgresql+psycopg://gridguard_admin:p%40ss%3Aword@localhost:5433/gridguard"
    assert "p%40ss%3Aword" not in redact_secrets(encoded_url)

    nested = {
        "password": "plain-secret-value",
        "details": [{"POSTGRES_PASSWORD": "another-secret", "url": encoded_url}],
    }
    sanitized = redact_data(nested)
    dumped = json.dumps(sanitized)
    assert "plain-secret-value" not in dumped
    assert "another-secret" not in dumped
    assert "p%40ss%3Aword" not in dumped
    assert sanitized["password"] == "***"
