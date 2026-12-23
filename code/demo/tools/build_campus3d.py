#!/usr/bin/env python3
"""把 OpenStreetMap 实测建筑轮廓 + 项目真实的负荷/光伏时序编译成三维场景数据。

数据来源
--------
1. 几何：OpenStreetMap 校园范围内 building / natural=water / waterway / highway /
   leisure=pitch 要素，通过 OSM 标准 Map API 拉取，ODbL 许可。
   缓存文件：tools/osm_cache/hkust_gz_2026-11-16.osm
2. 能耗：沿用项目已验证的数据资产
   - 负荷：data/fixtures/hkust_gz_selected_meter_load_2026-02-19_60min.csv（聚合负荷）
   - 光伏：data/fixtures/hkust_gz_physical_pv_roof_only_10350kwp_2026-02-19_60min.csv
   - 坐标原点：config/hkust_gz_physical_pv.json -> location

输出
----
dist/campus3d/campus-data.json

注意：楼层高度由 OSM building:levels 推算（住宅 3.3 m/层，实验楼 4.5 m/层），
不是竣工测量值；分楼负荷按屋面/建筑面积占比把校园聚合负荷拆分，属仿真拆分。
"""

from __future__ import annotations

import csv
import json
import math
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parents[1]
OSM = ROOT / "tools/osm_cache/hkust_gz_2026-11-16.osm"
OUT = ROOT / "dist/campus3d/campus-data.json"

# 与 config/hkust_gz_physical_pv.json 保持一致
LAT0, LON0 = 22.89174, 113.47908
M_PER_DEG_LAT = 110540.0
M_PER_DEG_LON = 111320.0 * math.cos(math.radians(LAT0))

# 建筑分类：关键字 -> (category, 每层高度 m, 默认层数, 是否铺光伏)
RULES = [
    ("图书馆", "library", 4.8, 5, True),
    ("行政", "admin", 4.2, 7, True),
    ("活动中心", "student_life", 5.0, 3, True),
    ("体育馆", "sports", 6.0, 2, False),
    ("数据中心", "data_center", 6.0, 3, False),
    ("能源中心", "energy", 6.0, 2, False),
    ("消防", "service", 5.0, 2, False),
    ("教职工", "faculty_housing", 3.2, 13, True),
    ("宿舍", "dorm", 3.3, 13, True),
]

# 分楼负荷拆分：功能功率密度权重（相对值，仿真拆分口径）
# 能源中心（含数据中心/集中制冷机房）是全校最大用电负荷，按高密度权重；
# 体育馆等大屋面、低人员设备密度的空间权重明显下调，避免"占地大=用电大"的失真。
LOAD_DENSITY = {
    "energy": 4.0,        # 能源中心 · 数据中心：全校最大用电
    "data_center": 4.0,
    "lab": 1.5,           # 实验楼：设备密集
    "admin": 1.1,
    "library": 1.0,
    "academic": 1.0,
    "student_life": 0.8,
    "dorm": 0.55,
    "faculty_housing": 0.45,
    "service": 0.5,
    "sports": 0.22,       # 大屋面低密度
    "transit": 0.2,
}


def to_xy(lat: float, lon: float) -> tuple[float, float]:
    return ((lon - LON0) * M_PER_DEG_LON, -(lat - LAT0) * M_PER_DEG_LAT)


def polygon_area(pts: list[tuple[float, float]]) -> float:
    a = 0.0
    for i, (x1, z1) in enumerate(pts):
        x2, z2 = pts[(i + 1) % len(pts)]
        a += x1 * z2 - x2 * z1
    return abs(a) / 2


def centroid(pts: list[tuple[float, float]]) -> tuple[float, float]:
    a = cx = cz = 0.0
    for i, (x1, z1) in enumerate(pts):
        x2, z2 = pts[(i + 1) % len(pts)]
        cross = x1 * z2 - x2 * z1
        a += cross
        cx += (x1 + x2) * cross
        cz += (z1 + z2) * cross
    if abs(a) < 1e-6:
        return (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts))
    a *= 0.5
    return (cx / (6 * a), cz / (6 * a))


def classify(name: str | None, btype: str, levels: str | None):
    label = (name or "").strip()
    # 剔除非校园建筑：地铁 4 号线东涌站站房等
    if btype in ("train_station", "station") or "地铁" in (name or "") or "东涌" in (name or ""):
        return None
    for key, cat, floor_h, dflt, pv in RULES:
        if key and key in label:
            return cat, floor_h, int(levels) if levels and levels.isdigit() else dflt, pv
    if btype == "dormitory":
        return "dorm", 3.3, int(levels) if levels and levels.isdigit() else 13, True
    if label.startswith(("W", "E")) and len(label) <= 3:
        return "lab", 4.5, int(levels) if levels and levels.isdigit() else 6, True
    return "academic", 4.5, int(levels) if levels and levels.isdigit() else 5, True


