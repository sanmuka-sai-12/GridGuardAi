GridGuard — Complete Industry-Grade Automated Data Engineering Pipeline
Since GridGuard is a hackathon project, our target should be:

You download raw datasets once, place them in the correct folders, run one command, and GridGuard automatically converts those raw files into clean, validated, standardized, integrated, and simulation-ready data.

We will use industry-level data engineering concepts, but implement them with free, open-source tools that can run on your Windows laptop.

This is not just a CSV-cleaning script. We are building a reusable Energy Data Engineering Platform that feeds the forecasting, digital twin, scenario simulation, classical optimization, and quantum optimization modules.
1. What the completed system should do
GridGuard automated data pipeline
RAW DATA

CSV · XLSX · XLS · PDF · SimBench files

320 existing files and future datasets

Automatic file discovery and registration

BRONZE — Source preservation
- File hashes and metadata
- Original data preserved
- Ingestion logs and source tracking


DATA PROFILING + QUALITY ENGINE
- Schema detection
- Missing-value analysis
- Duplicate detection
- Invalid values and outlier detection
- Date, unit and type checks
- Referential-integrity checks


SILVER — Clean and standardized data
- Normalize column names
- Fix known formatting issues
- Handle missing values using rules
- Remove confirmed duplicates
- Standardize units and timestamps
- Quarantine invalid records


GOLD — Integrated energy datasets
- Demand data product
- Weather data product
- Solar and wind data products
- Battery data product
- Diesel data product
- Grid/network data product


FEATURE + MODEL-READY DATA
- Forecasting features
- Physical equipment model inputs
- Time-series training datasets
- Historical validation datasets


GRIDGUARD APPLICATION

Forecasting → Digital Twin → Failure Scenarios → MILP → QAOA → Physical Validation


The most important design decision: raw files are never overwritten. Cleaning happens in a separate layer. If an automated rule makes a mistake, we can trace the output back to the original source.

2. Technology stack — free and open-source
We should not install every big-data technology just to make the project look advanced. Our laptop has 16 GB RAM, so we should choose tools that are practical locally.
Pipeline responsibility	Tool	Why we need it
Main language	Python 3.11	Pipeline implementation
Data ingestion	Pandas, Polars	CSV and Excel processing
Analytical processing	DuckDB	Fast local SQL analytics
Data storage	Apache Parquet + PyArrow	Efficient columnar storage
Schema and quality	Pandera	Data contracts and validation
Statistical profiling	ydata-profiling (optional)	Data quality reports
Data versioning	DVC	Versioning datasets and pipeline outputs
Transformations	dbt Core + dbt-duckdb (later)	SQL transformation models
Workflow orchestration	Prefect (later)	Automated pipeline scheduling
Testing	Pytest	Automated testing
Experiment tracking	MLflow (later)	Forecasting and model experiments
API integration	FastAPI	Serve processed data to GridGuard
Metadata storage	SQLite initially	Dataset and pipeline registry
Application database	PostgreSQL later	Application and operational records

My recommendation: start with Python, DuckDB, Pandera, PyArrow, Pytest and DVC. Add Prefect and dbt after the core pipeline works. This gives you a strong technical implementation without wasting hackathon time on infrastructure.
3. Installation — Windows 10
Step 1: Verify the existing project and tools
Open PowerShell:
cd D:\GridGuardAi

python --version
py -0p
git --version
node --version
npm --version


We want Python 3.11. If it is installed, use it. Do not install another Python version unnecessarily.
Step 2: Create a dedicated Python environment
cd D:\GridGuardAi

py -3.11 -m venv .venv

.\.venv\Scripts\Activate.ps1

python -m pip install --upgrade pip setuptools wheel


If PowerShell blocks activation, run this in the current terminal:
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass


Then activate the environment again.
Step 3: Install the main data engineering libraries
pip install pandas polars numpy pyarrow duckdb


Install file readers:
pip install openpyxl xlrd fastexcel pymupdf


Install validation and testing:
pip install pandera pytest great-expectations


For this project, Pandera should be our primary schema-validation tool. Great Expectations is optional; do not implement two competing quality systems in the first version.

Install utility libraries:
pip install pyyaml pydantic python-dotenv tqdm rich loguru


Install DVC:
pip install dvc


Optional profiling:
pip install ydata-profiling


Verify:
python -c "import pandas, polars, pyarrow, duckdb, pandera; print('Data engineering environment ready')"


Step 4: Initialize Git and DVC
Only initialize Git if the project is not already a Git repository.
git status


If it says this is not a repository:
git init


Then:
dvc init


Do not add the entire raw dataset to Git. Keep large files out of source control. DVC can version selected datasets locally, but we should configure that after deciding which processed outputs need versioning.

4. Create the data platform folder structure
We should preserve your existing data\raw directory and all downloaded datasets. The new structure should be added around it, not replace it.

