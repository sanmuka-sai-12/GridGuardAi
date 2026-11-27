For GridGuardAi, I recommend building the AI layer in three clearly separated stages:
1. Core ML models – establish reliable forecasting and anomaly detection.
2. Advanced ML models – improve accuracy, tune hyperparameters and add uncertainty estimation.
3. Deep Learning (DL) – train sequence-based models such as LSTM, GRU and TCN.
After the offline models are reliable, connect your live weather API through a separate data-ingestion layer. The system should work both with historical datasets and live API data.

I'll structure this around your actual laptop: Lenovo, Intel i7, 16 GB RAM, NVIDIA RTX 4050, 1 TB storage, Windows 10. This is enough for the proposed workflow if we train models in stages and avoid loading everything into memory.
GridGuardAi — complete AI development roadmap
AI development sequence
1. Stage 1 — Environment and dataset verification
   
   Verify Python, packages, Parquet datasets, features and train/validation/test splits.
2. Stage 2 — Core ML models
   
   Linear/Ridge baseline → Random Forest → XGBoost → LightGBM → CatBoost.
3. Stage 3 — Advanced ML
   
   Hyperparameter tuning, feature selection, ensemble models, anomaly detection and prediction intervals.
4. Stage 4 — Deep Learning
   
   LSTM → GRU → TCN → N-HiTS → TFT, selected according to available data and hardware.
5. Stage 5 — Live API integration
   
   Weather API → validation → feature engineering → model inference → forecast storage.
6. Stage 6 — AI inference integration
   
   Connect forecasts and anomaly results to the GridGuardAi optimization engine.

1. First understand what you are training
Your data engineering work has already prepared five ML tasks. According to your project review, the existing baseline evaluation includes Ridge and other baseline comparisons. You should build on those results instead of starting from scratch.
ML task	Input	Prediction
Demand forecasting	Historical demand, time, weather and other approved features	Future electricity demand
Solar forecasting	Historical solar, irradiance, temperature and time	Future solar generation
Wind forecasting	Historical wind generation, wind speed and other features	Future wind generation
Renewable forecasting	Solar, wind and approved combined features	Future renewable generation
Anomaly detection	Operational, energy and grid features	Abnormal operating conditions

Important: Before training, verify the actual feature columns, prediction horizon, timestamp and split files in your project. The names above describe the tasks, not guaranteed column names.

Your project should have two separate data paths:
Historical training path
Historical Parquet datasets

Feature validation and preprocessing

ML / DL training and evaluation

Versioned model artifacts

Live prediction path
Live weather API + latest available operational data

Feature transformation matching training

Trained model inference

Forecasts → Digital Twin → Optimization

The historical path trains models. The live path uses those trained models; it does not retrain them every time an API response arrives.

Stage 1 — Set up your ML environment
Step 1.1 — Verify your existing environment
Do not create another Python environment immediately. Your project already has a .venv according to the previous development status.

Open Antigravity terminal or PowerShell:
cd D:\GridGuardAi

.\.venv\Scripts\python.exe --version

.\.venv\Scripts\python.exe -m pip --version

.\.venv\Scripts\python.exe -m pip list


Check existing libraries:
.\.venv\Scripts\python.exe -m pip show pandas numpy scipy scikit-learn pyarrow duckdb


Check the environment:
.\.venv\Scripts\python.exe -m pip check


If the environment is healthy, continue using it. If it is broken, create a separate environment rather than damaging your existing data engineering setup.
Step 1.2 — Install core ML libraries
Start with the classical ML packages.
.\.venv\Scripts\python.exe -m pip install numpy pandas scipy scikit-learn


Install the advanced tree-based ML models:
.\.venv\Scripts\python.exe -m pip install xgboost lightgbm catboost


Install tuning and reporting packages:
.\.venv\Scripts\python.exe -m pip install optuna matplotlib seaborn joblib pyyaml tqdm


Install testing tools if they are not already installed:
.\.venv\Scripts\python.exe -m pip install pytest


Verify:
.\.venv\Scripts\python.exe -c "import numpy,pandas,sklearn,xgboost,lightgbm,catboost,optuna; print('All ML packages imported successfully')"


Then:
.\.venv\Scripts\python.exe -m pip check


Laptop recommendation: Start with CPU training and n_jobs=4. Don't configure CUDA or install large GPU-specific dependencies yet. Your RTX 4050 can be useful later, but CPU-based tree models are a sensible starting point for 16 GB RAM.
Step 1.3 — Protect your existing data engineering pipeline
Before implementing ML:
.\.venv\Scripts\python.exe -m pytest tests/ -v


