Below is the column-by-column guide based on your 42 schema groups.
1. Electricity demand datasets
A. corrected_daily_energy_met_MU.csv
Header	Importance	Purpose
Date	Core	Daily time index
State/UT columns	Core	State-wise electricity energy met; demand proxy
AMNSIL	Supporting	Industrial/consumer category reporting
Damodar Valley Corporation	Supporting	Separate utility reporting
Total	Core	All-India aggregate energy met

Use: Daily demand-pattern analysis, state-wise comparisons, long-term demand forecasting and validation.

The state columns include Andhra Pradesh, Telangana, Karnataka, Tamil Nadu, Maharashtra and the other listed states/UTs.

Do not assume energy met is identical to unconstrained electricity demand. It is a proxy.
B. corrected_peak_met_MW.csv
Header	Importance	Purpose
Date	Core	Daily time index
State/UT columns	Core	State-wise peak power met
AMNSIL	Supporting	Separate industrial reporting
Damodar Valley Corporation	Supporting	Separate utility reporting
Total	Core	Aggregate peak power met

Use: Peak-load forecasting, demand-spike scenarios and reserve-capacity analysis.

Important distinction:
- Daily energy in MU = how much electricity was supplied over a day.
- Peak power in MW = the highest power level reached.
These are different targets and should not be merged into one column.
C. NLDC monthly Excel files — Sheet1
Header	Importance	Purpose
Time	Core	Time-series index
TOTAL_THM_ONLY\|P	Supporting	Thermal generation
TOTAL_NLDC_HYD\|P	Supporting	Hydroelectric generation
TOTAL_NLDC_GAS\|P	Supporting	Gas generation
TOTAL_NLDC_NPC\|P	Supporting	Nuclear generation
ALL_INDIA_WIND\|P	Core	Wind generation
ALL_IND_SOLAR\|P	Core	Solar generation
Solar	Supporting	Solar aggregate; check whether it duplicates another field
Solar+Wind / Wind+Solar	Core	Combined renewable generation
Total	Core	Total generation
NLDC_DEMAND\|P	Core	National demand time series
INTRA_SYSTEM_INTERTIA\|P	Supporting	System inertia analysis
ER_Total_Inertia\|P	Supporting	Eastern-region inertia information
SYS_IN\|P	Supporting	System-level operational measurement; inspect definition
SPARE 05	Optional	Unused/reserve field unless actual values reveal meaning

Use: Hourly or sub-hourly national demand and generation analysis, renewable penetration, generation-deficit scenarios and forecasting.

Do not automatically retain both Solar and ALL_IND_SOLAR|P as separate model features. First establish whether they represent different measurements.
D. NLDC Sheet2
Header	Importance	Purpose
Time	Core	Time index
Solar+Wind / Wind+Solar	Core	Combined renewable generation
Every Hourly Timestamps	Optional	Possible timestamp annotation; inspect actual values

Sheet2 is useful as an independent renewable-generation record or cross-check. Do not assume it is a separate independent source of generation.
E. January 2024–June 2025 Report sheet
Header	Importance	Purpose
Timestamp	Core	Time index
Demand (MW)	Core	Demand forecasting
Wind (MW)	Core	Wind generation forecasting
Solar (MW)	Core	Solar generation forecasting
Total Generation (MW)	Core	Supply-demand balance analysis

This is one of your most useful datasets for the first forecasting prototype because demand, wind and solar are presented together.

2. SimBench grid network datasets
These files describe the electrical network itself. Preserve all columns initially. The following classifications tell us which fields the simulator needs most.
A. Coordinates.csv
Header	Importance	Purpose
id	Core	Coordinate identifier
x, y	Supporting	Network visualization and geographic layout
subnet	Core	Subnetwork membership
voltLvl	Core	Voltage-level identification

B. DCLineType.csv
Header	Importance	Purpose
id	Core	Equipment type ID
pDCLine	Core	DC line power parameter
relPLosses	Core	Relative losses
fixPLosses	Core	Fixed losses
pMax	Core	Maximum power
qMinA, qMinB	Conditional	Reactive-power limits at terminals
qMaxA, qMaxB	Conditional	Reactive-power limits at terminals

