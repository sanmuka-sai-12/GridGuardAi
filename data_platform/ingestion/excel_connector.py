"""Excel connector for .xlsx (streaming XML) and .xls (xlrd) workbooks."""

from __future__ import annotations

import json
import time
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import xlrd

from data_platform.discovery.scanner import SourceFileRecord
from data_platform.ingestion.base import (
    BaseConnector,
    atomic_output_path,
    atomic_write_text,
    ensure_within_directory,
    resolve_bronze_target_dir,
    run_with_retries,
    sanitize_name,
    utc_now_iso,
)
from data_platform.ingestion.csv_connector import make_arrow_safe_columns
from data_platform.ingestion.models import IngestionResult

_MAIN_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_REL_NS = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_PKG_REL_NS = "{http://schemas.openxmlformats.org/package/2006/relationships}"


def _col_ref_to_index(cell_ref: str) -> int:
    """Convert Excel cell coordinate like 'AB12' to 0-based column index."""
    idx = 0
    for ch in cell_ref:
        if ch.isalpha():
            idx = idx * 26 + (ord(ch.upper()) - ord("A") + 1)
        else:
            break
    return max(0, idx - 1)


def _stream_xlsx_sheets(xlsx_path: Path) -> tuple[dict[str, Any], list[tuple[str, list[list[str]]]]]:
    """Stream all worksheets from an .xlsx archive without loading whole DOM trees."""
    extra_meta: dict[str, Any] = {}
    sheets_out: list[tuple[str, list[list[str]]]] = []

    with zipfile.ZipFile(xlsx_path, "r") as zf:
        names = set(zf.namelist())
        shared_strings: list[str] = []
        if "xl/sharedStrings.xml" in names:
            with zf.open("xl/sharedStrings.xml") as sf:
                for _, elem in ET.iterparse(sf, events=("end",)):
                    if elem.tag == f"{_MAIN_NS}si":
                        shared_strings.append("".join(t.text or "" for t in elem.iter(f"{_MAIN_NS}t")))
                        elem.clear()

        wb_xml = ET.fromstring(zf.read("xl/workbook.xml"))
        rels_xml = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
        rid_to_target = {
            rel.attrib["Id"]: rel.attrib["Target"]
            for rel in rels_xml.findall(f"{_PKG_REL_NS}Relationship")
        }

        for sheet_el in wb_xml.iter(f"{_MAIN_NS}sheet"):
            sname = sheet_el.attrib["name"]
            rid = sheet_el.attrib[f"{_REL_NS}id"]
            target = rid_to_target[rid].lstrip("/")
            if not target.startswith("xl/"):
                target = "xl/" + target
            if target not in names:
                continue

            rows: list[list[str]] = []
            max_cols = 0
            with zf.open(target) as sh_f:
                for _, elem in ET.iterparse(sh_f, events=("end",)):
                    if elem.tag == f"{_MAIN_NS}row":
                        row_dict: dict[int, str] = {}
                        fallback_col = 0
                        for cell in elem.findall(f"{_MAIN_NS}c"):
                            ref = cell.attrib.get("r", "")
                            col_idx = _col_ref_to_index(ref) if ref else fallback_col
                            fallback_col = col_idx + 1
                            ctype = cell.attrib.get("t", "")
                            val = ""
                            if ctype == "s":
                                v_el = cell.find(f"{_MAIN_NS}v")
                                if v_el is not None and v_el.text is not None:
                                    s_idx = int(v_el.text)
                                    val = shared_strings[s_idx] if s_idx < len(shared_strings) else v_el.text
                            elif ctype == "inlineStr":
                                val = "".join(t.text or "" for t in cell.iter(f"{_MAIN_NS}t"))
                            else:
                                v_el = cell.find(f"{_MAIN_NS}v")
                                if v_el is not None and v_el.text is not None:
                                    val = v_el.text
                            row_dict[col_idx] = val
                            if col_idx + 1 > max_cols:
                                max_cols = col_idx + 1
                        if row_dict:
                            row = [row_dict.get(i, "") for i in range(max_cols)]
                            rows.append(row)
                        elem.clear()

            if sname == "_osi_config":
                extra_meta["osi_config"] = rows
                continue

            if max_cols > 0:
                padded = [r + [""] * (max_cols - len(r)) for r in rows]
                sheets_out.append((sname, padded))

    return extra_meta, sheets_out


def _read_xls_sheets(xls_path: Path) -> list[tuple[str, list[list[str]]]]:
    """Read all worksheets from a legacy .xls file using xlrd."""
    wb = xlrd.open_workbook(xls_path)
    sheets_out: list[tuple[str, list[list[str]]]] = []
    for sname in wb.sheet_names():
        ws = wb.sheet_by_name(sname)
        if ws.nrows == 0 or ws.ncols == 0:
            continue
        rows = [
            [str(ws.cell_value(r, c)).strip() for c in range(ws.ncols)]
            for r in range(ws.nrows)
        ]
        sheets_out.append((sname, rows))
    return sheets_out