Target structure:
D:\GridGuardAi\
│
├── data\
│   ├── raw\                         # Existing original datasets
│   │   ├── india\
│   │   │   ├── weather\
│   │   │   ├── demand\
│   │   │   ├── generation\
│   │   │   ├── battery_reference\
│   │   │   └── diesel_reference\
│   │   │
│   │   ├── equipment\
│   │   └── grid_network\
│   │       └── simbench\
│   │
│   ├── bronze\
│   │   ├── india\
│   │   ├── equipment\
│   │   └── simbench\
│   │
│   ├── silver\
│   │   ├── india\
│   │   │   ├── demand\
│   │   │   ├── weather\
│   │   │   ├── generation\
│   │   │   ├── battery\
│   │   │   └── diesel\
│   │   ├── equipment\
│   │   └── simbench\
│   │
│   ├── gold\
│   │   ├── demand\
│   │   ├── weather\
│   │   ├── renewable\
│   │   ├── battery\
│   │   ├── diesel\
│   │   └── grid\
│   │
│   ├── features\
│   ├── model_ready\
│   ├── simulation_ready\
│   ├── quarantine\
│   ├── quality_reports\
│   └── outputs\
│
├── data_platform\
│   ├── ingestion\
│   ├── discovery\
│   ├── profiling\
│   ├── contracts\
│   ├── validation\
│   ├── cleaning\
│   ├── standardization\
│   ├── deduplication\
│   ├── reconciliation\
│   ├── transformations\
│   ├── integration\
│   ├── feature_engineering\
│   ├── model_preparation\
│   ├── simulation_preparation\
│   ├── quality\
│   ├── lineage\
│   ├── registry\
│   ├── orchestration\
│   └── reporting\
│
├── catalog\
│   ├── datasets\
│   ├── schemas\
│   ├── contracts\
│   ├── dictionaries\
│   ├── units\
│   └── source_metadata\
│
├── config\
│   ├── sources\
│   ├── schemas\
│   ├── cleaning_rules\
│   ├── quality_rules\
│   ├── unit_mappings\
│   └── pipeline.yaml
│
├── transformations\
│   ├── bronze_to_silver\
│   ├── silver_to_gold\
│   ├── feature_models\
│   └── reconciliation\
│
├── metadata\
│   ├── dataset_registry.db
│   ├── pipeline_runs.db
│   └── manifests\
│
├── tests\
│   ├── unit\
│   ├── schema\
│   ├── data_quality\
│   ├── integration\
│   └── end_to_end\
│
├── logs\
├── artifacts\
├── notebooks\
├── docs\
├── scripts\
│
├── .env
├── .gitignore
├── requirements.txt
└── README.md


Why this structure?
- raw: original downloaded files.
- bronze: registered and ingested source data.
- silver: cleaned, standardized, validated datasets.
- gold: integrated datasets ready for project modules.
- features: engineered features for forecasting and analysis.
- model_ready: finalized model-training datasets.
- simulation_ready: inputs validated for the digital twin and optimization engine.
- quarantine: records that failed validation and need investigation.
- quality_reports: automated reports explaining data quality.
Do not manually create hundreds of files. Let Antigravity generate this structure and verify that existing files remain untouched.

5. Complete pipeline — 20 implementation stages
This is the core of GridGuard. Each stage should be a separate Python module, with configurable rules rather than hardcoded cleaning logic.
Stage 1 — Automatic source discovery
Goal: Whenever you add a new file to data\raw, the pipeline discovers it automatically.

What happens:
1. Scan all source folders recursively.
2. Detect file extensions.
3. Identify file sizes and modification times.
4. Calculate SHA-256 checksums.
5. Identify possible duplicate files.
6. Assign a unique source-file ID.
7. Register the file in the dataset registry.
8. Identify the likely dataset family.
Example:
File	Detected family	Format
telangana.csv	Weather	CSV
corrected_daily_energy_met_MU.csv	Demand	CSV
CEC Modules.csv	Solar equipment	CSV
Storage.csv	SimBench	CSV
regional-generation.xls	Generation	Excel

Advanced techniques:
- Recursive file discovery
- Content hashing
- File fingerprinting
- Metadata extraction
- Dataset classification
- Duplicate-file detection
Important: A matching checksum means two files have identical content. Matching column headers do not mean two files are duplicates.

Output:
metadata/
    source_manifest.csv
    dataset_registry.db
    discovery_report.json


Stage 2 — Automatic file ingestion
Goal: Read different source formats through one ingestion framework.

Build separate connectors:
Connector	Input
CSV connector	CSV
Excel connector	XLSX, XLS
PDF connector	Equipment manuals and reference documents
SimBench connector	Semicolon-separated network/profile CSVs

Each connector should return a standard ingestion result containing:
dataset_id
source_file_id
source_path
file_hash
ingestion_timestamp
source_format
detected_encoding
detected_delimiter
sheet_name
row_count
column_count
ingestion_status


Advanced techniques:
- Automatic encoding detection with a fallback strategy
- Delimiter detection
- Excel sheet discovery
- Chunk-based reading for large CSVs
- Memory-aware ingestion
- Retry handling
- Error logging
- Schema-on-read
- Idempotent ingestion
For your 277 MB diesel file, use chunked processing rather than loading the entire dataset into memory repeatedly.

Important: Do not automatically infer a CSV delimiter and silently accept a wrong result. Store the detected delimiter and validate the resulting column count.
Stage 3 — Schema discovery
Goal: Automatically identify the structure of each dataset.