C. ExternalNet.csv
Header	Importance	Purpose
id	Core	External grid identifier
node	Core	Connected network node
calc_type	Core	Calculation/model type
dspf	Supporting	Power-flow modelling flag
pExtNet, qExtNet	Core	External active/reactive power
pWardShunt, qWardShunt	Conditional	Ward equivalent parameters
rXWard, xXWard	Conditional	Equivalent resistance/reactance
vmXWard	Conditional	Equivalent voltage parameter
subnet, voltLvl	Core	Network grouping and voltage

D. Line.csv
Header	Importance	Purpose
id	Core	Line identifier
nodeA, nodeB	Core	Line endpoints
type	Core	Line electrical type
length	Core	Line length
loadingMax	Core	Maximum permitted loading
subnet, voltLvl	Core	Network grouping

Use: Line outage simulation, network topology and congestion detection.
E. LineType.csv
Header	Importance	Purpose
id	Core	Line type
r, x	Core	Resistance and reactance
b	Core	Line shunt susceptance
iMax	Core	Maximum current
type	Supporting	Equipment classification

F. Load.csv
Header	Importance	Purpose
id	Core	Load identifier
node	Core	Connected node
profile	Core	Profile reference
pLoad, qLoad	Core	Active/reactive load
sR	Supporting	Apparent-power rating/parameter
subnet, voltLvl	Core	Network information

G. LoadProfile.csv
Header	Importance	Purpose
time	Core	Time index
All *_pload columns	Core	Active load profiles
All *_qload columns	Core	Reactive load profiles

The many columns represent different load profiles, not unnecessary duplicates.
H. Measurement.csv
Header	Importance	Purpose
id	Core	Measurement identifier
element1, element2	Core	Related network elements
variable	Core	Measured variable
subnet, voltLvl	Supporting	Measurement context

I. Node.csv
Header	Importance	Purpose
id	Core	Bus/node identifier
type	Core	Node classification
vmSetp, vaSetp	Core	Voltage magnitude and angle setpoints
vmR	Supporting	Voltage reference
vmMin, vmMax	Core	Voltage operating limits
substation	Core	Substation relationship
coordID	Supporting	Coordinate lookup
subnet, voltLvl	Core	Network grouping

J. PowerPlant.csv
Header	Importance	Purpose
id	Core	Plant identifier
node	Core	Connected bus
type	Core	Plant type
profile	Core	Generation profile reference
calc_type, dspf	Supporting	Calculation/model settings
pPP, qPP	Core	Active/reactive generation
sR	Supporting	Apparent-power parameter
pMin, pMax	Core	Active-power limits
qMin, qMax	Core	Reactive-power limits
subnet, voltLvl	Core	Network context

K. PowerPlantProfile.csv
Header	Importance	Purpose
time	Core	Time index
imp0, imp1	Conditional	Profile-related values; inspect mapping
pp_1 through pp_318	Core	Individual plant generation profiles

L. RES.csv
Header	Importance	Purpose
id	Core	Renewable generator ID
node	Core	Connected bus
type	Core	Renewable type
profile	Core	Profile reference
calc_type	Supporting	Calculation type
pRES, qRES	Core	Active/reactive power
sR	Supporting	Apparent-power parameter
subnet, voltLvl	Core	Network information

M. RESProfile.csv
Header	Importance	Purpose
time	Core	Time index
PV1–PV8	Core	Solar generation profiles
WP1–WP11	Core	Wind generation profiles
BM1–BM5	Core	Biomass profiles
Hydro1–Hydro3	Core	Hydropower profiles
Remaining lv_*, mv_*, hv_*	Core	Other distributed/network-level renewable profiles

N. Storage.csv
Header	Importance	Purpose
id	Core	Storage ID
node	Core	Connected bus
type	Core	Storage type
profile	Core	Storage profile reference
pStor, qStor	Core	Active/reactive power
chargeLevel	Core	Initial charge state
sR	Supporting	Apparent-power parameter
eStore	Core	Energy capacity
etaStore	Core	Efficiency
sdStore	Supporting	Self-discharge
pMin, pMax	Core	Charge/discharge power bounds
qMin, qMax	Conditional	Reactive-power bounds
subnet, voltLvl	Core	Network information

