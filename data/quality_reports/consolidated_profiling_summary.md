# GridGuard Consolidated Data Profiling Report

- **Generated At**: `2026-11-27T11:17:20Z`
- **Bronze Tables Profiled**: `348`
- **Total Rows Profiled**: `12,496,702`
- **Exact Duplicate Rows Found**: `133`
- **Total Missing/Null Cells**: `6,471,183`
- **Schema Changes Detected**: `0`

## Domain Insights
```json
{
  "battery": {
    "files_count": 255,
    "total_observations": 367200,
    "soc_real_min": 0.0,
    "soc_real_max": 100.0,
    "invalid_soc_rows": 0,
    "header_anomaly_files": [
      {
        "file": "data/raw/india/battery_reference/02.February/20190217.csv",
        "columns": [
          "TIME",
          "P_PV",
          "LOAD",
          "P_BAT",
          "P_GRID",
          "P_BAT_kWh",
          "DELTA_ESS",
          "SOC_REAL",
          "ESS_MAX",
          "ESS_INI",
          "Unnamed: 9",
          "BDR (Kwh)",
          "BDR_Min",
          "BDR_Max",
          "DOD(%)"
        ]
      },
      {
        "file": "data/raw/india/battery_reference/02.February/20190219.csv",
        "columns": [
          "TIME",
          "P_PV",
          "LOAD",
          "P_BAT",
          "P_GRID",
          "P_BAT_kWh",
          "DELTA_ESS",
          "SOC_REAL",
          "ESS_MAX",
          "ESS_INI",
          "Unnamed: 9",
          "BDR (Kwh)",
          "BDR_Min",
          "BDR_Max",
          "DOD(%)"
        ]
      },
      {
        "file": "data/raw/india/battery_reference/03.March/20190310.csv",
        "columns": [
          "TIME",
          "P_PV",
          "LOAD",
          "P_BAT",
          "P_GRID",
          "P_BAT_kWh",
          "DELTA_ESS",
          "SOC_REAL",
          "ESS_MAX",
          "ESS_INI",
          "Unnamed: 9",
          "BDR (Kwh)",
          "BDR_Min",
          "BDR_Max",
          "DOD(%)"
        ]
      },
      {
        "file": "data/raw/india/battery_reference/03.March/20190313.csv",
        "columns": [
          "9",
          "P_PV",
          "LOAD",
          "P_BAT",
          "P_GRID",
          "P_BAT_kWh",
          "DELTA_ESS",
          "SOC_REAL",
          "ESS_MAX",
          "ESS_INI",
          "Unnamed: 10",
          "BDR (Kwh)",
          "BDR_Min",
          "BDR_Max",
          "DOD(%)"
        ]
      },
      {
        "file": "data/raw/india/battery_reference/04.April/20190409.csv",
        "columns": [
          "TIME",
          "P_PV",
          "LOAD",
          "P_BAT",
          "P_GRID",
          "P_BAT_kWh",
          "DELTA_ESS",
          "SOC_REAL",
          "ESS_MAX",
          "ESS_INI",
          "Unnamed: 9",
          "BDR (Kwh)",
          "BDR_Min",
          "BDR_Max",
          "DOD(%)"
        ]
      }
    ]
  },
  "diesel": {
    "date_range": [
      "2018-04-01",
      "2025-10-04"
    ],
    "by_plant_type": [
      {
        "type": "THERMAL",
        "rows": 2335112,
        "distinct_plants": 222,
        "outage_flagged_rows": 1158548,
        "mean_actual_gwh": 7.3981
      },
      {
        "type": "HYDRO",
        "rows": 617756,
        "distinct_plants": 218,
        "outage_flagged_rows": 570258,
        "mean_actual_gwh": 2.0972
      },
      {
        "type": "THER (GT)",
        "rows": 189173,
        "distinct_plants": 68,
        "outage_flagged_rows": 188873,
        "mean_actual_gwh": 1.5541
      },
      {
        "type": "NUCLEAR",
        "rows": 87672,
        "distinct_plants": 9,
        "outage_flagged_rows": 42842,
        "mean_actual_gwh": 8.092
      },
      {
        "type": "THER (DG)",
        "rows": 24729,
        "distinct_plants": 11,
        "outage_flagged_rows": 24729,
        "mean_actual_gwh": 0.0704
      },
      {
        "type": "THERMAL ",
        "rows": 2013,
        "distinct_plants": 1,
        "outage_flagged_rows": 2013,
        "mean_actual_gwh": 1.1858
      }
    ],
    "prediction_flag_counts": {
      "<empty>": 1841826,
      "S": 697052,
      "SC": 399080,
      "C": 230100,
      "PC": 35779,
      "PS": 33847,
      "PSC": 9532,
      "P": 9239
    }
  },
  "simbench": {
    "table_row_counts": {
      "Coordinates": 37800,
      "DCLineType": 2,
      "ExternalNet": 444,
      "Line": 34772,
      "LineType": 33,
      "Load": 45041,
      "LoadProfile": 35136,
      "Measurement": 13878,
      "Node": 105814,
      "PowerPlant": 345,
      "PowerPlantProfile": 35136,
      "RES": 8497,
      "RESProfile": 35136,
      "Storage": 6533,
      "StorageProfile": 35136,
      "StudyCases": 6,
      "Substation": 41,
      "Switch": 73589,
      "Transformer": 686,
      "TransformerType": 14
    },
    "referential_integrity_checks": [
      {
        "source": "Load.node",
        "target": "Node.id",
        "unmatched_count": 0
      },
      {
        "source": "RES.node",
        "target": "Node.id",
        "unmatched_count": 0
      },
      {
        "source": "Storage.node",
        "target": "Node.id",
        "unmatched_count": 0
      },
      {
        "source": "PowerPlant.node",
        "target": "Node.id",
        "unmatched_count": 0
      },
      {
        "source": "ExternalNet.node",
        "target": "Node.id",
        "unmatched_count": 0
      },
      {
        "source": "Line.nodeA",
        "target": "Node.id",
        "unmatched_count": 0
      },
      {
        "source": "Line.nodeB",
        "target": "Node.id",
        "unmatched_count": 0
      },
      {
        "source": "Switch.nodeA",
        "target": "Node.id",
        "unmatched_count": 0
      },
      {
        "source": "Switch.nodeB",
        "target": "Node.id",
        "unmatched_count": 0
      },
      {
        "source": "Transformer.nodeHV",
        "target": "Node.id",
        "unmatched_count": 0
      },
      {
        "source": "Transformer.nodeLV",
        "target": "Node.id",
        "unmatched_count": 0
      },
      {
        "source": "Line.type",
        "target": "LineType.id",
        "unmatched_count": 6
      },
      {
        "source": "Transformer.type",
        "target": "TransformerType.id",
        "unmatched_count": 0
      }
    ],
    "total_unmatched_references": 6
  },
  "weather": [
    {
      "file": "Humidity.csv",
      "parameter": "QV2M",
      "valid_rows": 51696,
      "sentinel_minus999_rows": 0,
      "min": -999.0,
      "max": 21.43
    },
    {
      "file": "Solar_radiation.csv",
      "parameter": "ALLSKY_SFC_SW_DWN",
      "valid_rows": 51696,
      "sentinel_minus999_rows": 0,
      "min": -999.0,
      "max": 1054.72
    },
    {
      "file": "telangana.csv",
      "rows": 16554,
      "date_range": [
        "1979-01-01",
        "2024-04-27"
      ]
    },
    {
      "file": "Temperature.csv",
      "parameter": "T2M",
      "valid_rows": 51696,
      "sentinel_minus999_rows": 0,
      "min": -999.0,
      "max": 44.71
    },
    {
      "file": "wind.csv",
      "parameter": "WS10M",
      "valid_rows": 51696,
      "sentinel_minus999_rows": 0,
      "min": -999.0,
      "max": 14.97
    }
  ],
  "demand": {
    "daily_state_files": [
      {
        "file": "corrected_daily_energy_met_MU.csv",
        "rows": 3955,
        "date_range": [
          "2013-01-01",
          "2024-04-28"
        ],
        "max_india_total": 5224.3
      },
      {
        "file": "corrected_peak_met_MW.csv",
        "rows": 3955,
        "date_range": [
          "2013-01-01",
          "2024-04-28"
        ],
        "max_india_total": 249623.0
      }
    ],
    "nldc_excel_sheets_count": 57
  }
}
```