All existing tests should continue passing.

Do not:
- Modify Bronze, Silver or Gold source datasets.
- Recreate the existing train/validation/test splits.
- Fit preprocessing on the test dataset.
- Replace existing feature definitions without reviewing them.
- Change existing database schemas without migrations.

Stage 2 — Audit and load your ML datasets
This is essential because your models must train on the correct columns.
Step 2.1 — Inspect your model-ready directory
Run:
Get-ChildItem .\data\model_ready -Recurse


Identify the five task directories:
data/
└── model_ready/
    ├── demand_forecasting/
    ├── solar_forecasting/
    ├── wind_forecasting/
    ├── renewable_forecasting/
    └── anomaly_detection/


This is the expected logical organization. Keep your existing directory names if they differ.
Step 2.2 — Inspect every task
For each dataset, identify:
- Training file.
- Validation file.
- Test file.
- Target column.
- Timestamp column.
- Feature columns.
- Prediction horizon.
- Missing values.
- Duplicate timestamps.
- Infinite values.
- Whether any feature contains future information.
Example inspection script:
import pandas as pdpath = "YOUR_ACTUAL_PARQUET_PATH"df = pd.read_parquet(path)print("Shape:", df.shape)print("\nColumns:")print(df.columns.tolist())print("\nData types:")print(df.dtypes)print("\nMissing values:")print(df.isna().sum())print("\nDuplicate rows:", df.duplicated().sum())print("\nPreview:")print(df.head())



Do not use the example path until you verify the actual filename.
Step 2.3 — Create a feature contract
For every forecasting task, create a contract containing:
task_name
timestamp_column
target_column
feature_columns
prediction_horizon
train_file
validation_file
test_file
dataset_version
preprocessing_version


The model must receive the same feature columns in the same order during training and live inference.

Very important: Your report already describes leakage prevention and past-only rolling features. Preserve this. For example, rolling features should use historical data only, not the current future target.

Stage 3 — Train your first ML models
This is your first major model-training milestone.

I recommend training in this order:
Core ML model sequence










1. Ridge Regression

Existing baseline. Retain it for comparison; do not assume it needs retraining.













2. Random Forest

First nonlinear tree-based benchmark.













3. XGBoost

Strong tabular forecasting model.













4. LightGBM

Efficient gradient boosting, useful for larger tabular datasets.













5. CatBoost

Another strong boosting benchmark.



Step 3.1 — Build one reusable training engine
Do not create five independent implementations of the same training logic.

Create a structure similar to this:
ml_engine/
│
├── config/
│   ├── training.yaml
│   └── models.yaml
│
├── data/
│   ├── loader.py
│   ├── validator.py
│   └── feature_contract.py
│
├── models/
│   ├── baseline.py
│   ├── random_forest.py
│   ├── xgboost_model.py
│   ├── lightgbm_model.py
│   └── catboost_model.py
│
├── training/
│   ├── train_demand.py
│   ├── train_solar.py
│   ├── train_wind.py
│   ├── train_renewable.py
│   └── train_anomaly.py
│
├── evaluation/
│   ├── metrics.py
│   ├── comparison.py
│   └── plots.py
│
├── inference/
│   ├── model_loader.py
│   └── predictor.py
│
├── registry/
│   └── model_registry.py
│
└── run_training.py


Step 3.2 — Create the data loader
Your loader should return:
X_train, y_trainX_val, y_valX_test, y_test



Its responsibilities:
1. Load the appropriate Parquet files.
2. Read the feature contract.
3. Select approved feature columns.
4. Extract the target.
5. Check missing values and data types.
6. Check timestamp ordering.
7. Return the three existing splits separately.
Do not randomly split chronological electricity data. Use your existing chronological splits.
Step 3.3 — Train Random Forest first
Use it as the first nonlinear model.

Starting configuration:
from sklearn.ensemble import RandomForestRegressormodel = RandomForestRegressor(    n_estimators=300,    max_depth=20,    min_samples_split=5,    min_samples_leaf=2,    random_state=42,    n_jobs=4)



Training flow:
model.fit(X_train, y_train)predictions = model.predict(X_val)



Evaluate on validation data.

