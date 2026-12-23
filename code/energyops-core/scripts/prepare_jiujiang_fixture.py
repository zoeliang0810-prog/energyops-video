"""Create a harness-ready 15-minute PV fixture from the real Device4 data."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from energyops.data_quality import (  # noqa: E402
    build_manifest,
    canonicalize_pv_window,
    load_pv_csv,
    profile_pv_data,
)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("--start", default="2026-02-19T00:00:00+08:00")
    parser.add_argument("--end", default="2026-02-20T00:00:00+08:00")
    parser.add_argument("--output-dir", type=Path, default=PROJECT_ROOT / "data" / "fixtures")
    args = parser.parse_args()

    frame = load_pv_csv(args.source)
    source_hash = __import__("hashlib").sha256(args.source.read_bytes()).hexdigest()
    source_version = f"sha256:{source_hash[:16]}"
    quality = profile_pv_data(frame, dataset_version=source_version)
    canonical = canonicalize_pv_window(frame, start=args.start, end=args.end)
    manifest = build_manifest(
        source_path=args.source,
        canonical=canonical,
        site_id="jiujiang_device4_demo",
        source_timezone="Asia/Shanghai",
        source_resolution_minutes=5,
        dispatch_resolution_minutes=15,
        assumptions=[
            "设备铭牌容量尚未核验；7.5 kWp 仅为基于历史功率分位数的估算",
            "该文件只提供光伏功率，不包含真实建筑负荷和江西本地电价",
        ],
    )

    args.output_dir.mkdir(parents=True, exist_ok=True)
    canonical.to_csv(args.output_dir / "jiujiang_device4_2026-02-19_15min.csv", index=False)
    (args.output_dir / "jiujiang_device4_manifest.json").write_text(
        json.dumps(manifest.model_dump(mode="json"), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (args.output_dir / "jiujiang_device4_quality.json").write_text(
        json.dumps(quality.model_dump(mode="json"), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"wrote {len(canonical)} canonical points to {args.output_dir}")
    print(f"source quality status: {quality.status.value}")


if __name__ == "__main__":
    main()