def read_osm():
    tree = ET.parse(OSM).getroot()
    nodes = {
        n.get("id"): (float(n.get("lat")), float(n.get("lon"))) for n in tree.findall("node")
    }
    buildings, water, waterways, roads, pitches, trees, parkings = [], [], [], [], [], [], []
    for w in tree.findall("way"):
        tags = {c.get("k"): c.get("v") for c in w.findall("tag")}
        coords = [nodes[nd.get("ref")] for nd in w.findall("nd") if nd.get("ref") in nodes]
        if len(coords) < 2:
            continue
        pts = [to_xy(*c) for c in coords]
        if tags.get("building"):
            buildings.append((tags, pts))
        elif tags.get("amenity") == "parking" and len(pts) >= 3:
            parkings.append((tags, pts))
        elif tags.get("natural") == "water":
            water.append(pts)
        elif tags.get("waterway"):
            waterways.append((tags.get("waterway"), pts))
        elif tags.get("highway") in {"tertiary", "tertiary_link", "residential", "service", "footway", "path", "unclassified", "steps"}:
            roads.append((tags, pts))
        elif tags.get("leisure") in {"pitch", "track", "sports_centre"}:
            pitches.append((tags, pts))
        elif tags.get("natural") == "tree_row":
            trees.append(pts)
    return buildings, water, waterways, roads, pitches, trees, parkings


def load_series():
    load_csv = REPO / "02_真实调度算法和结果/data/fixtures/hkust_gz_selected_meter_load_2026-02-19_60min.csv"
    pv_csv = REPO / "02_真实调度算法和结果/data/fixtures/hkust_gz_physical_pv_roof_only_10350kwp_2026-02-19_60min.csv"
    load = [float(r["load_power_kw"]) for r in csv.DictReader(load_csv.open())]
    rows = list(csv.DictReader(pv_csv.open()))
    pv = [float(r["roof_ac_power_kw"]) for r in rows]
    # 太阳位置直接取项目物理光伏模型输出的太阳几何，保证与已验证结果一致
    solar = [
        {
            "alt": round(float(r["solar_elevation_degrees"]), 2),
            "az": round(float(r["solar_azimuth_degrees"]), 2),
            "ghi": round(float(r["ghi_w_m2"]), 1),
            "temp": round(float(r["air_temperature_c"]), 1),
        }
        for r in rows
    ]
    return load[:24], pv[:24], solar[:24]


