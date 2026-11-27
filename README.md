# GridGuardAi

GridGuard is a hybrid quantum-classical microgrid resilience optimizer that uses AI forecasting, renewable energy data, and digital twin simulations to detect grid failures and optimize recovery using classical MILP and quantum QAOA, ensuring reliable, efficient, and resilient power distribution.

## Data Platform — Milestone 1 (Foundation & Source Discovery)

Milestone 1 sets up the medallion directory structure, YAML-driven configuration, streaming SHA-256 source discovery, manifest generation, and SQLite dataset registry without modifying `data/raw` or `data/reference`.

### Setup (Windows PowerShell)

```powershell
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### Run Source Discovery & Registry Registration

```powershell
.\.venv\Scripts\python.exe -m data_platform.run_discovery
```

### Generated Milestone 1 Outputs
- `metadata/manifests/source_manifest.csv` — CSV manifest of all discovered source files
- `metadata/manifests/source_manifest.json` — Machine-readable JSON manifest
- `metadata/discovery_report.json` — Discovery summary, checksum duplicate groups, and family counts
- `metadata/dataset_registry.db` — SQLite registry (`logical_datasets`, `source_files`, `discovery_runs`)
- `logs/source_discovery.log` — Structured discovery execution log
- `docs/milestone1_inspection_report.md` — Project inspection summary

### Run Unit Tests

```powershell
.\.venv\Scripts\python.exe -m pytest tests/unit/test_milestone1_discovery_registry.py -v
```
