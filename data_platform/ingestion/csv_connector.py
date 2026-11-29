"""CSV connector with encoding detection, delimiter validation, and chunked Bronze Parquet output."""

from __future__ import annotations

import csv
import json
import time
from pathlib import Path
from typing import Any

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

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
from data_platform.ingestion.models import IngestionResult


def make_arrow_safe_columns(raw_columns: list[str]) -> list[str]:
    """Ensure every column name is non-empty and unique for PyArrow Parquet."""
    seen: dict[str, int] = {}
    safe: list[str] = []
    for idx, col in enumerate(raw_columns):
        base = col if col != "" else f"__empty_col_{idx}"
        count = seen.get(base, 0)
        seen[base] = count + 1
        safe.append(base if count == 0 else f"{base}__dup_{count}")
    return safe


def detect_encoding(file_path: Path, fallbacks: tuple[str, ...]) -> str:
    """Detect file encoding from the leading byte sample using configured fallbacks."""
    with file_path.open("rb") as fh:
        sample = fh.read(262_144)
    for enc in fallbacks:
        try:
            sample.decode(enc)
            return enc
        except UnicodeDecodeError:
            continue
    raise UnicodeDecodeError("unknown", sample[:64], 0, 1, f"Failed fallbacks: {fallbacks}")


def _inspect_csv_structure(
    file_path: Path,
    encoding: str,
    candidate_delimiters: tuple[str, ...],
    forced_delimiter: str | None = None,
) -> dict[str, Any]:
    """Read leading lines to detect preambles, multi-row headers, delimiter, and column counts."""
    preamble: list[str] = []
    header_idx = 0
    lines: list[str] = []

    with file_path.open("r", encoding=encoding, errors="strict", newline="") as fh:
        for _ in range(60):
            line = fh.readline()
            if not line:
                break
            lines.append(line.rstrip("\r\n"))

    if not lines:
        raise ValueError(f"Empty CSV file: {file_path}")

    if lines[0].strip() == "-BEGIN HEADER-":
        for idx, line in enumerate(lines):
            preamble.append(line)
            if line.strip() == "-END HEADER-":
                header_idx = idx + 1
                break
        if header_idx == 0 or header_idx >= len(lines):
            raise ValueError(f"Malformed -BEGIN HEADER-/-END HEADER- block in {file_path}")

    sample_lines = [ln for ln in lines[header_idx : header_idx + 15] if ln.strip()]
    if not sample_lines:
        raise ValueError(f"No header/data lines found after preamble in {file_path}")

    delimiter = _select_and_validate_delimiter(
        sample_lines=sample_lines,
        candidates=(forced_delimiter,) if forced_delimiter else candidate_delimiters,
        file_path=file_path,
        forced=forced_delimiter is not None,
    )

    parsed_rows = [next(csv.reader([ln], delimiter=delimiter)) for ln in sample_lines]
    raw_header = parsed_rows[0]
    col_count = len(raw_header)

    # Detect CEC/SAM 3-row metadata header (Row 2 starts with "Units", Row 3 starts with "[0]")
    skip_after_header: list[int] = []
    units_row: list[str] = []
    sam_keys_row: list[str] = []
    if (
        len(parsed_rows) >= 3
        and parsed_rows[1]
        and parsed_rows[1][0].strip() == "Units"
        and parsed_rows[2]
        and parsed_rows[2][0].strip() == "[0]"
    ):
        units_row = parsed_rows[1]
        sam_keys_row = parsed_rows[2]
        skip_after_header = [header_idx + 1, header_idx + 2]

    return {
        "header_line_index": header_idx,
        "preamble": preamble,
        "delimiter": delimiter,
        "raw_columns": raw_header,
        "column_count": col_count,
        "skip_rows": list(range(header_idx)) + skip_after_header,
        "units_row": units_row,
        "sam_keys_row": sam_keys_row,
    }


def _select_and_validate_delimiter(
    sample_lines: list[str],
    candidates: tuple[str, ...],
    file_path: Path,
    forced: bool = False,
) -> str:
    """Pick delimiter producing consistent multi-column rows and validate column counts."""
    if forced:
        delim = candidates[0]
        header_cols = len(next(csv.reader([sample_lines[0]], delimiter=delim)))
        if header_cols < 2:
            raise ValueError(f"Forced delimiter {delim!r} produced <2 columns in {file_path}")
        return delim

    best_delim: str | None = None
    best_score = -1.0

    for delim in candidates:
        counts = [len(next(csv.reader([ln], delimiter=delim))) for ln in sample_lines]
        header_cols = counts[0]
        if header_cols < 2:
            continue
        consistent = sum(1 for c in counts[1:] if c == header_cols)
        ratio = consistent / max(1, len(counts) - 1) if len(counts) > 1 else 1.0
        score = ratio * 1000 + header_cols
        if ratio >= 0.8 and score > best_score:
            best_score = score
            best_delim = delim

    if best_delim is None:
        raise ValueError(
            f"Could not reliably infer delimiter from {candidates} for {file_path}"
        )
    return best_delim


