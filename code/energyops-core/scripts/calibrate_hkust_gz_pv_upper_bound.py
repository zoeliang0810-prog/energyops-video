"""Calibrate HKUST(GZ) PV technical-potential capacity from a 70 GWh annual target."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from energyops.scenario_config import load_scenario_config, resolve_derived_pv_capacity  # noqa: E402
from energyops.weather_pv import (  # noqa: E402
    PV_MODEL_VERSION,
    capacity_from_specific_yields,
    fetch_power_json,
    parse_hourly_records,
    pv_model_metadata,
    pv_power_per_kwp,
)


def _annual_specific_yield(
    *,
    latitude: float,
    longitude: float,
    timezone_name: str,
    years: list[int],
) -> tuple[dict[int, float], dict[int, str], dict[int, str]]:
    timezone = ZoneInfo(timezone_name)
    yields: dict[int, float] = {}
    hashes: dict[int, str] = {}
    urls: dict[int, str] = {}
    for year in years:
        start = f"{year}0101"
        end = f"{year}1231"
        url, raw, payload = fetch_power_json(
            latitude=latitude,
            longitude=longitude,
            start=start,
            end=end,
        )
        records = parse_hourly_records(payload)
        local_hours = []
        for item in records:
            local = item["timestamp_utc"].astimezone(timezone)
            if local.year != year:
                continue
            local_hours.append(float(item["pv_power_per_kwp_kw"]))
        if len(local_hours) < 8000:
            raise ValueError(
                f"{year} NASA POWER series is incomplete after local-year filtering: {len(local_hours)} hours"
            )
        yields[year] = float(sum(local_hours))
        hashes[year] = hashlib.sha256(raw).hexdigest()
        urls[year] = url
        print(f"{year}: {yields[year]:.6f} kWh/kWp  hours={len(local_hours)}")
    return yields, hashes, urls


def write_study_day_curve(
    *,
    config_path: Path,
    calibration: dict,
    project_root: Path,
) -> None:
    config, _ = resolve_derived_pv_capacity(
        load_scenario_config(config_path),
        project_root=project_root,
    )
    capacity = float(config.pv.capacity_kwp)
    weather_path = project_root / "data/fixtures/hkust_gz_weather_2026-02-19_60min.csv"
    if not weather_path.is_file():
        raise FileNotFoundError(
            "study-day weather fixture missing; run prepare_hkust_gz_weather_pv_fixture.py first. "
            "Do not substitute Jiujiang PV."
        )
    weather = pd.read_csv(weather_path)
    required = {"timestamp", "ghi_w_m2", "air_temperature_c"}
    if not required.issubset(weather.columns):
        raise ValueError("weather fixture missing ghi_w_m2 or air_temperature_c")
    rows = []
    for item in weather.to_dict(orient="records"):
        per_kwp, cell_temperature = pv_power_per_kwp(
            float(item["ghi_w_m2"]),
            float(item["air_temperature_c"]),
        )
        rows.append(
            {
                "timestamp": item["timestamp"],
                "ghi_w_m2": float(item["ghi_w_m2"]),
                "air_temperature_c": float(item["air_temperature_c"]),
                "estimated_cell_temperature_c": cell_temperature,
                "pv_power_per_kwp_kw": per_kwp,
                "derived_capacity_kwp": capacity,
                "campus_pv_power_kw": per_kwp * capacity,
            }
        )
    frame = pd.DataFrame(rows)
    if len(frame) != 24 or frame.isna().any().any():
        raise ValueError("upper-bound study-day PV curve must contain 24 complete hours")
    if "jiujiang" in str(config.pv.csv).lower():
        raise ValueError("upper-bound PV path must not use Jiujiang files")

    pv_path = project_root / config.pv.csv
    manifest_path = project_root / config.pv.manifest
    quality_path = project_root / config.pv.quality
    pv_path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(pv_path, index=False)

    weather_digest = hashlib.sha256(weather_path.read_bytes()).hexdigest()
    dataset_version = (
        f"sha256:{weather_digest[:16]}:{PV_MODEL_VERSION}:{capacity:.6f}kwp:upper_bound"
    )
    daily_energy = float(frame["campus_pv_power_kw"].sum())
    peak = float(frame["campus_pv_power_kw"].max())
    manifest = {
        "dataset_id": config.pv.dataset_id,
        "dataset_version": dataset_version,
        "site_id": config.site_id,
        "study_day": config.study_day.isoformat(),
        "source_name": "NASA POWER Hourly API via campus weather fixture and annual calibration",
        "source_time_standard": "UTC converted to Asia/Shanghai",
        "output_timezone": config.location.timezone,
        "latitude": config.location.latitude,
        "longitude": config.location.longitude,
        "derived_capacity_kwp": capacity,
        "capacity_status": "derived_from_annual_energy_target",
        "annual_pv_energy_target_kwh": config.annual_pv_energy_target_kwh,
        "fact_type": config.fact_type,
        "source": config.source,
        "verified": False,
        "weather_fixture": str(weather_path.relative_to(project_root)),
        "weather_fixture_sha256": weather_digest,
        "rows": len(frame),
        "resolution_minutes": 60,
        "variable": "campus_pv_power_kw",
        "unit": "kW",
        "model": pv_model_metadata(),
        "assumptions": [
            "70 GWh/年为同学估算的技术潜力上限，不是校园真实年发电量",
            "装机容量由代表年天气校准反算，不是设备铭牌，不是施工或采购建议",
            "本曲线不是校园光伏实测",
            "NASA POWER为卫星和再分析气象数据，不是校园气象站实测",
        ],
    }
    quality = {
        "status": "warning",
        "evidence_id": f"pv-upper-bound:{weather_digest[:16]}",
        "row_count": len(frame),
        "missing_hour_count": 0,
        "negative_power_count": int((frame["campus_pv_power_kw"] < 0).sum()),
        "derived_capacity_kwp": capacity,
        "capacity_unit": "kWp",
        "annual_pv_energy_target_kwh": config.annual_pv_energy_target_kwh,
        "daily_pv_energy_kwh": daily_energy,
        "peak_pv_power_kw": peak,
        "fact_type": "scenario_upper_bound",
        "source": "peer_estimate",
        "verified": False,
        "findings": [
            "70 GWh 是同学估算的技术潜力上限，不是已安装光伏的真实年发电量。",
            f"派生装机容量 {capacity:.6f} kWp 由 2021-2025 代表年天气校准得到，不是设备铭牌。",
            "目标日功率由港科广南沙附近 NASA POWER 天气与同一套透明模型生成，不是校园光伏实测。",
            "本文件不得用于施工或采购建议。",
        ],
        "warnings": [
            "所有结果必须保持simulation_only=true、executable=false。",
            "禁止把该曲线解释为校园已建光伏出力。",
        ],
    }
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    quality_path.write_text(json.dumps(quality, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"study-day PV energy: {daily_energy:.3f} kWh")
    print(f"study-day PV peak: {peak:.3f} kW")
    print(f"wrote: {pv_path}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--config",
        type=Path,
        default=PROJECT_ROOT / "config/scenarios/hkust_gz_pv_upper_bound.json",
    )
    args = parser.parse_args()
    config = load_scenario_config(args.config)
    years = list(config.representative_weather_years)
    if years != [2021, 2022, 2023, 2024, 2025]:
        raise ValueError("upper-bound calibration uses representative years 2021-2025")
    target = float(config.annual_pv_energy_target_kwh)
    try:
        yields, hashes, urls = _annual_specific_yield(
            latitude=config.location.latitude,
            longitude=config.location.longitude,
            timezone_name=config.location.timezone,
            years=years,
        )
    except RuntimeError as error:
        print(error, file=sys.stderr)
        print(
            "NASA POWER is unavailable. Upper-bound capacity was not invented, "
            "Jiujiang PV was not substituted, and no hardcoded MWp was written.",
            file=sys.stderr,
        )
        return 2

    values = [yields[year] for year in years]
    derived_stats = capacity_from_specific_yields(target, values)
    median_yield = float(derived_stats["median_specific_yield_kwh_per_kwp"])
    min_yield = float(derived_stats["min_specific_yield_kwh_per_kwp"])
    max_yield = float(derived_stats["max_specific_yield_kwh_per_kwp"])
    derived = float(derived_stats["derived_capacity_kwp"])
    capacity_range = derived_stats["derived_capacity_range_kwp"]
    calibrated_energy = float(derived_stats["calibrated_annual_energy_kwh"])
    error_ratio = float(derived_stats["calibration_error_ratio"])
    if error_ratio > 0.001:
        raise ValueError(f"calibration error {error_ratio:.6%} exceeds 0.1%")

    calibration = {
        "evidence_id": "pv-calibration:hkust_gz_upper_bound",
        "annual_pv_energy_target_kwh": target,
        "annual_pv_energy_target_unit": "kWh",
        "representative_weather_years": years,
        "annual_specific_yield_by_year": {str(year): yields[year] for year in years},
        "annual_specific_yield_unit": "kWh/kWp",
        "min_specific_yield_kwh_per_kwp": min_yield,
        "median_specific_yield_kwh_per_kwp": median_yield,
        "max_specific_yield_kwh_per_kwp": max_yield,
        "derived_capacity_kwp": derived,
        "derived_capacity_unit": "kWp",
        "derived_capacity_range_kwp": capacity_range,
        "calibrated_annual_energy_kwh": calibrated_energy,
        "calibration_error_ratio": error_ratio,
        "fact_type": "scenario_upper_bound",
        "source": "peer_estimate",
        "verified": False,
        "weather_source": "NASA POWER hourly ALLSKY_SFC_SW_DWN, T2M, WS10M; satellite/reanalysis, not a campus weather station",
        "model_version": PV_MODEL_VERSION,
        "capacity_mode": "annual_energy_target",
        "model": pv_model_metadata(),
        "location": {
            "latitude": config.location.latitude,
            "longitude": config.location.longitude,
            "timezone": config.location.timezone,
        },
        "source_hashes": hashes,
        "source_urls": urls,
        "assumptions": [
            "70 GWh/年是同学估算的技术潜力上限，不是实测年发电量",
            "容量由五年每kWp年发电量中位数反算，未硬编码55或60 MWp",
            "光伏换算与基准场景使用同一套水平辐照度透明模型",
            "结果未经校方核验，不得作为铭牌、施工或采购依据",
        ],
        "created_at_utc": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    json_path = PROJECT_ROOT / "data/fixtures/hkust_gz_pv_upper_bound_calibration.json"
    csv_path = PROJECT_ROOT / "data/fixtures/hkust_gz_pv_upper_bound_annual_summary.csv"
    json_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json.dumps(calibration, ensure_ascii=False, indent=2), encoding="utf-8")
    pd.DataFrame(
        {
            "year": years,
            "specific_yield_kwh_per_kwp": [yields[year] for year in years],
            "implied_capacity_kwp_for_70gwh": [target / yields[year] for year in years],
            "source_sha256": [hashes[year] for year in years],
        }
    ).to_csv(csv_path, index=False)
    print(f"median yield: {median_yield:.6f} kWh/kWp")
    print(f"derived capacity: {derived / 1000.0:.6f} MWp")
    print(f"calibration error: {error_ratio:.8%}")
    print(f"wrote: {json_path}")
    write_study_day_curve(config_path=args.config, calibration=calibration, project_root=PROJECT_ROOT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