After model selection, train your finalized version using the approved training procedure and evaluate on the test set once.
Step 3.4 — Train XGBoost
Starting configuration:
from xgboost import XGBRegressormodel = XGBRegressor(    n_estimators=500,    max_depth=6,    learning_rate=0.05,    subsample=0.8,    colsample_bytree=0.8,    objective="reg:squarederror",    random_state=42,    n_jobs=4)



This is a starting configuration, not a guaranteed optimum.
Step 3.5 — Train LightGBM
from lightgbm import LGBMRegressormodel = LGBMRegressor(    n_estimators=500,    learning_rate=0.05,    num_leaves=31,    subsample=0.8,    colsample_bytree=0.8,    random_state=42,    n_jobs=4,    verbosity=-1)



Step 3.6 — Train CatBoost
from catboost import CatBoostRegressormodel = CatBoostRegressor(    iterations=500,    depth=6,    learning_rate=0.05,    loss_function="RMSE",    random_seed=42,    verbose=False,    thread_count=4)



Step 3.7 — Apply the same training process to four forecasting tasks
Task	Models to train
Demand	Random Forest, XGBoost, LightGBM, CatBoost
Solar	Random Forest, XGBoost, LightGBM, CatBoost
Wind	Random Forest, XGBoost, LightGBM, CatBoost
Renewable	Random Forest, XGBoost, LightGBM, CatBoost

This gives you up to 16 task-model combinations, plus your existing baselines.

Laptop strategy: Run one task at a time, and then one model at a time. Avoid parallel training of all 16 combinations. Use Parquet column selection and avoid keeping all four task datasets in memory together.

Stage 4 — Evaluate your first ML models
Do not select a model simply because it has the highest R².

Use these metrics:
Metric	Purpose
MAE	Average absolute prediction error
RMSE	Penalizes large prediction errors
R²	Explains variance
WAPE	Relative error compared with actual total
Peak-period MAE	Measures peak-demand performance

For example:
from sklearn.metrics import (    mean_absolute_error,    mean_squared_error,    r2_score)import numpy as npmae = mean_absolute_error(y_val, predictions)rmse = np.sqrt(mean_squared_error(y_val, predictions))r2 = r2_score(y_val, predictions)denominator = np.abs(np.asarray(y_val)).sum()wape = (    np.abs(np.asarray(y_val) - predictions).sum() / denominator    if denominator > 0 else np.nan)print("MAE:", mae)print("RMSE:", rmse)print("R2:", r2)print("WAPE:", wape)



Create comparison reports:
reports/
└── ml/
    ├── demand_comparison.csv
    ├── solar_comparison.csv
    ├── wind_comparison.csv
    ├── renewable_comparison.csv
    ├── actual_vs_predicted/
    └── residual_analysis/


Your existing Ridge results provide the comparison point.

Completion condition: You should know which model wins for each task on validation data, whether the improvement is meaningful, and how it performs on the untouched test data.

Stage 5 — Advanced ML models
Only after the first ML models work correctly should you move here.

These models and techniques make the forecasting engine stronger.
5.1 Hyperparameter optimization using Optuna










Optuna

Automatically searches for better model configurations using validation performance.


Install it if you have not already:
.\.venv\Scripts\python.exe -m pip install optuna


Start with 30 trials for each promising model-task combination. Avoid tuning every model if it is clearly underperforming.

Example:
import optunafrom xgboost import XGBRegressorfrom sklearn.metrics import mean_squared_errorimport numpy as npdef objective(trial):    params = {        "n_estimators": trial.suggest_int(            "n_estimators", 200, 1000        ),        "max_depth": trial.suggest_int(            "max_depth", 3, 10        ),        "learning_rate": trial.suggest_float(            "learning_rate", 0.01, 0.15, log=True        ),        "subsample": trial.suggest_float(            "subsample", 0.7, 1.0        ),        "colsample_bytree": trial.suggest_float(            "colsample_bytree", 0.7, 1.0        ),        "random_state": 42,        "n_jobs": 4    }    model = XGBRegressor(**params)    model.fit(X_train, y_train)    predictions = model.predict(X_val)    return np.sqrt(        mean_squared_error(y_val, predictions)    )



This code assumes X_train, y_train, X_val and y_val have already been loaded. Never use test data inside the Optuna objective.

Repeat the tuning process for the strongest LightGBM and CatBoost models if justified.
5.2 Feature selection and feature importance
Use:
- Permutation importance.
- XGBoost feature importance.
- LightGBM feature importance.
- SHAP for explanation.
Why this matters in GridGuardAi:

