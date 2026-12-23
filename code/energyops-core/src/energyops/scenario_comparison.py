"""Deterministic comparison of assumed battery sizes supplied by a scenario."""

from __future__ import annotations

from .contracts import (
    BatteryScenarioComparison,
    BatteryScenarioResult,
    DispatchInputSeries,
    DispatchRequest,
)
from .optimization.cvxpy_pv_storage import CvxpyPVStorageOptimizer
from .scenario_config import BatteryScenarioSpec
from .verifier import verify_dispatch


DEFAULT_BATTERY_SCENARIOS = (
    BatteryScenarioSpec(scenario_id="small", power_kw=75.0, capacity_kwh=200.0),
    BatteryScenarioSpec(scenario_id="medium", power_kw=150.0, capacity_kwh=400.0),
    BatteryScenarioSpec(scenario_id="large", power_kw=300.0, capacity_kwh=800.0),
)

BATTERY_SCENARIOS = {
    item.scenario_id: (item.power_kw, item.capacity_kwh)
    for item in DEFAULT_BATTERY_SCENARIOS
}


def compare_battery_scenarios(
    inputs: DispatchInputSeries,
    base_request: DispatchRequest,
    *,
    solver_name: str | None = None,
    scenarios: list[BatteryScenarioSpec] | tuple[BatteryScenarioSpec, ...] | None = None,
) -> BatteryScenarioComparison:
    specs = tuple(scenarios) if scenarios else DEFAULT_BATTERY_SCENARIOS
    results: list[BatteryScenarioResult] = []
    for spec in specs:
        power_kw = spec.power_kw
        capacity_kwh = spec.capacity_kwh
        battery = base_request.battery.model_copy(
            update={
                "asset_id": f"scenario_{spec.scenario_id}_{power_kw:g}kw_{capacity_kwh:g}kwh",
                "capacity_kwh": capacity_kwh,
                "initial_energy_kwh": capacity_kwh * 0.5,
                "min_energy_kwh": capacity_kwh * 0.1,
                "max_energy_kwh": capacity_kwh * 0.9,
                "max_charge_kw": power_kw,
                "max_discharge_kw": power_kw,
            }
        )
        request = base_request.model_copy(
            update={
                "request_id": f"{base_request.request_id}_{spec.scenario_id}",
                "battery": battery,
                "required_terminal_energy_kwh": capacity_kwh * 0.5,
            }
        )
        dispatch = CvxpyPVStorageOptimizer(
            inputs, solver_name=solver_name
        ).solve(request)
        verification = verify_dispatch(request, dispatch)
        metrics = verification.recomputed_metrics
        results.append(
            BatteryScenarioResult(
                scenario_id=spec.scenario_id,
                power_kw=power_kw,
                capacity_kwh=capacity_kwh,
                solver_status=dispatch.status.value,
                verification_passed=verification.passed,
                peak_import_kw=metrics.peak_import_kw if metrics else None,
                peak_reduction_kw=metrics.peak_reduction_kw if metrics else None,
                pv_self_consumption_ratio=(
                    metrics.pv_self_consumption_ratio if metrics else None
                ),
                battery_throughput_kwh=(
                    metrics.battery_charge_energy_kwh
                    + metrics.battery_discharge_energy_kwh
                    if metrics
                    else None
                ),
                pv_curtailed_energy_kwh=(metrics.pv_curtailed_energy_kwh if metrics else None),
                pv_curtailment_ratio=(
                    metrics.pv_curtailed_energy_kwh / metrics.pv_energy_kwh
                    if metrics and metrics.pv_energy_kwh > 0
                    else None
                ),
                battery_charge_energy_kwh=(
                    metrics.battery_charge_energy_kwh if metrics else None
                ),
                battery_discharge_energy_kwh=(
                    metrics.battery_discharge_energy_kwh if metrics else None
                ),
                fact_type=spec.fact_type,
                verified=spec.verified,
                evidence_id=verification.evidence_id,
            )
        )
    return BatteryScenarioComparison(
        dataset_version=inputs.dataset_version,
        scenarios=results,
        simulation_only=True,
        executable=False,
    )
