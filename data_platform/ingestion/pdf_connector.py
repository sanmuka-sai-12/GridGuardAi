"""PDF connector extracting equipment manual pages and metadata to Bronze."""

from __future__ import annotations

import json
import time

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pymupdf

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


MAX_PDF_SIZE_BYTES = 50 * 1024 * 1024
MAX_PDF_PAGES = 200


class PDFConnector(BaseConnector):
    """Ingests PDF equipment manuals into Bronze page-level Parquet + metadata JSON."""

    def ingest(self, record: SourceFileRecord) -> list[IngestionResult]:
        t0 = time.perf_counter()
        src_path = self.config.project_root / record.relative_path
        bronze_dir = resolve_bronze_target_dir(self.config, record)
        bronze_dir.mkdir(parents=True, exist_ok=True)
        stem = sanitize_name(src_path.stem)
        bronze_parquet = bronze_dir / f"{stem}.parquet"
        metadata_json = bronze_dir / f"{stem}.metadata.json"

        def _run() -> IngestionResult:
            size_bytes = src_path.stat().st_size
            if size_bytes > MAX_PDF_SIZE_BYTES:
                raise ValueError(
                    f"PDF file exceeds maximum allowed size ({size_bytes} > {MAX_PDF_SIZE_BYTES} bytes)"
                )
            pages: list[dict[str, object]] = []
            with pymupdf.open(src_path) as doc:
                if doc.page_count > MAX_PDF_PAGES:
                    raise ValueError(
                        f"PDF page count exceeds maximum allowed limit ({doc.page_count} > {MAX_PDF_PAGES})"
                    )
                pdf_meta = dict(doc.metadata or {})
                for idx, page in enumerate(doc, start=1):
                    text = page.get_text("text")
                    pages.append(
                        {
                            "page_number": str(idx),
                            "char_count": str(len(text)),
                            "text": text,
                        }
                    )

            df = pd.DataFrame(pages, columns=["page_number", "char_count", "text"], dtype=str)
            ensure_within_directory(bronze_parquet, self.config.bronze_dir)
            ensure_within_directory(metadata_json, self.config.bronze_dir)
            with atomic_output_path(bronze_parquet) as tmp_pq:
                pq.write_table(pa.Table.from_pandas(df, preserve_index=False), tmp_pq, compression="snappy")

            meta_payload = {
                "source_file_id": record.source_file_id,
                "dataset_id": record.dataset_id,
                "source_path": record.relative_path,
                "file_hash": record.sha256,
                "page_count": len(pages),
                "pdf_metadata": pdf_meta,
            }
            atomic_write_text(metadata_json, json.dumps(meta_payload, indent=2), encoding="utf-8")

            return IngestionResult(
                dataset_id=record.dataset_id,
                source_file_id=record.source_file_id,
                source_path=record.relative_path,
                file_hash=record.sha256,
                ingestion_timestamp=utc_now_iso(),
                source_format=record.source_format,
                detected_encoding="pdf-binary",
                detected_delimiter="",
                sheet_name="pages",
                row_count=len(pages),
                column_count=3,
                ingestion_status="ingested",
                bronze_output_path=bronze_parquet.relative_to(self.config.project_root).as_posix(),
                metadata_output_path=metadata_json.relative_to(self.config.project_root).as_posix(),
                duration_seconds=round(time.perf_counter() - t0, 4),
                chunked=False,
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
                self.logger.exception("pdf_ingestion_failed path=%s error=%s", record.relative_path, exc)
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
