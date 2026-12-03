"""probe_sch_defects.py — 原理图层缺陷 → ERC 违规类型的实测探针（B2 步骤 8 前置）

为什么单独一个探针
------------------
`probe_defects.py` 测的是**网表 JSON 层**的缺陷注入。但 B2 的三层分类里有两层
是**原理图层**的（L1 布线层 / L3 意图层），它们的可达路径不同：

- L1 = 网表对、KiCad 说没接上 → 典型是「有根线但端点不落栅格」或「悬空线段」
- L3 = 源网表与产物网表对不上 → 典型是「该连的没连」

这两类**改网表 JSON 注入不出来**（改 JSON 只会改设计意图，改不了布线坐标），
必须**改生成出来的 .kicad_sch**。所以要单独实测。

实测结论会写进 `experiments/b2/probe/sch_defect_map.json`，
作为 `drc_classify.py` 分层判据的依据。
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

OUT_DIR = ROOT / "experiments" / "b2" / "probe"
KICAD_CLI = r"D:\KiCad8\bin\kicad-cli.exe"
BASE_SCH = ROOT / "experiments" / "b2" / "probe" / "base.kicad_sch"


def run_erc(sch: Path, workdir: Path) -> tuple[int, dict]:
    tmp = workdir / f"erc_{sch.stem}"
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)
    dst = tmp / sch.name
    shutil.copy2(sch, dst)
    (tmp / f"{sch.stem}.kicad_pro").write_text(
        json.dumps({"board": {}, "meta": {"filename": f"{sch.stem}.kicad_pro", "version": 1},
                    "net_settings": {}, "pcbnew": {}, "schematic": {},
                    "sheets": [], "text_variables": {}}, indent=2),
        encoding="utf-8")
    (tmp / "sym-lib-table").write_text(
        Path(r"D:\KiCad8\share\kicad\template\sym-lib-table")
        .read_text(encoding="utf-8")
        .replace("${KICAD8_SYMBOL_DIR}", r"D:/KiCad8/share/kicad/symbols"),
        encoding="utf-8")
    report = tmp / "erc.json"
    proc = subprocess.run(
        [KICAD_CLI, "sch", "erc", "--format", "json", "--severity-all",
         "--output", str(report), str(dst)],
        capture_output=True, text=True, encoding="utf-8", errors="replace")
    if not report.is_file():
        return proc.returncode, {"total": 0, "by_type": {}, "by_severity": {}}
    data = json.loads(report.read_text(encoding="utf-8"))
    types: Counter[str] = Counter()
    sev: Counter[str] = Counter()
    for sheet in data.get("sheets", []):
        for v in sheet.get("violations", []):
            types[v.get("type") or "?"] += 1
            sev[v.get("severity") or "?"] += 1
    return proc.returncode, {"total": sum(types.values()), "by_type": dict(types),
                             "by_severity": dict(sev)}


# ── 原理图层缺陷注入器 ────────────────────────────────────────────────────
def inject_stray_wire(text: str) -> tuple[str, str]:
    """L1 候选：在原理图里插一段两端都不落栅格的悬空线。

    期望 ERC：`wire_dangling`（悬空线段）。
    """
    stray = (
        "\t(wire\n\t\t(pts\n\t\t\t(xy 10.16 10.16) (xy 20.32 10.16)\n\t\t)\n"
        "\t\t(stroke\n\t\t\t(width 0)\n\t\t\t(type default)\n\t\t)\n"
        "\t\t(uuid \"00000000-0000-5000-9000-00000000d001\")\n\t)\n"
    )
    idx = text.find("\t(wire\n")
    if idx < 0:
        raise RuntimeError("找不到 wire 节点")
    return text[:idx] + stray + text[idx:], "在原理图中插入一段悬空线（两端都不在引脚上）"


def inject_offgrid_wire(text: str) -> tuple[str, str]:
    """L1 候选：把第一根线的起点挪到非栅格坐标（+0.01 mm）。

    期望 ERC：`endpoint_off_grid`。
    """
    m = re.search(r"\(wire\n\t\t\(pts\n\t\t\t\(xy ([\d.]+) ([\d.]+)\) \(xy ([\d.]+) ([\d.]+)\)", text)
    if not m:
        raise RuntimeError("找不到 wire 节点")
    x1 = float(m.group(1))
    new_x1 = x1 + 0.01
    old = m.group(0)
    new = old.replace(f"(xy {m.group(1)} {m.group(2)})", f"(xy {new_x1:.2f} {m.group(2)})", 1)
    return text.replace(old, new, 1), f"把第一根线的起点从 x={x1} 挪到 x={new_x1:.2f}（脱离 1.27mm 栅格）"


def inject_break_connection(text: str) -> tuple[str, str]:
    """L3 候选：删掉一根真正的连线（让该网散成单点）。

    期望 ERC：可能无（KiCad 对孤立引脚若已打 no_connect 则不报）；
    实际效果看 parity：应报 `lost`。
    """
    m = re.search(r"\t\(wire\n\t\t\(pts\n.*?\n\t\t\)\n.*?\n\t\)\n", text, re.S)
    if not m:
        raise RuntimeError("找不到 wire 节点")
    return text[:m.start()] + text[m.end():], "删掉原理图中的第一根连线（制造 lost 连接）"


def inject_label_move(text: str) -> tuple[str, str]:
    """L3 候选：把一个 label 挪走（网还在，但某个引脚接不上）。

    期望 ERC：可能出现 `pin_not_connected`；parity 报 lost。
    """
    m = re.search(r'\(label "USBDP"\n\t\t\(at ([\d.]+) ([\d.]+) 0\)', text)
    if not m:
        raise RuntimeError("找不到 USBDP label")
    x, y = float(m.group(1)), float(m.group(2))
    old = m.group(0)
    new = f'(label "USBDP"\n\t\t(at {x + 50.8:.2f} {y:.2f} 0)'
    return text.replace(old, new, 1), f"把 USBDP 的一个 label 从 ({x}, {y}) 挪到 x+50.8"


INJECTORS = {
    "L1_stray_wire": inject_stray_wire,
    "L1_offgrid_wire": inject_offgrid_wire,
    "L3_break_connection": inject_break_connection,
    "L3_label_move": inject_label_move,
}


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    if not BASE_SCH.is_file():
        print(f"[FAIL] 找不到基线原理图: {BASE_SCH}", file=sys.stderr)
        print("请先跑：python scripts/json_to_sch.py --json examples/netlist_arduino_minimal.json "
              "--out experiments/b2/probe/base.kicad_sch --format sch --quiet", file=sys.stderr)
        return 2

    base_text = BASE_SCH.read_text(encoding="utf-8")
    results: dict[str, dict] = {}

    print("=" * 76)
    print("探针：原理图层缺陷 → ERC 违规类型映射")
    print("=" * 76)

    with tempfile.TemporaryDirectory() as tmpdir:
        workdir = Path(tmpdir)
        # 基线对照
        sch = workdir / "baseline.kicad_sch"
        shutil.copy2(BASE_SCH, sch)
        code, rep = run_erc(sch, workdir)
        results["_baseline"] = {"erc_exit": code, "erc_total": rep["total"],
                                 "erc_by_type": rep["by_type"], "desc": "未注入任何缺陷"}
        print(f"[基线]     ERC {rep['total']} 条  {rep['by_type']}")

        for did, injector in INJECTORS.items():
            try:
                text, desc = injector(base_text)
            except Exception as exc:  # noqa: BLE001
                results[did] = {"inject_error": f"{type(exc).__name__}: {exc}"}
                print(f"[{did}] 注入失败: {exc}")
                continue
            target = workdir / f"{did}.kicad_sch"
            target.write_text(text, encoding="utf-8")
            code, rep = run_erc(target, workdir)
            results[did] = {"desc": desc, "erc_exit": code, "erc_total": rep["total"],
                            "erc_by_type": rep["by_type"], "erc_by_severity": rep["by_severity"]}
            print(f"[{did}] ERC {rep['total']} 条  {rep['by_type']}")
            print(f"          {desc}")

    (OUT_DIR / "sch_defect_map.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print("=" * 76)
    print(f"映射表已写入: {OUT_DIR / 'sch_defect_map.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