For every file, identify:
- Column names
- Data types
- Number of rows
- Number of columns
- Null percentages
- Unique values
- Candidate primary keys
- Candidate foreign keys
- Date/time columns
- Possible measurement columns
- Possible unit information
Example:
Dataset: Telangana Weather

date                          datetime
2m_temperature_mean           numeric
10m_u_component_of_wind_mean  numeric
10m_v_component_of_wind_mean  numeric
surface_solar_radiation...    numeric
total_cloud_cover_mean        numeric


Advanced techniques:
1. Schema inference
2. Type inference
3. Pattern recognition
4. Column semantic classification
5. Primary-key candidate detection
6. Foreign-key candidate detection
7. Schema fingerprinting
8. Schema evolution detection
Output:
catalog/schemas/
    weather_schema.json
    demand_schema.json
    battery_schema.json
    diesel_schema.json
    simbench_schema.json


Schema inference should suggest types, not make irreversible decisions. For example, SimBench IDs should remain strings if converting them to numbers could destroy their meaning.
Stage 4 — Data profiling
Goal: Understand the quality of the original dataset before modifying anything.

For every column, calculate:
Profile metric	Meaning
Row count	Total records
Null count	Missing values
Null percentage	Missing-data rate
Unique count	Number of distinct values
Minimum	Minimum numeric value
Maximum	Maximum numeric value
Mean	Average
Median	Middle value
Standard deviation	Spread
Quantiles	Distribution
Duplicate count	Repeated values or records
Data type	Column type
Date range	Time coverage

Also perform domain-specific profiling.

For weather:
- Temperature distribution
- Wind-speed distribution
- Irradiance distribution
- Missing hours or dates
For demand:
- Daily and monthly demand patterns
- Peak demand
- Missing days
- Sudden changes
For batteries:
- SOC distribution
- Charge/discharge distribution
- Capacity values
- Invalid SOC percentages
For diesel:
- Generation distribution
- Outage frequency
- Predicted versus observed record proportions
- Generation by plant and unit
For SimBench:
- Network node counts
- Line counts
- Transformer counts
- Profile time ranges
- Unmatched network references
Output: A profiling report for each source file and a consolidated report.
Stage 5 — Data contracts and validation rules
This is one of the most important industry-grade components.

A data contract describes what a dataset must look like and what values are acceptable.

Example: battery contract.
Column	Rule
TIME	Must be a valid timestamp
SOC_REAL	Must be within 0–100 if confirmed as percentage
ESS_MAX	Must be positive if it represents capacity
P_BAT	Must be numeric
LOAD	Must be numeric
P_PV	Must be numeric

Example: weather contract.
Column	Rule
date	Valid date
temperature	Numeric and plausible for its unit
wind components	Numeric
solar radiation	Non-negative when applicable
cloud cover	Range must match the source's documented scale

Example: SimBench contract.
- Required IDs must be present.
- Network references must resolve.
- Numeric electrical parameters must parse correctly.
- Profiles must map to valid assets.
- Semicolon delimiters must be handled correctly.
Advanced techniques:
- Schema validation
- Nullability constraints
- Type constraints
- Range constraints
- Referential-integrity validation
- Cross-column validation
- Time-series validation
- Versioned data contracts
Do not enforce a guessed unit or range. First verify the source documentation, then encode the rule.
Stage 6 — Structural cleaning
Now the pipeline corrects formatting and structural problems.

Examples:
Raw problem	Automatic treatment
" Date "	Normalize whitespace
"temperature "	Normalize column name
Blank rows	Remove if confirmed to contain no data
Repeated header row	Detect and remove if it is a header, not an observation
Completely empty columns	Remove only after confirming they have no useful metadata
Inconsistent date formatting	Parse using an explicit format or validated parser
Numeric value stored as text	Convert if conversion is unambiguous
Extra Excel header rows	Parse according to a dataset-specific configuration

Your existing data has some special cases:
- Battery files with Unnamed: 9 versus Unnamed: 10.
- One battery file with 9 instead of TIME.
- Solar module and inverter CSVs with multiple metadata/header rows.
- SimBench files using ;.
- Excel workbooks with merged headers.
- Different Solar+Wind and Wind+Solar column names.
These should be handled by specific source adapters, not broad rules that might damage unrelated files.
Stage 7 — Missing-value treatment
Do not simply remove every row containing a missing value.

The pipeline must choose a treatment based on the field and its purpose.
Missing-value decision engine
Is the missing field essential?

For example: missing timestamp or SimBench asset ID.

Yes
Quarantine or reject record


No
Continue evaluation

Can the value be safely derived?

For example: wind speed from two compatible wind components.

Yes
Derive and mark as derived


No
Keep null or quarantine, based on use


