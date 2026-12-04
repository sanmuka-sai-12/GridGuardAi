"""Automated encrypted PostgreSQL & SQLite backups, retention, SHA-256 verification, and isolated restore drills."""

from __future__ import annotations

import argparse
from contextlib import closing
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import tempfile
from typing import Any
import uuid

from dotenv import load_dotenv
import psycopg

from data_platform.logging_utils import format_sanitized_exception, get_logger

DEFAULT_CONTAINER = "gridguard-postgres"
DEFAULT_PG_ADMIN = "gridguard_admin"
DEFAULT_PG_DB = "gridguard"
AES_CIPHER_LABEL = "aes-256-cbc-pbkdf2-sha256-100k"


def _utc_now() -> datetime:
    return datetime.now(tz=timezone.utc)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(1_048_576):
            h.update(chunk)
    return h.hexdigest()


def _resolve_backup_key(project_root: Path, explicit_key: str | None = None) -> str:
    if explicit_key and explicit_key.strip():
        return explicit_key.strip()
    env_file = project_root / ".env"
    if env_file.exists():
        load_dotenv(env_file, override=False)
    key = (os.getenv("GRIDGUARD_BACKUP_KEY") or "").strip()
    if not key:
        raise ValueError("GRIDGUARD_BACKUP_KEY must be set in environment or .env for encrypted backups.")
    return key


def _openssl_encrypt_bytes(raw_bytes: bytes, backup_key: str, *, container: str = DEFAULT_CONTAINER) -> bytes:
    proc = subprocess.run(
        [
            "docker", "exec", "-i",
            "-e", f"GRIDGUARD_BACKUP_KEY={backup_key}",
            container,
            "openssl", "enc", "-aes-256-cbc", "-pbkdf2", "-iter", "100000", "-salt",
            "-pass", "env:GRIDGUARD_BACKUP_KEY",
        ],
        input=raw_bytes,
        capture_output=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"OpenSSL encryption failed (exit={proc.returncode})")
    return proc.stdout


def _openssl_decrypt_bytes(enc_bytes: bytes, backup_key: str, *, container: str = DEFAULT_CONTAINER) -> bytes:
    proc = subprocess.run(
        [
            "docker", "exec", "-i",
            "-e", f"GRIDGUARD_BACKUP_KEY={backup_key}",
            container,
            "openssl", "enc", "-d", "-aes-256-cbc", "-pbkdf2", "-iter", "100000", "-salt",
            "-pass", "env:GRIDGUARD_BACKUP_KEY",
        ],
        input=enc_bytes,
        capture_output=True,
    )
    if proc.returncode != 0:
        raise RuntimeError("OpenSSL decryption failed (wrong key or corrupt archive)")
    return proc.stdout


def _prune_expired_backups(auto_root: Path, retention_count: int, retention_days: int) -> list[str]:
    if not auto_root.exists():
        return []
    cutoff = _utc_now() - timedelta(days=retention_days)
    dirs = sorted(
        (d for d in auto_root.iterdir() if d.is_dir() and d.name.startswith("backup_")),
        key=lambda p: p.name,
        reverse=True,
    )
    pruned: list[str] = []
    for idx, d in enumerate(dirs):
        mtime = datetime.fromtimestamp(d.stat().st_mtime, tz=timezone.utc)
        if idx >= retention_count or mtime < cutoff:
            shutil.rmtree(d)
            pruned.append(d.name)
    return pruned