O. StorageProfile.csv
Header	Importance	Purpose
time	Core	Time index
Storage_* columns	Core	Individual storage profiles and associated energy values

Do not discard the columns containing 3%_e_MWh; they may encode specific energy-related profiles.
P. StudyCases.csv
Header	Importance	Purpose
Study Case	Core	Scenario identifier
pload, qload	Core	Load scaling
Wind_p, PV_p	Core	Wind/PV scaling
RES_p	Core	Renewable scaling
Slack_vm	Core	Slack-bus voltage parameter

Q. Substation.csv
All three columns are important:
- id: substation ID.
- subnet: network grouping.
- voltLvl: voltage level.
R. Switch.csv
Header	Importance	Purpose
id	Core	Switch ID
nodeA, nodeB	Core	Connected nodes
type	Core	Switch type
cond	Core	Switch condition/status
substation, subnet, voltLvl	Core	Network context

S. Transformer.csv
Header	Importance	Purpose
id	Core	Transformer ID
nodeHV, nodeLV	Core	High/low voltage nodes
type	Core	Transformer specification
tappos	Core	Tap position
autoTap	Supporting	Automatic tap setting
autoTapSide	Supporting	Tap side
loadingMax	Core	Maximum loading
substation, subnet, voltLvl	Core	Network context

T. TransformerType.csv
Header	Importance	Purpose
id	Core	Transformer type ID
sR	Core	Rated apparent power
vmHV, vmLV	Core	High/low voltage ratings
va0	Supporting	Phase-angle parameter
vmImp	Core	Impedance voltage parameter
pCu, pFe	Core	Copper and iron losses
iNoLoad	Supporting	No-load current
tapable	Core	Tap capability
tapside	Core	Tap side
dVm, dVa	Core	Tap voltage/angle increments
tapNeutr, tapMin, tapMax	Core	Tap limits

SimBench conclusion: For the first grid simulator, preserve every original network table and its IDs. We will only exclude fields from a particular calculation if the simulator's data model proves they are not needed.

3. Battery reference datasets
Your 255 battery files are particularly useful for understanding real battery operation.
Header	Importance	Purpose
TIME	Core	Time index
P_PV	Core	Solar power input
LOAD	Core	Electrical load
P_BAT	Core	Battery charging/discharging power
P_GRID	Core	Grid import/export power
P_BAT_kWh	Core	Battery energy measurement
DELTA_ESS	Supporting	Change in energy-storage state
SOC_REAL	Core	Actual state of charge
ESS_MAX	Core	Maximum storage capacity
ESS_INI	Supporting	Initial energy state
Unnamed: 10 / Unnamed: 9	Optional	Inspect whether these contain meaningful values
BDR (Kwh)	Supporting	Battery discharge-rate-related field; confirm its meaning
BDR_Min	Supporting	Minimum discharge-rate bound
BDR_Max	Supporting	Maximum discharge-rate bound
DOD(%)	Core	Depth of discharge

Main purposes:
- Battery SOC prediction.
- Battery charge/discharge behaviour analysis.
- Battery constraints for MILP optimization.
- Battery degradation or operating-limit analysis, if the data supports it.
- Validation of simulated battery behaviour.
Important: Check the units, sign convention and sampling interval before using P_BAT and P_BAT_kWh together.
Special battery header issues
- Four files use Unnamed: 9 instead of Unnamed: 10.
- One file starts with 9 instead of TIME.
Do not delete those files. Correct their headers only after examining their actual rows.

4. Diesel datasets
A. CHETNA_Power_Plants_daily.csv
Header	Importance	Purpose
state	Supporting	Geographic analysis
date	Core	Daily time index
plant_name	Core	Generator identification
unit	Core	Plant/unit identification
type	Core	Fuel/technology classification
fiscal_year	Supporting	Annual grouping
actual_GWh	Core	Actual generation measurement
net_generation	Core	Net generation
outage_flag	Core	Outage information
emissions_tons	Supporting	Emissions analysis
prediction_flag	Core	Identify predicted/imputed values
emissions_tons_lower_95	Optional	Lower uncertainty bound
emissions_tons_upper_95	Optional	Upper uncertainty bound
emissions_tons_knn_q05	Optional	Emissions uncertainty estimate
emissions_tons_knn_q95	Optional	Emissions uncertainty estimate

