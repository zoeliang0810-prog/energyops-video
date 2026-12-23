"""Create the primary 15-minute campus PV fixture from five inverters."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from energyops.contracts import QualityStatus  # noqa: E402
from energyops.data_quality import (  # noqa: E402
    DEFAULT_CAMPUS_PV_COLUMNS,
    build_manifest,
    canonicalize_campus_pv_window,
    load_campus_pv_csv,
    profile_pv_data,
    sha256_file,
)


def device_summary(
    source: pd.DataFrame,
    canonical: pd.DataFrame,
    *,
    performance_ratio: float = 0.8,
) -> dict[str, object]:
    devices: dict[str, object] = {}
    for column in DEFAULT_CAMPUS_PV_COLUMNS:
        observed_peak = float(source[column].max())
        selected_energy = float(canonical[column].sum() * 0.25)
        devices[column] = {
            "observed_peak_kw": round(observed_peak, 4),
            "p99_5_power_kw": round(float(source[column].quantile(0.995)), 4),
            "selected_window_energy_kwh": round(selected_energy, 4),
            "selected_window_peak_kw": round(float(canonical[column].max()), 4),
            "selected_window_nonzero_points": int((canonical[column] > 0).sum()),
            "selected_window_status": (
                "suspected_unavailable" if selected_energy == 0 else "observed"
            ),
        }

    aggregate = source["pv_power_kw"]
    return {
        "devices": devices,
        "campus": {
            "observed_simultaneous_peak_kw": round(float(aggregate.max()), 4),
            "p99_5_power_kw": round(float(aggregate.quantile(0.995)), 4),
            "estimated_capacity_kwp_at_pr_0_8": round(
                float(aggregate.quantile(0.995) / performance_ratio), 4
            ),
            "selected_window_energy_kwh": round(
                float(canonical["campus_pv_power_kw"].sum() * 0.25), 4
            ),
            "selected_window_peak_kw": round(
                float(canonical["campus_pv_power_kw"].max()), 4
            ),
        },
        "capacity_note": (
            "装机容量为统计估算，不是铭牌值；正式决策前必须用五台设备铭牌或项目竣工资料核验。"
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("--start", default="2026-02-19T00:00:00+08:00")
    parser.add_argument("--end", default="2026-02-20T00:00:00+08:00")
    parser.add_argument(
        "--output-dir", type=Path, default=PROJECT_ROOT / "data" / "fixtures"
    )
    args = parser.parse_args()

    source = load_campus_pv_csv(args.source)
    source_hash = sha256_file(args.source)
    source_version = f"sha256:{source_hash[:16]}"
    quality = profile_pv_data(source, dataset_version=source_version)
    canonical = canonicalize_campus_pv_window(
        source, start=args.start, end=args.end
    )
    summary = device_summary(source, canonical)

    unavailable = [
        device
        for device, metrics in summary["devices"].items()
        if metrics["selected_window_status"] == "suspected_unavailable"
    ]
    if unavailable and quality.status != QualityStatus.FAIL:
        quality.status = QualityStatus.WARNING
        warning = (
            "选定窗口存在全天零发电设备，可能为停机、离线或当天不可用："
            + "、".join(unavailable)
        )
        if quality.findings == ["时间戳、功率范围和连续性检查均通过。"]:
            quality.findings = [warning]
        else:
            quality.findings.append(warning)
    quality.details = summary

    manifest = build_manifest(
        source_path=args.source,
        canonical=canonical,
        dataset_id="jiujiang_campus_pv",
        site_id="jiujiang_campus",
        source_timezone="Asia/Shanghai",
        source_resolution_minutes=5,
        dispatch_resolution_minutes=15,
        variable="campus_pv_power_kw",
        transformations=[
            "保留五台逆变器的 5 分钟功率列，不删除全天零发电设备",
            "逐时间戳相加得到园区光伏总功率",
            "各设备按 15 分钟窗口取三个 5 分钟功率点的平均值",
            "园区 15 分钟总功率严格等于五台设备 15 分钟平均功率之和",
            "不进行静默删行、插值或停机数据替换",
        ],
        assumptions=[
            "用户已确认五台设备属于同一园区",
            "约 158 kWp 仅为基于历史功率 99.5 分位数和 0.8 性能比的统计估算",
            "真实校园负荷将在后续接入；当前不得输出真实运行节省结论",
            "江西适用电价与并网政策尚待确认",
        ],
    )

    args.output_dir.mkdir(parents=True, exist_ok=True)
    canonical.to_csv(
        args.output_dir / "jiujiang_campus_pv_2026-02-19_15min.csv", index=False
    )
    (args.output_dir / "jiujiang_campus_pv_manifest.json").write_text(
        json.dumps(manifest.model_dump(mode="json"), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (args.output_dir / "jiujiang_campus_pv_quality.json").write_text(
        json.dumps(quality.model_dump(mode="json"), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"wrote {len(canonical)} campus points to {args.output_dir}")
    print(f"source quality status: {quality.status.value}")
    print(json.dumps(summary["campus"], ensure_ascii=False))


if __name__ == "__main__":
    main()