Possible techniques:
1. Mean/median imputation — only when statistically appropriate.
2. Forward fill — suitable for certain state measurements, with a maximum permitted gap.
3. Interpolation — appropriate for selected continuous time-series measurements.
4. Seasonal imputation — when sufficient seasonal history exists.
5. Model-based imputation — only after testing and recording the method.
6. Missingness indicators — preserve the information that a value was missing.
7. Quarantine — for critical missing values.
For GridGuard:
- Missing timestamps should not be fabricated.
- Missing SimBench IDs should not be guessed.
- Battery SOC should not be interpolated across long outages.
- Demand gaps should be marked, not silently replaced.
- Weather interpolation should respect maximum gap lengths and physical limits.
Every imputed value should have an associated quality flag or provenance record.
Stage 8 — Duplicate detection and removal
There are different types of duplicates. We need to detect them separately.
Duplicate type	Example	Treatment
Exact duplicate file	Same SHA-256	Register as identical content
Exact duplicate row	Every column matches	Remove from clean output and log
Business-key duplicate	Same plant + date + unit	Investigate source semantics
Timestamp duplicate	Same time, different values	Resolve by source rules or quarantine
Near duplicate	Similar values and timestamps	Flag for review

For example, a diesel record may have this business key:
plant_name + unit + date


But only if the source confirms that this combination uniquely identifies an observation. Multiple records could legitimately exist for a plant on the same day.

For SimBench, never deduplicate by matching numeric values. Use the actual asset IDs and relationship rules.

Advanced techniques:
- Hash-based exact deduplication
- Composite business keys
- Duplicate clustering
- Fuzzy matching for names
- Near-duplicate detection
- Source-priority reconciliation
Crucial: A duplicate should be removed only when the evidence and dataset contract justify it. Otherwise, quarantine or flag it.
Stage 9 — Outlier and anomaly detection
Outlier detection is especially important for energy systems.

We will use multiple techniques rather than automatically deleting every unusual value.
Technique	Purpose
IQR	Statistical extreme values
Z-score	Values far from distribution
Rolling median	Time-series spikes
Rolling MAD	Robust anomaly detection
Isolation Forest	Multivariate anomalies
Seasonal decomposition	Seasonal deviations
Physical constraints	Impossible engineering values

Examples:
- Negative solar irradiance where the documented variable cannot be negative.
- Battery SOC above its confirmed maximum.
- Negative diesel generation when the field represents non-negative output.
- Unusual wind speeds.
- Sudden demand spikes.
- Unexpectedly high line loading.
An unusual value might be a real failure event, not an error. For a resilience project, that distinction is critical.

Therefore:
- Correct obvious format errors.
- Flag suspicious values.
- Quarantine physically impossible values.
- Preserve legitimate extreme events.
- Never automatically delete a failure event simply because it is statistically unusual.
Stage 10 — Standardization
This stage converts different sources into consistent formats.
A. Column naming
Normalize names into a standard form:
Date                 -> timestamp
Wind Speed           -> wind_speed
P_BAT                -> battery_power
SOC_REAL             -> state_of_charge
Demand (MW)          -> demand_mw


Retain the original name in the column-mapping metadata.
B. Units
Create a central unit dictionary.
Domain	Example standardized unit
Power	MW
Energy	MWh
Temperature	°C
Wind speed	m/s
Irradiance	W/m²
Battery SOC	%
Diesel fuel	L/hour
Emissions	tonnes

Do not convert values until the source unit is confirmed. For example, temperature might be stored in Kelvin, and energy values may use different scales.
C. Time
Standardize:
- Timestamp format
- Timezone
- Daylight-saving treatment
- Date parsing
- Sampling frequency
- Missing interval detection
For example:
2023/02/01 01:00
01-02-2023 01:00
2023-02-01T01:00:00


Can be converted into a standard timestamp representation, but the original time interpretation must be preserved.
D. Geography and asset names
Normalize state names, plant names, turbine IDs, battery IDs and network IDs using controlled reference tables.

Do not merge two similarly named plants without verifying their identity.
Stage 11 — Data reconciliation
This is where multiple datasets are checked against each other.

Examples:

Demand
- Compare daily energy met and peak demand.
- Check whether the national aggregate matches the sum of available components, allowing for differences in coverage.
Generation
- Compare generation with available capacity and outage information.
- Reconcile annual values with daily records where compatible.
Weather and renewable
- Compare irradiance with PV generation patterns when geography and timestamps match.
- Compare wind speed with generation through a turbine power curve.
Battery
- Compare charge/discharge power, SOC and energy capacity.
- Check SOC changes against battery efficiency and elapsed time.
SimBench
- Check network asset references.
- Validate profiles against assets.
- Confirm network and profile time alignment.
Reconciliation should produce:
- Passed checks
- Failed checks
- Uncertain checks
- Differences
- Explanations
Never force two datasets to agree if their geography, frequency, definitions or reporting boundaries differ.
Stage 12 — Silver data generation
After the previous steps, produce standardized clean data.

Example:
data/silver/india/
    demand/
        daily_demand.parquet
        daily_peak.parquet

    weather/
        telangana_weather_daily.parquet
        nasa_weather_hourly.parquet

    generation/
        nldc_generation_hourly.parquet
        regional_generation_reference.parquet

    battery/
        battery_observations.parquet

    diesel/
        diesel_daily_generation.parquet

data/silver/equipment/
    pv_modules.parquet
    pv_inverters.parquet
    wind_turbine_power_curves.parquet
    diesel_fuel_curves.parquet

