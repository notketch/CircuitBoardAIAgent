"""check_parity.py — 网表保真闸门（B2 闸门 2）

用途
----
把生成的原理图**反向导出网表**，与源 JSON 比对，确认「该连的都连上了、不该连的没连上」。

为什么是薄适配层而不是重新实现
------------------------------
A2 已在 `scripts/parity_check.py` 实现了完整的 parity 引擎：
- 源侧按**引脚集合的连通分量**归一化（不是按网名 —— KiCad 局部 label 的网名带 `/` 前缀）
- 三级引脚解析（`pin_aliases.json` → `pin_map.json` → 动态符号库）
- 同名多引脚展开（U1.GND → 8+22，源 68 点 → 展开 71 点）
- 差集四档：`lost` / `extra-misconnect` / `extra-geometry` / `dangling`

本模块**只做适配**：把 A2 的返回结构整理成 B2 分层器要的形态，并补一条
「产物侧引脚 → 所属网络」的索引，供分层器判断某条 ERC 违规涉及哪些引脚。

B2 计划（§3 决策 B）与 A2 的口径**已统一**，不存在两套算法。

用法
----
    python scripts/check_parity.py --sch <原理图.kicad_sch> --netlist <源.json>
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import parity_check  # noqa: E402  (A2 的 parity 引擎，本模块不重复实现)


def check(sch_path: Path, netlist: dict, xml_path: Path | None = None) -> dict[str, Any]:
    """跑一次 parity 校验，返回 B2 分层器可消费的规范化结果。

    返回:
        {
          "status": "PASS" | "DIFF",
          "matched": [...], "lost": [...],
          "extra_misconnect": [...], "extra_geometry": [...],
          "dangling": [...],
          "src_net_count": int, "src_point_count": int,
          "prod_multi_count": int, "prod_point_count": int,
          "src_net_class": {网名: class},       # ← B2 分层器需要：判断 lost 网络是电源还是信号
          "point_net": {(ref, pin): 网名},      # ← B2 分层器需要：违规引脚落在哪个源网络
        }
    """
    tmpdir = None
    try:
        if xml_path is not None:
            xml = xml_path
        else:
            tmpdir = tempfile.mkdtemp(prefix="parity_")
            xml = Path(tmpdir) / "netlist.xml"
            parity_check.export_netlist(sch_path, xml)

        src = parity_check.source_side(netlist)
        prod = parity_check.product_side(xml)
        result = parity_check.compare(src, prod)
    finally:
        if tmpdir:
            shutil.rmtree(tmpdir, ignore_errors=True)

    # 补两样分层器需要、而 A2 compare() 未返回的索引
    src_net_class = {n["name"]: n["class"] for n in src["nets"]}
    point_net: dict[tuple[str, str], str] = {}
    for n in src["nets"]:
        for p in n["points"]:
            point_net[p] = n["name"]

    diff_count = len(result["lost"]) + len(result["extra_misconnect"])
    result["status"] = "PASS" if diff_count == 0 else "DIFF"
    result["src_net_class"] = src_net_class
    result["point_net"] = {f"{k[0]}.{k[1]}": v for k, v in point_net.items()}
    return result


def check_files(sch_path: str, netlist_path: str) -> dict[str, Any]:
    """便捷入口：从文件读网表 JSON 再校验。"""
    netlist = json.loads(Path(netlist_path).read_text(encoding="utf-8"))
    return check(Path(sch_path), netlist)


def summarize(result: dict[str, Any]) -> str:
    """一行摘要，供日志与控制台共用。"""
    return (
        f"parity={result['status']} "
        f"matched={len(result['matched'])} lost={len(result['lost'])} "
        f"misconnect={len(result['extra_misconnect'])} "
        f"geometry={len(result['extra_geometry'])} dangling={len(result['dangling'])}"
    )


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="check_parity.py", description="网表保真闸门（B2）")
    ap.add_argument("--sch", required=True, help="原理图 .kicad_sch")
    ap.add_argument("--netlist", required=True, help="源网表 JSON")
    ap.add_argument("--json-out", default="", help="结果写出路径")
    args = ap.parse_args(argv)

    sch, nl = Path(args.sch), Path(args.netlist)
    if not sch.is_file() or not nl.is_file():
        print(f"[E-PARITY] 文件不存在: {sch} / {nl}", file=sys.stderr)
        return 2
    try:
        result = check_files(str(sch), str(nl))
    except Exception as exc:  # noqa: BLE001
        print(f"[E-PARITY] {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2

    print(summarize(result))
    for item in result["lost"]:
        print(f"  [LOST] 源网 {item['source_net']}(class={item.get('class')}) "
              f"期望 {item['expected']}")
    for item in result["extra_misconnect"]:
        print(f"  [EXTRA-MISCONNECT] 产物网 {item['product_net']} 点集 {item['points']} "
              f"源侧分属 {item['source_nets']}")
    if args.json_out:
        Path(args.json_out).write_text(
            json.dumps(result, ensure_ascii=False, indent=2, default=list), encoding="utf-8")
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