Use:
- Diesel availability estimation.
- Generator outage scenarios.
- Historical generation analysis.
- Diesel generation and emissions reporting.
- Validation of the diesel component of your resilience optimizer.
Filter actual diesel units using the appropriate type and fuel/technology information. Do not assume every record is diesel.
B. CHETNA_Power_Plants_inventory.csv
Header group	Importance	Purpose
plant_name, unit, possible_names	Core	Plant identification and name reconciliation
state_id, zone_name	Supporting	Location and regional analysis
type, fuel_gem, fuel1, fuel2, technology	Core	Fuel and technology classification
fiscal_year	Core	Reporting period
latitude, longitude	Supporting	Plant mapping
unit_status, start_year, retired_year	Core	Operating availability
installed_capacity_mw	Core	Installed capacity
monitored_capacity_mw	Core	Monitored capacity
net_generation_mu	Core	Annual generation
fuel_1_consumption_if_coal_only_national_coal	Conditional	Coal consumption
fuel_1_consumption_only_for_imported_coal	Conditional	Imported coal consumption
fuel_2_consumption	Conditional	Secondary fuel consumption
gcvkcal_kg_fuel_1_if_coal_only_national_coal	Conditional	Fuel calorific value
gcvkcal_kg_fuel_1_only_for_imported_coal	Conditional	Imported fuel calorific value
gcvkcal_kg_fuel_2	Conditional	Secondary fuel calorific value
co2ton_fuel_1, co2ton_fuel_2	Supporting	Fuel-specific emissions
co2_fuel2_pct	Supporting	Secondary-fuel proportion
total_co2ton	Supporting	Total emissions
emission_factor_ton_mwh	Supporting	Emission intensity
auxilary_cons_pct_cal	Supporting	Auxiliary consumption
is_emission_factor_predicted	Supporting	Emission estimate quality
daily_agg_gross_GWh	Supporting	Daily aggregate generation
lower_95_prediction_emission_factor_ton_mwh	Optional	Uncertainty
upper_95_prediction_emission_factor_ton_mwh	Optional	Uncertainty
emission_factor_ton_mwh_knn_q05	Optional	Lower estimate
emission_factor_ton_mwh_knn_q25	Optional	Lower quartile
emission_factor_ton_mwh_knn_q75	Optional	Upper quartile
emission_factor_ton_mwh_knn_q95	Optional	Upper estimate
emission_factor_ton_mwh_knn_mean	Optional	Estimated mean

Important: Coal-specific fuel columns are not automatically useful for your diesel model. Filter by fuel and technology before using them.

5. Weather datasets
A. telangana.csv
Header	Importance	Purpose
date	Core	Daily time index
10m_u_component_of_wind_min/mean/max	Core	Wind direction/speed component analysis
10m_v_component_of_wind_min/mean/max	Core	Wind direction/speed component analysis
2m_temperature_min/mean/max	Core	Temperature forecasting features
2m_dewpoint_temperature_min/mean/max	Supporting	Humidity and weather analysis
surface_solar_radiation_downwards_min/mean/max	Core	Solar generation estimation
total_cloud_cover_min/mean/max	Core	Solar availability estimation
utci_min/mean/max	Optional	Human thermal comfort; not essential to grid optimization

For wind speed, combine the two horizontal components:
\[
WS=\sqrt{u^2+v^2}
\]

Use compatible units and timestamps.
B. NASA POWER Humidity.csv
Header	Importance	Purpose
YEAR	Core	Year
MO	Core	Month
DY	Core	Day
HR	Core	Hour
QV2M	Core	Specific humidity at 2 metres