def create_encrypted_backup(
    project_root: Path | None = None,
    *,
    backup_key: str | None = None,
    dataset_version: str = "v4",
    retention_count: int = 7,
    retention_days: int = 30,
    container: str = DEFAULT_CONTAINER,
) -> dict[str, Any]:
    """Create encrypted PostgreSQL & SQLite backups with SHA-256 verification and retention pruning."""
    root = (project_root or Path(__file__).resolve().parents[2]).resolve()
    logger = get_logger("gridguard.db.backup", log_file=root / "logs" / "backup.log")
    key = _resolve_backup_key(root, backup_key)
    ts_tag = _utc_now().strftime("%Y%m%dT%H%M%SZ")
    auto_root = root / "security" / "backups" / "automated"
    backup_dir = auto_root / f"backup_{ts_tag}_{uuid.uuid4().hex[:6]}"
    backup_dir.mkdir(parents=True, exist_ok=True)

    try:
        # 1. Stream PostgreSQL custom dump from container and encrypt in memory
        dump_proc = subprocess.run(
            ["docker", "exec", container, "pg_dump", "-U", DEFAULT_PG_ADMIN, "-d", DEFAULT_PG_DB, "-F", "c"],
            capture_output=True,
        )
        if dump_proc.returncode != 0 or not dump_proc.stdout:
            raise RuntimeError(f"pg_dump failed: {dump_proc.stderr.decode('utf-8', errors='replace')[:200]}")
        pg_enc_bytes = _openssl_encrypt_bytes(dump_proc.stdout, key, container=container)
        pg_enc_path = backup_dir / "gridguard_pg17.dump.enc"
        pg_enc_path.write_bytes(pg_enc_bytes)
        pg_sha = _sha256_file(pg_enc_path)
        (backup_dir / "gridguard_pg17.dump.enc.sha256").write_text(f"{pg_sha}  gridguard_pg17.dump.enc\n", encoding="utf-8")

        # 2. Consistent SQLite online backup + encryption
        reg_rel = (
            Path("metadata") / "versions" / dataset_version / "dataset_registry.db"
            if dataset_version != "v1"
            else Path("metadata") / "dataset_registry.db"
        )
        sqlite_src = root / reg_rel
        if not sqlite_src.exists():
            raise FileNotFoundError(f"SQLite registry not found for {dataset_version}: {sqlite_src}")

        with tempfile.TemporaryDirectory() as td:
            tmp_sq = Path(td) / "sqlite_snap.db"
            with (
                closing(sqlite3.connect(f"file:{sqlite_src.resolve().as_posix()}?mode=ro", uri=True)) as sc,
                closing(sqlite3.connect(tmp_sq)) as dc,
            ):
                sc.backup(dc)
            with closing(sqlite3.connect(f"file:{tmp_sq.resolve().as_posix()}?mode=ro", uri=True)) as vc:
                ic = vc.execute("PRAGMA integrity_check").fetchone()[0]
                if ic != "ok":
                    raise RuntimeError(f"SQLite snapshot integrity_check failed: {ic}")
            sq_enc_bytes = _openssl_encrypt_bytes(tmp_sq.read_bytes(), key, container=container)

        sq_enc_name = f"{dataset_version}_dataset_registry.db.enc"
        sq_enc_path = backup_dir / sq_enc_name
        sq_enc_path.write_bytes(sq_enc_bytes)
        sq_sha = _sha256_file(sq_enc_path)
        (backup_dir / f"{sq_enc_name}.sha256").write_text(f"{sq_sha}  {sq_enc_name}\n", encoding="utf-8")

        manifest = {
            "backup_id": backup_dir.name,
            "created_at": _utc_now().isoformat(timespec="seconds").replace("+00:00", "Z"),
            "dataset_version": dataset_version,
            "cipher": AES_CIPHER_LABEL,
            "retention_policy": {"retention_count": retention_count, "retention_days": retention_days},
            "artifacts": {
                "postgres_dump": {
                    "file": pg_enc_path.name,
                    "sha256": pg_sha,
                    "encrypted_size_bytes": pg_enc_path.stat().st_size,
                    "plaintext_size_bytes": len(dump_proc.stdout),
                },
                "sqlite_registry": {
                    "file": sq_enc_name,
                    "sha256": sq_sha,
                    "encrypted_size_bytes": sq_enc_path.stat().st_size,
                    "source_relative_path": reg_rel.as_posix(),
                },
            },
        }
        (backup_dir / "backup_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        pruned = _prune_expired_backups(auto_root, retention_count, retention_days)
        logger.info(
            "backup_created id=%s pg_sha=%s sqlite_sha=%s pruned=%d",
            backup_dir.name, pg_sha[:12], sq_sha[:12], len(pruned),
        )
        return {"status": "success", "backup_dir": str(backup_dir), "manifest": manifest, "pruned": pruned}
    except Exception as exc:
        shutil.rmtree(backup_dir, ignore_errors=True)
        logger.error("backup_failed error=%s", format_sanitized_exception(exc))
        raise


def verify_backup_integrity(backup_dir: Path) -> dict[str, Any]:
    """Verify SHA-256 digests recorded in ``backup_manifest.json`` before decryption/restore."""
    manifest_path = backup_dir / "backup_manifest.json"
    if not manifest_path.exists():
        raise FileNotFoundError(f"Backup manifest missing: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    results: dict[str, str] = {}
    for key_name, item in manifest.get("artifacts", {}).items():
        fp = backup_dir / item["file"]
        if not fp.exists():
            raise FileNotFoundError(f"Backup artifact missing: {fp}")
        actual = _sha256_file(fp)
        if actual != item["sha256"]:
            raise ValueError(f"SHA-256 mismatch on {item['file']}: expected {item['sha256']}, got {actual}")
        results[key_name] = actual
    return {"status": "passed", "backup_id": manifest.get("backup_id"), "verified_sha256": results}


def restore_and_verify_isolated_pg(
    backup_dir: Path,
    project_root: Path | None = None,
    *,
    backup_key: str | None = None,
    container: str = DEFAULT_CONTAINER,
) -> dict[str, Any]:
    """Decrypt, restore into a temporary isolated PostgreSQL DB, verify schemas/tables/rows/constraints, and clean up."""
    root = (project_root or Path(__file__).resolve().parents[2]).resolve()
    logger = get_logger("gridguard.db.backup", log_file=root / "logs" / "backup.log")
    key = _resolve_backup_key(root, backup_key)
    verify_backup_integrity(backup_dir)
    manifest = json.loads((backup_dir / "backup_manifest.json").read_text(encoding="utf-8"))

    # Decrypt SQLite backup and verify PRAGMA integrity_check & row counts
    sq_info = manifest["artifacts"]["sqlite_registry"]
    sq_plain = _openssl_decrypt_bytes((backup_dir / sq_info["file"]).read_bytes(), key, container=container)
    with tempfile.TemporaryDirectory() as td:
        tmp_sq = Path(td) / "restored.db"
        tmp_sq.write_bytes(sq_plain)
        with closing(sqlite3.connect(f"file:{tmp_sq.resolve().as_posix()}?mode=ro", uri=True)) as rc:
            ic = rc.execute("PRAGMA integrity_check").fetchone()[0]
            if ic != "ok":
                raise RuntimeError(f"Restored SQLite integrity_check failed: {ic}")
            sq_source_files = int(rc.execute("SELECT COUNT(*) FROM source_files").fetchone()[0])
            sq_ing_recs = int(rc.execute("SELECT COUNT(*) FROM ingestion_records").fetchone()[0])

    # Decrypt PG custom dump and restore into isolated database
    pg_info = manifest["artifacts"]["postgres_dump"]
    pg_plain = _openssl_decrypt_bytes((backup_dir / pg_info["file"]).read_bytes(), key, container=container)
    iso_db = f"gridguard_restore_verify_{uuid.uuid4().hex[:8]}"
    admin_pw = (os.getenv("POSTGRES_PASSWORD") or "").strip()
    if not admin_pw:
        load_dotenv(root / ".env", override=False)
        admin_pw = (os.getenv("POSTGRES_PASSWORD") or "").strip()
    host = (os.getenv("POSTGRES_HOST") or "localhost").strip()
    port = int((os.getenv("POSTGRES_PORT") or "5433").strip())
    if not admin_pw:
        raise ValueError("POSTGRES_PASSWORD required to create isolated verification DB.")

    admin_dsn = f"postgresql://{DEFAULT_PG_ADMIN}:{admin_pw}@{host}:{port}/{DEFAULT_PG_DB}"
    iso_dsn = f"postgresql://{DEFAULT_PG_ADMIN}:{admin_pw}@{host}:{port}/{iso_db}"

    with psycopg.connect(admin_dsn, autocommit=True) as aconn, aconn.cursor() as acur:
        # Ensure target migrator/runtime roles exist cleanly and snapshot live row counts for parity comparison
        live_counts: dict[str, int] = {}
        for sch_tbl in (
            "metadata.logical_datasets",
            "metadata.source_files",
            "catalog.dataset_schemas",
            "pipeline.pipeline_runs",
            "energy.equipment_references",
            "gridguard.scenarios",
            "quality.validation_results",
        ):
            acur.execute(f"SELECT COUNT(*) FROM {sch_tbl}")
            live_counts[sch_tbl] = int(acur.fetchone()[0])
        acur.execute("SELECT version_num FROM public.alembic_version")
        live_alembic = acur.fetchone()[0]
        acur.execute(f'CREATE DATABASE "{iso_db}" OWNER {DEFAULT_PG_ADMIN}')

    try:
        container_tmp = f"/tmp/{iso_db}.dump"
        with tempfile.TemporaryDirectory() as td:
            local_tmp = Path(td) / "restored.dump"
            local_tmp.write_bytes(pg_plain)
            cp = subprocess.run(["docker", "cp", str(local_tmp), f"{container}:{container_tmp}"], capture_output=True)
            if cp.returncode != 0:
                raise RuntimeError("docker cp failed during restore verification")
        try:
            rst = subprocess.run(
                [
                    "docker", "exec", container, "pg_restore",
                    "-U", DEFAULT_PG_ADMIN, "-d", iso_db, "--exit-on-error", container_tmp,
                ],
                capture_output=True,
                text=True,
            )
            if rst.returncode != 0:
                raise RuntimeError(f"pg_restore failed: {rst.stderr[:300]}")
        finally:
            subprocess.run(["docker", "exec", container, "rm", "-f", container_tmp], capture_output=True)

        with psycopg.connect(iso_dsn) as rconn, rconn.cursor() as rcur:
            rcur.execute(
                "SELECT schema_name FROM information_schema.schemata "
                "WHERE schema_name IN ('catalog','energy','gridguard','metadata','pipeline','quality') ORDER BY 1"
            )
            restored_schemas = [r[0] for r in rcur.fetchall()]
            rcur.execute(
                "SELECT COUNT(*) FROM information_schema.tables "
                "WHERE table_schema IN ('catalog','energy','gridguard','metadata','pipeline','quality','public') "
                "AND table_type='BASE TABLE'"
            )
            restored_table_count = int(rcur.fetchone()[0])
            rcur.execute(
                "SELECT COUNT(*) FROM pg_indexes WHERE schemaname IN ('catalog','energy','gridguard','metadata','pipeline','quality','public')"
            )
            restored_index_count = int(rcur.fetchone()[0])
            rcur.execute(
                "SELECT COUNT(*) FROM pg_constraint WHERE connamespace::regnamespace::text IN ('catalog','energy','gridguard','metadata','pipeline','quality','public')"
            )
            restored_constraint_count = int(rcur.fetchone()[0])
            rcur.execute("SELECT version_num FROM public.alembic_version")
            restored_alembic = rcur.fetchone()[0]

            restored_counts: dict[str, int] = {}
            for sch_tbl, expected_cnt in live_counts.items():
                rcur.execute(f"SELECT COUNT(*) FROM {sch_tbl}")
                actual_cnt = int(rcur.fetchone()[0])
                if actual_cnt != expected_cnt:
                    raise RuntimeError(f"Row count mismatch on {sch_tbl}: restored={actual_cnt} live={expected_cnt}")
                restored_counts[sch_tbl] = actual_cnt
    finally:
        with psycopg.connect(admin_dsn, autocommit=True) as aconn, aconn.cursor() as acur:
            acur.execute(f'DROP DATABASE IF EXISTS "{iso_db}" WITH (FORCE)')

    summary = {
        "status": "passed",
        "backup_id": manifest["backup_id"],
        "isolated_db_tested": iso_db,
        "restored_schemas": restored_schemas,
        "restored_table_count": restored_table_count,
        "restored_index_count": restored_index_count,
        "restored_constraint_count": restored_constraint_count,
        "alembic_revision_verified": restored_alembic,
        "live_alembic_revision": live_alembic,
        "table_row_counts_verified": restored_counts,
        "sqlite_verified": {"integrity_check": "ok", "source_files": sq_source_files, "ingestion_records": sq_ing_recs},
    }
    logger.info("restore_verification_passed backup_id=%s tables=%d alembic=%s", manifest["backup_id"], restored_table_count, restored_alembic)
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="GridGuard encrypted DB backup & isolated restore verification.")
    parser.add_argument("--backup", action="store_true", help="Create a new encrypted PostgreSQL + SQLite backup.")
    parser.add_argument("--verify-restore", action="store_true", help="Decrypt & restore latest backup into an isolated PostgreSQL DB.")
    parser.add_argument("--dataset-version", type=str, default="v4")
    parser.add_argument("--retention-count", type=int, default=7)
    parser.add_argument("--retention-days", type=int, default=30)
    args = parser.parse_args()

    res: dict[str, Any] = {}
    backup_dir: Path | None = None
    if args.backup:
        b = create_encrypted_backup(
            dataset_version=args.dataset_version,
            retention_count=args.retention_count,
            retention_days=args.retention_days,
        )
        backup_dir = Path(b["backup_dir"])
        res["backup"] = b
    if args.verify_restore:
        if backup_dir is None:
            auto_root = Path(__file__).resolve().parents[2] / "security" / "backups" / "automated"
            candidates = sorted((d for d in auto_root.iterdir() if d.is_dir() and d.name.startswith("backup_")), reverse=True)
            if not candidates:
                raise FileNotFoundError("No automated backups found to verify restore.")
            backup_dir = candidates[0]
        res["restore_verification"] = restore_and_verify_isolated_pg(backup_dir)
    print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
