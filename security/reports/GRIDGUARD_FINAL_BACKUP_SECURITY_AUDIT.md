# GridGuardAI v4 — Final Backup & Recovery Security Audit

- **Audit Area:** `AUDIT 3 — Backup and Recovery Security`
- **Audit Mode:** Strict Read-Only (`2026-12-04T23:42:00+05:30`)
- **Overall Area Status:** **`NOT VERIFIED` (Multi-account access probe)** / **`PARTIAL` (Unauthenticated CBC cipher)** *(Backup creation, SHA-256 verification, retention, and isolated PG restore are verified PASS)*

---

## 1. Detailed Findings

### Finding `BKP-SEC-01`: Encrypted PG + SQLite Backup, SHA-256 Integrity & Isolated Restore Drill
- **Severity:** `INFORMATIONAL`
- **Status:** **`PASS`**
- **Existing Implementation:** [backup_manager.py](file:///d:/GridGuardAi/data_platform/db/backup_manager.py) performs atomic `pg_dump -Fc`, SQLite `.backup()` + `PRAGMA integrity_check`, OpenSSL PBKDF2-100k encryption using `.env` `GRIDGUARD_BACKUP_KEY` passed via container env (never CLI args), SHA-256 `backup_manifest.json`, retention pruning preserving `*pre_hardening*`, and automated temporary DB restore checks. `security/backups/` ACL removes `Authenticated Users` and `BUILTIN\Users`.
- **Execution Evidence:** `backup_20261204T175347Z_a90865` passed `restore_verification` against isolated DB `gridguard_restore_verify_dfc5cecc`: `6` schemas, `18` tables, `24` indexes, `27` constraints, Alembic `0e299d0294a7`, `7/7` live row-count matches (`pipeline.pipeline_runs=115`), SQLite `integrity_check=ok` ([restore_test_report.json](file:///d:/GridGuardAi/artifacts/release_assessment/gridguard_v4_final/03_backup_recovery/restore_test_report.json)), plus `test_b03_*` unit tests passing.

### Finding `BKP-SEC-02`: `AES-256-CBC` Lack of Authenticated Cipher Mode (Relies on Manifest SHA-256)
- **Severity:** `MEDIUM`
- **Status:** **`PARTIAL`**
- **Existing Implementation:** [backup_manager.py](file:///d:/GridGuardAi/data_platform/db/backup_manager.py#L26-L85) invokes OpenSSL `enc -aes-256-cbc -pbkdf2 -iter 100000 -salt` because `cryptography` is absent from `.venv` and OpenSSL `enc` does not support AEAD modes (`-aes-256-gcm` fails in OpenSSL `enc` CLI). Integrity/tampering is currently detected externally by `verify_backup_integrity()` checking artifact SHA-256 digests in `backup_manifest.json`.
- **Root Cause:** Choice of OpenSSL CLI `enc` without `cryptography` AEAD (`AESGCM` / `ChaCha20Poly1305`) or signed HMAC over `(ciphertext + manifest)`.
- **Security Impact:** If an attacker modifies **both** the encrypted `.enc` blob and the plaintext `backup_manifest.json` SHA-256 (same folder), `aes-256-cbc` does not itself fail an authentication tag check (though `pg_restore`/`sqlite3` header parsing rejects corrupt structures).
- **Recommended Remediation:** Add `cryptography` (or compute HMAC-SHA256 using derived subkey stored/verified on restore) supporting AEAD `AES-256-GCM` for v2 archives while maintaining backward-compatible fallback decryption for existing `aes-256-cbc-pbkdf2-sha256-100k` backups.
- **Blocks Data Pipeline Closure?:** **No** (recommended hardening, non-blocking while `security/backups/` is owner/Admin ACL-restricted and legacy backups remain readable).
- **Verification Procedure:** Round-trip encrypt/decrypt & tamper one ciphertext byte expecting immediate AEAD tag error while still restoring `backup_20261204T175347Z_a90865`.

### Finding `BKP-SEC-03`: No Separate Non-Admin Windows Account Access Test Executed
- **Severity:** `HIGH`
- **Status:** **`NOT VERIFIED`**
- **Existing Implementation:** `Get-LocalUser` shows `kudir` is the sole enabled interactive local account (`Administrator`/`Guest`/`DefaultAccount` disabled; `CodexSandbox*` are sandbox service accounts).
- **Execution Evidence:** `icacls` inspections (`acl_validation.json`) prove `Authenticated Users` and `BUILTIN\Users` are absent from `.env` and `security/backups/` and `BUILTIN\Users` has only `(RX)` on `data/raw`, `data/reference`, `config/`, and `v4_manifest.json`; however, **no live access attempt was executed from an independent standard Windows account** (`test_user`).
- **Root Cause:** No secondary standard local Windows test account exists on this host.
- **Security Impact:** Multi-user OS isolation is inferred from NTFS ACLs rather than proven dynamically by logging in / `runas` as an unprivileged second user.
- **Recommended Remediation:** Under administrator elevation, create a temporary non-admin Windows test user (or inspect token via `AccessCheck` Win32 API), run negative read probes on `.env`/`security/backups/` and write probes on `data/raw`/`data/reference`/`v4_manifest.json`/`config/`, record results, and remove the test account.
- **Blocks Data Pipeline Closure?:** **Clarified by Stage B review** (counts as unverified multi-user OS check until executed or formally waived for single-user workstation).
- **Verification Procedure:** Execute positive/negative file operations under a separate non-admin security context and assert `PermissionError`.
