"""SimBench semicolon-delimited CSV connector."""

from __future__ import annotations

from data_platform.ingestion.csv_connector import CSVConnector


class SimBenchConnector(CSVConnector):
    """Ingests semicolon-delimited SimBench network and profile CSV tables."""

    forced_delimiter = ";"
