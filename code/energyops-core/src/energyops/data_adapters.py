"""Deterministic adapters and quality gates for forecast and carbon inputs.

Language-model providers never read databases or repair these records.  Future
MySQL integration must implement ``LoadDataAdapter`` outside the Harness layer.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Protocol

from .contracts import (
    CarbonFactorSeries,
    DispatchInputSeries,
    ForecastSeries,
    InputValidationReport,
    QualityStatus,
)


class LoadDataAdapter(Protocol):
    """Boundary for a future deterministic file/SQL load adapter."""

    def load(self, *, start: datetime, steps: int, step_minutes: int) -> DispatchInputSeries: ...


class MySQLLoadAdapter:
    """Deliberately unconfigured placeholder; credentials must come from the environment."""

    def load(self, *, start: datetime, steps: int, step_minutes: int) -> DispatchInputSeries:
        raise RuntimeError("MYSQL_ADAPTER_NOT_CONFIGURED_USE_STANDARDIZED_OFFLINE_FILE")


def _read_json(path: str | Path) -> object:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def load_forecast(path: str | Path) -> ForecastSeries:
    """Read the canonical shared-metadata format or the documented record format."""
    payload = _read_json(path)
    if isinstance(payload, dict):
        return ForecastSeries.model_validate(payload)
    if not isinstance(payload, list) or not payload:
        raise ValueError("FORECAST_FILE_MUST_CONTAIN_RECORDS")
    first = payload[0]
    if not isinstance(first, dict):
        raise ValueError("FORECAST_RECORD_MUST_BE_OBJECT")
    metadata = {
        "generated_at": first.get("generated_at"),
        "model_version": first.get("model_version"),
        "source": first.get("source"),
        "unit": first.get("unit", "kW"),
        "step_minutes": first.get("step_minutes", 60),
        "points": [
            {
                "timestamp": item.get("timestamp"),
                "load_kw": item.get("load_kw"),
                "pv_kw": item.get("pv_kw"),
                "load_confidence": item.get("load_confidence"),
                "pv_confidence": item.get("pv_confidence"),
            }
            for item in payload
            if isinstance(item, dict)
        ],
    }
    return ForecastSeries.model_validate(metadata)


def load_carbon_factors(path: str | Path) -> CarbonFactorSeries:
    payload = _read_json(path)
    if isinstance(payload, dict):
        return CarbonFactorSeries.model_validate(payload)
    if not isinstance(payload, list) or not payload:
        raise ValueError("CARBON_FACTOR_FILE_MUST_CONTAIN_RECORDS")
    first = payload[0]
    if not isinstance(first, dict):
        raise ValueError("CARBON_FACTOR_RECORD_MUST_BE_OBJECT")
    metadata = {
        "unit": first.get("unit"),
        "source": first.get("source"),
        "generated_at": first.get("generated_at"),
        "version": first.get("version"),
        "step_minutes": first.get("step_minutes", 60),
        "points": [
            {
                "timestamp": item.get("timestamp"),
                "carbon_factor": item.get("carbon_factor"),
                "quality": item.get("quality", "normal"),
            }
            for item in payload
            if isinstance(item, dict)
        ],
    }
    return CarbonFactorSeries.model_validate(metadata)


def _validate_timeline(
    timestamps: list[datetime],
    *,
    start: datetime,
    steps: int,
    step_minutes: int,
) -> list[str]:
    errors: list[str] = []
    if len(timestamps) != steps:
        errors.append(f"INCOMPLETE_HORIZON_EXPECTED_{steps}_GOT_{len(timestamps)}")
    if len(set(timestamps)) != len(timestamps):
        errors.append("DUPLICATE_TIMESTAMPS")
    expected = [start + timedelta(minutes=index * step_minutes) for index in range(steps)]
    if timestamps != expected:
        missing = [timestamp.isoformat() for timestamp in expected if timestamp not in timestamps]
        errors.append("TIMESTAMP_COVERAGE_MISMATCH" + (f":{','.join(missing)}" if missing else ""))
    offsets = {timestamp.utcoffset() for timestamp in timestamps}
    if len(offsets) > 1 or (timestamps and timestamps[0].utcoffset() != start.utcoffset()):
        errors.append("TIMEZONE_MISMATCH")
    return errors


def validate_forecast(
    series: ForecastSeries,
    *,
    start: datetime,
    steps: int,
    step_minutes: int,
    max_age_hours: float = 48,
) -> InputValidationReport:
    errors = _validate_timeline(
        [point.timestamp for point in series.points],
        start=start,
        steps=steps,
        step_minutes=step_minutes,
    )
    if series.step_minutes != step_minutes:
        errors.append("FORECAST_RESOLUTION_MISMATCH")
    if series.generated_at < start - timedelta(hours=max_age_hours):
        errors.append("FORECAST_STALE")
    return InputValidationReport(
        status=QualityStatus.FAIL if errors else QualityStatus.PASS,
        errors=errors,
        expected_points=steps,
        actual_points=len(series.points),
        source=series.source,
        version=series.model_version,
        generated_at=series.generated_at,
    )


def validate_carbon_factors(
    series: CarbonFactorSeries,
    *,
    start: datetime,
    steps: int,
    step_minutes: int,
    max_age_hours: float = 48,
) -> InputValidationReport:
    errors = _validate_timeline(
        [point.timestamp for point in series.points],
        start=start,
        steps=steps,
        step_minutes=step_minutes,
    )
    if series.step_minutes != step_minutes:
        errors.append("CARBON_FACTOR_RESOLUTION_MISMATCH")
    if series.generated_at < start - timedelta(hours=max_age_hours):
        errors.append("CARBON_FACTOR_STALE")
    return InputValidationReport(
        status=QualityStatus.FAIL if errors else QualityStatus.PASS,
        errors=errors,
        expected_points=steps,
        actual_points=len(series.points),
        source=series.source,
        version=series.version,
        generated_at=series.generated_at,
    )


def attach_carbon_factors(
    inputs: DispatchInputSeries,
    factors: CarbonFactorSeries,
) -> DispatchInputSeries:
    """Join only by exact timestamp; never interpolate or fill missing factors."""
    by_timestamp = {point.timestamp: point.carbon_factor for point in factors.points}
    missing = [point.timestamp for point in inputs.points if point.timestamp not in by_timestamp]
    if missing:
        raise ValueError("CARBON_FACTOR_TIMESTAMPS_MISSING")
    points = [
        point.model_copy(
            update={"carbon_factor_kgco2e_per_kwh": by_timestamp[point.timestamp]}
        )
        for point in inputs.points
    ]
    return inputs.model_copy(
        update={
            "points": points,
            "carbon_factor_version": factors.version,
            "carbon_factor_source": factors.source,
            "carbon_generated_at": factors.generated_at,
            "dataset_version": f"{inputs.dataset_version};carbon={factors.version}",
        }
    )


def forecast_to_dispatch_inputs(
    forecast: ForecastSeries,
    *,
    prices: list[float],
    sell_price_cny_per_kwh: float = 0,
) -> DispatchInputSeries:
    if len(prices) != len(forecast.points):
        raise ValueError("PRICE_HORIZON_MISMATCH")
    from .contracts import DispatchSeriesPoint

    return DispatchInputSeries(
        dataset_version=f"forecast={forecast.model_version}",
        forecast_model_version=forecast.model_version,
        forecast_source=forecast.source,
        forecast_generated_at=forecast.generated_at,
        points=[
            DispatchSeriesPoint(
                timestamp=point.timestamp,
                load_power_kw=point.load_kw,
                pv_power_kw=point.pv_kw,
                load_confidence=point.load_confidence,
                pv_confidence=point.pv_confidence,
                buy_price_cny_per_kwh=prices[index],
                sell_price_cny_per_kwh=sell_price_cny_per_kwh,
            )
            for index, point in enumerate(forecast.points)
        ],
    )


__all__ = [
    "LoadDataAdapter",
    "MySQLLoadAdapter",
    "attach_carbon_factors",
    "forecast_to_dispatch_inputs",
    "load_carbon_factors",
    "load_forecast",
    "validate_carbon_factors",
    "validate_forecast",
]
