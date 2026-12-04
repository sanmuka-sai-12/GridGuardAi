# GridGuardAI v4 — Phase 0 & Phase 1 Security Remediation Report

- **Timestamp (Local):** `2026-12-04T17:00:00+05:30`
- **Repository:** `D:\GridGuardAi`
- **Overall Status:** Phase 0 Baseline & Backups **COMPLETED & VERIFIED**; Phase 1 **Check 2 (CSV binary/magic validation)**, **Check 47 (PostgreSQL least-privilege roles)**, **Check 48 (6-schema ACLs & default privileges)**, **Check 51 (Alembic vs runtime privilege separation)**, and **Check 73 DB/SQLite permission regression tests COMPLETED & VERIFIED**; **Checks 44 & 63 (Windows `icacls` filesystem ACL modification)** **DEFERRED PER USER SELECTION** (staging commands & rollback snapshots remain ready).

---

## 1. Phase 0 — Baseline & Verified Backups

- **Git Branch / Commit:** `fix_data_pipeline` @ `1ea0d65375df439ab95b192a136249c8fef8f94c`
- **Baseline Test Suite (`.venv\Scripts\python.exe -m pytest tests/ -q`):** `90 passed, 1 skipped in 34.40s`
- **PostgreSQL 17 Container:** `gridguard-postgres` (`PostgreSQL 17.11`), pre-hardening baseline used single superuser `gridguard_admin` (`usesuper=True`) and `nspacl = None` across all 6 custom schemas (`catalog`, `energy`, `gridguard`, `metadata`, `pipeline`, `quality`).
- **Windows Identity (`whoami /groups`):** `LAPTOP-03U2G1O3\kudir` (`Medium Mandatory Level`; `BUILTIN\Administrators` deny-only when unelevated); file owner across `data\raw`, `metadata\versions\v4\dataset_registry.db`, and `metadata\versions\v4_manifest.json`.
- **Pre-Hardening Verified Backups (`security/backups/`):**
  - `gridguard_pg17_pre_hardening.dump` (`213,604` B, `pg_restore -l`: `6` schemas, `18` `TABLE DATA` entries, SHA-256 `7f27b741f514dd22e2eaaf707e57a215e2dda474d7cb7132153d98d9773110e9`)
  - `gridguard_pg17_pre_hardening.sql` (`2,486,803` B, SHA-256 `9d05135a7651af33842e765a82d7c3f8cdfa85340aba1058a42b33a8cfd882d3`)
  - `v4_dataset_registry_pre_hardening.db` (`2,060,288` B, `PRAGMA integrity_check = ok`, exact counts `logical_datasets=16, source_files=320, ingestion_records=348, schema_snapshots=348`, SHA-256 `65cbf8a1fa4e88f1caeea461eaa7c0b7e97819a02f0df505998df9de18981063`)
  - `v1_dataset_registry_pre_hardening.db` (`2,048,000` B, `PRAGMA integrity_check = ok`, SHA-256 `59003ee43f2185330b68fa0f290aaf645056fffcf54cf3890b127b9d0b9f7524`)
  - Windows ACL rollback snapshots: `security/backups/acl_{data_raw,data_reference,v4_registry,v4_manifest}.txt`.

---

## 2. Files Modified & Created in Phase 1

