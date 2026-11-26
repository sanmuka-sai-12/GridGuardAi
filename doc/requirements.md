GridGuard — Complete Technical Stack
Project: GridGuard — Hybrid Quantum-Classical Resilience Optimizer for Renewable Microgrids
The recommended stack uses Python for the entire AI, electrical-grid simulation, optimization, and quantum-computing backend, with React and TypeScript for the frontend.
The goal is to build a complete working product without introducing unnecessary technologies.
1. Technology stack overview
Frontend
React + TypeScript + Vite
Tailwind CSS · Recharts · Plotly.js · React Flow
Backend API
Python + FastAPI
Pydantic · SQLAlchemy · Background Tasks
AI/ML Engine
Pandas · NumPy · Scikit-learn · XGBoost
Grid Digital Twin
pandapower · SciPy
Classical Optimization
Pyomo · HiGHS
Quantum Engine
Qiskit · Qiskit Aer · QAOA
Data Engineering
Pandera · PyArrow · OpenPyXL
Benchmarking
NumPy · Pandas · Matplotlib
Storage and infrastructure
PostgreSQL + Parquet + JSON
Docker · Git · GitHub · Pytest · Vitest
2. Frontend stack
Technology	Purpose
React	Build the complete dashboard
TypeScript	Type-safe frontend development
Vite	Frontend development and build
Tailwind CSS	Styling and responsive layouts
Recharts	Demand, solar, wind and battery charts
Plotly.js	Advanced scientific charts
React Flow	Grid topology and component diagrams
Axios	Communicate with FastAPI
React Router	Dashboard navigation
What you build with this stack:
•	Main operator dashboard.
•	Data management dashboard.
•	Forecasting dashboard.
•	Grid digital twin visualization.
•	Failure simulation interface.
•	Classical and quantum optimization interface.
•	Quantum circuit information and benchmarking dashboard.
•	Recovery recommendation and report interface.
3. Backend and API stack
Technology	Purpose
Python 3.11	Main backend language
FastAPI	REST API development
Pydantic	Request and response validation
SQLAlchemy	Database ORM
Alembic	Database migrations
Uvicorn	Run FastAPI
Background job system	Run longer optimization experiments
FastAPI connects all independent engineering modules.
Example API groups:
/api/v1/datasets
/api/v1/pipeline
/api/v1/forecast
/api/v1/grid
/api/v1/failures
/api/v1/optimization/milp
/api/v1/optimization/qaoa
/api/v1/validation
/api/v1/benchmark
/api/v1/recovery
/api/v1/reports
For longer-running QAOA and optimization jobs, use a background worker rather than keeping an HTTP request open. Start with a simple database-backed job queue or worker process; Celery and Redis can be added if needed.
4. Data engineering and preprocessing stack
Technology	Purpose
Pandas	Load, clean and manipulate datasets
NumPy	Numerical calculations
PyArrow	Parquet file processing
OpenPyXL	Excel data processing
Pandera	DataFrame schema validation
Pydantic	Structured data validation
SciPy	Scientific and numerical operations
Requests	Download data from APIs
Matplotlib	Data analysis visualizations
Responsibilities:
1.	Dataset ingestion.
2.	Data validation.
3.	Missing-value handling.
4.	Duplicate detection.
5.	Outlier identification.
6.	Timestamp alignment.
7.	Unit standardization.
8.	Feature engineering.
9.	Dataset integration.
10.	Data-quality reports.
Keep the original datasets unchanged and store cleaned versions separately.
5. AI/ML forecasting stack
Technology	Purpose
Scikit-learn	Baseline ML models and evaluation
XGBoost	Main forecasting model
Pandas	Time-series preparation
NumPy	Numerical calculations
Matplotlib	Forecast evaluation plots
Statsmodels	Statistical forecasting baselines
Joblib	Save and load trained models
Models to implement
Forecasting task	Models
Electricity demand	Linear Regression, Random Forest, XGBoost
Solar generation	Linear Regression, Random Forest, XGBoost
Wind generation	Random Forest, XGBoost
Advanced experiments	LSTM, optional
Use MAE, RMSE and suitable percentage-based metrics to evaluate the forecasts.
Recommendation: Start with Linear Regression as a baseline and XGBoost as the main model. Do not start with LSTM before establishing a reliable baseline.
6. Grid digital twin and electrical simulation stack
Built-in plot functions — pandapower 2.9.0 documentation
pandapower
Main electrical network simulation framework.
Official documentation
Technology	Purpose
pandapower	Grid modeling and power-flow analysis
NumPy	Electrical calculations
SciPy	Numerical computations
NetworkX	Network topology and connectivity analysis
Matplotlib	Grid analysis visualization
What it handles
•	Bus and line modeling.
•	Transformers and generators.
•	Solar and wind connections.
•	Battery integration.
•	AC power-flow analysis.
•	Voltage violation detection.
•	Line overload detection.
•	Network outage simulation.
•	Grid feasibility checks.
Important: NetworkX is useful for topology and connectivity, but it does not replace pandapower's electrical power-flow calculations.
7. Classical optimization stack
GitHub - usmanf07/pulp-solver-tkinter: Personal Project: Python PULP Linear Programming Solver for Optimality · GitHub
Pyomo + HiGHS
Main classical MILP optimization engine.
Pyomo documentationHiGHS solver
Technology	Purpose
Pyomo	Formulate MILP optimization models
HiGHS	Solve linear and mixed-integer optimization
SciPy	Supporting numerical calculations
OR-Tools	Optional alternative optimization framework
Optimization responsibilities
•	Battery charge/discharge scheduling.
•	Grid electricity imports.
•	Generator dispatch.
•	Flexible-load shedding.
•	Renewable curtailment.
•	Power balance.
•	Battery state-of-charge constraints.
•	Cost minimization.
MILP is the dependable baseline and fallback if the quantum engine does not produce a feasible result.
8. Quantum computing stack
Improving the Solving of Optimization Problems: A Comprehensive Review of Quantum Approaches | MDPI
Qiskit + Qiskit Aer
Quantum algorithm development and local simulation.
Qiskit documentationQiskit Aer documentation
Technology	Purpose
Qiskit	Quantum circuit construction
Qiskit Aer	Local quantum circuit simulation
QAOA	Approximate combinatorial optimization
QUBO	Binary optimization formulation
Ising model	Convert QUBO into spin Hamiltonian
Classical parameter optimizer	Optimize QAOA gamma and beta parameters
Quantum workflow
1.	Select a small discrete recovery problem.
2.	Define binary decision variables.
3.	Construct QUBO.
4.	Convert QUBO to Ising.
5.	Construct the QAOA circuit.
6.	Run the circuit using Qiskit Aer.
7.	Measure candidate bitstrings.
8.	Decode recovery actions.
9.	Check constraints and feasibility.
10.	Compare against MILP.
QAOA should solve a limited discrete subproblem, not the entire continuous electrical-grid problem.
9. Validation and benchmarking stack
Technology	Purpose
pandapower	Physical grid feasibility validation
Pyomo	Recalculate classical objective and constraints
NumPy	Metric calculations
Pandas	Comparison and experiment records
Matplotlib	Benchmark charts
MLflow (optional)	Experiment and model tracking
Measure:
•	Objective value.
•	Runtime.
•	Solution quality.
•	Feasibility rate.
•	Constraint violations.
•	Unserved energy.
•	Critical-load service.
•	Renewable curtailment.
•	QAOA variability across random seeds.
•	End-to-end runtime.
Do not compare only QAOA circuit execution time against MILP solver time. Record the full optimization pipeline time as well.
10. Database and storage stack
Technology	Purpose
PostgreSQL	Main relational database
SQLAlchemy	Database access
Alembic	Schema migrations
Parquet	Processed time-series data
JSON	Grid topology and configuration
CSV	Experiment exports
Joblib	ML model artifacts
PDF generation	Final technical reports
Suggested database tables
users
datasets
dataset_versions
pipeline_runs
data_quality_reports
grid_networks
grid_components
forecast_runs
forecast_values
failure_scenarios
failure_events
optimization_jobs
milp_results
qaoa_results
validation_results
benchmark_runs
recovery_plans
recovery_actions
reports
Store large time-series data in Parquet rather than putting every measurement into PostgreSQL. Use PostgreSQL for metadata, experiments, relationships and result summaries.
11. Testing and development tools
Technology	Purpose
Pytest	Backend and engineering module testing
HTTPX	FastAPI endpoint testing
Vitest	Frontend unit testing
React Testing Library	Frontend component testing
Git	Version control
GitHub	Repository and collaboration
Docker	Reproducible environments
Jupyter Notebook	Data analysis and model experiments
Google Antigravity	Main development IDE
Postman	API testing
Testing is especially important for grid constraints, battery calculations, QUBO encoding/decoding, optimization feasibility and recovery recommendations.
12. Dataset and benchmark sources
Dataset/source	What it provides	Project usage
SimBench
Grid networks and profiles	Primary simulation dataset
MATPOWER
IEEE benchmark networks	Independent grid testing
NSRDB
Solar irradiance and weather	Solar forecasting
NLR India Wind
Indian wind-resource data	Wind forecasting
CEA India
Indian electricity statistics	India-oriented context
Use SimBench first for the integrated prototype. Add India-specific weather profiles as a separate scenario with documented grid and generation assumptions.
13. Deployment and infrastructure
Technology	Purpose
Docker	Containerization
Docker Compose	Run frontend, backend and database
PostgreSQL	Persistent storage
Nginx (optional)	Reverse proxy
GitHub	Source-code management
GitHub Actions (optional)	Automated testing
For the first version, run everything locally. Cloud deployment can come after the complete system works.
14. Recommended Python environment
Use Python 3.11 initially, with a virtual environment.
pip install pandas numpy scipy
pip install scikit-learn xgboost statsmodels
pip install pandapower networkx
pip install pyomo highspy
pip install qiskit qiskit-aer
pip install fastapi uvicorn pydantic
pip install sqlalchemy alembic psycopg
pip install pandera pyarrow openpyxl
pip install matplotlib joblib
pip install pytest httpx
Install compatible package versions and freeze them in requirements.txt after testing. Some quantum and scientific packages can have platform-specific compatibility requirements.
15. Complete stack by project module
Module	Primary stack
Frontend	React, TypeScript, Vite
UI design	Tailwind CSS
Charts	Recharts, Plotly.js
Grid visualization	React Flow
Backend	Python, FastAPI
Data ingestion	Pandas, OpenPyXL
Data validation	Pandera, Pydantic
Data processing	NumPy, Pandas, PyArrow
AI/ML	Scikit-learn, XGBoost
Grid simulation	pandapower
Network topology	NetworkX
Classical optimization	Pyomo, HiGHS
Quantum optimization	Qiskit, Qiskit Aer, QAOA
QUBO/Ising	Qiskit optimization tooling or your own tested formulation
Physical validation	pandapower
Benchmarking	NumPy, Pandas, Matplotlib
Database	PostgreSQL
ORM	SQLAlchemy
Testing	Pytest, Vitest
Deployment	Docker, Docker Compose
Version control	Git, GitHub
16. What you should NOT add initially
Avoid increasing the project complexity without a clear need.
Technology	Recommendation
Kafka	Not needed for the initial prototype
Kubernetes	Not needed
Microservices	Start with a modular monolithic backend
LangChain	Not needed; this is primarily an optimization system
LangGraph	Not needed unless you later add a genuine multi-step agent
LLM integration	Optional, not core to the engineering solution
Redis	Add if background-job or caching requirements justify it
Physical quantum hardware	Not required for the hackathon prototype
IoT hardware	Optional future extension
17. Recommended development order
1.	Foundation
Python, Git, environment, SimBench, Pandas, NumPy.
2.	Grid simulation
pandapower, NetworkX, network modeling, power flow, failures.
3.	AI forecasting
Scikit-learn, XGBoost, demand, solar and wind models.
4.	Classical optimization
Pyomo, HiGHS, MILP, battery scheduling, load management.
5.	Quantum optimization
Qiskit, Qiskit Aer, QUBO, Ising, QAOA.
6.	Validation and benchmarking
pandapower validation, experiment runner, metrics and comparison.
7.	Backend and database
FastAPI, PostgreSQL, SQLAlchemy, background jobs.
8.	Frontend
React, TypeScript, dashboards, charts and grid visualization.
9.	Integration and deployment
Docker, testing, reports, demo scenarios and documentation.
My recommendation: Keep this as the official baseline stack. Your highest-priority engineering components are SimBench + pandapower + XGBoost + Pyomo/HiGHS + Qiskit/QAOA. Build and test those before investing heavily in frontend design.
