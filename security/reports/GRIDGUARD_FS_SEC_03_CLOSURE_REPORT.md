# GridGuardAI v4 — `FS-SEC-03` Closure Report

- **Blocker ID:** `FS-SEC-03` (Symlink, Windows NTFS Junction, & Discovery Path Traversal Hardening)
- **Status:** `CLOSED` (`VERIFIED`)

## 1. Root Cause & Fix Summary

`data_platform/discovery/scanner.py` previously walked source directories with `Path.rglob("*")`, which did not proactively prune symlinks/reparse points before directory descent and lacked an unprivileged Windows NTFS directory-junction integration test (`tests/unit/test_final_rectification.py:96` skips unprivileged file-symlink creation on Windows).

### Implemented Code Changes
1. **`data_platform/config.py`**
   - Exported `is_symlink_or_junction(path)` compatible with Python `3.11.7` using `path.is_symlink()`, optional `os.path.isjunction` when available, and `os.lstat` `st_file_attributes` `FILE_ATTRIBUTE_REPARSE_POINT` (`0x400`).
   - Added `is_unsafe_source_path(path, approved_root)` to walk path ancestors checking reparse points and enforce `resolve(strict=True).relative_to(...)` containment inside `approved_root`.
2. **`data_platform/discovery/scanner.py`**
   - Replaced `root.rglob("*")` with `os.walk(root, topdown=True, followlinks=False)`.
   - Pruned unsafe subdirectories (symlinks, NTFS junctions, and containment escapes) prior to descent.
   - Added an immediate pre-read `is_unsafe_source_path` check before reading/hashing each candidate file (TOCTOU mitigation).
   - Emitted structured `discovery_unsafe_path_rejected` security warnings and populated `security_rejections_count` + `security_rejections` in the discovery report.

## 2. Verification & Test Evidence

- Added to `tests/unit/test_security_phase1.py`:
  1. `test_fs_sec_03_scanner_and_config_reject_symlinks_traversal_and_missing` (mocked symlinks, traversal escapes, broken links)
  2. `test_fs_sec_03_real_windows_junction_rejected_by_scanner_and_config` (creates real unprivileged Windows `cmd /c mklink /J` junctions pointing externally, internally to non-source directory `data/cleaned`, and to `versions/v2`, asserts rejection in both `load_pipeline_config` and `discover_sources`, and removes junctions via `cmd /c rmdir`).
- `tests/unit/test_security_phase1.py`: **`15 passed, 0 skipped`**.
- Discovery & `v4` integrity verification: `320/320` approved source files verified against `metadata/versions/v4/dataset_registry.db` with `0` checksum mismatches and `0` missing/stale entries.
- Verified Windows ACLs (`icacls`):
  - `data\raw` & `data\reference`: `LAPTOP-03U2G1O3\kudir:(OI)(CI)(RX)`
  - `metadata\versions\v4_manifest.json`: `LAPTOP-03U2G1O3\kudir:(R)` (inheritance removed)
  - `.env`: `LAPTOP-03U2G1O3\kudir:(R)`
  - `security\backups`: `LAPTOP-03U2G1O3\kudir:(OI)(CI)(M)` (restricted to Administrators, SYSTEM, `kudir`)