C. NASA POWER Solar_radiation.csv
Header	Importance	Purpose
YEAR, MO, DY, HR	Core	Time construction
ALLSKY_SFC_SW_DWN	Core	Solar radiation under all-sky conditions

D. NASA POWER Temperature.csv
Header	Importance	Purpose
YEAR, MO, DY, HR	Core	Time construction
T2M	Core	2-metre temperature

E. NASA POWER wind.csv
Header	Importance	Purpose
YEAR, MO, DY, HR	Core	Time construction
WS10M	Core	Wind speed at 10 metres

Weather purpose: Improve solar/wind generation forecasting, renewable availability estimation and weather-related failure scenarios.

Do not merge all weather files until their location, time zone, temporal resolution and date coverage are verified.

6. Solar PV technical specifications
A. CEC Modules.csv
Header	Importance	Purpose
Name	Core	Module identification
Manufacturer	Supporting	Manufacturer identification
Technology	Supporting	PV technology
Bifacial	Supporting	Bifacial module identification
STC	Supporting	Standard test-condition rating
PTC	Supporting	PVUSA test-condition rating
A_c	Core	Module area
Length, Width	Supporting	Physical dimensions
N_s	Core	Number of cells in series
I_sc_ref	Core	Reference short-circuit current
V_oc_ref	Core	Reference open-circuit voltage
I_mp_ref	Core	Reference maximum-power current
V_mp_ref	Core	Reference maximum-power voltage
alpha_sc	Core	Short-circuit current temperature coefficient
beta_oc	Core	Open-circuit voltage temperature coefficient
T_NOCT	Supporting	Nominal operating cell temperature
a_ref	Core	Diode-model parameter
I_L_ref	Core	Reference light-generated current
I_o_ref	Core	Reference diode saturation current
R_s	Core	Series resistance
R_sh_ref	Core	Shunt resistance
Adjust	Supporting	Model adjustment parameter
gamma_pmp	Core	Maximum-power temperature coefficient
BIPV	Optional	Building-integrated PV indicator
Version, Date	Supporting	Library version and date

Purpose: Estimate solar PV output under different irradiance and temperature conditions.
B. CEC Inverters.csv
Header	Importance	Purpose
Name	Core	Inverter identification
Vac	Core	AC voltage
Pso	Core	Standby/consumption parameter
Paco	Core	Maximum AC output power
Pdco	Core	DC input power parameter
Vdco	Core	DC operating voltage
C0, C1, C2, C3	Core	Inverter efficiency model coefficients
Pnt	Supporting	Night tare power
Vdcmax	Core	Maximum DC voltage
Idcmax	Core	Maximum DC current
Mppt_low, Mppt_high	Core	MPPT voltage limits
CEC_Date, CEC_hybrid	Supporting	Model metadata and hybrid status

Purpose: Convert estimated DC PV output into realistic AC power and enforce inverter constraints.

Preserve the units row and SAM keys row as metadata. They are not ordinary data records.

7. Wind turbine specifications
IEA_Reference_3.4MW_130.csv
Header	Importance	Purpose
Wind Speed [m/s]	Core	Wind-speed input
Power [kW]	Core	Turbine power output
Cp [-]	Supporting	Power coefficient
Thrust [kN]	Supporting	Turbine thrust
Ct [-]	Supporting	Thrust coefficient

Purpose: Convert wind speed into estimated wind power using the turbine power curve.

For the first GridGuard prototype, Wind Speed and Power are the most important columns.

Remember that this is a 3.4 MW reference turbine. Your earlier 85 kW wind capacity is much smaller. We need to scale or select an appropriate turbine model using a documented assumption; do not use the 3.4 MW curve as though it were an 85 kW turbine.

8. Diesel equipment specifications
A. CAT_C7.1_fuel_curve.csv
Header	Importance	Purpose
generator_model	Core	Generator identification
rated_power_kW	Core	Generator capacity
load_percent	Core	Generator loading level
fuel_L_per_hour	Core	Fuel consumption rate

