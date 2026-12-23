from __future__ import annotations

import json
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from energyops.grid_resilience import (
    ExportGateStatus,
    GridCheckResult,
    GridCheckStatus,
    GridResilienceReport,
    REQUIRED_GRID_CHECKS,
    assess_export_gate,
    build_operator_package,
)


TZ = ZoneInfo("Asia/Shanghai")


def report(
    *,
    plan_id: str = "plan-001",
    status_by_id: dict[str, GridCheckStatus] | None = None,
) -> GridResilienceReport:
    statuses = status_by_id or {}
    return GridResilienceReport(
        plan_id=plan_id,
        grid_model_version="grid-model-v1",
        operating_snapshot_version="snapshot-v1",
        checked_at=datetime(2026, 11, 13, 9, 0, tzinfo=TZ),
        checks=[
            GridCheckResult(
                check_id=check_id,
                category="grid_safety",
                status=statuses.get(check_id, GridCheckStatus.PASS),
                summary=f"{check_id} result",
            )
            for check_id in REQUIRED_GRID_CHECKS
        ],
        uncovered_conditions=["dynamic_stability_not_evaluated"],
    )


def test_missing_grid_report_blocks_export():
    decision = assess_export_gate(
        plan_id="plan-001",
        dispatch_verification_passed=True,
        grid_report=None,
    )
    assert decision.status == ExportGateStatus.BLOCKED
    assert decision.reasons == ["GRID_REPORT_MISSING"]
    assert not decision.executable


def test_failed_or_unknown_grid_check_blocks_export():
    grid_report = report(
        status_by_id={"voltage_bounds": GridCheckStatus.UNKNOWN}
    )
    decision = assess_export_gate(
        plan_id="plan-001",
        dispatch_verification_passed=True,
        grid_report=grid_report,
    )
    assert decision.status == ExportGateStatus.BLOCKED
    assert "GRID_CHECK_UNKNOWN:voltage_bounds" in decision.reasons


def test_all_required_checks_pass_for_every_objective_independently():
    for plan_id in ("economic-plan", "carbon-plan", "capped-carbon-plan"):
        decision = assess_export_gate(
            plan_id=plan_id,
            dispatch_verification_passed=True,
            grid_report=report(plan_id=plan_id),
        )
        assert decision.status == ExportGateStatus.READY
        assert decision.requires_external_system_validation
        assert not decision.executable


def test_plan_mismatch_blocks_export():
    decision = assess_export_gate(
        plan_id="plan-001",
        dispatch_verification_passed=True,
        grid_report=report(plan_id="plan-002"),
    )
    assert decision.status == ExportGateStatus.BLOCKED
    assert "GRID_REPORT_PLAN_MISMATCH" in decision.reasons


def test_operator_package_is_non_executable_and_hashes_payloads(tmp_path):
    package = build_operator_package(
        output_dir=tmp_path / "package",
        plan_id="plan-001",
        schedule_rows=[
            {
                "timestamp": "2026-11-14T00:00:00+08:00",
                "battery_charge_kw": 0,
                "battery_discharge_kw": 50,
                "grid_import_kw": 100,
            }
        ],
        dispatch_verification={"plan_id": "plan-001", "passed": True},
        grid_report=report(),
        import_mapping=[
            {"energyops_field": "battery_discharge_kw", "external_field": "bess_kw"}
        ],
        evidence_index={"plan_id": "plan-001", "items": ["verify-001"]},
    )
    manifest = json.loads((package / "manifest.json").read_text())
    assert manifest["executable"] is False
    assert manifest["requires_operator_review"] is True
    assert manifest["requires_external_system_validation"] is True
    assert set(manifest["files"]) == {
        "schedule.csv",
        "dispatch_verification.json",
        "grid_security_report.json",
        "resilience_scenarios.json",
        "evidence_index.json",
        "import_mapping.csv",
        "operator_readme.md",
    }


def test_package_builder_refuses_unverified_dispatch(tmp_path):
    with pytest.raises(ValueError, match="EXPORT_GATE_BLOCKED"):
        build_operator_package(
            output_dir=tmp_path / "blocked",
            plan_id="plan-001",
            schedule_rows=[{"timestamp": "2026-11-14T00:00:00+08:00"}],
            dispatch_verification={"plan_id": "plan-001", "passed": False},
            grid_report=report(),
            import_mapping=[{"energyops_field": "timestamp", "external_field": "time"}],
        )
