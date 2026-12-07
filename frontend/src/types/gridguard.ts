/** Shared TypeScript contracts matching GridGuardAI FastAPI responses cleanly. */

export type RoleName = 'administrator' | 'operator' | 'analyst' | 'viewer';

export type NavTabId =
  | 'overview'
  | 'forecasting'
  | 'digital_twin'
  | 'scenarios'
  | 'milp'
  | 'quantum'
  | 'comparison'
  | 'resilience'
  | 'history'
  | 'monitoring'
  | 'settings';

export interface AuthUser {
  user_id: string;
  username: string;
  display_name: string;
  role: RoleName;
  permissions: string[];
}

export interface MLModelInfo {
  task_id: string;
  task_type: string;
  model_name: string;
  model_version: string;
  dataset_version: string;
  target_column: string;
  units: string;
  readiness_status: string;
  interval_method?: string;
  val_metrics?: Record<string, number>;
  test_metrics?: Record<string, number>;
  uncertainty_coverage?: Record<string, number>;
  split_periods?: Record<string, unknown>;
  artifact_sha256: string;
}

export interface ForecastPoint {
  timestamp: string;
  actual: number | null;
  prediction: number;
  p10?: number | null;
  p50?: number | null;
  p90?: number | null;
  residual?: number | null;
  solar_component_mw?: number | null;
  wind_component_mw?: number | null;
}

export interface ForecastResponse {
  task_id: string;
  model_name: string;
  model_version: string;
  dataset_version: string;
  units: string;
  data_origin: string;
  slice_metrics: { n_points: number; slice_mae: number | null; slice_rmse: number | null };
  test_metrics?: Record<string, number>;
  val_metrics?: Record<string, number>;
  uncertainty_coverage?: Record<string, number>;
  warnings: string[];
  series: ForecastPoint[];
}

export interface DTNetworkResponse {
  network_summary: {
    subnet: string;
    asset_mode: string;
    slack_bus_id: string;
    bus_count: number;
    line_count: number;
    transformer_count: number;
    load_count: number;
    res_count: number;
    storage_count: number;
    diesel_count: number;
    total_nominal_load_kw: number;
    total_installed_solar_kw: number;
    total_installed_wind_kw: number;
    total_storage_nominal_kwh: number;
    total_storage_effective_kwh: number;
    total_storage_power_kw: number;
    total_diesel_kw: number;
    grid_import_limit_kw: number;
    grid_export_limit_kw: number;
    metadata: Record<string, unknown>;
  };
  topology: {
    total_buses: number;
    connected_buses: number;
    is_fully_connected: boolean;
    is_radial: boolean;
    active_lines: number;
  };
  buses: Array<{
    bus_id: string;
    voltage_kv: number;
    is_slack: boolean;
    vm_min_pu: number;
    vm_max_pu: number;
    x_coord: number | null;
    y_coord: number | null;
  }>;
  lines: Array<{
    line_id: string;
    from_bus: string;
    to_bus: string;
    line_type: string;
    length_km: number;
    i_max_ka: number;
    loading_max_pct: number;
    in_service: boolean;
  }>;
  transformers: Array<{
    trafo_id: string;
    hv_bus: string;
    lv_bus: string;
    s_mva: number;
    vm_hv_kv: number;
    vm_lv_kv: number;
    loading_max_pct: number;
    in_service: boolean;
  }>;
  loads: Array<{ load_id: string; bus_id: string; p_nominal_kw: number; q_nominal_kvar: number }>;
  res_units: Array<{ res_id: string; bus_id: string; res_type: string; p_rated_kw: number }>;
  storage_units: Array<{
    storage_id: string;
    bus_id: string;
    energy_capacity_kwh: number;
    effective_energy_kwh: number;
    max_discharge_kw: number;
    soh_health_factor: number;
  }>;
  diesel_units: Array<{ unit_id: string; bus_id: string; rated_kw: number; min_load_kw: number }>;
  decision_support_notice: string;
}

export interface ScenarioItem {
  scenario_id: string;
  scenario_type: string;
  network_name: string;
  parameters: {
    scenario_id: string;
    scenario_type: string;
    description: string;
    subnet: string;
    demand_multiplier: number;
    solar_multiplier: number;
    wind_multiplier: number;
    battery_available: boolean;
    diesel_cap_ratio: number;
    grid_available: boolean;
    outage_lines: string[];
    disturbance_start_hour: number;
    disturbance_end_hour: number;
    critical_load_share: number;
  };
}

export interface JobStatusRecord {
  job_id: string;
  job_type: string;
  scenario_id: string;
  status: 'queued' | 'running' | 'completed' | 'failed';
  created_by: string;
  result_id: string | null;
  error_message: string | null;
  runtime_seconds: number | null;
  created_at: string;
  completed_at: string | null;
}
