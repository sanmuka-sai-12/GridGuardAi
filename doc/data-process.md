
GridGuard: Which dataset is used for what, and where it integrates
Your 320 files are not all used by one AI model. They support different parts of GridGuard. The system combines them through a data pipeline, then sends the relevant data to forecasting, grid simulation, optimization, and validation modules.

The most important distinction is:

SimBench provides the electrical network and benchmark operating profiles.

India datasets provide India-specific demand, weather, generation, battery, and diesel evidence.

Equipment specifications provide the physical limits and performance curves used by the simulator and optimizer.

ML models forecast future operating conditions; they do not replace the grid simulator or optimizer.

1. Dataset-to-module integration map
Stage 1
Raw datasets

India data · SimBench · Equipment specifications

Data ingestion, cleaning and validation

Read files, normalize timestamps and units, check missing values, preserve source IDs and data lineage.

Forecasting

Demand · Solar · Wind

Grid digital twin

Network · Loads · Generators · Storage

Scenario engine

Failures · Outages · Demand spikes

Equipment models

Battery · PV · Wind · Diesel

Shared optimization engine

Classical MILP (Pyomo + HiGHS) and experimental QAOA (Qiskit Aer) choose recovery actions.

Physical validation

Pandapower checks power flow, voltage, line loading, generation and storage constraints.

Results and dashboard

Forecasts · Failure impact · Recovery schedule · Cost/fuel · Emissions · Feasibility · Solver comparison

2. Exact purpose of each dataset
A. Electricity demand datasets
Dataset

Purpose

Integration location

corrected_daily_energy_met_MU.csv

Historical daily electricity consumption/supply-met proxy; train and evaluate demand forecasting

Demand forecasting module

corrected_peak_met_MW.csv

Historical daily peak power proxy; forecast peak demand and stress periods

Peak-demand forecasting and scenario engine

NLDC monthly Excel files

Hourly/interval national demand, solar, wind and generation information, depending on sheet

National operating profile analysis and forecasting

Jan 2024–Jun 2025 combined workbook

Demand, wind, solar and total generation time series

Forecasting validation and India scenario inputs

What GridGuard does with them:

Learn historical demand patterns.

Forecast future demand.

Identify demand spikes.

Pass forecast demand to the grid simulation.

Create stress scenarios when demand exceeds available generation.

Important: daily state-level data and national hourly data have different geographic and time resolutions. Keep them as separate datasets until you have a valid alignment strategy.

B. Weather datasets
Dataset

Purpose

Integration location

telangana.csv

Historical temperature, wind components, solar radiation and cloud cover

Weather feature engineering and forecast models

Humidity.csv

Humidity-related weather input

Weather features

Temperature.csv

Hourly temperature

Demand and renewable forecasting features

Solar_radiation.csv

Solar irradiance

PV generation estimation

wind.csv

Wind speed

Wind generation estimation

What GridGuard does with them:

Temperature can help explain demand variation.

Solar irradiance and cloud cover help estimate solar output.

Wind speed helps estimate wind turbine output.

Humidity can be retained as an additional weather feature and tested for predictive value.

These are weather inputs, not electricity generation measurements. Your PV and wind equipment models convert weather conditions into estimated renewable generation.

C. Solar PV equipment specifications
Dataset

Purpose

Integration location

CEC Modules.csv

Solar panel electrical and temperature characteristics

PV equipment model

CEC Inverters.csv

Inverter efficiency, power and voltage limits

PV equipment model and grid simulator

What GridGuard does with them:

Receive irradiance and temperature.

Estimate panel DC power.

Apply inverter conversion and capacity limits.

Produce estimated AC solar generation.

Send solar generation to the digital twin.

Simulate PV loss or reduced solar production.

D. Wind turbine specifications
Dataset

Purpose

Integration location

IEA_Reference_3.4MW_130.csv

Wind-speed-to-power curve; Cp, thrust and Ct characteristics

Wind turbine equipment model

What GridGuard does with it:

Convert wind-speed forecasts into estimated wind generation.

Simulate low-wind conditions and turbine outages.

Apply turbine output limits.

