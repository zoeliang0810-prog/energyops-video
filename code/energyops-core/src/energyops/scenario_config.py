"""Validated, file-backed EnergyOps scenario configuration."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator

from .contracts import BatteryConfig, ObjectiveMode, StrictModel


CapacityMode = Literal["fixed_capacity", "annual_energy_target"]


class LocationConfig(StrictModel):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    timezone: str
    address: str
    coordinate_basis: str


class DatasetPathConfig(StrictModel):
    dataset_id: str
    csv: str
    manifest: str
    quality: str


class PVScenarioConfig(DatasetPathConfig):
    capacity_mode: CapacityMode = "fixed_capacity"
    capacity_kwp: float | None = Field(default=None, gt=0)
    capacity_status: str = "scenario_assumption"
    profile_basis: str
    calibration_json: str | None = None

    @model_validator(mode="after")
    def validate_capacity_mode(self) -> "PVScenarioConfig":
        if self.capacity_mode == "fixed_capacity" and self.capacity_kwp is None:
            raise ValueError("fixed_capacity PV scenarios require capacity_kwp")
        return self


class TariffConfig(StrictModel):
    region: str
    version: str
    verified: bool = False
    buy_price_cny_per_kwh_by_hour: list[float]
    sell_price_cny_per_kwh: float = Field(default=0, ge=0)

    @model_validator(mode="after")
    def validate_hourly_prices(self) -> "TariffConfig":
        if len(self.buy_price_cny_per_kwh_by_hour) != 24:
            raise ValueError("tariff must contain exactly 24 hourly buy prices")
        if any(price < 0 for price in self.buy_price_cny_per_kwh_by_hour):
            raise ValueError("tariff prices must be non-negative")
        return self


class GridConfig(StrictModel):
    import_headroom_kw: float = Field(gt=0)
    export_limit_kw: float = Field(default=0, ge=0)
    allow_grid_charging: bool = True
    allow_grid_export: bool = False


class CarbonFactorConfig(StrictModel):
    path: str
    dataset_id: str
    source_type: str = "external_input"


class BatteryScenarioSpec(StrictModel):
    scenario_id: str
    power_kw: float = Field(gt=0)
    capacity_kwh: float = Field(gt=0)
    fact_type: str = "scenario_assumption"
    verified: bool = False

    @model_validator(mode="after")
    def validate_assumption(self) -> "BatteryScenarioSpec":
        if self.verified:
            raise ValueError("battery sensitivity cases remain unverified assumptions")
        return self


class CampusScenarioConfig(StrictModel):
    scenario_id: str
    scenario_name: str
    site_id: str
    study_day: date
    step_minutes: int = 60
    horizon_steps: int = 24
    objective_mode: ObjectiveMode = ObjectiveMode.COST
    location: LocationConfig
    load: DatasetPathConfig
    pv: PVScenarioConfig
    battery: BatteryConfig
    required_terminal_energy_kwh: float = Field(ge=0)
    grid: GridConfig
    tariff: TariffConfig
    carbon_factors: CarbonFactorConfig | None = None
    assumptions: list[str]
    simulation_only: bool = True
    executable: bool = False
    fact_type: str = "scenario_assumption"
    source: str = "internal_scenario"
    verified: bool = False
    annual_pv_energy_target_kwh: float | None = Field(default=None, gt=0)
    capacity_mode: CapacityMode = "fixed_capacity"
    representative_weather_years: list[int] = Field(default_factory=list)
    battery_scenarios: list[BatteryScenarioSpec] | None = None

    @model_validator(mode="after")
    def validate_policy(self) -> "CampusScenarioConfig":
        if self.step_minutes != 60 or self.horizon_steps != 24:
            raise ValueError("the baseline campus scenario requires 24 hourly points")
        if not self.grid.allow_grid_charging or self.grid.allow_grid_export:
            raise ValueError("policy requires grid charging and forbids export")
        if self.tariff.verified:
            raise ValueError("the current reference tariff must remain unverified")
        if self.required_terminal_energy_kwh > self.battery.max_energy_kwh:
            raise ValueError("terminal energy cannot exceed battery maximum")
        if not self.simulation_only or self.executable:
            raise ValueError("unverified equipment scenarios must be simulation-only")
        if self.capacity_mode != self.pv.capacity_mode:
            raise ValueError("capacity_mode must match pv.capacity_mode")
        if self.capacity_mode == "annual_energy_target":
            if self.annual_pv_energy_target_kwh is None:
                raise ValueError("annual_energy_target requires annual_pv_energy_target_kwh")
            if not self.pv.calibration_json:
                raise ValueError("annual_energy_target requires pv.calibration_json")
            if not self.fact_type or not self.source:
                raise ValueError("annual_energy_target requires fact_type and source")
        if self.fact_type == "scenario_upper_bound":
            if self.verified:
                raise ValueError("upper-bound scenarios remain unverified")
            if not self.simulation_only or self.executable:
                raise ValueError("upper-bound scenarios cannot be executable")
        return self


def load_scenario_config(path: str | Path) -> CampusScenarioConfig:
    config_path = Path(path)
    return CampusScenarioConfig.model_validate_json(
        config_path.read_text(encoding="utf-8")
    )


def write_scenario_snapshot(path: str | Path, config: CampusScenarioConfig) -> None:
    Path(path).write_text(
        json.dumps(config.model_dump(mode="json"), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def load_pv_calibration(path: str | Path) -> dict:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("PV calibration file must be a JSON object")
    return payload


def resolve_derived_pv_capacity(
    config: CampusScenarioConfig,
    *,
    project_root: Path,
) -> tuple[CampusScenarioConfig, dict]:
    """Fill derived kWp from calibration without falling back to the baseline."""
    if config.capacity_mode != "annual_energy_target":
        if config.pv.capacity_kwp is None:
            raise ValueError("fixed_capacity scenario is missing capacity_kwp")
        return config, {}
    if not config.pv.calibration_json:
        raise FileNotFoundError("CALIBRATION_JSON_NOT_CONFIGURED")
    calibration_path = project_root / config.pv.calibration_json
    if not calibration_path.is_file():
        raise FileNotFoundError("PV_UPPER_BOUND_CALIBRATION_MISSING")
    calibration = load_pv_calibration(calibration_path)
    derived = calibration.get("derived_capacity_kwp")
    if not isinstance(derived, (int, float)) or derived <= 0:
        raise ValueError("calibration is missing a positive derived_capacity_kwp")
    target = float(config.annual_pv_energy_target_kwh or 0)
    calibrated_target = float(calibration.get("annual_pv_energy_target_kwh") or 0)
    if target and calibrated_target and abs(target - calibrated_target) > 1.0:
        raise ValueError("calibration target does not match scenario annual_pv_energy_target_kwh")
    resolved_pv = config.pv.model_copy(
        update={
            "capacity_kwp": float(derived),
            "capacity_status": "derived_from_annual_energy_target",
        }
    )
    return config.model_copy(update={"pv": resolved_pv}), calibration
