"""Grid-resilience export gate and operator package contracts.

This module does not run power flow or dynamic-stability calculations. A
specialist grid-analysis module must supply the check report. EnergyOps uses
that report to decide whether an operator-review package may be exported.
"""

from __future__ import annotations

import csv
import hashlib
import json
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import Any

from pydantic import Field, model_validator

from .contracts import StrictModel


REQUIRED_GRID_CHECKS = (
    "voltage_bounds",
    "thermal_limits",
    "interconnection_limits",
    "configured_resilience_scenarios",
)


class GridCheckStatus(StrEnum):
    PASS = "pass"
    FAIL = "fail"
    UNKNOWN = "unknown"
    NOT_EVALUATED = "not_evaluated"


class ExportGateStatus(StrEnum):
    BLOCKED = "blocked"
    READY = "export_ready_for_operator_review"


class GridCheckResult(StrictModel):
    check_id: str = Field(min_length=1)
    category: str = Field(min_length=1)
    status: GridCheckStatus
    summary: str = Field(min_length=1)
    violations: list[str] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)


class GridResilienceReport(StrictModel):
    plan_id: str = Field(min_length=1)
    grid_model_version: str = Field(min_length=1)
    operating_snapshot_version: str = Field(min_length=1)
    checked_at: datetime
    checks: list[GridCheckResult]
    assumptions: list[str] = Field(default_factory=list)
    uncovered_conditions: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_report(self) -> "GridResilienceReport":
        if self.checked_at.tzinfo is None:
            raise ValueError("checked_at must include timezone information")
        check_ids = [item.check_id for item in self.checks]
        if len(check_ids) != len(set(check_ids)):
            raise ValueError("grid check IDs must be unique")
        return self


class ExportGateDecision(StrictModel):
    plan_id: str
    status: ExportGateStatus
    reasons: list[str] = Field(default_factory=list)
    grid_model_version: str | None = None
    operating_snapshot_version: str | None = None
    simulation_only: bool = True
    executable: bool = False
    requires_external_system_validation: bool = True


def assess_export_gate(
    *,
    plan_id: str,
    dispatch_verification_passed: bool,
    grid_report: GridResilienceReport | None,
) -> ExportGateDecision:
    """Allow export only when dispatch and every required grid check pass."""
    reasons: list[str] = []
    if not dispatch_verification_passed:
        reasons.append("DISPATCH_VERIFICATION_NOT_PASSED")
    if grid_report is None:
        reasons.append("GRID_REPORT_MISSING")
        return ExportGateDecision(
            plan_id=plan_id,
            status=ExportGateStatus.BLOCKED,
            reasons=reasons,
        )
    if grid_report.plan_id != plan_id:
        reasons.append("GRID_REPORT_PLAN_MISMATCH")

    checks = {item.check_id: item for item in grid_report.checks}
    for check_id in REQUIRED_GRID_CHECKS:
        result = checks.get(check_id)
        if result is None:
            reasons.append(f"GRID_CHECK_MISSING:{check_id}")
        elif result.status != GridCheckStatus.PASS:
            reasons.append(f"GRID_CHECK_{result.status.value.upper()}:{check_id}")

    return ExportGateDecision(
        plan_id=plan_id,
        status=(ExportGateStatus.BLOCKED if reasons else ExportGateStatus.READY),
        reasons=reasons,
        grid_model_version=grid_report.grid_model_version,
        operating_snapshot_version=grid_report.operating_snapshot_version,
    )


def _write_json(path: Path, payload: Any) -> None:
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True),
        encoding="utf-8",
    )


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build_operator_package(
    *,
    output_dir: str | Path,
    plan_id: str,
    schedule_rows: list[dict[str, Any]],
    dispatch_verification: dict[str, Any],
    grid_report: GridResilienceReport,
    import_mapping: list[dict[str, str]],
    evidence_index: dict[str, Any] | None = None,
) -> Path:
    """Build a non-executable package for operator review and external import."""
    decision = assess_export_gate(
        plan_id=plan_id,
        dispatch_verification_passed=bool(dispatch_verification.get("passed")),
        grid_report=grid_report,
    )
    if decision.status != ExportGateStatus.READY:
        raise ValueError("EXPORT_GATE_BLOCKED:" + ",".join(decision.reasons))
    if not schedule_rows:
        raise ValueError("SCHEDULE_ROWS_REQUIRED")
    if not import_mapping:
        raise ValueError("IMPORT_MAPPING_REQUIRED")

    package_dir = Path(output_dir)
    package_dir.mkdir(parents=True, exist_ok=False)

    schedule_path = package_dir / "schedule.csv"
    schedule_fields = list(schedule_rows[0])
    with schedule_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=schedule_fields)
        writer.writeheader()
        writer.writerows(schedule_rows)

    verification_path = package_dir / "dispatch_verification.json"
    grid_report_path = package_dir / "grid_security_report.json"
    resilience_path = package_dir / "resilience_scenarios.json"
    evidence_path = package_dir / "evidence_index.json"
    mapping_path = package_dir / "import_mapping.csv"

    _write_json(verification_path, dispatch_verification)
    _write_json(grid_report_path, grid_report.model_dump(mode="json"))
    _write_json(
        resilience_path,
        {
            "plan_id": plan_id,
            "configured_check": next(
                item.model_dump(mode="json")
                for item in grid_report.checks
                if item.check_id == "configured_resilience_scenarios"
            ),
            "uncovered_conditions": grid_report.uncovered_conditions,
        },
    )
    _write_json(evidence_path, evidence_index or {"plan_id": plan_id, "items": []})

    mapping_fields = sorted({key for item in import_mapping for key in item})
    with mapping_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=mapping_fields)
        writer.writeheader()
        writer.writerows(import_mapping)

    readme_path = package_dir / "operator_readme.md"
    readme_path.write_text(
        "\n".join(
            [
                f"# Operator review package: {plan_id}",
                "",
                "This package is a reviewed scheduling proposal, not a device command.",
                "The receiving control system must validate mappings, device state,",
                "operating limits, and effective time before deciding whether to execute.",
                "EnergyOps does not store control credentials or submit commands.",
                "",
            ]
        ),
        encoding="utf-8",
    )

    payload_files = [
        schedule_path,
        verification_path,
        grid_report_path,
        resilience_path,
        evidence_path,
        mapping_path,
        readme_path,
    ]
    manifest = {
        "plan_id": plan_id,
        "status": "exported",
        "grid_model_version": grid_report.grid_model_version,
        "operating_snapshot_version": grid_report.operating_snapshot_version,
        "simulation_only": True,
        "executable": False,
        "requires_operator_review": True,
        "requires_external_system_validation": True,
        "files": {item.name: _sha256(item) for item in payload_files},
    }
    _write_json(package_dir / "manifest.json", manifest)
    return package_dir


__all__ = [
    "ExportGateDecision",
    "ExportGateStatus",
    "GridCheckResult",
    "GridCheckStatus",
    "GridResilienceReport",
    "REQUIRED_GRID_CHECKS",
    "assess_export_gate",
    "build_operator_package",
]
