"""Compare campus load under raw-register and scale-applied assumptions."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from energyops.boundary import validate_boundary_selection  # noqa: E402
from energyops.load_data import canonicalize_campus_load_window, scan_meter_dump  # noqa: E402


def write_json(path: Path, payload: dict[str, object]) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("--start", default="2026-02-19T00:00:00+08:00")
    parser.add_argument("--end", default="2026-02-20T00:00:00+08:00")
    parser.add_argument(
        "--selection",
        type=Path,
        default=PROJECT_ROOT / "data/fixtures/campus_boundary_selection.csv",
    )
    parser.add_argument(
        "--inventory",
        type=Path,
        default=PROJECT_ROOT / "data/fixtures/campus_meter_inventory_reviewed.csv",
    )
    parser.add_argument(
        "--output-dir", type=Path, default=PROJECT_ROOT / "outputs/campus_scale_check"
    )
    parser.add_argument("--max-meter-power-kw", type=float, default=10_000.0)
    args = parser.parse_args()

    boundary = validate_boundary_selection(args.selection, args.inventory)
    if not boundary.passed:
        raise SystemExit("; ".join(boundary.errors))
    selected_keys = set(boundary.selected_meter_keys)
    selected_ids = {ssuid for ssuid, _ in selected_keys}
    start = pd.Timestamp(args.start).tz_localize(None).to_pydatetime()
    end = pd.Timestamp(args.end).tz_localize(None).to_pydatetime()
    scan = scan_meter_dump(
        args.source,
        selected_meter_ids=selected_ids,
        collect_start=start,
        collect_end=end,
    )

    results = {}
    for label, apply_scale in (("value_already_scaled", False), ("apply_scale", True)):
        results[label] = canonicalize_campus_load_window(
            scan.selected_readings,
            selected_meter_keys=selected_keys,
            start=args.start,
            end=args.end,
            dispatch_resolution_minutes=60,
            max_source_interval_hours=3,
            max_meter_power_kw=args.max_meter_power_kw,
            apply_scale=apply_scale,
        )

    args.output_dir.mkdir(parents=True, exist_ok=True)
    comparison = pd.DataFrame({"timestamp": results["value_already_scaled"].campus["timestamp"]})
    summary_rows = []
    interval_totals = {}
    for label, result in results.items():
        campus = result.campus
        comparison[f"{label}_observed_power_kw"] = campus["interval_energy_kwh"]
        comparison[f"{label}_coverage_ratio"] = campus["coverage_ratio"]
        result.meter_intervals.to_csv(args.output_dir / f"{label}_meter_intervals.csv", index=False)
        write_json(args.output_dir / f"{label}_quality.json", result.quality)
        interval_totals[label] = result.meter_intervals.groupby("ssuid")["energy_kwh"].sum()
        observed_power = campus["interval_energy_kwh"]
        summary_rows.append(
            {
                "assumption": label,
                "daily_observed_energy_kwh": observed_power.sum(),
                "peak_observed_power_kw": observed_power.max(),
                "mean_observed_power_kw": observed_power.mean(),
                "minimum_coverage_ratio": campus["coverage_ratio"].min(),
                "median_coverage_ratio": campus["coverage_ratio"].median(),
                "maximum_coverage_ratio": campus["coverage_ratio"].max(),
                "incomplete_dispatch_bins": result.quality["incomplete_dispatch_bin_count"],
                "accepted_intervals": result.quality["accepted_interval_count"],
            }
        )

    comparison.to_csv(args.output_dir / "hourly_assumption_comparison.csv", index=False)
    summary = pd.DataFrame(summary_rows)
    summary.to_csv(args.output_dir / "summary.csv", index=False)

    meter_comparison = pd.concat(interval_totals, axis=1).fillna(0)
    meter_comparison["difference_kwh"] = (
        meter_comparison["apply_scale"] - meter_comparison["value_already_scaled"]
    )
    meter_comparison["absolute_difference_kwh"] = meter_comparison["difference_kwh"].abs()
    meter_comparison.sort_values("absolute_difference_kwh", ascending=False).to_csv(
        args.output_dir / "meter_scale_difference.csv"
    )
    print(summary.to_string(index=False))
    print("\nLargest meter-level differences:")
    print(meter_comparison.sort_values("absolute_difference_kwh", ascending=False).head(10).to_string())


if __name__ == "__main__":
    main()