class CSVConnector(BaseConnector):
    """Ingests standard, NASA/POWER, CEC/SAM, and large chunked CSV files to Bronze Parquet."""

    forced_delimiter: str | None = None

    def ingest(self, record: SourceFileRecord) -> list[IngestionResult]:
        t0 = time.perf_counter()
        src_path = ensure_within_directory(self.config.project_root / record.relative_path, self.config.project_root)
        bronze_dir = ensure_within_directory(resolve_bronze_target_dir(self.config, record), self.config.bronze_dir)
        bronze_dir.mkdir(parents=True, exist_ok=True)
        stem = sanitize_name(src_path.stem)
        bronze_parquet = ensure_within_directory(bronze_dir / f"{stem}.parquet", self.config.bronze_dir)
        metadata_json = ensure_within_directory(bronze_dir / f"{stem}.metadata.json", self.config.bronze_dir)

        def _run() -> IngestionResult:
            encoding = detect_encoding(src_path, self.config.ingestion.encoding_fallbacks)
            info = _inspect_csv_structure(
                file_path=src_path,
                encoding=encoding,
                candidate_delimiters=self.config.ingestion.candidate_delimiters,
                forced_delimiter=self.forced_delimiter,
            )
            delimiter = str(info["delimiter"])
            raw_columns: list[str] = list(info["raw_columns"])
            safe_columns = make_arrow_safe_columns(raw_columns)
            col_count = len(safe_columns)
            skip_rows: list[int] = list(info["skip_rows"])

            is_large = record.file_size_bytes >= self.config.ingestion.large_file_threshold_bytes
            chunk_rows = self.config.ingestion.chunk_size_rows

            read_kwargs: dict[str, Any] = {
                "filepath_or_buffer": src_path,
                "sep": delimiter,
                "encoding": encoding,
                "dtype": str,
                "keep_default_na": False,
                "skiprows": skip_rows if skip_rows else None,
                "header": 0,
                "names": safe_columns,
                "engine": "c",
            }
            # When providing explicit names with header=0, skip the header row itself so it isn't read as data
            read_kwargs["header"] = 0

            row_count = 0
            with atomic_output_path(bronze_parquet) as tmp_parquet:
                if is_large:
                    writer: pq.ParquetWriter | None = None
                    try:
                        reader = pd.read_csv(chunksize=chunk_rows, **read_kwargs)
                        for chunk in reader:
                            if len(chunk.columns) != col_count:
                                raise ValueError(
                                    f"Column count mismatch in {src_path}: expected {col_count}, got {len(chunk.columns)}"
                                )
                            table = pa.Table.from_pandas(chunk, preserve_index=False)
                            if writer is None:
                                writer = pq.ParquetWriter(tmp_parquet, table.schema, compression="snappy")
                            writer.write_table(table)
                            row_count += len(chunk)
                    finally:
                        if writer is not None:
                            writer.close()
                    if writer is None:
                        empty_df = pd.DataFrame(columns=safe_columns)
                        pa.parquet.write_table(pa.Table.from_pandas(empty_df, preserve_index=False), tmp_parquet, compression="snappy")
                else:
                    df = pd.read_csv(**read_kwargs)
                    if len(df.columns) != col_count:
                        raise ValueError(
                            f"Column count mismatch in {src_path}: expected {col_count}, got {len(df.columns)}"
                        )
                    table = pa.Table.from_pandas(df, preserve_index=False)
                    pq.write_table(table, tmp_parquet, compression="snappy")
                    row_count = len(df)

            meta_payload = {
                "source_file_id": record.source_file_id,
                "dataset_id": record.dataset_id,
                "source_path": record.relative_path,
                "file_hash": record.sha256,
                "detected_encoding": encoding,
                "detected_delimiter": delimiter,
                "original_columns": raw_columns,
                "bronze_columns": safe_columns,
                "row_count": row_count,
                "column_count": col_count,
                "preamble": info["preamble"],
                "units_row": info["units_row"],
                "sam_keys_row": info["sam_keys_row"],
                "chunked": is_large,
            }
            atomic_write_text(metadata_json, json.dumps(meta_payload, indent=2), encoding="utf-8")

            return IngestionResult(
                dataset_id=record.dataset_id,
                source_file_id=record.source_file_id,
                source_path=record.relative_path,
                file_hash=record.sha256,
                ingestion_timestamp=utc_now_iso(),
                source_format=record.source_format,
                detected_encoding=encoding,
                detected_delimiter=delimiter,
                sheet_name="",
                row_count=row_count,
                column_count=col_count,
                ingestion_status="ingested",
                bronze_output_path=bronze_parquet.relative_to(self.config.project_root).as_posix(),
                metadata_output_path=metadata_json.relative_to(self.config.project_root).as_posix(),
                duration_seconds=round(time.perf_counter() - t0, 4),
                chunked=is_large,
            )

        try:
            return [
                run_with_retries(
                    _run,
                    max_retries=self.config.ingestion.max_retries,
                    logger=self.logger,
                    label=record.relative_path,
                )
            ]
        except Exception as exc:
            if self.logger:
                self.logger.exception("csv_ingestion_failed path=%s error=%s", record.relative_path, exc)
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
