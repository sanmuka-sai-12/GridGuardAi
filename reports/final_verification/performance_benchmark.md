# Performance & Hardware Benchmark Report

- **Status**: `PASSED` (Measured on target development laptop)
- **Hardware Observed**:
  - OS: `Windows-10-10.0.26200-SP0`
  - CPU: `20` logical cores
  - RAM: `15.73 GB` total (`4.36 GB` available at measurement; audit RSS `280.11 MB`)
  - GPU: `NVIDIA GeForce RTX 4050 Laptop GPU, 6141 MiB, 5921 MiB`
  - Disk Free: `98.08 GB`
- **Measured Pipeline & I/O Timings**:
  - v3 `silver..reporting` pipeline total: `93.572s` (`silver=80.416s`, `features_and_models=8.312s`, `gold=2.301s`, `reconciliation=1.803s`, `simulation_prep=0.740s`, `reporting=0.161s`)
  - 367,200-row Battery Parquet read -> pandas: `0.0356s`
  - 4,075,224-row NLDC Silver DuckDB aggregation scan: `0.0334s`
  - 33,432-row Snappy Parquet write: `0.0636s`
  - PostgreSQL query latency: `0.585 ms`
