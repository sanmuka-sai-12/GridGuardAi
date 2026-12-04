# GridGuardAI v4 — Final Excel, CSV & PDF Ingestion Security Audit

- **Audit Area:** `AUDIT 6 — Excel/CSV/PDF Ingestion Security`
- **Audit Mode:** Strict Read-Only (`2026-12-04T23:42:00+05:30`)
- **Overall Area Status:** **`PARTIAL`** *(CSV binary/NUL validation verified PASS and PDF size/page limits PASS; Excel lacks size/row/sheet caps, `defusedxml`, input path guard, and timeout)*

---

## 1. Legitimate Corpus Measurements (`320` Source Files)

| Format | Count | Maximum Observed File Size | Maximum Observed Pages / Notes |
| :--- | ---: | :--- | :--- |
| `.csv` | `288` | **`277.68 MB`** (`CHETNA_Power_Plants_daily.csv`) | Chunked UTF-8/CP1252/Latin-1 decoding with binary/NUL pre-check |
| `.xlsx` | `29` | **`47.57 MB`** (`December 2022.xlsx`) | Streaming ZIP XML (`xl/sharedStrings.xml`, worksheet XML) |
| `.xls` | `1` | **`0.37 MB`** (`regional-generation.xls`) | Legacy BIFF8 workbook via `xlrd` (`1,481` rows) |
| `.pdf` | `2` | **`1.26 MB`** (`LEHE1245-05.pdf`) | Max **`9` pages** (`LEHE1585-03.pdf` = `0.58 MB`, `3` pages) |

*Safe non-breaking configuration headroom above max legitimate files: CSV `>= 512 MiB`, Excel `>= 100 MiB`, Excel sheets `>= 25`, Excel rows per sheet `>= 500,000`, PDF `50 MiB` & `200` pages.*

---

## 2. Detailed Findings

### Finding `ING-SEC-01`: CSV Binary/NUL Validation (`Check 2`) & PDF Size/Page Caps
- **Severity:** `INFORMATIONAL`
- **Status:** **`PASS`**
- **Existing Implementation:** [csv_connector.py](file:///d:/GridGuardAi/data_platform/ingestion/csv_connector.py) enforces `validate_text_csv_content` rejecting NUL bytes and binary headers (`%PDF-`, `PK`, PNG, ELF/PE) without failing any of `288` valid raw CSVs; [pdf_connector.py](file:///d:/GridGuardAi/data_platform/ingestion/pdf_connector.py#L27-L68) enforces `MAX_PDF_SIZE_BYTES = 50 MiB` (`52,428,800`), `MAX_PDF_PAGES = 200`, output `ensure_within_directory`, and non-crashing exception catch.
- **Execution Evidence:** `test_check2_*` (`6` tests in `test_security_phase1.py`) + live full ingestion (`320/320` verified).

### Finding `ING-SEC-02`: Missing Input Path Containment, Excel Size/Row/Sheet Caps, `defusedxml`, & Execution Timeout
- **Severity:** `MEDIUM`
- **Status:** **`PARTIAL`** *(Failed files do not crash orchestration and return `ingestion_status="failed"`, but lack DoS bounds & XML bomb defense)*
- **Existing Implementation:**
  1. [excel_connector.py](file:///d:/GridGuardAi/data_platform/ingestion/excel_connector.py): Uses stdlib `xml.etree.ElementTree` (not `defusedxml`), buffers full sheet row lists in RAM (`rows.append(row)`), has **no max file size check**, **no max worksheet count**, **no max rows cap**, **no password-protected workbook check message**, and calls `ensure_within_directory` only on outputs (lines 192–193), not on `src_path` against approved roots.
  2. [pdf_connector.py](file:///d:/GridGuardAi/data_platform/ingestion/pdf_connector.py): Enforces size/page caps, **lacks extraction timeout** and **lacks input `ensure_within_directory`** check on `src_path`.
  3. [csv_connector.py](file:///d:/GridGuardAi/data_platform/ingestion/csv_connector.py): Streams CSV chunks cleanly, lacks explicit configurable `max_file_size_bytes` guard and input `ensure_within_directory`.
  4. **Formulas:** Neither `openpyxl` formula evaluation nor Excel macro execution is performed (`excel_connector.py` reads `<v>` cached values / raw XML cells only -> formula execution risk = **safe**).
- **Root Cause:** Ingestion hardening Phase 1 prioritized Check 2 (binary CSV rejection) and PDF page/size caps first.
- **Security Impact:** Maliciously crafted `.xlsx` (XML entity expansion / billion-row zip bomb) or unexpectedly huge CSV/PDF inside `data/raw` could exhaust RAM or hang ingestion indefinitely.
- **Recommended Remediation (Configured Safely Above Legitimate Corpus Maxima):**
  - Add configurable limits in `config/pipeline.yaml` (`max_csv_size_mb: 512`, `max_excel_size_mb: 100`, `max_excel_sheets: 25`, `max_excel_rows_per_sheet: 500000`, `max_pdf_size_mb: 50`, `max_pdf_pages: 200`, `extraction_timeout_seconds: 60`).
  - Reject XML DTD/entity declarations (`<!DOCTYPE` / `<!ENTITY`) in `_stream_xlsx_sheets` (or install `defusedxml`), enforce input `ensure_within_directory(src_path, project_root)` across CSV/Excel/PDF connectors, fail encrypted/corrupt/oversized inputs cleanly with logged error record (without touching existing legitimate files).
- **Blocks Data Pipeline Closure?:** **No** (recommended ingestion hardening; existing corpus validated `320/320` cleanly and malformed files return `ingestion_status="failed"` rather than crashing).
- **Verification Procedure:** Unit tests feeding synthetic XML-entity `.xlsx`, `>max_sheets` workbook, corrupt `.xls`/`.pdf`, traversal `relative_path`, and confirming all `320` real corpus files still ingest with `0` regressions.