def _extract_headers_and_data(sheet_name: str, rows: list[list[str]]) -> tuple[list[str], list[list[str]], dict[str, Any]]:
    """Detect header rows vs data rows cleanly for SCADA 2-row, Report 1-row, and CEA .xls."""
    if not rows:
        return [], [], {}

    # SCADA 2-row header: Row 0 starts with "Time" and Row 1 col 0 is empty
    if len(rows) >= 2 and rows[0] and rows[0][0].strip() == "Time" and rows[1][0].strip() == "":
        r0, r1 = rows[0], rows[1]
        raw_cols = [
            (r1[i].strip() or r0[i].strip() or f"col_{i}")
            for i in range(len(r0))
        ]
        return raw_cols, rows[2:], {"header_rows": [r0, r1]}

    # Legacy CEA regional-generation.xls: multi-row title + merged header rows 1..5
    if sheet_name == "OPM1_2" and len(rows) >= 5 and "POWER STATION" in rows[2][0]:
        col_names = [f"col_{i+1}" for i in range(len(rows[0]))]
        return col_names, rows[5:], {"report_header_rows": rows[:5]}

    # Standard 1-row header (e.g., "Report" sheet)
    return [c.strip() for c in rows[0]], rows[1:], {"header_rows": [rows[0]]}


class ExcelConnector(BaseConnector):
    """Ingests .xlsx and .xls workbooks per sheet into Bronze Parquet + metadata JSON."""

    def ingest(self, record: SourceFileRecord) -> list[IngestionResult]:
        t0 = time.perf_counter()
        src_path = self.config.project_root / record.relative_path
        bronze_dir = resolve_bronze_target_dir(self.config, record)
        bronze_dir.mkdir(parents=True, exist_ok=True)
        file_stem = sanitize_name(src_path.stem)

        def _run() -> list[IngestionResult]:
            ext = src_path.suffix.lower()
            if ext == ".xlsx":
                extra_meta, sheets = _stream_xlsx_sheets(src_path)
            elif ext == ".xls":
                extra_meta, sheets = {}, _read_xls_sheets(src_path)
            else:
                raise ValueError(f"Unsupported Excel extension: {ext}")

            results: list[IngestionResult] = []
            for sname, raw_rows in sheets:
                raw_cols, data_rows, hdr_meta = _extract_headers_and_data(sname, raw_rows)
                if not raw_cols:
                    continue
                safe_cols = make_arrow_safe_columns(raw_cols)
                col_count = len(safe_cols)
                normalized_rows = [
                    (r[:col_count] + [""] * max(0, col_count - len(r)))
                    for r in data_rows
                ]
                df = pd.DataFrame(normalized_rows, columns=safe_cols, dtype=str)
                sheet_tag = sanitize_name(sname)
                bronze_parquet = ensure_within_directory(bronze_dir / f"{file_stem}__{sheet_tag}.parquet", self.config.bronze_dir)
                metadata_json = ensure_within_directory(bronze_dir / f"{file_stem}__{sheet_tag}.metadata.json", self.config.bronze_dir)

                table = pa.Table.from_pandas(df, preserve_index=False)
                with atomic_output_path(bronze_parquet) as tmp_pq:
                    pq.write_table(table, tmp_pq, compression="snappy")

                meta_payload = {
                    "source_file_id": record.source_file_id,
                    "dataset_id": record.dataset_id,
                    "source_path": record.relative_path,
                    "file_hash": record.sha256,
                    "sheet_name": sname,
                    "original_columns": raw_cols,
                    "bronze_columns": safe_cols,
                    "row_count": len(df),
                    "column_count": col_count,
                    **hdr_meta,
                    **extra_meta,
                }
                atomic_write_text(metadata_json, json.dumps(meta_payload, indent=2), encoding="utf-8")

                results.append(
                    IngestionResult(
                        dataset_id=record.dataset_id,
                        source_file_id=record.source_file_id,
                        source_path=record.relative_path,
                        file_hash=record.sha256,
                        ingestion_timestamp=utc_now_iso(),
                        source_format=record.source_format,
                        detected_encoding="binary-xml" if ext == ".xlsx" else "biff8",
                        detected_delimiter="",
                        sheet_name=sname,
                        row_count=len(df),
                        column_count=col_count,
                        ingestion_status="ingested",
                        bronze_output_path=bronze_parquet.relative_to(self.config.project_root).as_posix(),
                        metadata_output_path=metadata_json.relative_to(self.config.project_root).as_posix(),
                        duration_seconds=round(time.perf_counter() - t0, 4),
                        chunked=False,
                    )
                )

            if not results:
                raise ValueError(f"No non-empty data sheets found in {src_path}")
            return results

        try:
            return run_with_retries(
                _run,
                max_retries=self.config.ingestion.max_retries,
                logger=self.logger,
                label=record.relative_path,
            )
        except Exception as exc:
            if self.logger:
                self.logger.exception("excel_ingestion_failed path=%s error=%s", record.relative_path, exc)
            return [
                IngestionResult(
                    dataset_id=record.dataset_id,
                    source_file_id=record.source_file_id,
                    source_path=record.relative_path,
                    file_hash=record.sha256,
                    ingestion_timestamp=utc_now_iso(),
                    source_format=record.source_format,
                    detected_encoding="",
                    detected_delimiter="",
                    sheet_name="",
                    row_count=0,
                    column_count=0,
                    ingestion_status="failed",
                    duration_seconds=round(time.perf_counter() - t0, 4),
                    error_message=str(exc),
                )
            ]