You should be able to explain why a forecast predicts a demand increase or a solar generation drop.
5.3 Ensemble models
After individual models are evaluated, try:
- Weighted average.
- Stacking.
- Model-specific ensembles.
Example:
\[
\hat{y}=0.4\hat{y}_{XGB}+0.35\hat{y}_{LGBM}+0.25\hat{y}_{CatBoost}
\]

These weights are illustrative only. Determine the actual weights using validation data.

Do not assume an ensemble will always outperform the best individual model.
5.4 Advanced anomaly detection
Your anomaly task deserves separate treatment.
Anomaly detection sequence










Isolation Forest

Unsupervised anomaly detection benchmark.













Local Outlier Factor

Finds unusual observations relative to their neighbors.













One-Class SVM

Learns a boundary around normal observations.













Supervised XGBoost classifier

Useful when anomaly labels are reliable.



Installations are already covered by your ML environment. Use:
from sklearn.ensemble import IsolationForestmodel = IsolationForest(    n_estimators=300,    contamination="auto",    random_state=42,    n_jobs=4)model.fit(X_train)scores = model.decision_function(X_val)labels = model.predict(X_val)



For Isolation Forest, -1 means an outlier and +1 means an inlier. The decision score is not a calibrated anomaly probability.

Important for your existing dataset: Your review reported very high anomaly classification performance. Before presenting that as a major result, verify class imbalance, label quality, leakage, precision, recall and PR-AUC. Accuracy alone can be misleading.

Stage 6 — Deep Learning models
Start only after Stage 5
Deep Learning is where your project starts learning more complex temporal patterns rather than relying only on engineered tabular features.

Your laptop can support small and carefully configured DL experiments. It is not ideal to train multiple large Transformers or huge sequence models simultaneously.
6.1 Install PyTorch
Install PyTorch after the classical ML stage is stable.

First check your GPU:
nvidia-smi


Then check the official PyTorch installation selector for the correct Windows, Python and CUDA-compatible installation command:
PyTorch official installation selectorDo not blindly install a CUDA version copied from an old tutorial. Verify the driver and supported package combination first.

Verify after installation:
.\.venv\Scripts\python.exe -c "import torch; print(torch.__version__); print(torch.cuda.is_available()); print(torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'CPU mode')"


If GPU support fails, CPU training is still possible.
6.2 Deep Learning model sequence










1. LSTM

First sequence model. Learns dependencies across historical time steps.
Start here













2. GRU

Similar temporal modelling with a simpler recurrent architecture.













3. TCN

Temporal convolutional network. Good candidate for efficient time-series modelling.













4. N-HiTS

Specialized architecture for multi-horizon forecasting.













5. Temporal Fusion Transformer

Advanced multi-horizon forecasting architecture. More demanding; keep it for later.



6.3 DL installation
Install PyTorch as above. Then add:
.\.venv\Scripts\python.exe -m pip install lightning torchmetrics


You can consider a dedicated time-series library later, but do not add multiple frameworks at once.
6.4 Prepare sequence datasets
Tree models usually consume rows of engineered features.

LSTM, GRU and TCN need sequences.

For example, if your data is hourly, a 24-hour input window might be used to predict the next hour:
Illustrative sequence input
Hour 1


Hour 2


Hour 3


...


Hour 21


Hour 22


Hour 23


Hour 24




LSTM / GRU / TCN


Next-hour forecast

Example only. Choose the actual window and horizon based on your dataset and operational requirements.
Your sequence builder must:
1. Sort records chronologically.
2. Build windows without crossing train/validation/test boundaries.
3. Fit scalers on training data only.
4. Apply the same transformations to validation and test.
5. Preserve the actual target horizon.
6. Avoid using unavailable future features.
6.5 DL training configuration for your laptop
Start conservatively:
Setting	Recommended starting point
Batch size	32
Sequence window	24 or 48 time steps, subject to data frequency
Hidden units	64
LSTM layers	1–2
Epochs	20–50
Early stopping	5 epochs
Models running simultaneously	1
Precision	FP32 initially
Device	CUDA if verified, otherwise CPU

These are starting settings, not universal optimal values.

Monitor GPU memory, system RAM and temperature. If memory pressure occurs, reduce batch size to 16 or sequence length.
6.6 DL anomaly detection
After forecasting models work, try:
- Autoencoder.
- Variational Autoencoder.
- LSTM Autoencoder.
These can learn normal operational patterns and flag unusual reconstruction errors.