data/silver/simbench/
    nodes.parquet
    lines.parquet
    loads.parquet
    storage.parquet
    profiles/


Store clean analytical datasets as Parquet.

Keep the original workbook, metadata rows, equipment PDF and source documentation preserved separately. Some source information is not a normal table and should not be discarded.
Stage 13 — Integration and Gold data products
This is where useful domain-level datasets are built.

We should create six main products.










1. Demand Data Product

Daily energy met, daily peak, national hourly demand, timestamps, geography, source and quality indicators.













2. Weather Data Product

Temperature, wind speed, irradiance, humidity, cloud cover, location, timestamps and quality flags.













3. Renewable Data Product

Solar and wind observations, turbine power curves, PV equipment specifications and calculated generation estimates.













4. Battery Data Product

SOC, charge/discharge limits, capacity, efficiency assumptions and historical observations.













5. Diesel Data Product

Historical plant generation, capacity references, emissions and fuel consumption curves.













6. Grid Data Product

SimBench network topology, buses, lines, transformers, generators, storage and profiles.



Important integration rule: Keep the India data products and SimBench benchmark separate. SimBench represents a German benchmark network, not an actual Indian network. The system can support both, but should not combine unrelated data and present it as a real Indian microgrid.
Stage 14 — Advanced feature engineering
Once Gold data is ready, create additional features for forecasting and resilience analysis.
Demand features
- Lag 1, 7 and 14 days
- Rolling mean
- Rolling standard deviation
- Daily and weekly patterns
- Month and season
- Peak-demand indicators
Solar features
- Irradiance
- Temperature
- Cloud cover
- Solar time features
- PV module characteristics
- Inverter efficiency assumptions
Wind features
- Wind speed
- Wind speed squared/cubed where justified
- Wind direction, if available
- Turbine power curve
- Turbine operating region
Battery features
- SOC
- Available charging capacity
- Available discharging capacity
- Charge/discharge efficiency
- Battery degradation assumptions
- Remaining energy
Grid features
- Bus voltage
- Line loading
- Available generation
- Network connectivity
- Critical load
- Renewable penetration
- Power deficit
Advanced techniques:
- Rolling windows
- Lag features
- Seasonal features
- Physics-informed features
- Cross-domain features
- Feature selection
- Leakage detection
Stage 15 — Model-ready dataset generation
Create separate training datasets for each prediction task.
data/model_ready/
    demand_forecasting/
    solar_forecasting/
    wind_forecasting/
    renewable_forecasting/
    anomaly_detection/


For each model:
1. Select the correct Gold data product.
2. Check target availability.
3. Build time-based features.
4. Handle remaining missing data.
5. Remove leakage columns.
6. Split chronologically into train, validation and test.
7. Fit transformations using training data only.
8. Save the dataset version and feature definitions.
Start with simple baselines before advanced models:
- Persistence baseline
- Seasonal naive baseline
- Linear regression
- Random Forest
- XGBoost
Use chronological validation and walk-forward testing for time-series forecasting.
Stage 16 — Simulation-ready data
This stage is especially important for GridGuard.

Your output should be usable directly by pandapower and the scenario engine.
data/simulation_ready/
    simbench/
        network/
        profiles/
        asset_parameters/
        baseline_inputs/

    india_scenarios/
        demand_profiles/
        renewable_profiles/
        battery_parameters/
        diesel_parameters/
        assumptions/


Simulation-ready data must include:
- Network topology
- Bus and asset mapping
- Voltage and power limits
- Demand profiles
- Renewable generation profiles
- Battery parameters
- Diesel generator parameters
- Scenario assumptions
- Data quality status
For your first demo, SimBench should be the main digital twin. The India datasets can support separate India-oriented analyses and scenarios with explicit modelling assumptions.
Stage 17 — Scenario data preparation
The data pipeline should produce reusable scenario inputs.

Example scenario catalogue:
Scenario	Input change
Solar collapse	Solar output falls
Wind failure	Wind generation falls
Demand spike	Load increases
Line outage	Selected line unavailable
Battery failure	Storage unavailable
Diesel limitation	Diesel output constrained

The pipeline should prepare the baseline values, asset limits, and scenario parameters. The scenario engine applies the actual failure conditions.
Stage 18 — Optimization data preparation
Prepare one common optimization input package.
optimization_input/
    demand.json
    renewable.json
    battery.json
    diesel.json
    grid_constraints.json
    scenario.json
    metadata.json


The same scenario and constraints should be used to build:
- Classical MILP optimization inputs
- QUBO/Ising inputs for selected discrete decisions
- Physical-validation inputs
This is essential for a fair comparison between classical and quantum approaches.

QAOA should be used for a carefully selected discrete recovery problem, not as a replacement for the entire electrical power-flow calculation.
Stage 19 — Automated quality reports and observability
Every pipeline execution should produce a report.

Example:
GridGuard data quality report
Illustrative pipeline report
Example

320
Files discovered

42
Header schemas identified

—
Rows accepted (actual run required)

—
Rows quarantined (actual run required)



