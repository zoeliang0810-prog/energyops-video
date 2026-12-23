from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError

from energyops.contracts import (
    CarbonFactorSeries,
    DispatchInputSeries,
    DispatchSeriesPoint,
    ForecastPoint,
    ForecastSeries,
    ProviderCarbonFactorPoint,
)
from energyops.data_adapters import (
    attach_carbon_factors,
    validate_carbon_factors,
    validate_forecast,
)
from energyops.evidence import calibration_evidence_claims
from energyops.scenario_config import (
    load_scenario_config,
    resolve_derived_pv_capacity,
)
from energyops.weather_pv import capacity_from_specific_yields, pv_power_per_kwp


PROJECT_ROOT = Path(__file__).resolve().parents[1]
TZ = ZoneInfo("Asia/Shanghai")
START = datetime(2026, 9, 18, tzinfo=TZ)


def _forecast(points: int = 24) -> ForecastSeries:
    return ForecastSeries(
        generated_at=START - timedelta(hours=6),
        model_version="forecast-v1",
        source="test-provider",
        step_minutes=60,
        points=[
            ForecastPoint(
                timestamp=START + timedelta(hours=index),
                load_kw=100,
                pv_kw=max(0, 40 - abs(index - 12) * 8),
                load_confidence=0.9,
                pv_confidence=0.8,
            )
            for index in range(points)
        ],
    )


def _carbon(points: int = 24) -> CarbonFactorSeries:
    return CarbonFactorSeries(
        unit="kgCO2e/kWh",
        source="test-provider",
        generated_at=START - timedelta(hours=6),
        version="carbon-v1",
        step_minutes=60,
        points=[
            ProviderCarbonFactorPoint(
                timestamp=START + timedelta(hours=index),
                carbon_factor=0.3 if 10 <= index <= 14 else 0.7,
            )
            for index in range(points)
        ],
    )


def test_external_forecast_and_carbon_quality_gates_are_strict():
    assert validate_forecast(
        _forecast(), start=START, steps=24, step_minutes=60
    ).status.value == "pass"
    incomplete = validate_forecast(
        _forecast(23), start=START, steps=24, step_minutes=60
    )
    assert incomplete.status.value == "fail"
    assert any("INCOMPLETE_HORIZON" in item for item in incomplete.errors)

    with pytest.raises(ValidationError):
        CarbonFactorSeries(
            unit="gCO2/kWh",
            source="bad-provider",
            generated_at=START,
            version="bad-v1",
            step_minutes=60,
            points=[],
        )
    carbon_report = validate_carbon_factors(
        _carbon(23), start=START, steps=24, step_minutes=60
    )
    assert carbon_report.status.value == "fail"


def test_carbon_join_never_interpolates_missing_timestamps():
    inputs = DispatchInputSeries(
        dataset_version="fixture-v1",
        points=[
            DispatchSeriesPoint(
                timestamp=START + timedelta(hours=index),
                pv_power_kw=0,
                load_power_kw=100,
                buy_price_cny_per_kwh=0.5,
                sell_price_cny_per_kwh=0,
            )
            for index in range(24)
        ],
    )
    with pytest.raises(ValueError, match="CARBON_FACTOR_TIMESTAMPS_MISSING"):
        attach_carbon_factors(inputs, _carbon(23))
    attached = attach_carbon_factors(inputs, _carbon())
    assert attached.carbon_factor_version == "carbon-v1"
    assert attached.points[0].carbon_factor_kgco2e_per_kwh == pytest.approx(0.7)


def test_weather_pv_calibration_is_derived_not_hardcoded():
    result = capacity_from_specific_yields(
        70_000_000, [1000.0, 1100.0, 1200.0, 1300.0, 1400.0]
    )
    assert result["derived_capacity_kwp"] == pytest.approx(70_000_000 / 1200.0)
    assert result["calibration_error_ratio"] < 0.001
    power, cell_temperature = pv_power_per_kwp(800, 25)
    assert 0 < power <= 1
    assert cell_temperature > 25


def test_sanitized_upper_bound_config_resolves_calibration():
    config = load_scenario_config(
        PROJECT_ROOT / "config/scenarios/hkust_gz_pv_upper_bound.json"
    )
    assert config.capacity_mode == "annual_energy_target"
    assert config.fact_type == "scenario_upper_bound"
    assert config.load.dataset_id == "public_synthetic_campus_load_v1"
    assert config.simulation_only
    assert not config.executable
    resolved, calibration = resolve_derived_pv_capacity(
        config, project_root=PROJECT_ROOT
    )
    assert resolved.pv.capacity_kwp == pytest.approx(
        calibration["derived_capacity_kwp"]
    )
    claims = calibration_evidence_claims(calibration)
    assert {claim.claim_id for claim in claims} >= {
        "annual_pv_energy_target_kwh",
        "derived_capacity_kwp",
        "verified",
    }