- **Modified Code & Templates:**
  - [csv_connector.py](file:///d:/GridGuardAi/data_platform/ingestion/csv_connector.py): Added `_BINARY_SIGNATURES` and `validate_text_csv_content()` called prior to encoding detection in `CSVConnector.ingest._run()` to reject NUL bytes, control characters, PNG/PDF/ZIP/OLE2/JPEG/GIF/ELF/GZIP/Parquet/Windows PE headers.
  - [session.py](file:///d:/GridGuardAi/data_platform/db/session.py): Added `get_migration_database_url()` honoring `ALEMBIC_DATABASE_URL` / `MIGRATION_DATABASE_URL` with safe fallback.
  - [env.py](file:///d:/GridGuardAi/alembic/env.py): Updated offline & online Alembic runners to use `get_migration_database_url()` (`gridguard_migrator`) and check `information_schema.schemata` before schema creation.
  - [.env.example](file:///d:/GridGuardAi/.env.example): Documented separated `DATABASE_URL` (`gridguard_runtime`), `ALEMBIC_DATABASE_URL` (`gridguard_migrator`), `INGEST_DATABASE_URL` (`gridguard_ingest`), and `READONLY_DATABASE_URL` (`gridguard_readonly`).
  - `.env` (gitignored, not committed): Switched `DATABASE_URL` to `gridguard_runtime` and added `ALEMBIC_DATABASE_URL`, `INGEST_DATABASE_URL`, and `READONLY_DATABASE_URL` with distinct local generated credentials.
- **Added Security SQL, Tests & Reports:**
  - [001_roles_and_schema_privileges.sql](file:///d:/GridGuardAi/security/sql/001_roles_and_schema_privileges.sql) & [001_rollback_roles_and_privileges.sql](file:///d:/GridGuardAi/security/sql/001_rollback_roles_and_privileges.sql)
  - [test_security_phase1.py](file:///d:/GridGuardAi/tests/unit/test_security_phase1.py)
  - [v4_security_audit_report.md](file:///d:/GridGuardAi/doc/v4_security_audit_report.md) (updated status summary & checks `2, 47, 48, 51, 73`)

---

## 3. Applied PostgreSQL Role & Schema Permission Matrix

Verified live on `gridguard` (`pg_roles` + `pg_namespace`) after applying [001_roles_and_schema_privileges.sql](file:///d:/GridGuardAi/security/sql/001_roles_and_schema_privileges.sql):

| Role | Privileges | Verified Live `nspacl` / Ownership Scope |
| :--- | :--- | :--- |
| **`gridguard_admin`** | `LOGIN SUPERUSER` | Disaster-recovery / admin only; removed from runtime `DATABASE_URL` |
| **`gridguard_migrator`** | `LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS` | Owns all 6 schemas (`catalog`, `energy`, `gridguard`, `metadata`, `pipeline`, `quality`), all 18 tables, 11 sequences, and `public.alembic_version`; Alembic connects via `ALEMBIC_DATABASE_URL` |
| **`gridguard_runtime`** | `LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS` | `USAGE` + `SELECT, INSERT, UPDATE` + sequence `USAGE` across all 6 schemas; `SELECT` only on `public.alembic_version`; zero `DELETE`/`TRUNCATE`/`DDL` |
| **`gridguard_ingest`** | `LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS` | `USAGE` + `SELECT, INSERT, UPDATE` on `metadata, quality, catalog, pipeline`; **zero access** to `energy` or `gridguard` |
| **`gridguard_readonly`** | `LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS` | `USAGE` + `SELECT` only on all 6 schemas + `public.alembic_version` |

Default privileges configured via `ALTER DEFAULT PRIVILEGES FOR ROLE gridguard_migrator` across future tables and sequences.

---

## 4. Deferred Windows ACL Hardening (Checks 44 & 63)

Windows ACL modifications on `data\raw`, `data\reference`, `metadata\versions\v4\dataset_registry.db`, and `metadata\versions\v4_manifest.json` were **not executed** because they were unselected in your approval step. Commands remain staged for review/execution whenever ready:

```powershell
icacls data\raw /inheritance:d
icacls data\raw /remove:g "Authenticated Users"
icacls data\raw /grant:r "LAPTOP-03U2G1O3\kudir:(OI)(CI)(RX)"

icacls data\reference /inheritance:d
icacls data\reference /remove:g "Authenticated Users"
icacls data\reference /grant:r "LAPTOP-03U2G1O3\kudir:(OI)(CI)(RX)"

icacls metadata\versions\v4_manifest.json /inheritance:d
icacls metadata\versions\v4_manifest.json /remove:g "Authenticated Users"
icacls metadata\versions\v4_manifest.json /grant:r "LAPTOP-03U2G1O3\kudir:(R)"

icacls metadata\versions\v4\dataset_registry.db /inheritance:d
icacls metadata\versions\v4\dataset_registry.db /remove:g "Authenticated Users"
icacls metadata\versions\v4\dataset_registry.db /grant:r "LAPTOP-03U2G1O3\kudir:(M)"
```

---

## 5. Verification Evidence After Final Changes

- **CSV Scan (`288` real CSVs in `data/raw` & `data/reference`):** `0` false positives flagged.
- **Targeted Security Regression Suite (`tests/unit/test_security_phase1.py`):** `9 passed` — verifies exact binary probe `b"a,b\n\x00\x01\x89PNG,2\n"` + PDF/ZIP/PNG/PE rejection, UTF-8-BOM & Latin-1 ingestion, `ALEMBIC_DATABASE_URL` precedence, SQLite `read_only=True` write denial, and live privilege enforcement across all 4 new PostgreSQL roles.
- **Alembic Check (`alembic current` under `gridguard_migrator`):** `0e299d0294a7 (head)`.
- **Live Pipeline Sync (`run_pipeline --stages reconciliation --dataset-version v4 --require-postgres` under `gridguard_runtime`):** `status=success`, `12/12` reconciliation checks passed, `pg_sync_status=synced` (`pg_run_id=105`).
- **Frozen `v4` Manifest Verification (`versioning --verify v4`):** `passed (72/72)`.
- **Full Pytest Suite (`python -m pytest tests/ -q`):** **`99 passed, 1 skipped in 34.60s`** (sole skip is Windows Dev Mode `os.symlink` privilege in `test_final_rectification.py:96`).

---

## 6. Before-and-After Status (Phase 1 Scope Checks)

| Check | Description | Before | After | Notes |
| ---: | :--- | :--- | :--- | :--- |
| **2** | CSV binary & magic-byte validation | **FAIL** | **PASS** | `validate_text_csv_content` + `9/9` tests passing |
| **44** | SQLite registry permissions | **FAIL** | **FAIL** | Deferred pending Windows `icacls` approval; SQLite `read_only=True` verified |
| **47** | PostgreSQL least-privilege runtime role | **FAIL** | **PASS** | Runtime switched to `gridguard_runtime` (`rolsuper=False`) |
| **48** | PostgreSQL schema-level permissions | **NOT IMPLEMENTED** | **PASS** | Explicit grants + `DEFAULT PRIVILEGES` on all 6 schemas verified |
| **51** | Migration vs runtime privilege separation | **NOT IMPLEMENTED** | **PASS** | Alembic uses `gridguard_migrator` via `ALEMBIC_DATABASE_URL` |
| **63** | Overall raw/manifest/DB access control | **FAIL** | **FAIL** | PostgreSQL role access **PASS**; Windows `icacls` deferred |
| **73** | Permission regression tests | **PARTIAL** | **PARTIAL** | SQLite RO & live PostgreSQL role tests **PASS**; Windows OS ACL negative test pending `icacls` apply |

---

## 7. Next Steps for Phase 2
1. Decide when to apply the staged Windows `icacls` commands (`Checks 44, 63`) and add OS-level negative ACL test.
2. Remediate remaining `PARTIAL` / `NOT IMPLEMENTED` checks from [v4_security_audit_report.md](file:///d:/GridGuardAi/doc/v4_security_audit_report.md): automated encrypted PostgreSQL backup workflow (**Check 52**), PostgreSQL TLS (`SHOW ssl`) (**Check 50**), direct connector source containment (**Check 4**), CSV/Excel file-size & sheet caps + `defusedxml` (**Checks 3, 10, 65**), PDF extraction timeout (**Check 11**), source symlink rejection in `scanner.py` (**Checks 6, 68**), global vs chunk-local outlier thresholds (**Check 33**), and atomic Silver/Gold Parquet publication (**Check 43**).