Your reference curve is for a 3.4 MW turbine, whereas your earlier project capacity assumption was 85 kW. Do not directly treat the 3.4 MW output as an 85 kW system. Use a documented scaling assumption or an appropriately sized turbine curve.

E. Battery datasets
Dataset

Purpose

Integration location

255 daily battery CSVs

Learn or inspect battery charging/discharging behaviour, SOC changes, PV/load interaction

Battery behaviour model and validation

TIME

Establish the time sequence

Data preprocessing

P_PV, LOAD

Understand the PV supply and load context around battery operation

Battery model inputs

P_BAT, P_GRID

Examine battery power and grid import/export behaviour

Battery model and grid simulation

SOC_REAL, ESS_MAX, DOD(%)

Examine state of charge, capacity and depth-of-discharge limits

Battery constraints in optimizer

P_BAT_kWh, DELTA_ESS, ESS_INI, BDR fields

Additional energy and battery-operation information, subject to unit/meaning checks

Battery model after validation

What GridGuard does with them:

Estimate how much energy is available in the battery.

Set minimum and maximum SOC.

Limit charging and discharging.

Prevent the optimizer from recommending impossible battery actions.

Compare simulated battery behaviour with the reference data.

Do not assume the meaning or units of P_BAT_kWh and BDR fields from their names alone. Confirm their source definitions first.

F. Diesel datasets
Dataset

Purpose

Integration location

CHETNA_Power_Plants_daily.csv

Historical daily diesel-plant generation, outage and emissions information

Diesel reference data, scenario engine and evaluation

CHETNA_Power_Plants_inventory.csv

Plant identity, fuel/technology, installed capacity and annual information

Diesel asset reference database

CAT_C7.1_fuel_curve.csv

Fuel consumption at different generator load percentages

Diesel generator fuel model

CAT C7.1 and 3512B PDFs

Technical ratings and fuel consumption specifications

Diesel equipment parameter extraction

regional-generation.xls

Plant generation, capacity and outage information in the regional report

Generation availability and outage analysis

What GridGuard does with them:

Estimate available diesel capacity.

Simulate diesel-generator contribution during renewable failures.

Calculate fuel consumption for a selected output level.

Estimate emissions.

Compare diesel-supported recovery against battery-supported recovery.

Include diesel limits and operating cost in the optimization problem.

Important limitation: CHETNA daily data does not provide hourly dispatch or generator start/stop logs. Minimum output, ramp rate, startup cost and minimum up/down time need manufacturer information or clearly documented engineering assumptions.

G. SimBench grid datasets
This is the foundation of your first working electrical simulation.

SimBench files

Purpose

Integration location

Node.csv, Coordinates.csv, Substation.csv

Network buses, locations and substations

Grid topology

Line.csv, LineType.csv

Lines, connections and electrical characteristics

Network model

Transformer.csv, TransformerType.csv

Transformer connections and ratings

Network model

Switch.csv

Switch state and network connectivity

Network model and failure scenarios

Load.csv, LoadProfile.csv

Loads and time-varying demand profiles

Grid simulation

RES.csv, RESProfile.csv

Renewable assets and renewable output profiles

Grid simulation

PowerPlant.csv, PowerPlantProfile.csv

Conventional generation and time-varying profiles

Grid simulation

Storage.csv, StorageProfile.csv

Storage assets and storage profiles

Grid simulation and battery constraints

ExternalNet.csv

External grid connection and parameters

Grid model, where present

Measurement.csv

Measurement definitions

Monitoring/measurement layer

StudyCases.csv

Defined operating scenarios and profile selections

Scenario configuration

DCLineType.csv

DC-line parameters, if used by the selected network

Extended network model

What GridGuard does with them:

Build a complete benchmark network.

Load buses, lines, transformers, loads and generators.

Run baseline power flow.

Simulate line outages, generator outages and renewable failures.

Check voltage and line loading after recovery.

Validate whether the optimizer's recommended actions are physically feasible.

SimBench provides grid models and corresponding load, generation and storage profiles, and its official Python integration supports loading these into pandapower. That is why I recommend using it for the first working digital twin. 

simbench 1.6.1 documentation
+2

H. What is generated by GridGuard instead of downloaded?
Not everything should come from an external dataset.

