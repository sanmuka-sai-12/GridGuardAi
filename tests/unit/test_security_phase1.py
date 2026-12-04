"""Phase 1 security regression tests (Check 2 CSV validation & Check 73 DB/SQLite permissions)."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ProgrammingError

from data_platform.config import is_symlink_or_junction, is_unsafe_source_path, load_pipeline_config
from data_platform.db.backup_manager import (
    _openssl_decrypt_bytes,
    _openssl_encrypt_bytes,
    _prune_expired_backups,
    verify_backup_integrity,
)
from data_platform.db.session import (
    clear_engine_cache,
    get_database_url,
    get_migration_database_url,
)
from data_platform.discovery.scanner import SourceFileRecord, compute_sha256_streaming, discover_sources
from data_platform.ingestion.csv_connector import CSVConnector, validate_text_csv_content
from data_platform.ingestion.runner import run_milestone2
from data_platform.registry.sqlite_registry import SQLiteDatasetRegistry
from data_platform.run_discovery import run_milestone1


def _seed_workspace(tmp_path: Path) -> Path:
    repo_root = Path(__file__).resolve().parents[2]
    shutil.copytree(repo_root / "config", tmp_path / "config")
    raw = tmp_path / "data" / "raw" / "demand"
    raw.mkdir(parents=True)
    return tmp_path


@pytest.mark.parametrize(
    ("name", "payload"),
    [
        ("binary_probe.csv", b"a,b\n\x00\x01\x89PNG,2\n"),
        ("fake_pdf.csv", b"%PDF-1.7\na,b\n1,2\n"),
        ("fake_zip.csv", b"PK\x03\x04\x14\x00a,b\n1,2\n"),
        ("fake_png.csv", b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"),
        ("fake_exe.csv", b"MZ\x90\x00\x03\x00\x00\x00" + b"\x00" * 52 + b"PE\x00\x00"),
    ],
)
def test_check2_rejects_binary_and_nul_csv_without_bronze_artifact(
    tmp_path: Path, name: str, payload: bytes
) -> None:
    root = _seed_workspace(tmp_path)
    target = root / "data" / "raw" / "demand" / name
    target.write_bytes(payload)

    with pytest.raises(ValueError):
        validate_text_csv_content(target)

    cfg = load_pipeline_config(project_root=root, dataset_version="v4")
    rec = SourceFileRecord(
        source_file_id="src_probe",
        dataset_id="india_demand_daily_energy_mu",
        relative_path=f"data/raw/demand/{name}",
        file_name=name,
        extension=".csv",
        file_size_bytes=len(payload),
        modified_time="2026-12-04T00:00:00Z",
        sha256=compute_sha256_streaming(target),
        source_format="CSV",
        discovery_time="2026-12-04T00:00:00Z",
        classification_status="classified",
        ingestion_status="discovered",
        dataset_family="demand",
    )
    res = CSVConnector(cfg).ingest(rec)[0]
    assert res.ingestion_status == "failed"
    assert res.bronze_output_path == ""
    assert not list(cfg.bronze_dir.rglob("*.parquet"))


def test_check2_legitimate_utf8_bom_and_latin1_csvs_still_ingest(tmp_path: Path) -> None:
    root = _seed_workspace(tmp_path)
    (root / "data" / "raw" / "demand" / "corrected_daily_energy_met_MU.csv").write_bytes(
        "\ufeffDate,Telangana,Total\n2024-01-01,150.5,4000.0\n".encode("utf-8")
    )
    (root / "data" / "raw" / "demand" / "corrected_peak_met_MW.csv").write_bytes(
        "Date,Telangana,Total\n2024-01-01,8200.0,185000.0\n".encode("latin-1")
    )

    run_milestone1(project_root=root, sync_postgres=False, dataset_version="v4")
    ing = run_milestone2(project_root=root, sync_postgres=False, dataset_version="v4")
    assert ing["files_failed"] == 0
    assert ing["files_processed"] == 2


def test_check51_get_migration_database_url_precedence(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    clear_engine_cache()
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://gridguard_runtime:runpw@localhost:5433/gridguard")
    monkeypatch.setenv("ALEMBIC_DATABASE_URL", "postgresql+psycopg://gridguard_migrator:migpw@localhost:5433/gridguard")

    assert make_url(get_database_url(project_root=tmp_path)).username == "gridguard_runtime"
    assert make_url(get_migration_database_url(project_root=tmp_path)).username == "gridguard_migrator"

    monkeypatch.delenv("ALEMBIC_DATABASE_URL", raising=False)
    monkeypatch.setenv("MIGRATION_DATABASE_URL", "postgresql+psycopg://gridguard_migrator:migpw2@localhost:5433/gridguard")
    assert make_url(get_migration_database_url(project_root=tmp_path)).username == "gridguard_migrator"


def test_check73_sqlite_readonly_connection_blocks_all_writes(tmp_path: Path) -> None:
    db_path = tmp_path / "metadata" / "versions" / "v4" / "dataset_registry.db"
    SQLiteDatasetRegistry(db_path)

    ro = SQLiteDatasetRegistry(db_path, read_only=True)
    with pytest.raises(sqlite3.OperationalError, match="readonly"):
        with ro._connect() as conn:
            conn.execute(
                "INSERT INTO logical_datasets(dataset_id, dataset_family, description, created_at, updated_at) "
                "VALUES ('x', 'demand', '', '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')"
            )


def _require_live_roles_or_skip() -> dict[str, str]:
    repo_root = Path(__file__).resolve().parents[2]
    runtime_url = get_database_url(project_root=repo_root)
    migrator_url = get_migration_database_url(project_root=repo_root)
    ingest_url = (os.getenv("INGEST_DATABASE_URL") or "").strip()
    readonly_url = (os.getenv("READONLY_DATABASE_URL") or "").strip()

    if make_url(runtime_url).username != "gridguard_runtime" or not (ingest_url and readonly_url):
        pytest.skip("Least-privilege PostgreSQL roles not configured in current environment")
    return {
        "runtime": runtime_url,
        "migrator": migrator_url,
        "ingest": ingest_url,
        "readonly": readonly_url,
    }


def _assert_blocked(engine, sql: str) -> None:
    with engine.connect() as conn:
        with pytest.raises(ProgrammingError):
            conn.execute(text(sql))
        conn.rollback()


def _assert_allowed_rolled_back(engine, sql: str) -> None:
    with engine.connect() as conn:
        conn.execute(text(sql))
        conn.rollback()


def test_check73_live_postgres_least_privilege_boundaries() -> None:
    urls = _require_live_roles_or_skip()

    # 1. Runtime must not be superuser, createdb, createrole, or bypassrls
    rt_engine = create_engine(urls["runtime"])
    try:
        with rt_engine.connect() as conn:
            user, is_super, is_createdb, is_createrole, is_bypass = conn.execute(
                text(
                    "SELECT current_user, rolsuper, rolcreatedb, rolcreaterole, rolbypassrls "
                    "FROM pg_roles WHERE rolname = current_user"
                )
            ).fetchone()
            assert user == "gridguard_runtime"
            assert (is_super, is_createdb, is_createrole, is_bypass) == (False, False, False, False)

        # Runtime cannot DDL (CREATE TABLE), escalate privileges, delete data, or write alembic_version
        for blocked_sql in (
            "CREATE TABLE pipeline._sec_probe_runtime (id int)",
            "CREATE TABLE public._sec_probe_public (id int)",
            "ALTER TABLE pipeline.pipeline_runs ADD COLUMN _bad int",
            "DROP TABLE pipeline.execution_logs",
            "ALTER ROLE gridguard_runtime WITH SUPERUSER",
            "DELETE FROM pipeline.pipeline_runs WHERE run_id = -1",
            "INSERT INTO public.alembic_version (version_num) VALUES ('bad')",
        ):
            _assert_blocked(rt_engine, blocked_sql)

        # Authorized runtime DML succeeds cleanly (verified inside rolled-back tx)
        _assert_allowed_rolled_back(
            rt_engine,
            "INSERT INTO pipeline.pipeline_runs (stage_name, started_at, completed_at, status, summary_json) "
            "VALUES ('_sec_probe', '2026-01-01T00:00:00Z', '2026-01-01T00:00:01Z', 'success', '{}'::json)",
        )
    finally:
        rt_engine.dispose()

    # 2. Ingest role can write metadata/quality/catalog/pipeline, NOT energy or gridguard
    ing_engine = create_engine(urls["ingest"])
    try:
        with ing_engine.connect() as conn:
            assert conn.execute(text("SELECT current_user")).scalar_one() == "gridguard_ingest"
        _assert_allowed_rolled_back(
            ing_engine,
            "INSERT INTO metadata.logical_datasets (dataset_id, dataset_family, description, created_at, updated_at) "
            "VALUES ('_sec_probe_ds', 'demand', '', '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')",
        )
        for blocked_sql in (
            "INSERT INTO energy.equipment_references (reference_id, equipment_type, model_name, rated_capacity_kw, specs_json) "
            "VALUES ('_sec_eq', 'diesel', 'x', 1.0, '{}'::json)",
            "INSERT INTO gridguard.scenarios (scenario_id, scenario_type, network_name, parameters_json, created_at) "
            "VALUES ('_sec_sc', 'resilience', 'x', '{}'::json, '2026-01-01T00:00:00Z')",
            "CREATE TABLE metadata._sec_probe_ingest (id int)",
        ):
            _assert_blocked(ing_engine, blocked_sql)
    finally:
        ing_engine.dispose()

    # 3. Read-only role can SELECT all 6 schemas and CANNOT INSERT/UPDATE/DELETE/CREATE
    ro_engine = create_engine(urls["readonly"])
    try:
        with ro_engine.connect() as conn:
            assert conn.execute(text("SELECT current_user")).scalar_one() == "gridguard_readonly"
            for tbl in (
                "catalog.dataset_schemas",
                "energy.equipment_references",
                "gridguard.scenarios",
                "metadata.source_files",
                "pipeline.pipeline_runs",
                "quality.validation_results",
                "public.alembic_version",
            ):
                assert conn.execute(text(f"SELECT COUNT(*) FROM {tbl}")).scalar_one() >= 0

        for blocked_sql in (
            "INSERT INTO pipeline.pipeline_runs (stage_name, started_at, completed_at, status, summary_json) "
            "VALUES ('_ro', '2026-01-01T00:00:00Z', '2026-01-01T00:00:01Z', 'success', '{}'::json)",
            "UPDATE metadata.source_files SET ingestion_status = 'hacked' WHERE 1=0",
            "DELETE FROM gridguard.scenarios WHERE 1=0",
            "CREATE TABLE energy._sec_probe_ro (id int)",
        ):
            _assert_blocked(ro_engine, blocked_sql)
    finally:
        ro_engine.dispose()

    # 4. Dedicated migrator role is non-superuser and authorized for DDL (tested inside rolled-back tx)
    mig_engine = create_engine(urls["migrator"])
    try:
        with mig_engine.connect() as conn:
            user, is_super, is_createdb, _, is_bypass = conn.execute(
                text(
                    "SELECT current_user, rolsuper, rolcreatedb, rolcreaterole, rolbypassrls "
                    "FROM pg_roles WHERE rolname = current_user"
                )
            ).fetchone()
            assert user == "gridguard_migrator"
            assert (is_super, is_createdb, is_bypass) == (False, False, False)
            conn.execute(text("CREATE TABLE metadata._sec_alembic_ddl_test (id int PRIMARY KEY)"))
            conn.execute(text("DROP TABLE metadata._sec_alembic_ddl_test"))
            conn.rollback()
    finally:
        mig_engine.dispose()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows ACL verification test")
def test_b02_windows_acls_hardened_and_write_blocked() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    protected = [
        repo_root / "data" / "raw",
        repo_root / "data" / "reference",
        repo_root / "metadata" / "versions" / "v4" / "dataset_registry.db",
        repo_root / "metadata" / "versions" / "v4_manifest.json",
        repo_root / "security" / "backups",
        repo_root / ".env",
        repo_root / "config",
        repo_root / "config" / "pipeline.yaml",
    ]
    for p in protected:
        out = subprocess.check_output(["icacls", str(p)], text=True)
        assert "Authenticated Users" not in out, f"Authenticated Users ACL still present on {p}"
        if p.name in {"backups", ".env"}:
            assert "BUILTIN\\Users" not in out, f"Users ACL still present on {p}"

    # Verify read succeeds while write to protected paths is blocked under owner UAC token
    manifest_path = repo_root / "metadata" / "versions" / "v4_manifest.json"
    assert json.loads(manifest_path.read_text(encoding="utf-8"))["dataset_version"] == "v4"
    with pytest.raises(PermissionError):
        manifest_path.open("a", encoding="utf-8")

    for ro_file in (repo_root / ".env", repo_root / "config" / "pipeline.yaml"):
        assert len(ro_file.read_text(encoding="utf-8")) > 0
        with pytest.raises(PermissionError):
            ro_file.open("a", encoding="utf-8")

    raw_probe = repo_root / "data" / "raw" / "_acl_test_blocked.tmp"
    with pytest.raises(PermissionError):
        raw_probe.write_text("x", encoding="utf-8")


def test_b03_verify_backup_integrity_rejects_tampering(tmp_path: Path) -> None:
    bdir = tmp_path / "backup_20261204T000000Z_abc123"
    bdir.mkdir()
    pg_file = bdir / "gridguard_pg17.dump.enc"
    sq_file = bdir / "v4_dataset_registry.db.enc"
    pg_file.write_bytes(b"Salted__pg_payload")
    sq_file.write_bytes(b"Salted__sq_payload")
    manifest = {
        "backup_id": bdir.name,
        "artifacts": {
            "postgres_dump": {"file": pg_file.name, "sha256": hashlib.sha256(pg_file.read_bytes()).hexdigest()},
            "sqlite_registry": {"file": sq_file.name, "sha256": hashlib.sha256(sq_file.read_bytes()).hexdigest()},
        },
    }
    (bdir / "backup_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    verified = verify_backup_integrity(bdir)
    assert verified["status"] == "passed"

    pg_file.write_bytes(b"Salted__TAMPERED")
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        verify_backup_integrity(bdir)


def test_b03_retention_pruning_preserves_pre_hardening(tmp_path: Path) -> None:
    pre = tmp_path / "pre_hardening_backup_20261204"
    pre.mkdir()
    for tag in ("20261201T000000Z_01", "20261202T000000Z_02", "20261203T000000Z_03", "20261204T000000Z_04"):
        (tmp_path / f"backup_{tag}").mkdir()

    pruned = _prune_expired_backups(tmp_path, retention_count=2, retention_days=30)
    assert sorted(pruned) == ["backup_20261201T000000Z_01", "backup_20261202T000000Z_02"]
    assert (tmp_path / "backup_20261203T000000Z_03").exists()
    assert (tmp_path / "backup_20261204T000000Z_04").exists()
    assert pre.exists()


def test_b03_wrong_backup_key_rejected() -> None:
    ps = subprocess.run(
        ["docker", "inspect", "-f", "{{.State.Running}}", "gridguard-postgres"],
        capture_output=True,
        text=True,
    )
    if ps.returncode != 0 or ps.stdout.strip().lower() != "true":
        pytest.skip("gridguard-postgres container not running")

    payload = b"gridguard-secret-backup-payload"
    enc = _openssl_encrypt_bytes(payload, "correct-key-123456")
    assert payload not in enc
    assert _openssl_decrypt_bytes(enc, "correct-key-123456") == payload
    with pytest.raises(RuntimeError, match="decryption failed"):
        _openssl_decrypt_bytes(enc, "wrong-key-999999")


def test_fs_sec_03_scanner_and_config_reject_symlinks_traversal_and_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    import logging

    root = _seed_workspace(tmp_path)
    nested_dir = root / "data" / "raw" / "demand" / "nested"
    nested_dir.mkdir(parents=True, exist_ok=True)
    good_csv = root / "data" / "raw" / "demand" / "good.csv"
    nested_csv = nested_dir / "nested.csv"
    good_csv.write_text("a,b\n1,2\n", encoding="utf-8")
    nested_csv.write_text("a,b\n3,4\n", encoding="utf-8")

    # Normal files & nested dirs accepted
    raw_root = root / "data" / "raw"
    assert is_unsafe_source_path(good_csv, raw_root) == (False, "")
    assert is_unsafe_source_path(nested_csv, raw_root) == (False, "")

    # Missing file and ../ traversal rejected safely
    assert is_unsafe_source_path(raw_root / "demand" / "missing.csv", raw_root)[0] is True
    outside = tmp_path / "secret.csv"
    outside.write_text("secret\n", encoding="utf-8")
    assert is_unsafe_source_path(raw_root / ".." / ".." / "secret.csv", raw_root)[0] is True

    # Config version path traversal rejected
    cfg_raw = root / "config" / "pipeline.yaml"
    assert "../" not in cfg_raw.read_text(encoding="utf-8")
    bad_cfg = tmp_path / "bad_pipeline.yaml"
    bad_cfg.write_text(cfg_raw.read_text(encoding="utf-8").replace("bronze_dir: data/bronze", "bronze_dir: ../escape"), encoding="utf-8")
    with pytest.raises(ValueError, match="escapes"):
        load_pipeline_config(project_root=root, config_path=bad_cfg, dataset_version="v4")

    # External file symlink, external dir symlink, and broken symlink via deterministic symlink hooks
    ext_file_link = root / "data" / "raw" / "demand" / "ext_file_link.csv"
    ext_file_link.write_text("x\n", encoding="utf-8")
    broken_link = root / "data" / "raw" / "demand" / "broken_link.csv"
    ext_dir_link = root / "data" / "raw" / "demand" / "ext_dir_link"
    ext_dir_link.mkdir()
    (ext_dir_link / "secret.csv").write_text("leak\n", encoding="utf-8")

    real_is_sym = is_symlink_or_junction
    sym_targets = {ext_file_link.resolve(), broken_link.absolute(), ext_dir_link.resolve()}

    def _fake_sym(p: Path) -> bool:
        try:
            if p.absolute() in sym_targets or p.resolve() in sym_targets:
                return True
        except OSError:
            return True
        return real_is_sym(p)

    monkeypatch.setattr("data_platform.config.is_symlink_or_junction", _fake_sym)
    monkeypatch.setattr("data_platform.discovery.scanner.is_symlink_or_junction", _fake_sym)

    assert is_unsafe_source_path(ext_file_link, raw_root) == (True, "symlink_or_junction_rejected")
    assert is_unsafe_source_path(broken_link, raw_root) == (True, "symlink_or_junction_rejected")
    assert is_unsafe_source_path(ext_dir_link, raw_root) == (True, "symlink_or_junction_rejected")

    cfg = load_pipeline_config(project_root=root, dataset_version="v4")
    logger = logging.getLogger("test.fs_sec_03")
    with caplog.at_level(logging.WARNING, logger="test.fs_sec_03"):
        recs, rep = discover_sources(cfg, logger=logger)

    discovered_names = {r.file_name for r in recs}
    assert discovered_names == {"good.csv", "nested.csv"}
    assert "ext_file_link.csv" not in discovered_names
    assert "secret.csv" not in discovered_names
    assert rep["security_rejections_count"] >= 2
    assert any("discovery_unsafe_path_rejected" in m for m in caplog.messages)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows NTFS junction integration test")
def test_fs_sec_03_real_windows_junction_rejected_by_scanner_and_config(tmp_path: Path) -> None:
    root = _seed_workspace(tmp_path)
    good_csv = root / "data" / "raw" / "demand" / "good.csv"
    good_csv.write_text("a,b\n1,2\n", encoding="utf-8")

    # Real external NTFS directory junction + internal NTFS directory junction (unprivileged mklink /J)
    ext_target = tmp_path / "external_secret_dir"
    ext_target.mkdir()
    (ext_target / "outside.csv").write_text("secret,val\n1,99\n", encoding="utf-8")
    ext_junc = root / "data" / "raw" / "demand" / "junc_external"

    int_target = root / "data" / "cleaned"
    int_target.mkdir(parents=True, exist_ok=True)
    (int_target / "inside.csv").write_text("x,y\n1,2\n", encoding="utf-8")
    int_junc = root / "data" / "raw" / "demand" / "junc_internal"

    ver_target = root / "data" / "silver"
    ver_target.mkdir(parents=True, exist_ok=True)
    (root / "data" / "versions").mkdir(parents=True, exist_ok=True)
    ver_junc = root / "data" / "versions" / "v2"

    try:
        for link, tgt in ((ext_junc, ext_target), (int_junc, int_target), (ver_junc, ver_target)):
            proc = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(tgt)], capture_output=True, text=True)
            assert proc.returncode == 0, f"mklink /J failed: {proc.stderr} {proc.stdout}"
            assert is_symlink_or_junction(link) is True

        # 1. Config loader must reject NTFS junction in version directory
        with pytest.raises(ValueError, match="Symlink or junction not permitted"):
            load_pipeline_config(project_root=root, dataset_version="v2")

        # 2. Scanner must reject both external AND internal junctions while discovering legitimate CSV
        cfg = load_pipeline_config(project_root=root, dataset_version="v4")
        recs, rep = discover_sources(cfg)
        assert [r.file_name for r in recs] == ["good.csv"]
        rejected_paths = {x["relative_path"] for x in rep["security_rejections"]}
        assert "data/raw/demand/junc_external" in rejected_paths
        assert "data/raw/demand/junc_internal" in rejected_paths
    finally:
        # Remove only junctions via rmdir (never deleting junction target contents)
        for link in (ext_junc, int_junc, ver_junc):
            if link.exists() or is_symlink_or_junction(link):
                subprocess.run(["cmd", "/c", "rmdir", str(link)], capture_output=True, text=True)