For example:
- Solar generation inconsistent with irradiance.
- Unexpected wind generation relative to wind speed.
- Abnormal battery state-of-charge changes.
- Demand spikes.
- Unexpected grid voltage or line-loading patterns.

Stage 7 — Live weather API integration
You specifically mentioned that you will keep a live API. I would design the system so live API integration does not interfere with historical training.
7.1 Which live data do you need?
For GridGuardAi, weather information can improve solar and wind predictions.
Data	Why you need it
Temperature	Solar panel efficiency and demand
Solar irradiance / radiation	Solar generation
Wind speed	Wind generation
Wind direction	Wind generation behaviour
Humidity	Weather context and demand
Cloud cover	Solar generation
Weather timestamp	Correct temporal alignment
Forecast issue time	Determine when a forecast was available

A weather API may provide different fields depending on the provider and location. Verify the available fields before selecting your model features.

Potential providers:










Open-Meteo

Good first option for a free prototype. Provides weather forecasts and historical weather datasets, subject to its terms and limits.
Open-Meteo website












Visual Crossing

Another option for historical and forecast weather data. Check current plan limits.
Visual Crossing API












WeatherAPI.com

Alternative provider for current conditions and forecasts. Check current API quotas and terms.
WeatherAPI website


My recommendation: start with Open-Meteo for the prototype, then keep the provider replaceable. Verify the exact free-tier limits and permitted usage before deploying.
7.2 Build a separate API ingestion module
Suggested structure:
live_data/
│
├── providers/
│   ├── base_provider.py
│   ├── open_meteo.py
│   └── alternative_provider.py
│
├── ingestion/
│   ├── fetch_weather.py
│   ├── validate_weather.py
│   └── normalize_weather.py
│
├── storage/
│   ├── weather_repository.py
│   └── cache.py
│
├── scheduling/
│   └── weather_scheduler.py
│
└── schemas/
    └── weather_schema.py


The API provider should not be hardcoded throughout the ML models. All providers should produce a consistent internal schema.
7.3 Live API flow
Weather API provider


Fetch current conditions + forecast


Validate timestamps, units and missing fields


Normalize into GridGuardAi weather schema


Store in PostgreSQL / Parquet cache


Generate model-compatible features


Run saved ML / DL models


Publish demand, solar and wind forecasts


7.4 Important: live weather must match the training features
This is one of the most important parts of your system.

Suppose your solar model was trained using:
- Temperature.
- Solar radiation.
- Cloud cover.
- Historical solar output.
- Time features.
Your live inference must provide those same inputs, with matching units, transformations and feature order.

If your API doesn't provide a training feature, do not silently insert zero. Use an approved fallback or return a clear unavailable-data status.

Also distinguish:
- Actual weather observations.
- Weather forecasts.
- Historical weather reanalysis.
For predicting future generation, you need weather forecasts for the same future horizon. Current temperature alone is not sufficient to predict tomorrow's solar generation.
7.5 How frequently should your API fetch data?
For your simulation demo, start with:
Data	Initial refresh
Current weather	Every 15–30 minutes
Weather forecast	Every 1–3 hours
Historical weather	Initial backfill, then as needed
ML prediction	On a schedule or user request

These are suggested application settings, not API-provider guarantees. Adjust them according to API limits and your model's forecast horizon.

Implement:
- Request timeouts.
- Retry with exponential backoff.
- Rate-limit handling.
- Last successful fetch timestamp.
- Cache of the last valid forecast.
- Clear stale-data indicator.
- API failure fallback to historical/synthetic scenario inputs.
Never make a failed API call silently appear as a valid fresh forecast.
7.6 Keep API credentials secure
If your selected provider requires an API key:
WEATHER_API_KEY=your_actual_key
WEATHER_API_PROVIDER=open_meteo


Only use a key if that provider requires one. Add .env to .gitignore. Never put credentials inside React frontend code or commit them to GitHub.

Stage 8 — Connect ML/DL forecasts to GridGuardAi
Once your offline and live inference are both working, expose a common prediction interface.

Suggested structure:
ml_engine/
└── inference/
    ├── model_loader.py
    ├── predictor.py
    ├── forecast_service.py
    └── prediction_schema.py


