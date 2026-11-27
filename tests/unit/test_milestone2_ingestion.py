"""Unit tests for Milestone 2 ingestion connectors, chunking, and idempotency."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pyarrow.parquet as pq
import pymupdf
import yaml

from data_platform.ingestion.runner import run_milestone2


def _write_minimal_xlsx(path: Path) -> None:
    """Create a valid minimal .xlsx workbook with 2-row SCADA headers."""
    content_types = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        "</Types>"
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
        "</Relationships>"
    )
    wb = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        '<sheets><sheet name="Sheet1" sheetId="1" r:id="rId1"/></sheets>'
        "</workbook>"
    )
    wb_rels = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
        "</Relationships>"
    )
    sheet1 = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        "<sheetData>"
        '<row r="1"><c r="A1" t="inlineStr"><is><t>Time</t></is></c><c r="B1" t="inlineStr"><is><t>TAG_1</t></is></c></row>'
        '<row r="2"><c r="B2" t="inlineStr"><is><t>NLDC_DEMAND|P</t></is></c></row>'
        '<row r="3"><c r="A3"><v>44652</v></c><c r="B3"><v>183308.5</v></c></row>'
        "</sheetData></worksheet>"
    )
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", rels)
        zf.writestr("xl/workbook.xml", wb)
        zf.writestr("xl/_rels/workbook.xml.rels", wb_rels)
        zf.writestr("xl/worksheets/sheet1.xml", sheet1)


def _create_ingestion_workspace(tmp_path: Path) -> Path:
    (tmp_path / "config" / "sources").mkdir(parents=True)
    raw = tmp_path / "data" / "raw"
    (raw / "india" / "weather" / "solar" / "pv_specs").mkdir(parents=True)
    (raw / "grid_network" / "simbench").mkdir(parents=True)
    (raw / "demand" / "Electricity Demand, Solar and Wind Generation Data" / "Electricity Demand, Solar and Wind Generation Data").mkdir(parents=True)
    (raw / "india" / "diesel_reference").mkdir(parents=True)
    (tmp_path / "data" / "reference" / "equipment_specs" / "diesel").mkdir(parents=True)

    rules = {
        "rules": [
            {"pattern": "data/raw/india/weather/solar/pv_specs/*.csv", "dataset_id": "equipment_solar_pv_cec", "dataset_family": "solar_equipment"},
            {"pattern": "data/raw/india/weather/**/*.csv", "dataset_id": "india_weather_nasa", "dataset_family": "weather"},
            {"pattern": "data/raw/grid_network/simbench/*.csv", "dataset_id": "simbench_grid", "dataset_family": "simbench"},
            {"pattern": "data/raw/demand/**/*.xlsx", "dataset_id": "india_nldc", "dataset_family": "demand"},
            {"pattern": "data/raw/india/diesel_reference/*.csv", "dataset_id": "india_diesel_daily", "dataset_family": "diesel"},
            {"pattern": "data/reference/equipment_specs/diesel/*", "dataset_id": "equipment_diesel_cat", "dataset_family": "diesel_equipment"},
        ]
    }
    (tmp_path / "config" / "sources" / "dataset_classification.yaml").write_text(yaml.safe_dump(rules), encoding="utf-8")

    cfg = {
        "project": {"name": "GridGuardTest", "version": "0.1.0"},
        "paths": {
            "source_roots": ["data/raw", "data/reference"],
            "bronze_dir": "data/bronze",
            "source_manifest_csv": "metadata/manifests/source_manifest.csv",
            "source_manifest_json": "metadata/manifests/source_manifest.json",
            "discovery_report_json": "metadata/discovery_report.json",
            "ingestion_report_json": "metadata/ingestion_report.json",
            "registry_db": "metadata/dataset_registry.db",
            "discovery_log": "logs/source_discovery.log",
            "ingestion_log": "logs/ingestion.log",
        },
        "platform_directories": ["data/bronze", "metadata/manifests", "logs"],
        "discovery": {
            "supported_extensions": [".csv", ".xlsx", ".xls", ".pdf"],
            "extension_to_format": {".csv": "CSV", ".xlsx": "Excel", ".xls": "Excel", ".pdf": "PDF"},
            "checksum_chunk_size_bytes": 1024,
            "classification_config": "config/sources/dataset_classification.yaml",
        },
        "ingestion": {
            "chunk_size_rows": 2,
            "large_file_threshold_bytes": 100,
            "max_retries": 1,
            "encoding_fallbacks": ["utf-8-sig", "utf-8", "cp1252", "latin-1"],
            "candidate_delimiters": [",", ";", "\t", "|"],
        },
    }
    (tmp_path / "config" / "pipeline.yaml").write_text(yaml.safe_dump(cfg), encoding="utf-8")

    # 1. NASA/POWER CSV with preamble
    (raw / "india" / "weather" / "Temperature.csv").write_text(
        "-BEGIN HEADER-\nNASA/POWER Hourly\n-END HEADER-\nYEAR,MO,DY,HR,T2M\n2024,1,1,0,18.5\n2024,1,1,1,17.9\n",
        encoding="utf-8",
    )
    # 2. CEC 3-row header CSV with trailing empty cols
    (raw / "india" / "weather" / "solar" / "pv_specs" / "CEC Modules.csv").write_text(
        "Name,STC,Date,,\nUnits,W,,,\n[0],cec_stc,,,\nPanelA,400,2026-01-01,,\n",
        encoding="utf-8",
    )
    # 3. SimBench semicolon CSV
    (raw / "grid_network" / "simbench" / "Node.csv").write_text(
        "id;type;vmR\nBus_001;busbar;380\nBus_002;busbar;110\n",
        encoding="utf-8",
    )
    # 4. Chunked CSV (> 100 bytes threshold, 5 rows with chunk_size_rows=2)
    rows = ["state,date,actual_GWh"] + [f"AP,2024-01-0{i},10.{i}" for i in range(1, 6)]
    (raw / "india" / "diesel_reference" / "CHETNA_Power_Plants_daily.csv").write_text(
        "\n".join(rows) + "\n", encoding="utf-8"
    )
    # 5. XLSX workbook
    _write_minimal_xlsx(
        raw / "demand" / "Electricity Demand, Solar and Wind Generation Data" / "Electricity Demand, Solar and Wind Generation Data" / "April 2022.xlsx"
    )
    # 6. PDF manual
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Cat C7.1 Standby 200 ekW")
    doc.save(tmp_path / "data" / "reference" / "equipment_specs" / "diesel" / "sample.pdf")
    doc.close()

    return tmp_path


def test_all_connectors_and_incremental_idempotency(tmp_path: Path) -> None:
    ws = _create_ingestion_workspace(tmp_path)

    first = run_milestone2(project_root=ws)
    assert first["files_considered"] == 6
    assert first["files_processed"] == 6
    assert first["files_skipped"] == 0
    assert first["files_failed"] == 0

    report = json.loads((ws / "metadata" / "ingestion_report.json").read_text(encoding="utf-8"))
    by_path = {r["source_path"]: r for r in report["results"]}

    # NASA/POWER preamble stripped cleanly from data rows and preserved in metadata
    nasa = by_path["data/raw/india/weather/Temperature.csv"]
    assert nasa["row_count"] == 2
    assert nasa["column_count"] == 5
    nasa_meta = json.loads((ws / nasa["metadata_output_path"]).read_text(encoding="utf-8"))
    assert "-BEGIN HEADER-" in nasa_meta["preamble"]

    # CEC 3-row metadata extracted
    cec = by_path["data/raw/india/weather/solar/pv_specs/CEC Modules.csv"]
    assert cec["row_count"] == 1
    cec_meta = json.loads((ws / cec["metadata_output_path"]).read_text(encoding="utf-8"))
    assert cec_meta["units_row"][1] == "W"
    assert cec_meta["sam_keys_row"][1] == "cec_stc"

    # SimBench delimiter ; and string ID preserved
    sb = by_path["data/raw/grid_network/simbench/Node.csv"]
    assert sb["detected_delimiter"] == ";"
    sb_table = pq.read_table(ws / sb["bronze_output_path"])
    assert sb_table.column("id").to_pylist() == ["Bus_001", "Bus_002"]

    # Chunked CSV processed in chunks
    chetna = by_path["data/raw/india/diesel_reference/CHETNA_Power_Plants_daily.csv"]
    assert chetna["chunked"] is True
    assert chetna["row_count"] == 5

    # XLSX SCADA 2-row header parsed
    xlsx = by_path["data/raw/demand/Electricity Demand, Solar and Wind Generation Data/Electricity Demand, Solar and Wind Generation Data/April 2022.xlsx"]
    assert xlsx["sheet_name"] == "Sheet1"
    assert xlsx["row_count"] == 1
    xlsx_table = pq.read_table(ws / xlsx["bronze_output_path"])
    assert xlsx_table.column_names == ["Time", "NLDC_DEMAND|P"]

    # PDF extracted
    pdf = by_path["data/reference/equipment_specs/diesel/sample.pdf"]
    assert pdf["row_count"] == 1
    pdf_table = pq.read_table(ws / pdf["bronze_output_path"])
    assert "Cat C7.1" in pdf_table.column("text").to_pylist()[0]

    # Second run skips all 6 files incrementally
    second = run_milestone2(project_root=ws)
    assert second["files_processed"] == 0
    assert second["files_skipped"] == 6
    assert second["files_failed"] == 0