Report sections
- Files successfully ingested
- Rows read, accepted, rejected and quarantined
- Duplicate records found and removed
- Missing values by column
- Schema changes
- Unit conversion records
- Validation failures
- Processing time
- Source-to-output lineage

The numbers above are illustrative, not actual cleaning results.

Track these metrics:
- Freshness
- Completeness
- Validity
- Uniqueness
- Consistency
- Referential integrity
- Schema changes
- Pipeline success rate
- Processing duration
A dataset should not be marked production-ready merely because it has a high aggregate quality score. A missing timestamp or broken network reference can be critical even when 99% of other checks pass.
Stage 20 — Orchestration and one-command execution
Eventually, the entire workflow should run automatically.

A possible command:
python -m data_platform.run_pipeline --all


The execution flow:
1. Discover new or changed source files
2. Register source files
3. Ingest source data
4. Profile datasets
5. Detect schema changes
6. Apply data contracts
7. Clean structural issues
8. Handle missing values
9. Detect duplicates
10. Detect anomalies
11. Standardize columns, units and timestamps
12. Validate cleaned datasets
13. Reconcile related datasets
14. Write Silver Parquet outputs
15. Generate Gold data products
16. Generate model-ready datasets
17. Generate simulation-ready datasets
18. Generate quality and lineage reports
19. Register pipeline execution status
20. Publish successful outputs


If a critical stage fails, the pipeline must stop publishing that dataset as a successful Gold output. It should preserve the failure details, quarantine affected records and allow a controlled retry.

For the first implementation, build this as a Python pipeline runner. Once it is stable, use Prefect for scheduling, retries, task dependencies and monitoring.

6. How to make the pipeline genuinely automatic
The key is a configuration-driven pipeline.

We should not write separate cleaning scripts for every CSV. Instead, create reusable processing engines and configure their behaviour for each dataset family.

For example, create:
config/
    pipeline.yaml

    sources/
        india_weather.yaml
        india_demand.yaml
        india_battery.yaml
        india_diesel.yaml
        simbench.yaml
        solar_equipment.yaml
        wind_equipment.yaml

    cleaning_rules/
        weather.yaml
        demand.yaml
        battery.yaml
        diesel.yaml
        simbench.yaml

    quality_rules/
        weather.yaml
        demand.yaml
        battery.yaml
        diesel.yaml
        simbench.yaml


A simplified example of a dataset configuration:
dataset_id: india_weather_telangana
dataset_family: weather

source:
  path: data/raw/india/weather/telangana.csv
  format: csv

ingestion:
  encoding: utf-8
  delimiter: ","

schema:
  timestamp_column: date
  required_columns:
    - date
    - 2m_temperature_mean
    - 10m_u_component_of_wind_mean
    - 10m_v_component_of_wind_mean

cleaning:
  trim_column_names: true
  remove_completely_empty_rows: true
  remove_exact_duplicate_rows: true
  normalize_timestamps: true

missing_values:
  timestamp: quarantine
  weather_measurements: preserve_and_flag

quality:
  require_valid_timestamp: true
  check_duplicate_timestamps: true
  check_physical_ranges: true

output:
  format: parquet
  silver_path: data/silver/india/weather/


This is an illustrative configuration. The final rules must be based on the actual file's metadata, units and contents.

When you add another weather dataset, the same weather processing engine can use its configuration.
7. Advanced industry techniques we should include
These are the techniques that will make the implementation technically impressive without making it unnecessarily complicated.
Technique	Implementation in GridGuard	Priority
Metadata-driven ingestion	Source registry and YAML configurations	Essential
Idempotent processing	Hashes, run IDs and output tracking	Essential
Schema evolution	Compare current and previous schemas	Essential
Data contracts	Pandera	Essential
Intelligent deduplication	Exact hashes and business keys	Essential
Adaptive missing-value treatment	Dataset-specific rules	Essential
Statistical anomaly detection	IQR, MAD, rolling statistics	Essential
Physics-based validation	Energy and equipment constraints	Essential
Incremental processing	Process changed files only	Essential
Data lineage	Source-to-output tracking	Essential
Data versioning	DVC	Important
Workflow orchestration	Prefect	Important
SQL transformations	dbt-duckdb	Later
Distribution drift	Statistical monitoring	Later
Automated schema-change alerts	Registry and quality engine	Important
ML experiment tracking	MLflow	Later

Some particularly important advanced techniques
A. Idempotency

If you run the pipeline twice without changing any source data, it should not create duplicate records or duplicate output files.

B. Incremental ingestion

If you add one new monthly demand workbook, the system should process the new file and only reprocess dependent outputs where necessary.

C. Data lineage

For a Gold value, GridGuard should be able to identify:
- Which source file it came from.
- Which source column it came from.
- Which transformation was applied.
- Which pipeline run generated it.
- Whether it was derived or imputed.
D. Schema evolution

If a new battery file introduces a column, the system should detect the change and classify it as:
- New optional column.
- New required column.
- Renamed column.
- Removed column.
- Incompatible type change.
It should not silently accept every schema change.

E. Data quality gates

Before Gold publication, enforce rules such as:
Schema validation       PASS
Required fields         PASS
Timestamp validation    PASS
Critical null checks    PASS
Duplicate validation    PASS
Physical constraints    PASS
Referential integrity   PASS