Your FastAPI backend can then expose:
API endpoint	Purpose
/api/forecast/demand	Demand prediction
/api/forecast/solar	Solar prediction
/api/forecast/wind	Wind prediction
/api/forecast/renewable	Renewable prediction
/api/anomaly/detect	Anomaly detection
/api/weather/current	Latest validated weather
/api/weather/forecast	Future weather data
/api/forecast/run	Run the forecasting workflow

These are proposed endpoints; coordinate them with your existing API rather than duplicating routes.

The output should include:
task
prediction
forecast_timestamp
prediction_horizon
model_name
model_version
input_data_timestamp
weather_data_timestamp
data_quality_status


Later, add prediction intervals or quantiles. Do not fabricate uncertainty bounds.

The optimizer should receive the forecasts and, eventually, their uncertainty information. It should not consume raw API responses directly.

Stage 9 — Model storage and laptop resource management
9.1 Model artifact structure
Keep each task and model separate:
artifacts/
│
├── demand/
│   ├── random_forest/
│   ├── xgboost/
│   ├── lightgbm/
│   ├── catboost/
│   └── lstm/
│
├── solar/
├── wind/
├── renewable/
└── anomaly/


Save:
- Model artifact.
- Model metadata.
- Feature contract.
- Dataset version.
- Preprocessing version.
- Training configuration.
- Validation metrics.
- Final test metrics.
- Software versions.
Use native formats where practical: XGBoost JSON, LightGBM model text, CatBoost CBM, and joblib for sklearn models.
9.2 What your laptop can realistically handle
Your hardware and recommended workload
RAM
16 GB
Good for staged tabular ML and small DL experiments
GPU
RTX 4050
Useful for small GPU-enabled DL experiments


Workload	Laptop suitability
Ridge / Random Forest	Suitable
XGBoost / LightGBM / CatBoost	Suitable
Optuna tuning	Suitable, staged
Isolation Forest	Suitable
Small LSTM / GRU	Suitable
Small TCN	Suitable
N-HiTS	Test carefully
Large TFT / Transformer	Resource constrained
Multiple large DL training jobs	Avoid


Your RTX 4050's exact available VRAM depends on the laptop configuration. Check it with nvidia-smi; do not assume all RTX 4050 laptops have the same memory.
9.3 Recommended resource rules
1. Keep only one large training job running at a time.
2. Read only required Parquet columns.
3. Use batches or chunks for larger datasets.
4. Save intermediate results to disk.
5. Use CPU for classical models initially.
6. Use GPU only after confirming PyTorch CUDA support.
7. Stop unused Docker containers and applications during training.
8. Track RAM and GPU memory during every DL experiment.

Stage 10 — Final project execution order
Here is the exact order I would follow. Do not jump ahead.
Phase	Work	Completion result
1	Verify environment	Working ML environment
2	Audit datasets	Verified feature contracts
3	Random Forest	First nonlinear models
4	XGBoost	Boosting benchmarks
5	LightGBM	Boosting benchmarks
6	CatBoost	Boosting benchmarks
7	Evaluation	Four task comparison reports
8	Optuna	Tuned best models
9	Anomaly detection	Validated anomaly engine
10	Ensembles / SHAP	Advanced ML
11	PyTorch setup	Verified DL environment
12	LSTM / GRU	First sequence models
13	TCN / N-HiTS	Advanced time-series models
14	TFT (optional)	Transformer-based comparison
15	DL anomaly detection	Autoencoder-based anomaly engine
16	Live weather API	Validated real-time data ingestion
17	Model inference	Offline + live prediction
18	FastAPI integration	Forecasting API
19	Digital Twin integration	Forecast-driven simulations
20	Optimization integration	Forecast-informed dispatch

You can build the live API module in parallel with the early ML stages after the weather schema is agreed, but don't make live API availability a dependency for historical model training.

Your first implementation task
I recommend starting with only these three tasks:
1. Verify the current .venv and install the classical ML packages.
2. Audit the five model-ready datasets and their feature contracts.
3. Implement and train Random Forest, XGBoost, LightGBM and CatBoost for the four forecasting tasks.
Do not start LSTM or the live API implementation until the first ML evaluation pipeline is working. You can design the API schema now, though.
Antigravity prompt — Phase 1 and core ML implementation
Use this prompt to make Antigravity inspect your actual repository and implement the first stages safely.
GridGuardAi — Core ML Training Engine Implementation
You are working inside the existing GridGuardAi project at D:\GridGuardAi.
Objective
Implement the first complete classical ML training stage for the five existing ML tasks, preparing the architecture for later advanced ML, Deep Learning and live weather API integration.

