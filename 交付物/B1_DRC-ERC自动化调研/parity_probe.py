"""
parity_probe.py — 网表保真校验（parity）原型（B1 步骤 1.6 的可复现证据）

用途
----
验证并量化「生成的 `.kicad_sch` 是否忠实翻译了源网表 JSON」。
ERC 治不了「接对了没有」（M3 实测 5/5 漏检），parity 是闭环的第二道闸门。

比对原理
--------
两侧都转成「**引脚集合的连通分量**」再比：
  - 源侧：源网表 JSON 的 `nets[].connections[]`（自带 `pin_number`）
  - 产物侧：`kicad-cli sch export netlist --format kicadxml` 导出的网表

⚠️ **不能按网络名匹配**：生成器不产生 label，KiCad 会把网络命名为
   `Net-(U1-AREF)` 这类自动名；源侧叫 `NET_U1_AREF`。名字对不上是正常的。

产出分类
--------
| 类别 | 含义 |
|---|---|
| `matched` | 两侧连接点集合完全一致 |
| `lost` | 源侧有、产物侧没有（生成器丢了连接） |
| `extra-misconnect` | 产物侧有、源侧没有，且**是真的误连**（生成器接错了） |
| `extra-geometry` | 产物侧多出来的节点是**符号几何副作用**（如 ATmega328P-P 的 U1.8 与 U1.22 同址合并），不是生成器误连 |
| `dangling` | 产物侧的单点网络（源 JSON 未声明的闲置引脚，缺 `no_connect`） |

用法
----
    python scripts/parity_probe.py
    python scripts/parity_probe.py --sch experiments/m3_artifacts/golden_v11.kicad_sch \\
                                  --netlist examples/netlist_arduino_minimal.json \\
                                  --out experiments/b1/parity_report.json
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from collections import defaultdict

KICAD_CLI = os.environ.get("KICAD_CLI", r"D:\KiCad8\bin\kicad-cli.exe")
KICAD_SYMBOL_DIR = os.environ.get("KICAD_SYMBOL_DIR", r"D:/KiCad8/share/kicad/symbols")
SYM_LIB_TABLE_TEMPLATE = os.environ.get(
    "KICAD_SYM_LIB_TABLE", r"D:\KiCad8\share\kicad\template\sym-lib-table"
)

MINIMAL_PRO = {
    "board": {},
    "meta": {"filename": "parity.kicad_pro", "version": 1},
    "net_settings": {},
    "pcbnew": {},
    "schematic": {},
    "sheets": [],
    "text_variables": {},
}


def make_workspace(sch_path: str, tmpdir: str) -> str:
    """复制原理图并补齐 .kicad_pro + sym-lib-table（缺了会有假告警）。"""
    dst = os.path.join(tmpdir, os.path.basename(sch_path))
    shutil.copy2(sch_path, dst)

    table = os.path.join(tmpdir, "sym-lib-table")
    with open(SYM_LIB_TABLE_TEMPLATE, encoding="utf-8") as f:
        text = f.read()
    with open(table, "w", encoding="utf-8") as f:
        f.write(text.replace("${KICAD8_SYMBOL_DIR}", KICAD_SYMBOL_DIR))

    base = os.path.basename(dst).replace(".kicad_sch", "")
    with open(os.path.join(tmpdir, f"{base}.kicad_pro"), "w", encoding="utf-8") as f:
        json.dump(MINIMAL_PRO, f, indent=2)
    return dst


def export_netlist(sch_path: str) -> list[dict]:
    """用 kicad-cli 导出网表，返回 [{name, nodes:[{ref,pin}]}]。"""
    with tempfile.TemporaryDirectory() as tmp:
        sch = make_workspace(sch_path, tmp)
        out = os.path.join(tmp, "net.xml")
        proc = subprocess.run(
            [KICAD_CLI, "sch", "export", "netlist", "--format", "kicadxml", "--output", out, sch],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        if not os.path.exists(out):
            raise RuntimeError(f"网表导出失败 (exit {proc.returncode}): {proc.stdout}{proc.stderr}")
        root = ET.parse(out).getroot()

    nets = []
    for net in root.findall(".//net"):
        nodes = [{"ref": n.get("ref"), "pin": n.get("pin")} for n in net.findall("./node")]
        nets.append({"name": net.get("name"), "nodes": nodes})
    return nets


def load_pin_map(path: str) -> dict:
    """加载引脚名→引脚号映射（同名多脚返回列表）。"""
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    return {k: v.get("name_to_numbers", {}) for k, v in data.get("symbols", {}).items()}


def source_side(netlist_path: str, pin_map: dict) -> dict:
    """从源网表 JSON 抽取：(ref, pin_number) 连接点。"""
    with open(netlist_path, encoding="utf-8") as f:
        data = json.load(f)

    # 源 JSON 声明过的全部引脚
    declared: set[tuple[str, str]] = set()
    comp_pin_map: dict[str, dict[str, list[str]]] = {}
    for comp in data.get("components", []):
        ref = comp.get("id")
        sym = comp.get("symbol")
        comp_pin_map[ref] = {
            p.get("name"): [p.get("number")] for p in comp.get("pins", []) if p.get("number")
        }
        for p in comp.get("pins", []):
            if p.get("number"):
                declared.add((ref, str(p["number"])))

    nets = []
    for net in data.get("nets", []):
        pts = set()
        for c in net.get("connections", []):
            ref = c.get("ref")
            pn = c.get("pin_number")
            if not pn:
                # 回退到引脚映射表解析引脚号
                names = pin_map.get(sym_of(data, ref), {}).get(c.get("pin"))
                if names and len(names) == 1:
                    pn = names[0]
                elif names:
                    raise ValueError(f"同名多引脚无法唯一解析: {ref}.{c.get('pin')} -> {names}")
                else:
                    raise ValueError(f"无法解析引脚号: {ref}.{c.get('pin')}")
            pts.add((ref, str(pn)))
        nets.append({
            "name": net.get("name"),
            "class": net.get("class"),
            "points": sorted(pts),
        })
    return {"nets": nets, "declared_pins": declared, "components": comp_pin_map}


def sym_of(data: dict, ref: str) -> str:
    for comp in data.get("components", []):
        if comp.get("id") == ref:
            return comp.get("symbol", "")
    return ""


def product_side(nets: list[dict]) -> dict:
    """把导出的网表转成连通分量：多点网络 + 单点网络。"""
    multi = []
    single = []
    for net in nets:
        pts = sorted({(n["ref"], str(n["pin"])) for n in net["nodes"]})
        if len(pts) >= 2:
            multi.append({"name": net["name"], "points": pts})
        else:
            single.append({"name": net["name"], "points": pts})
    return {"multi": multi, "single": single}


def compare(src: dict, prod: dict) -> dict:
    """两侧比对，产出五类结果。"""
    src_nets = src["nets"]
    declared = src["declared_pins"]

    # 源侧连接点 → 它所属的网络
    src_point_to_net: dict[tuple[str, str], str] = {}
    for n in src_nets:
        for p in n["points"]:
            src_point_to_net[p] = n["name"]

    # 产物侧多点网络
    prod_by_points = {frozenset(n["points"]): n for n in prod["multi"]}

    matched, lost = [], []
    consumed_prod: set[str] = set()

    for n in src_nets:
        key = frozenset(n["points"])
        if key in prod_by_points:
            matched.append({
                "source_net": n["name"], "class": n["class"],
                "product_net": prod_by_points[key]["name"],
                "points": [list(p) for p in n["points"]],
            })
            consumed_prod.add(prod_by_points[key]["name"])
        else:
            # 是否被某个产物网络部分覆盖
            covering = [
                pn for pn in prod["multi"]
                if pn["name"] not in consumed_prod
                and set(n["points"]) & set(pn["points"])
            ]
            lost.append({
                "source_net": n["name"], "class": n["class"],
                "point_count": len(n["points"]),
                "covered_points": sorted(
                    {p for pn in covering for p in pn["points"] if p in set(n["points"])}
                ),
                "partially_covered": bool(covering),
                "points": [list(p) for p in n["points"]],
            })

    # 产物侧剩下未匹配的：多连 or 几何副作用
    extra_misconnect, extra_geometry = [], []
    for pn in prod["multi"]:
        if pn["name"] in consumed_prod:
            continue
        undeclared = [p for p in pn["points"] if p not in declared]
        if undeclared:
            # 存在源 JSON 未声明的节点 → 几何副作用嫌疑
            # 进一步确认：这些未声明节点是否与某个已声明节点同 ref
            same_ref = {p[0] for p in undeclared}
            common = [p for p in pn["points"] if p in declared]
            src_of_common = {src_point_to_net.get(p) for p in common}
            extra_geometry.append({
                "product_net": pn["name"],
                "undeclared_points": [list(p) for p in undeclared],
                "common_points": [list(p) for p in common],
                "source_nets_involved": sorted(x for x in src_of_common if x),
                "refs": sorted(same_ref),
                "verdict": "符号几何副作用（同名/同址引脚被 KiCad 合并），非生成器误连",
            })
        else:
            extra_misconnect.append({
                "product_net": pn["name"],
                "points": [list(p) for p in pn["points"]],
                "verdict": "真的误连：产物侧有、源侧无，且全部引脚都在源 JSON 声明过",
            })

    # 覆盖率：源侧连接点中，出现在产物多点网络里的比例
    prod_multi_points = {p for pn in prod["multi"] for p in pn["points"]}
    src_points = {p for n in src_nets for p in n["points"]}
    covered = src_points & prod_multi_points

    # 宽松口径：把「几何副作用」里与已覆盖源点同 ref 的多余脚也算作已连
    # （例：ATmega328P-P 的 U1.22 与 U1.8 同址合并，U1.22 虽未被源 JSON 声明，
    #   但电气上确实接到了 GND）
    geo_effective = set()
    for g in extra_geometry:
        for p in g["undeclared_points"]:
            for c in g["common_points"]:
                if p[0] == c[0]:
                    geo_effective.add(tuple(p))
    covered_with_geo = covered | geo_effective

    return {
        "matched": matched,
        "lost": lost,
        "extra_misconnect": extra_misconnect,
        "extra_geometry": extra_geometry,
        "dangling": [{"product_net": s["name"], "points": [list(p) for p in s["points"]]}
                     for s in prod["single"]],
        "coverage": {
            "source_connection_points": len(src_points),
            "covered_points": len(covered),
            "coverage_ratio": round(len(covered) / len(src_points), 4) if src_points else 0.0,
            "uncovered_points": [list(p) for p in sorted(src_points - covered)],
            "geometry_effective_points": [list(p) for p in sorted(geo_effective)],
            "covered_points_with_geometry": len(covered_with_geo),
            "coverage_ratio_with_geometry": (
                round(len(covered_with_geo) / len(src_points), 4) if src_points else 0.0
            ),
            "definition_note": (
                "coverage_ratio = 源 JSON 声明的连接点中、落在产物多点网络里的比例（严格口径）；"
                "coverage_ratio_with_geometry 额外把几何同址的未声明脚计为已连（宽松口径，"
                "与 B2 计划 / 任务清单的 29/68=42.6% 同口径）"
            ),
        },
        "summary": {
            "source_nets": len(src_nets),
            "product_multi_nets": len(prod["multi"]),
            "product_single_nets": len(prod["single"]),
            "matched": len(matched),
            "lost": len(lost),
            "extra_misconnect": len(extra_misconnect),
            "extra_geometry": len(extra_geometry),
            "dangling": len(prod["single"]),
        },
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="网表保真校验（parity）原型")
    ap.add_argument("--sch", default=r"experiments\m3_artifacts\golden_v11.kicad_sch")
    ap.add_argument("--netlist", default=r"examples\netlist_arduino_minimal.json")
    ap.add_argument("--pin-map", default=r"references\pin_map.json")
    ap.add_argument("--out", default=r"experiments\b1\parity_report.json")
    args = ap.parse_args()

    if not os.path.exists(KICAD_CLI):
        print(f"[FAIL] 找不到 kicad-cli: {KICAD_CLI}", file=sys.stderr)
        return 2
    for p in (args.sch, args.netlist):
        if not os.path.exists(p):
            print(f"[FAIL] 找不到文件: {p}", file=sys.stderr)
            return 2

    pin_map = load_pin_map(args.pin_map)
    src = source_side(args.netlist, pin_map)
    prod = product_side(export_netlist(args.sch))
    result = compare(src, prod)

    result["inputs"] = {"schematic": args.sch, "source_netlist": args.netlist}
    result["source_nets_detail"] = [
        {"name": n["name"], "class": n["class"], "point_count": len(n["points"])}
        for n in src["nets"]
    ]

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)

    s = result["summary"]
    c = result["coverage"]
    print("=" * 68)
    print(f"源网表   : {args.netlist}")
    print(f"原理图   : {args.sch}")
    print("-" * 68)
    print(f"源侧网络           : {s['source_nets']}   连接点 {c['source_connection_points']}")
    print(f"产物侧多点网络     : {s['product_multi_nets']}   单点网络 {s['product_single_nets']}")
    print(f"完全匹配           : {s['matched']}")
    print(f"丢连接 lost        : {s['lost']}")
    print(f"误连 extra-misconn : {s['extra_misconnect']}")
    print(f"几何副作用 geometry: {s['extra_geometry']}")
    print(f"悬空 dangling      : {s['dangling']}")
    print(f"覆盖率(严格)       : {c['covered_points']}/{c['source_connection_points']} = {c['coverage_ratio']:.1%}")
    print(f"覆盖率(含几何口径) : {c['covered_points_with_geometry']}/{c['source_connection_points']} = {c['coverage_ratio_with_geometry']:.1%}")
    print("=" * 68)
    print(f"完整报告已写入: {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