Information

How GridGuard obtains it

Solar-collapse scenarios

Scenario engine reduces or disables PV output

Wind-failure scenarios

Scenario engine reduces or disables wind output

Line-outage scenarios

Scenario engine changes line/switch status

Demand-spike scenarios

Scenario engine increases load

Battery-failure scenarios

Scenario engine makes storage unavailable or limits it

Diesel dispatch schedule

Optimizer decides generator output within its constraints

Battery dispatch schedule

Optimizer decides charging/discharging

Load-shedding schedule

Optimizer selects which loads to curtail, subject to priority

Optimized recovery plan

MILP or experimental QAOA

Before/after network results

Pandapower power-flow calculations

Solver performance comparison

GridGuard benchmarking module

This is important: the diesel schedule, battery dispatch and optimized recovery data are outputs of your system, not datasets you need to download.

3. Where each dataset integrates in the software
Here is how I would organize the backend modules:

GridGuard module

Datasets integrated

Main output

data_ingestion

All raw datasets

Imported source records

data_validation

All datasets

Quality reports, missing-value and unit checks

demand_forecasting

Daily demand, NLDC demand, weather

Predicted demand

renewable_forecasting

Weather, PV specs, wind curve, NLDC solar/wind

Predicted solar and wind generation

battery_model

Battery CSVs, SimBench storage, battery assumptions

Available energy, SOC and operating limits

diesel_model

CHETNA, CAT fuel curves, inventory, regional report

Diesel capacity, fuel use and emissions

grid_digital_twin

SimBench network and profiles

Electrical network and power-flow results

scenario_engine

Forecasts, network, equipment models

Simulated grid failures

optimization_engine

Scenario results and equipment constraints

Recovery decisions

quantum_optimizer

Optimization problem from shared optimizer

Experimental QAOA solution

feasibility_validator

Optimizer decisions and grid model

Feasible/infeasible recovery plan

benchmark_engine

Simulation and solver results

MILP vs QAOA performance

dashboard_api

Results from all modules

Dashboard data

4. How the datasets work together in one example
Suppose GridGuard detects a solar-generation failure.

Example: Solar generation failure
Forecasting module

Weather and historical demand data estimate upcoming demand, solar and wind generation.

Digital twin

SimBench provides the network, loads, generators, storage and electrical constraints.

Scenario engine

Solar output is reduced, for example, by 80%, to simulate a major solar failure.

Battery and diesel models

Battery data and equipment specifications establish available battery energy, diesel capacity and fuel consumption.

Optimization engine

MILP chooses how much battery power, diesel generation and load curtailment to use. QAOA can be tested on selected discrete decisions.

Feasibility validator

Pandapower checks whether the proposed recovery plan respects network voltage, line loading and equipment constraints.

Dashboard

Displays the original condition, failure impact, proposed recovery, fuel consumption, emissions and validation result.

5. Important: Keep the India and SimBench data paths separate
You have two different data contexts:

SimBench benchmark

First implementation
Network topology

Electrical parameters

Load profiles

Renewable profiles

Storage profiles

Use this to build and test the first digital twin.

India scenario

Second integration
Indian demand

Indian weather

Diesel references

Battery references

Indian generation reports

Use this for India-oriented forecasts and scenarios.

Do not directly combine Telangana weather, Indian demand and Germany's SimBench network and describe the result as an actual Indian grid. You can use India data as external forecasting inputs or create a separately documented India scenario, but the location, time resolution, units and network assumptions must be aligned.

6. What should we implement first?
My recommended order is:

Order

Work

Expected result

1

Dataset profiler and validation

Know actual data quality, units and time coverage

2

SimBench loader

Load the network into pandapower

3

Baseline power flow

Obtain initial voltage, loading and power-flow results

4

Scenario engine

Simulate solar failure, wind failure and line outage

5

Battery and diesel models

Apply equipment operating constraints

6

Demand and renewable forecasting

Predict future operating conditions

7

MILP optimization

Generate recovery schedules

8

QAOA integration

Experiment with selected discrete decisions

9

Physical feasibility validation

Reject invalid recovery schedules

10

Dashboard and benchmarking

Present results and compare solvers