"""parity_check.py — 网表保真校验（A2 步骤 4）

用途
----
把生成的原理图**反向导出网表**，与源 JSON 比对，确认「该连的都连上了、不该连的没连上」。
这是 A2 的第二条机器闸门（第一条是 ERC）。

为什么按「引脚集合的连通分量」比对，而不是按网名
------------------------------------------------
KiCad 导出网表时，**局部 label 的网名会带 sheet 路径前缀**（如 `/USBDP`、`/RESET`），
而电源网的网名取自 power 符号的 value 字段（无前缀）。
若按网名比对，信号网会全部「对不上」—— 这是**命名规范化差异**，不是连线错误。

真正要校验的是**电气连接关系**：同一网络上的引脚集合是否完全一致。
→ 比对键 = `frozenset[(ref, pin), ...]`。

差集四档（沿用支线 B 的口径，见 B2_执行计划 §3 决策 B）
--------------------------------------------------
| 类别 | 定义 | 归属 |
|---|---|---|
| `lost` | 源侧某网络的所有引脚，在产物侧没有全部落在同一网 | 真丢连接 → 生成器缺陷 |
| `extra-misconnect` | 产物侧某网络含 ≥2 个**源侧已声明**引脚，且源侧它们不在同一网络 | 真误连 → 生成器缺陷 |
| `extra-geometry` | 产物侧某网络含**源侧未声明**的引脚 | 符号几何副作用（如 U1.22 与 U1.8 同址被 KiCad 合并），**不是生成器缺陷** |
| `dangling` | 产物侧的单点网络（源侧该引脚存在，但没接进任何网络） | 丢连接 |

用法
----
    python scripts/parity_check.py <原理图.kicad_sch> <网表.json> [--xml <导出的.xml>]

退出码
------
    0  完全一致
    1  存在差异（逐条打印）
    2  运行错误（文件缺失 / 导出失败）
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from pin_resolver import resolve_pin_numbers  # noqa: E402

KICAD_CLI_CANDIDATES = [r"D:\KiCad8\bin\kicad-cli.exe", r"D:\KiCad\bin\kicad-cli.exe"]


def find_kicad_cli() -> str | None:
    import os

    env = os.environ.get("KICAD_CLI")
    if env and (shutil.which(env) or Path(env).is_file()):
        return env
    for cand in KICAD_CLI_CANDIDATES:
        if Path(cand).is_file():
            return cand
    return shutil.which("kicad-cli")


def export_netlist(sch_path: Path, out_xml: Path) -> None:
    cli = find_kicad_cli()
    if not cli:
        raise RuntimeError("找不到 kicad-cli；请设置 KICAD_CLI 环境变量")
    cmd = [cli, "sch", "export", "netlist", "--format", "kicadxml", "--output", str(out_xml), str(sch_path)]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if not out_xml.is_file():
        raise RuntimeError(f"导出网表失败（exit={proc.returncode}）: {proc.stderr[-300:]}")


def source_side(netlist: dict) -> dict[str, Any]:
    """源侧：把 JSON 的功能引脚名展开成 (ref, pin_number) 集合。"""
    symbols = {c["id"]: c["symbol"] for c in netlist["components"]}
    nets: list[dict] = []
    declared: set[tuple[str, str]] = set()
    for net in netlist["nets"]:
        points: set[tuple[str, str]] = set()
        for conn in net["connections"]:
            ref = conn["ref"]
            for number in resolve_pin_numbers(symbols[ref], conn["pin"]):
                points.add((ref, number))
                declared.add((ref, number))
        nets.append({"name": net["name"], "class": net.get("class", "signal"), "points": points})
    return {"nets": nets, "declared": declared}


def product_side(xml_path: Path) -> dict[str, Any]:
    """产物侧：解析导出的 kicadxml 网表。"""
    root = ET.parse(xml_path).getroot()
    nets_el = root.find("nets")
    multi: list[dict] = []
    single: list[dict] = []
    if nets_el is None:
        return {"multi": multi, "single": single}
    for net in nets_el.findall("net"):
        name = net.get("name") or ""
        points = {(n.get("ref"), n.get("pin")) for n in net.findall("node") if n.get("ref")}
        entry = {"name": name, "points": points}
        if len(points) >= 2:
            multi.append(entry)
        else:
            single.append(entry)
    return {"multi": multi, "single": single}


def compare(src: dict[str, Any], prod: dict[str, Any]) -> dict[str, Any]:
    """两侧比对，产出四档差集。"""
    src_nets = src["nets"]
    declared = src["declared"]

    # 源侧：连接点 → 所属网络
    point_to_net: dict[tuple[str, str], str] = {}
    for n in src_nets:
        for p in n["points"]:
            point_to_net[p] = n["name"]

    prod_by_points = {frozenset(n["points"]): n for n in prod["multi"]}
    matched: list[dict] = []
    lost: list[dict] = []
    consumed: set[frozenset] = set()

    # ---- 源侧每个网络都要在产物侧找到完全相同的引脚集合 ----
    for n in src_nets:
        key = frozenset(n["points"])
        if key in prod_by_points:
            matched.append(
                {
                    "source_net": n["name"],
                    "class": n["class"],
                    "product_net": prod_by_points[key]["name"],
                    "points": sorted(n["points"]),
                }
            )
            consumed.add(key)
        else:
            # 被拆散：产物侧该网络的引脚分散在多个网里
            covering = []
            for pm in prod["multi"]:
                overlap = pm["points"] & n["points"]
                if overlap:
                    covering.append({"product_net": pm["name"], "covered": sorted(overlap)})
            lost.append(
                {
                    "source_net": n["name"],
                    "class": n["class"],
                    "expected": sorted(n["points"]),
                    "covering": covering,
                }
            )

    # ---- 产物侧多出来的网络 ----
    extra_misconnect: list[dict] = []
    extra_geometry: list[dict] = []
    for pm in prod["multi"]:
        key = frozenset(pm["points"])
        if key in consumed:
            continue
        declared_here = {p for p in pm["points"] if p in declared}
        undeclared_here = {p for p in pm["points"] if p not in declared}
        if len(declared_here) >= 2:
            # 源侧已声明的引脚同处一网 —— 检查源侧它们是否真的同网
            src_nets_of = {point_to_net.get(p) for p in declared_here}
            if len(src_nets_of) > 1:
                extra_misconnect.append(
                    {
                        "product_net": pm["name"],
                        "points": sorted(pm["points"]),
                        "source_nets": sorted(x for x in src_nets_of if x),
                    }
                )
            else:
                # 源侧同网但引脚集合不完全相同 → 部分丢失
                lost.append(
                    {
                        "source_net": next(iter(src_nets_of)) if src_nets_of else "?",
                        "class": "signal",
                        "expected": sorted(declared_here),
                        "covering": [{"product_net": pm["name"], "covered": sorted(declared_here)}],
                    }
                )
        elif undeclared_here:
            extra_geometry.append(
                {"product_net": pm["name"], "points": sorted(pm["points"]), "undeclared": sorted(undeclared_here)}
            )
        else:
            extra_geometry.append({"product_net": pm["name"], "points": sorted(pm["points"]), "undeclared": []})

    # ---- 产物侧单点网络 = dangling ----
    dangling = []
    for ps in prod["single"]:
        p = next(iter(ps["points"])) if ps["points"] else ("?", "?")
        dangling.append({"product_net": ps["name"], "point": list(p), "declared": p in declared})

    return {
        "matched": matched,
        "lost": lost,
        "extra_misconnect": extra_misconnect,
        "extra_geometry": extra_geometry,
        "dangling": dangling,
        "src_net_count": len(src_nets),
        "prod_multi_count": len(prod["multi"]),
        "src_point_count": sum(len(n["points"]) for n in src_nets),
        "prod_point_count": sum(len(n["points"]) for n in prod["multi"]),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="parity_check.py", description="网表保真校验（A2）")
    ap.add_argument("sch", help="原理图 .kicad_sch")
    ap.add_argument("netlist", help="源网表 JSON")
    ap.add_argument("--xml", default="", help="已导出的 kicadxml（不给则现导）")
    ap.add_argument("--json-out", default="", help="把结果写成 JSON")
    args = ap.parse_args(argv)

    sch = Path(args.sch)
    nl = Path(args.netlist)
    if not sch.is_file():
        print(f"[E-PARITY] 原理图不存在: {sch}", file=sys.stderr)
        return 2
    if not nl.is_file():
        print(f"[E-PARITY] 网表 JSON 不存在: {nl}", file=sys.stderr)
        return 2

    tmpdir = None
    try:
        if args.xml:
            xml_path = Path(args.xml)
        else:
            tmpdir = tempfile.mkdtemp(prefix="parity_")
            xml_path = Path(tmpdir) / "netlist.xml"
            export_netlist(sch, xml_path)

        netlist = json.loads(nl.read_text(encoding="utf-8"))
        src = source_side(netlist)
        prod = product_side(xml_path)
        result = compare(src, prod)
    except Exception as exc:  # noqa: BLE001
        print(f"[E-PARITY] {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    finally:
        if tmpdir:
            shutil.rmtree(tmpdir, ignore_errors=True)

    diff_count = len(result["lost"]) + len(result["extra_misconnect"])
    passed = diff_count == 0

    if passed:
        print(
            f"PARITY PASS: {result['src_net_count']} nets, "
            f"{result['src_point_count']} pin-level connections, 0 diffs"
        )
    else:
        print(f"PARITY DIFF: {result['src_net_count']} nets, {result['src_point_count']} pin-level connections")
        for item in result["lost"]:
            print(f"  [LOST] 源网 {item['source_net']} 期望 {item['expected']}")
            for c in item["covering"]:
                print(f"         被 {c['product_net']} 部分覆盖 {c['covered']}")
        for item in result["extra_misconnect"]:
            print(f"  [EXTRA-MISCONNECT] 产物网 {item['product_net']} 点集 {item['points']} 源侧分属 {item['source_nets']}")
    if result["extra_geometry"]:
        print(f"  [EXTRA-GEOMETRY] {len(result['extra_geometry'])} 个（符号几何副作用，非生成器缺陷）")
    if result["dangling"]:
        print(f"  [DANGLING] {len(result['dangling'])} 个单点网络")

    if args.json_out:
        Path(args.json_out).write_text(
            json.dumps(result, ensure_ascii=False, indent=2, default=list), encoding="utf-8"
        )
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