A failed critical gate means no successful publication.

8. Exactly how your existing datasets will flow
This is important because we already know some of your actual datasets.
Existing dataset	Silver output	Gold consumer
Telangana historical weather	Standardized daily weather	Weather features
NASA POWER hourly files	Standardized hourly weather	Solar/wind forecasting
Daily energy met	Standardized daily demand	Demand analytics
Daily peak met	Standardized daily peak	Peak forecasting
NLDC hourly workbooks	Standardized hourly generation and demand	National energy analytics
Battery reference CSVs	Clean battery observations	Battery modelling
CHETNA daily generation	Clean diesel daily generation	Diesel analytics
CAT fuel curves	Standardized fuel curves	Diesel optimization
CEC Modules	Standardized PV module specifications	Solar model
CEC Inverters	Standardized inverter specifications	Solar model
IEA wind power curve	Standardized turbine curve	Wind model
SimBench network files	Standardized network tables	Digital twin
SimBench profiles	Standardized time-series profiles	Digital twin

There are some important technical details here:
1. The 320 files should be registered individually, but the 42 header schemas should not automatically become 42 datasets. A logical dataset can consist of multiple monthly or daily files.
2. Battery files need a source-specific parser for their malformed headers and inconsistent Unnamed columns.
3. Solar equipment files need a multi-row-header parser to preserve their units and SAM key metadata.
4. SimBench must preserve all asset IDs and profile relationships.
5. The CHETNA diesel data is daily. We must not manufacture hourly dispatch observations from it.
6. Solar and wind generation derived from weather should be marked as modelled estimates, not historical measured generation.
7. Diesel fuel curves and operational constraints should be stored separately from actual historical generation.

9. Additional installations — after the core pipeline works
Do not install these immediately. Add them when the relevant stages are ready.
Prefect — workflow orchestration
pip install prefect


Purpose:
- Run dependent pipeline tasks.
- Retry failed tasks.
- Schedule processing.
- Track pipeline runs.
- Inspect execution failures.
Use it after the Python pipeline runner works.
dbt Core — transformation management
pip install dbt-core dbt-duckdb


Purpose:
- SQL-based Bronze-to-Silver and Silver-to-Gold transformations.
- Reusable transformation models.
- Data tests.
- Documentation and dependency tracking.
MLflow — forecasting experiments
pip install mlflow


Purpose:
- Track forecasting experiments.
- Compare models.
- Store metrics and parameters.
- Track model versions.
PostgreSQL — application integration
Install PostgreSQL only when you need persistent multi-user application records, operational data and API-backed services. SQLite and DuckDB are enough for the first local data pipeline.
What I would not install right now
- Apache Spark
- Apache Kafka
- Kubernetes
- Hadoop
- Airflow
- A distributed object-storage cluster
These technologies are useful in larger deployments, but your current dataset and laptop do not justify the extra complexity.

10. How we should implement this in Antigravity
Do not ask Antigravity to build all 20 stages in one huge request. It may generate many files that look complete but have incorrect cleaning logic.

We should build in milestones, test each one and only then proceed.
GridGuard implementation roadmap
1. Milestone 1 — Foundation
   
   Environment, folder structure, Git, configuration system, source inventory and checksum verification.
   Start here
2. Milestone 2 — Ingestion framework
   
   CSV, Excel, PDF and SimBench connectors; large-file chunking; source registry.
3. Milestone 3 — Profiling and schema discovery
   
   Automatic data profiling, schema fingerprints, column metadata and reports.
4. Milestone 4 — Data contracts
   
   Pandera schemas, dataset-specific quality rules and validation engine.
5. Milestone 5 — Cleaning engine
   
   Structural cleanup, missing values, duplicates, anomalies and quarantine.
6. Milestone 6 — Standardization
   
   Column names, units, timestamps, geography, asset names and data types.
7. Milestone 7 — Silver data generation
   
   Validated Parquet outputs and transformation lineage.
8. Milestone 8 — Reconciliation
   
   Cross-dataset checks, time-series checks, engineering constraints and network integrity.
9. Milestone 9 — Gold data products
   
   Six energy-domain data products.
10. Milestone 10 — Feature and model preparation
    
    Forecasting features, chronological splits and model-ready outputs.
11. Milestone 11 — Simulation preparation
    
    SimBench and India scenario input packages.
12. Milestone 12 — Orchestration and reporting
    
    One-command execution, Prefect, quality reports, lineage and automated tests.

