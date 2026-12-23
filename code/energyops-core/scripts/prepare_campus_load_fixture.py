"""Inventory cumulative meter data and optionally build a 15-minute load fixture."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from energyops.load_data import (  # noqa: E402
    canonicalize_campus_load_window,
    scan_meter_dump,
)
from energyops.boundary import validate_boundary_selection  # noqa: E402
from energyops.reviewed_metadata import apply_reviewed_meter_labels  # noqa: E402


def read_meter_ids(path: Path) -> set[str]:
    with path.open(encoding="utf-8-sig", newline="") as source:
        sample = source.read(4096)
        source.seek(0)
        if "," in sample or "\t" in sample:
            dialect = csv.Sniffer().sniff(sample, delimiters=",\t")
            rows = csv.DictReader(source, dialect=dialect)
            fieldnames = rows.fieldnames or []
            id_field = (
                "selected_ssuid" if "selected_ssuid" in fieldnames else "ssuid"
            )
            if id_field not in fieldnames:
                raise ValueError(
                    "meter file must contain selected_ssuid or ssuid"
                )
            selected: set[str] = set()
            for row in rows:
                include = row.get("include", "true").strip().lower()
                if include not in {"1", "true", "yes", "y", "是"}:
                    continue
                meter_id = row[id_field].strip()
                if meter_id:
                    selected.add(meter_id)
            return selected
        return {
            line.strip()
            for line in source
            if line.strip() and not line.lstrip().startswith("#")
        }


def write_json(path: Path, payload: dict[str, object]) -> None:
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("--start", default="2026-02-19T00:00:00+08:00")
    parser.add_argument("--end", default="2026-02-20T00:00:00+08:00")
    parser.add_argument("--meter-file", type=Path)
    parser.add_argument(
        "--reviewed-labels",
        type=Path,
        default=PROJECT_ROOT / "data" / "fixtures" / "campus_meter_reviewed_labels.csv",
        help="Reviewed ssuid+chno metadata overlay; raw source fields remain unchanged.",
    )
    parser.add_argument(
        "--output-dir", type=Path, default=PROJECT_ROOT / "data" / "fixtures"
    )
    parser.add_argument("--max-source-interval-hours", type=float, default=3.0)
    parser.add_argument(
        "--max-meter-power-kw",
        type=float,
        default=10_000.0,
        help="Reject a single terminal-meter interval above this physical sanity ceiling.",
    )
    parser.add_argument("--dispatch-resolution-minutes", type=int, default=60)
    parser.add_argument(
        "--value-already-scaled",
        action="store_true",
        help="Do not multiply register differences by the scale field.",
    )
    parser.add_argument(
        "--availability-summary",
        type=Path,
        default=PROJECT_ROOT / "outputs/campus_study_day_availability/summary.json",
        help="Optional study-day asset coverage summary to attach to data-quality evidence.",
    )
    args = parser.parse_args()

    selected = read_meter_ids(args.meter_file) if args.meter_file else set()
    selection_context = ""
    if args.meter_file:
        selection_frame = pd.read_csv(args.meter_file, dtype=str).fillna("")
        if "selection_context" in selection_frame.columns:
            contexts = sorted(
                value
                for value in selection_frame["selection_context"].unique()
                if value
            )
            selection_context = ";".join(contexts)
    dataset_id = (
        "hkust_gz_complete_observed_meter_panel"
        if selection_context.startswith("complete_observed_panel:")
        else "hkust_gz_selected_meter_load"
    )
    start = pd.Timestamp(args.start).tz_localize(None).to_pydatetime()
    end = pd.Timestamp(args.end).tz_localize(None).to_pydatetime()
    result = scan_meter_dump(
        args.source,
        selected_meter_ids=selected,
        collect_start=start if selected else None,
        collect_end=end if selected else None,
    )

    args.output_dir.mkdir(parents=True, exist_ok=True)
    inventory_path = args.output_dir / "campus_meter_inventory.csv"
    usersn_prefix3_path = args.output_dir / "campus_usersn_prefix3_summary.csv"
    site_mapping_path = args.output_dir / "campus_site_mapping.csv"
    categories_path = args.output_dir / "campus_load_category_summary.csv"
    milp_summary_path = args.output_dir / "campus_milp_load_summary.csv"
    profile_path = args.output_dir / "campus_meter_dump_profile.json"
    inventory = result.inventory
    if args.reviewed_labels.exists():
        inventory = apply_reviewed_meter_labels(inventory, args.reviewed_labels)
        print(f"applied reviewed meter labels: {args.reviewed_labels}")
    inventory.to_csv(inventory_path, index=False)
    result.usersn_prefix3_summary.to_csv(usersn_prefix3_path, index=False)
    result.site_mapping.to_csv(site_mapping_path, index=False)
    result.category_summary.to_csv(categories_path, index=False)
    result.milp_summary.to_csv(milp_summary_path, index=False)
    write_json(
        profile_path,
        {
            "source_name": args.source.name,
            "source_sha256": result.source_sha256,
            "total_rows": result.total_rows,
            "parse_error_rows": result.parse_error_rows,
            "meter_count": len(result.inventory),
            "earliest_timestamp": result.earliest_timestamp.isoformat(sep=" ")
            if result.earliest_timestamp
            else None,
            "latest_timestamp": result.latest_timestamp.isoformat(sep=" ")
            if result.latest_timestamp
            else None,
            "boundary_candidate_count": int(result.inventory["boundary_candidate"].sum()),
            "notes": [
                "清单同时包含总表与分表，未选择园区边界表前不得汇总为园区负荷。",
                "负载类别由名称、编号、地址和备注关键词推断，需要人工复核。",
            ],
        },
    )
    print(f"wrote meter inventory: {inventory_path}")
    print(f"wrote usersn prefix summary: {usersn_prefix3_path}")
    print(f"wrote site mapping: {site_mapping_path}")
    print(f"wrote load category summary: {categories_path}")
    print(f"wrote MILP load summary: {milp_summary_path}")
    print(f"wrote dump profile: {profile_path}")

    if not selected:
        print("inventory only: pass --meter-file after reviewing campus boundary meters")
        return

    boundary_validation = validate_boundary_selection(args.meter_file, inventory_path)
    if not boundary_validation.passed:
        for error in boundary_validation.errors:
            print(f"boundary error: {error}")
        raise SystemExit("boundary selection failed review contract")
    for warning in boundary_validation.warnings:
        print(f"boundary warning: {warning}")

    canonical = canonicalize_campus_load_window(
        result.selected_readings,
        selected_meter_keys=set(boundary_validation.selected_meter_keys),
        start=args.start,
        end=args.end,
        max_source_interval_hours=args.max_source_interval_hours,
        max_meter_power_kw=args.max_meter_power_kw,
        apply_scale=not args.value_already_scaled,
        dispatch_resolution_minutes=args.dispatch_resolution_minutes,
    )
    date_label = pd.Timestamp(args.start).strftime("%Y-%m-%d")
    resolution_label = f"{args.dispatch_resolution_minutes}min"
    load_path = args.output_dir / f"hkust_gz_selected_meter_load_{date_label}_{resolution_label}.csv"
    intervals_path = args.output_dir / "hkust_gz_selected_meter_load_intervals.csv"
    quality_path = args.output_dir / "hkust_gz_selected_meter_load_quality.json"
    manifest_path = args.output_dir / "hkust_gz_selected_meter_load_manifest.json"
    canonical.campus.to_csv(load_path, index=False)
    canonical.meter_intervals.to_csv(intervals_path, index=False)
    quality_payload = dict(canonical.quality)
    if args.availability_summary.exists():
        availability = json.loads(args.availability_summary.read_text(encoding="utf-8"))
        if availability.get("study_day") == date_label:
            anomaly_count = int(availability.get("daily_anomaly_count", 0))
            asset_coverage = float(
                availability.get("date_effective_asset_coverage_ratio", 1.0)
            )
            quality_payload.update(
                {
                    "coverage_scope": "complete_observed_panel_not_full_campus",
                    "master_selected_meter_count": availability.get(
                        "master_selected_meter_count"
                    ),
                    "date_effective_meter_count": availability.get(
                        "date_effective_meter_count"
                    ),
                    "complete_observed_panel_count": availability.get(
                        "complete_24h_meter_count"
                    ),
                    "date_effective_asset_coverage_ratio": asset_coverage,
                    "daily_anomaly_count": anomaly_count,
                    "daily_anomaly_report": str(
                        PROJECT_ROOT
                        / "outputs/campus_study_day_availability/daily_anomaly_report.csv"
                    ),
                    "findings": [
                        f"研究日完整观测面板覆盖有效资产的 {asset_coverage:.2%}。",
                        f"另有 {anomaly_count} 台研究日缺失表已记录为日期异常并保留在资产清单。",
                        "当前输出不是覆盖全部校园资产的总表负荷。",
                    ],
                    "warnings": [
                        "向用户展示调度结果时必须同时披露研究日异常表数量和资产覆盖率。"
                    ],
                }
            )
    write_json(quality_path, quality_payload)
    write_json(
        manifest_path,
        {
            "dataset_id": dataset_id,
            "dataset_version": f"sha256:{result.source_sha256[:16]}",
            "site_id": "hkust_gz",
            "source_sha256": result.source_sha256,
            "source_name": args.source.name,
            "source_timezone": "Asia/Shanghai",
            "variable": "load_power_kw",
            "unit": "kW",
            "source_resolution_minutes": 60,
            "dispatch_resolution_minutes": args.dispatch_resolution_minutes,
            "rows": len(canonical.campus),
            "start_time": args.start,
            "end_time": args.end,
            "selection_context": selection_context,
            "coverage_scope": quality_payload.get("coverage_scope", "selected_meters"),
            "selected_meter_keys": [
                {"ssuid": ssuid, "channel": channel}
                for ssuid, channel in sorted(boundary_validation.selected_meter_keys)
            ],
            "transformations": [
                "按 ssuid、chno、refreshdt 去重，优先保留通信正常且非负的读数",
                "过滤通信异常、-1 读数、表计回绕和超过阈值的采集间隔",
                f"剔除单台末端表平均功率超过 {args.max_meter_power_kw:g} kW 的物理异常区间",
                (
                    "相邻累计读数差直接作为区间电量（目标日 value 已含有效倍率）"
                    if args.value_already_scaled
                    else "相邻累计读数差乘以 scale 得到区间电量"
                ),
                f"将区间电量均匀分配到重叠的 {args.dispatch_resolution_minutes} 分钟时间片并换算为平均功率",
            ],
            "assumptions": [
                "selected_meter_ids 是不重叠的园区边界表，不包含其下游分表",
                "scale 是累计寄存器读数的倍率；如源系统已应用倍率，必须使用 --value-already-scaled",
                "10 MW 是无铭牌条件下的保守异常防线，不等于设备额定功率；获得铭牌后应按表计覆盖对象收紧",
                "小时级电量在小时内部均匀分布，不能用于分钟级控制效果评估",
                *(
                    ["该数据集是研究日完整观测面板，不是覆盖全部校园资产的总表负荷"]
                    if dataset_id == "hkust_gz_complete_observed_meter_panel"
                    else []
                ),
            ],
        },
    )
    print(f"wrote canonical campus load: {load_path}")
    print(f"load quality status: {quality_payload['status']}")
    if quality_payload["status"] != "pass":
        raise SystemExit("load fixture failed quality checks")


if __name__ == "__main__":
    main()