Purpose: Estimate diesel consumption and fuel cost for each operating point in the optimization model.
B. LEHE1245-05.pdf — CAT 3512B
Keep the following technical information:
- Engine model and specifications.
- Standby and prime power ratings.
- Fuel consumption at 25%, 50%, 75% and 100% load.
- Cooling and exhaust requirements.
- Emissions information.
- Generator dimensions and weight, if needed for equipment documentation.
C. LEHE1585-03.pdf — CAT C7.1
Keep:
- Generator model and rated output.
- Fuel consumption at different loading levels.
- Electrical ratings.
- Cooling and exhaust specifications.
- Emissions information.
For the first optimization prototype, the most important information from both PDFs is the rated capacity and fuel consumption at different load percentages.

Other mechanical specifications are mainly equipment-reference information.

9. Regional generation XLS
Your regional-generation.xls has a merged header and fields including:
- Power station.
- Monitored capacity (MW).
- Today's program and actual generation (MU).
- Financial-year-to-date program and actual generation (MU).
- Coal stock in days.
- Capacity under outage (MW).
- Outage date.
- Expected date/synchronization date.
- Remarks.
Field	Importance	Purpose
Power station	Supporting	Plant identification
Monitored capacity	Core	Available capacity context
Today's program	Supporting	Planned generation
Today's actual	Supporting	Actual generation
FY-to-date program/actual	Supporting	Performance comparison
Coal stock	Optional	Thermal fuel availability
Capacity under outage	Core	Available generation estimation
Outage date	Core	Outage timing
Expected/synchronization date	Supporting	Restoration estimate
Remarks	Optional	Operational notes

This is mainly useful for generation availability and outage analysis. It is not an hourly demand dataset or a diesel fuel curve.

10. Which columns can we actually remove?
Here is the practical policy for your preprocessing code.
Safe candidates to exclude from model features
After validation

- Completely empty Unnamed columns.
- Completely empty rows.
- Duplicate columns containing exactly the same measurements.
- Irrelevant metadata such as physical dimensions when the model does not use them.
- Unused emissions uncertainty fields in the first forecasting model.
  
  Never delete from raw datasets
  Preserve
- IDs and network references.
- Timestamps.
- Capacity and operating limits.
- Electrical resistance/reactance.
- Battery SOC and energy measurements.
- Original source columns.
- Units and source metadata.

Also, do not delete prediction_flag from the diesel dataset. It tells us whether a recorded value may have been predicted or imputed, which is important when preparing training data.
11. Which datasets feed which GridGuard modules?
This is the most important relationship for your project.
GridGuard data-to-module mapping
Demand forecasting
- Daily state-wise energy and peak demand
- NLDC demand
- Weather

Solar forecasting
- NLDC solar generation
- Solar radiation
- Temperature and cloud cover
- CEC PV module and inverter specifications

Wind forecasting
- NLDC wind generation
- NASA wind speed
- Telangana wind components
- IEA turbine power curve

Battery optimization
- Battery reference CSVs
- SimBench Storage and StorageProfile
- Battery capacity, SOC, efficiency and power limits

Diesel optimization
- CHETNA daily generation and outage data
- CHETNA plant inventory
- CAT fuel curves
- Generator capacity and operating assumptions

Grid digital twin
- All SimBench network tables
- Load, RES, plant and storage profiles
- IEEE 33-bus network generated locally

Resilience optimization and validation
- Forecasted demand and renewable generation
- Battery and diesel constraints
- Grid topology and power-flow limits
- Scenario failures and equipment outages


12. My recommended priority for preprocessing
Do not clean all 320 files in random order. Follow this priority:
Priority	Dataset family	Why
1	SimBench	Build the first functioning digital twin
2	NLDC demand/generation	Forecasting and renewable supply
3	Battery	Energy storage constraints
4	Weather	Improve solar/wind forecasting
5	Diesel	Backup generation and fuel optimization
6	Solar/wind specifications	Physics-based renewable modelling
7	Regional generation	Supporting operational analysis
8	PDFs/equipment references	Extract and document technical parameters

My final recommendation: Keep two separate versions of each dataset:
1. processed: cleaned and standardized, retaining useful source columns.
2. model_ready: only the features required by a particular ML model or optimization component.
That way, you will not lose important information just because a particular model does not need it.