def main():
    buildings, water, waterways, roads, pitches, trees, parkings = read_osm()
    load24, pv24, solar24 = load_series()

    items = []
    for tags, pts in buildings:
        if len(pts) < 3:
            continue
        name = (tags.get("name") or "").strip()
        if classify(name, tags.get("building", ""), tags.get("building:levels")) is None:
            continue    # 非校园建筑（如地铁 4 号线东涌站站房），不进校园模型
        cat, floor_h, levels, pv_ok = classify(name, tags.get("building", ""), tags.get("building:levels"))
        area = polygon_area(pts)
        cx, cz = centroid(pts)
        dist = math.hypot(cx, cz)
        if dist > 780 or area < 60:      # 只保留校园核心范围
            continue
        height = round(levels * floor_h, 1)
        items.append(
            {
                "id": f"b{len(items):02d}",
                "name": name or ("附属构筑物" if cat == "academic" else cat),
                "cat": cat,
                "levels": levels,
                "h": height,
                "area": round(area),
                "pool": [[round(x, 1), round(z, 1)] for x, z in pts],
                "cx": round(cx, 1),
                "cz": round(cz, 1),
                "pv": pv_ok and area > 700,
                "dist": round(dist),
            }
        )

    # 屋顶可铺光伏的建筑面积占比 -> 分配到项目 10,350 kWp 屋面光伏
    pv_total_kwp = 10350.0
    roof_pool = sum(b["area"] for b in items if b["pv"])
    # 分楼负荷：面积 × 功能功率密度加权（能源中心/数据中心为最大负荷）
    weighted = {b["id"]: b["area"] * LOAD_DENSITY.get(b["cat"], 1.0) for b in items}
    w_total = sum(weighted.values())
    for b in items:
        share = (b["area"] / roof_pool) if (b["pv"] and roof_pool) else 0.0
        # 按屋面面积占比分配项目 10,350 kWp 屋面光伏；阵列排布为示意，非组件级设计
        b["pvKwp"] = round(pv_total_kwp * share, 1)
        b["loadShare"] = round(weighted[b["id"]] / w_total, 5)

    # ---- 三类光伏形态：屋面（实测模型）+ 光伏车棚 / 幕墙 BIPV（规划示意，无项目实测数据） ----
    # 光伏车棚：校园核心范围内的停车场轮廓，覆盖率 55% × 约 0.21 kWp/m² 组件功率密度
    CARPORT_COVER, CARPORT_DENS = 0.55, 0.21
    parking_items = []
    for tags, pts in parkings:
        a = polygon_area(pts)
        cx, cz = centroid(pts)
        if math.hypot(cx, cz) > 600 or a < 300:    # 排除地铁站旁停车场等非校园地块
            continue
        parking_items.append({
            "pool": [[round(x, 1), round(z, 1)] for x, z in pts],
            "area": round(a),
            "kwp": round(a * CARPORT_COVER * CARPORT_DENS, 1),
        })
    carport_kwp = round(sum(p["kwp"] for p in parking_items), 1)

    # 幕墙 BIPV：面向南面的立面（周长 × 层高估算），取朝南 30% 立面 × 0.10 kWp/m²（光伏玻璃）
    BIPV_FACE, BIPV_DENS = 0.30, 0.10
    bipv_cats = {"lab", "library", "admin", "student_life"}
    for b in items:
        if b["cat"] in bipv_cats and b["h"] >= 18:
            perimeter = sum(
                math.dist(b["pool"][i], b["pool"][(i + 1) % len(b["pool"])])
                for i in range(len(b["pool"]))
            )
            facade = perimeter * b["h"]
            b["bipvKwp"] = round(facade * BIPV_FACE * BIPV_DENS, 1)
    bipv_kwp = round(sum(b.get("bipvKwp", 0.0) for b in items), 1)

    def rnd(pts):
        return [[round(x, 1), round(z, 1)] for x, z in pts]

    data = {
        "meta": {
            "site": "香港科技大学（广州）",
            "address": "广州市南沙区笃学路 1 号",
            "origin": {"lat": LAT0, "lon": LON0},
            "geometry": {
                "source": "OpenStreetMap (ODbL)",
                "fetched": "2026-11-16",
                "note": "建筑轮廓与层数来自 OSM 实测要素；高度=层数×每层估算高度，非竣工测量。",
            },
            "energy": {
                "load": "hkust_gz_selected_meter_load_2026-02-19_60min.csv（聚合实测负荷，1,000 表计）",
                "pv": "hkust_gz_physical_pv_roof_only_10350kwp（物理光伏模型输出）",
                "split": "分楼负荷按「建筑面积 × 功能功率密度」加权拆分（仿真）：能源中心（含数据中心）与智算中心按高密度权重，为校园最大用电负荷；体育馆等大屋面低密度空间权重下调。不等于分表实测。",
                "pvSplit": "分楼装机按屋面面积占比分配 10,350 kWp；屋面组件排布为示意。",
                "pvScenarios": "光伏车棚与幕墙 BIPV 为规划示意，无项目实测数据；出力按屋面光伏同曲线等比缩放。",
            },
            "studyDay": "2026-02-19",
            "simulationOnly": True,
        },
        "pv": {
            "roofKwp": pv_total_kwp,
            "carportKwp": carport_kwp,
            "bipvKwp": bipv_kwp,
            "roofNote": "物理光伏模型（实测）",
            "carportNote": "规划示意（55% 车位覆盖率）",
            "bipvNote": "规划示意（朝南立面 30%）",
        },
        "kpi": {
            "buildings": len(items),
            "gfa": round(sum(b["area"] * b["levels"] for b in items)),
            "roofArea": round(sum(b["area"] for b in items)),
            "pvKwp": pv_total_kwp,
            "carportKwp": carport_kwp,
            "bipvKwp": bipv_kwp,
            "loadPeakKw": round(max(load24), 1),
            "loadDayKwh": round(sum(load24), 1),
            "pvPeakKw": round(max(pv24), 1),
            "pvDayKwh": round(sum(pv24), 1),
        },
        "series": {
            "loadKw": [round(v, 1) for v in load24],
            "pvKw": [round(v, 1) for v in pv24],
            "solar": solar24,
        },
        "buildings": items,
        "parkings": parking_items,
        "water": [rnd(p) for p in water],
        "waterways": [{"kind": k, "pts": rnd(p)} for k, p in waterways],
        "roads": [
            {"pts": rnd(p), "cls": t.get("highway"), "bridge": t.get("bridge") == "yes"}
            for t, p in roads
        ],
        "pitches": [rnd(p) for _, p in pitches if len(p) > 3],
        "trees": [rnd(p) for p in trees],
    }

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}  buildings={len(items)}  "
          f"roof={data['kpi']['roofArea']}m2  gfa={data['kpi']['gfa']}m2  "
          f"load_peak={data['kpi']['loadPeakKw']}kW  pv_peak={data['kpi']['pvPeakKw']}kW")


if __name__ == "__main__":
    main()