The project already has a completed data engineering pipeline, historical datasets, model-ready datasets, feature engineering, chronological splits and baseline evaluation. Preserve all existing functionality.
Phase 1 — Repository and environment inspection
1. Inspect the complete project structure.
2. Inspect the existing .venv and Python version.
3. Inspect installed dependencies.
4. Inspect existing tests and execute them before making changes.
5. Inspect all five model-ready tasks:
   - demand_forecasting
   - solar_forecasting
   - wind_forecasting
   - renewable_forecasting
   - anomaly_detection
6. Identify the exact Parquet paths, columns, targets, timestamps, features, horizons and splits.
7. Read existing feature definitions, dataset versions and preprocessing metadata.
8. Do not assume filenames or column names.
Phase 2 — Dataset and feature validation
Implement reusable:
- Dataset loader
- Dataset validator
- Feature contract reader
- Timestamp validator
- Missing-value and infinity checks
- Duplicate detection
- Leakage checks
Preserve existing chronological train/validation/test splits. Never fit preprocessing on validation or test data.

Do not modify original datasets.
Phase 3 — Core ML training
Implement reusable training for:
- Random Forest
- XGBoost
- LightGBM
- CatBoost
Apply these models to:
- Demand forecasting
- Solar forecasting
- Wind forecasting
- Renewable forecasting
Reuse existing Ridge and naive baselines for comparisons.

Start with CPU training and conservative resource settings appropriate for an Intel i7 laptop with 16 GB RAM and NVIDIA RTX 4050. Run one task at a time.
Phase 4 — Evaluation
Calculate:
- MAE
- RMSE
- R²
- WAPE
Include task-specific evaluation for peak demand, daylight solar generation, wind operating regions and seasonal performance where supported by the available data.

Use validation data for model selection. Keep the test dataset untouched until final evaluation.

Generate:
- Model comparison CSV files
- Actual-versus-predicted plots
- Residual plots
- Feature importance reports
- Final metrics JSON
Phase 5 — Anomaly detection
Implement Isolation Forest as an initial unsupervised model.

Review the existing anomaly dataset's label distribution, data leakage, precision, recall, F1 and PR-AUC. Do not claim high accuracy without validating the labels and class balance.
Phase 6 — Model artifacts and registry
Save native model formats and metadata, including:
- Task
- Model name and version
- Feature names and ordering
- Target
- Prediction horizon
- Dataset version
- Preprocessing version
- Training configuration
- Validation and test metrics
- Software versions
Implement model loading with strict feature-contract validation.

Do not casually modify existing database schemas. Use migrations if a registry table is required.
Phase 7 — Live API readiness
Do not yet make model training depend on a live API.

Design a provider-independent weather input contract that can later support:
- Temperature
- Solar radiation
- Cloud cover
- Wind speed
- Wind direction
- Humidity
- Weather timestamp
- Forecast issue timestamp
Distinguish historical observations, current conditions and future forecasts.

Do not invent missing weather fields or insert zero values silently.

Prepare the inference interface so historical and live inputs use the same validated feature transformations.
Phase 8 — Tests and completion
Add tests for:
- Dataset loading
- Feature contracts
- Leakage prevention
- Model training
- Metrics
- Model saving and loading
- Inference validation
- Anomaly detection
Run the new ML tests and the complete existing project test suite.
Implementation rules
1. Work in small, verifiable phases.
2. Report the exact files changed.
3. Never overwrite historical datasets.
4. Never delete existing functionality.
5. Never fabricate metrics.
6. Never use test data during hyperparameter tuning.
7. Do not install unnecessary DL or GPU packages yet.
8. Do not implement LSTM, GRU, TCN or TFT in this phase.
9. Stop after each major phase and report results before proceeding.
10. If existing project assumptions conflict with this plan, explain the conflict and propose a safe solution.
Final deliverables
- Working classical ML engine
- Four forecasting task model comparisons
- Initial anomaly detection model
- Model artifacts and metadata
- Inference interface
- Tests
- ML training report
- Live weather API input contract
Begin with repository inspection. Do not immediately start writing training scripts.




My recommendation: Make this first classical ML engine your next milestone. Once you have real comparison reports, we can decide which tasks genuinely benefit from LSTM, GRU, TCN or TFT instead of spending your laptop's resources training every possible model.