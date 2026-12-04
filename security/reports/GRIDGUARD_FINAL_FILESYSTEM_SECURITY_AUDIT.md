# GridGuardAI v4 — Final Filesystem, Windows ACL & Symlink Security Audit

- **Audit Area:** `AUDIT 7 — Windows ACL, Symlink and Path Security`
- **Audit Mode:** Strict Read-Only (`2026-12-04T23:42:00+05:30`)
- **Overall Area Status:** **`PARTIAL`** *(Windows ACLs and path traversal verified PASS; Windows symlink test SKIPPED (`NOT VERIFIED`) and multi-user standard account probe NOT VERIFIED)*

---

## 1. Detailed Findings

### Finding `FS-SEC-01`: Windows ACL Least-Privilege Hardening Across Raw, Reference, Config, Secrets & Backups
- **Severity:** `INFORMATIONAL`
- **Status:** **`PASS`** *(Verified under Windows ACL inspection + owner UAC context)*
- **Existing Implementation:** Windows NTFS ACLs applied via `icacls`; automated regression test `test_b02_windows_acls_hardened_and_write_blocked` in [test_security_phase1.py](file:///d:/GridGuardAi/tests/unit/test_security_phase1.py#L263-L295).
- **Execution Evidence:** Verified zero `NT AUTHORITY\Authenticated Users` on `data/raw`, `data/reference`, `metadata/versions/v4/dataset_registry.db`, `metadata/versions/v4_manifest.json`, `security/backups`, `.env`, `config/`, and `config/pipeline.yaml` (and zero `BUILTIN\Users` on `.env` and `security/backups/`). Negative write probes confirm `PermissionError` on `data/raw`, `v4_manifest.json`, `.env`, and `config/pipeline.yaml` ([acl_validation.json](file:///d:/GridGuardAi/artifacts/release_assessment/gridguard_v4_final/02_security/acl_validation.json)).
- **Limitation:** No second non-admin local Windows account probe executed yet (see Audit 3 `BKP-SEC-03`).

### Finding `FS-SEC-02`: Path Traversal Containment in Versioned Helpers (`cr012`)
- **Severity:** `INFORMATIONAL`
- **Status:** **`PASS`**
- **Existing Implementation:** `ensure_within_directory()` in [base.py](file:///d:/GridGuardAi/data_platform/ingestion/base.py) and `versioned_rel` path normalization in [config.py](file:///d:/GridGuardAi/data_platform/config.py).
- **Execution Evidence:** `test_cr012_versioned_rel_rejects_traversal` PASSED in full pytest suite (`106 passed, 1 skipped`).

### Finding `FS-SEC-03`: Skipped Symlink Rejection Test (`test_fix3_rejects_symlink_version_directory`) & Unchecked Raw Symlinks in `scanner.py`
- **Severity:** `MEDIUM`
- **Status:** **`NOT VERIFIED`** *(Test skipped on Windows due to `os.symlink` privilege; `scanner.py` skips no `is_symlink()` check)*
- **Existing Implementation:**
  1. [test_final_rectification.py](file:///d:/GridGuardAi/tests/unit/test_final_rectification.py#L88-L99) calls `os.symlink(tmp_path / "data", v2_link, target_is_directory=True)` and calls `pytest.skip(...)` on `OSError` when Windows lacks Developer Mode / `SeCreateSymbolicLinkPrivilege`. Thus, `load_pipeline_config` symlink/junction blocking has **0 live execution evidence** on this host.
  2. [scanner.py](file:///d:/GridGuardAi/data_platform/discovery/scanner.py#L143-L160) iterates `root.rglob("*")` and reads `file_path` without rejecting symlinks or verifying `ensure_within_directory(file_path, root)` (an external symlink inside `data/raw/` could ingest unintended host files).
- **Root Cause:** Native Windows `os.symlink` requires elevation/Developer Mode whereas NTFS directory junctions (`cmd /c mklink /J` or `_winapi.CreateJunction`) work unprivileged; `scanner.py` lacked an explicit symlink/reparse-point guard.
- **Security Impact:** Symlink rejection logic in `config.py` is unverified in live execution (`1 skipped`), and `scanner.py` could follow unexpected symlinks inside source roots.
- **Recommended Remediation:**
  1. Add a companion Windows NTFS junction test (`mklink /J`) or mocked `is_symlink()`/`os.path.isjunction()` positive/negative test in [test_security_phase1.py](file:///d:/GridGuardAi/tests/unit/test_security_phase1.py) so symlink/junction rejection executes unconditionally without privilege skips (and run elevated / Developer Mode test once for native `os.symlink`).
  2. In [scanner.py](file:///d:/GridGuardAi/data_platform/discovery/scanner.py), reject `file_path.is_symlink()` and enforce resolved path containment within `root` (recording a quarantine/security warning rather than following outside links).
- **Blocks Data Pipeline Closure?:** **Yes** (per Closure Gate 7: symlink/path traversal must have executed positive/negative test evidence, not `SKIPPED`).
- **Verification Procedure:** Both junction/symlink rejection test and `scanner.py` external-symlink rejection test execute and `PASS` (`0 skipped`).