First Antigravity prompt — Milestone 1
Start with this prompt. It tells Antigravity to inspect the project before making changes.
GridGuard — Milestone 1: Data Platform Foundation
You are acting as a Senior Data Engineer designing the data engineering platform for GridGuard, a hackathon project that implements a hybrid quantum-classical renewable microgrid resilience optimizer.
Project environment
- Project root: D:\GridGuardAi
- OS: Windows 10
- Python target: 3.11
- RAM: 16 GB
- Existing raw datasets: approximately 320 files
- Existing dataset families: India demand, weather, generation, battery, diesel, equipment specifications and SimBench network/profile data.
- Existing project files and source datasets must be preserved.
Objective
Implement Milestone 1 only. Do not implement the complete pipeline yet.
1. Inspect the existing project
- Inspect the entire project directory.
- Identify existing folders, files, virtual environments and dependencies.
- Identify the current data directory structure.
- Identify any existing data inventory reports.
- Do not delete, overwrite, rename or move existing source files.
- Produce a concise project inspection report.
2. Prepare the data platform structure
Create the required directories for:
- data/bronze
- data/silver
- data/gold
- data/features
- data/model_ready
- data/simulation_ready
- data/quarantine
- data/quality_reports
- data/outputs
- data_platform
- catalog
- config
- metadata
- tests
- logs
- docs
- scripts
Preserve the existing data/raw structure.
3. Implement source discovery
Build a reusable Python source discovery module.

It must:
- Recursively discover supported source files.
- Detect file extensions and formats.
- Extract file sizes and modification timestamps.
- Calculate SHA-256 checksums.
- Generate stable source-file identifiers.
- Detect identical file contents.
- Record relative paths.
- Record dataset family where confidently identifiable.
- Mark unknown datasets for manual classification.
- Never use header similarity alone to declare files duplicates.
4. Build the source manifest
Generate:

metadata/manifests/source_manifest.csv

Required fields:
- source_file_id
- dataset_id
- relative_path
- file_name
- extension
- file_size_bytes
- modified_time
- sha256
- source_format
- discovery_time
- classification_status
- ingestion_status
Also create a machine-readable JSON manifest.
5. Build a dataset registry
Create a lightweight SQLite registry containing:
- Logical datasets
- Individual source files
- File checksums
- Dataset family
- Source location
- Discovery timestamp
- Classification status
Use appropriate unique constraints and indexes.
6. Add tests
Test:
- Source discovery.
- Checksum generation.
- Duplicate-file identification.
- Registry insertion.
- Repeated execution.
- Preservation of source files.
7. Required outputs
Produce:
- Project inspection report.
- Source manifest CSV.
- Source manifest JSON.
- SQLite dataset registry.
- Source discovery logs.
- Unit tests.
- README instructions.
8. Important engineering requirements
- Use Python 3.11.
- Follow modular architecture.
- Use pathlib for Windows-safe paths.
- Use structured logging.
- Use type hints and docstrings.
- Handle errors explicitly.
- Do not load large CSV files just to calculate file metadata.
- Make execution idempotent.
- Do not hardcode absolute paths throughout the code.
- Use configuration for dataset paths.
- Never modify raw files.
- Do not generate fabricated metadata.
- Do not implement cleaning, imputation, deduplication of records or transformation in this milestone.
Completion criteria
Run the discovery process over the existing raw data and verify:
1. All supported files are discovered.
2. Each file has a SHA-256 checksum.
3. Identical files are identified correctly.
4. Registry entries are created.
5. Running it again does not create duplicate registry records.
6. All original source files remain unchanged.
Stop after Milestone 1. Report the exact files created, commands executed, test results and any errors. Do not start Milestone 2 until Milestone 1 passes.





11. What the judges should eventually see
A good data pipeline should not remain hidden in the backend. We can expose its results in a dedicated Data Engineering and Data Quality section in the GridGuard dashboard.
GridGuard — Data Platform dashboard concept
320
Discovered source files

6
Domain data products

Auto
Ingestion and validation

Traceable
Source-to-output lineage



Pipeline stages
1
Source discovery

Stage tracked

2
Ingestion

Stage tracked

3
Schema validation

Stage tracked

4
Data cleaning

Stage tracked

5
Deduplication

Stage tracked

6
Standardization

Stage tracked

7
Silver generation

Stage tracked

8
Gold generation

Stage tracked

9
Simulation preparation

Stage tracked

Concept only: the dashboard must display real execution statuses and metrics from the pipeline, not preset success indicators.

The judges should be able to select a dataset and see:
- Original filename and source.
- Original row count.
- Cleaned row count.
- Duplicates identified.
- Missing values.
- Outliers flagged.
- Records quarantined.
- Transformations applied.
- Final Gold output.
- Which GridGuard module consumes it.
That demonstrates actual data engineering, not simply a collection of cleaned CSV files.
12. What makes this hackathon implementation strong?
I would prioritize these five capabilities above adding more infrastructure:
1. Automatic processing: Add a new supported file, discover it, validate it and process it without manually writing another cleaning script.
2. Trustworthy cleaning: Every removal, correction, imputation and quarantine decision is explainable.
3. Engineering-aware validation: Energy and electrical constraints are checked, not just generic statistical rules.
4. Traceability: Every output can be traced to the source data and transformation run.
5. Direct integration: Gold data products feed forecasting and the simulation/optimization engine without manual CSV preparation.
My final recommendation: Don't download more datasets or install more tools yet. You already have a substantial source collection. First build Milestones 1–5, then run the cleaning engine on a small representative sample from each family. Once those rules are verified, process the complete dataset collection.

This gives GridGuard an industry-style automated data platform while keeping the actual hackathon deliverable focused on a working microgrid resilience demonstration.