"""inject_defect.py — 受控缺陷注入（B2 步骤 8 的执行器）

为什么需要注入
--------------
B2 的验收标准是「**能自动完成「报错 → 修正 → 通过」的闭环**」。
但真实工程里能自动修的缺陷极少 —— 真实缺陷多半是**布线层**（改网表修不了），
所以「闭环跑通」的证据只能来自**受控注入**：注入一个已知缺陷，
看闭环能不能自己把它找出来并修掉。

注入的三个层次（实测决定，不是拍脑袋）
--------------------------------------
B2_执行计划 §4 步骤 8 原本设计了 4 类缺陷，但那份计划写于 **A2 交付之前**，
当时的基线是「黄金图」——一个本身就有 89 条 ERC 违规的旧产物。
A2 交付后，基线换成了 ERC 零违规的生成器，**缺陷的可达路径完全变了**，
必须重新实测（见 `scripts/probe_defects.py` 与 `scripts/probe_sch_defects.py`）。

实测结论：

| 层 | 注入方式 | 实测 ERC | 实测 parity | 期望闭环行为 |
|---|---|---|---|---|
| **L2 电气层** | 网表 JSON：把电源网 class 改成 signal | `power_pin_not_driven`(error) | PASS | ✅ 喂 LLM → 修好 → PASS |
| **L2 语义层** | 网表 JSON：UART TX/RX 对调 | **ERC 0 条** | PASS | ✅ 靠 H-Lint 抓 → LLM 修 → PASS |
| **L1 布线层** | 原理图：插入悬空线段 | `wire_dangling`(error) | PASS | ⛔ 挂起，**不喂 LLM** |
| **L3 意图层** | 原理图：删掉一根连线 | `pin_not_connected`×2 | DIFF | ⛔ 挂起，**不喂 LLM** |

⚠️ 两个重要的实测结论（推翻了计划里的部分预期）：

1. **「网表 JSON 层」的 disconnect / 重复位号缺陷无法注入**：
   A2 的生成器在渲染前就检查网表不变量 I5（同一引脚不得出现在两个网络），
   这类缺陷会被生成器**直接拒绝**（退出码 4），根本走不到 ERC。
   → 它们不是「ERC 抓不到」，而是「更早的一道闸门抓到了」。

2. **UART 回环缺陷 ERC 报 0 条** —— 只有 H-Lint H2 抓得到。
   → 实证了 M3 的结论「**ERC 治不了接对了没有**」，也是 B2 必须把
   H-Lint/C-Lint 作为提示词**主料**的直接理由。

用法
----
    python scripts/inject_defect.py --spec experiments/b2/defects/<case>.json \
        --out-dir experiments/b2/injected/<case>
"""

from __future__ import annotations

import argparse
import copy
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

BASE_NETLIST = ROOT / "examples" / "netlist_arduino_minimal.json"

# ── 网表 JSON 层注入器 ──────────────────────────────────────────────────
def inj_power_class_to_signal(nl: dict) -> str:
    """L2 电气层：把 AVCC 网的 class 从 power 改成 signal。

    效果：A2 对 signal 类网用局部 label 而非 power 符号 → 该网上的
    U1.AVCC（power_in）失去 power_out 驱动 → ERC 报 `power_pin_not_driven`。
    修法：把 class 改回 power（纯网表语义修正，不需要动布线）。
    """
    for net in nl["nets"]:
        if net["name"] == "AVCC":
            net["class"] = "signal"
            net["notes"] = "注入缺陷：电源网被误标为 signal，导致 power_in 脚失去驱动"
            return "把 AVCC 网 class: power → signal"
    raise RuntimeError("找不到 AVCC 网")


def inj_uart_loopback(nl: dict) -> str:
    """L2 语义层：对调 U2.TXD / U2.RXD 的连接（形成回环，未交叉）。

    效果：ERC **报 0 条**（信号连接本身合法），只有 H-Lint H2 抓得到。
    修法：把 TXD/RXD 的连接改回交叉。
    """
    for net in nl["nets"]:
        if net["name"] == "NET_U1_PD0":
            for c in net["connections"]:
                if c["ref"] == "U2" and c.get("pin_number") == "1":
                    c["pin"], c["pin_number"] = "RXD", "5"
        if net["name"] == "NET_U1_PD1":
            for c in net["connections"]:
                if c["ref"] == "U2" and c.get("pin_number") == "5":
                    c["pin"], c["pin_number"] = "TXD", "1"
    nl.setdefault("design_notes", []).append("注入缺陷：UART TX/RX 对调成回环")
    return "对调 U2.TXD / U2.RXD 的连接（UART 回环）"


def inj_duplicate_ref(nl: dict) -> str:
    """L2 电气层：把 C12 的位号改成 C1（重复位号）。

    效果：A2 的生成器会在渲染前被 I5 拦住（退出码 4）——
    **这说明重复位号在更早的闸门就被挡住了**，走不到 ERC。
    """
    c12 = next(c for c in nl["components"] if c["id"] == "C12")
    c12["id"] = "C1"
    for net in nl["nets"]:
        for conn in net["connections"]:
            if conn["ref"] == "C12":
                conn["ref"] = "C1"
    return "把 C12 的位号改成 C1（与已存在的 C1 重复）"


def inj_disconnect(nl: dict) -> str:
    """L3 意图层候选：删掉 C11.1 与 NET_U1_AREF 的连接（断开去耦一端）。

    效果：A2 会给「源 JSON 未声明的引脚」打 no_connect → ERC 可能无新增违规，
    但 parity 报 lost。**改网表解决不了**（因为网表本身已经是这样了）。
    """
    for net in nl["nets"]:
        if net["name"] == "NET_U1_AREF":
            for conn in list(net["connections"]):
                if conn["ref"] == "C11":
                    net["connections"].remove(conn)
                    net["connections"].append({"ref": "C12", "pin": "1", "pin_number": "1"})
                    for g in nl["nets"]:
                        if g["name"] == "GND":
                            g["connections"] = [
                                c for c in g["connections"]
                                if not (c["ref"] == "C12" and c.get("pin_number") == "2")
                            ]
                    return "删掉 C11.1 与 NET_U1_AREF 的连接（断开去耦电容一端）"
    raise RuntimeError("找不到 NET_U1_AREF 网")


NETLIST_INJECTORS = {
    "power_class_to_signal": inj_power_class_to_signal,
    "uart_loopback": inj_uart_loopback,
    "duplicate_ref": inj_duplicate_ref,
    "disconnect": inj_disconnect,
}


# ── 原理图层注入器 ──────────────────────────────────────────────────────
def inj_stray_wire(text: str) -> tuple[str, str]:
    """L1 布线层：插入一段两端都不落引脚的悬空线。"""
    stray = (
        "\t(wire\n\t\t(pts\n\t\t\t(xy 10.16 10.16) (xy 20.32 10.16)\n\t\t)\n"
        "\t\t(stroke\n\t\t\t(width 0)\n\t\t\t(type default)\n\t\t)\n"
        "\t\t(uuid \"00000000-0000-5000-9000-00000000d001\")\n\t)\n"
    )
    idx = text.find("\t(wire\n")
    if idx < 0:
        raise RuntimeError("原理图里找不到 wire 节点")
    return text[:idx] + stray + text[idx:], "插入一段悬空线（两端都不在引脚上）"


def inj_break_connection(text: str) -> tuple[str, str]:
    """L3 意图层：删掉一根真正的连线（让该网散成单点）。"""
    m = re.search(r"\t\(wire\n\t\t\(pts\n.*?\n\t\t\)\n.*?\n\t\)\n", text, re.S)
    if not m:
        raise RuntimeError("原理图里找不到 wire 节点")
    return text[:m.start()] + text[m.end():], "删掉原理图中的第一根连线（制造 lost 连接）"


SCH_INJECTORS = {
    "stray_wire": inj_stray_wire,
    "break_connection": inj_break_connection,
}


def apply_netlist_defect(netlist: dict, kind: str) -> tuple[dict, str]:
    """按名字施加一个网表 JSON 层缺陷。"""
    if kind not in NETLIST_INJECTORS:
        raise KeyError(f"未知的网表缺陷类型: {kind}（可用: {list(NETLIST_INJECTORS)}）")
    nl = copy.deepcopy(netlist)
    desc = NETLIST_INJECTORS[kind](nl)
    return nl, desc


def apply_sch_defect(sch_text: str, kind: str) -> tuple[str, str]:
    """按名字施加一个原理图层缺陷。"""
    if kind not in SCH_INJECTORS:
        raise KeyError(f"未知的原理图缺陷类型: {kind}（可用: {list(SCH_INJECTORS)}）")
    return SCH_INJECTORS[kind](sch_text)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="inject_defect.py", description="受控缺陷注入（B2）")
    ap.add_argument("--netlist", default=str(BASE_NETLIST), help="基线网表 JSON")
    ap.add_argument("--netlist-defect", default="", help="网表层缺陷类型")
    ap.add_argument("--sch-defect", default="", help="原理图层缺陷类型")
    ap.add_argument("--out-dir", required=True, help="产物目录")
    ap.add_argument("--regen", default="", help="重新生成原理图的命令模板")
    args = ap.parse_args(argv)

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    base = json.loads(Path(args.netlist).read_text(encoding="utf-8"))

    netlist = base
    notes: list[str] = []
    if args.netlist_defect:
        netlist, desc = apply_netlist_defect(base, args.netlist_defect)
        notes.append(f"[网表层] {desc}")

    nl_path = out_dir / "injected_netlist.json"
    nl_path.write_text(json.dumps(netlist, ensure_ascii=False, indent=2), encoding="utf-8")

    sch_path = out_dir / "injected.kicad_sch"
    if args.sch_defect:
        # 先生成干净原理图，再在原理图上注入
        gen_cmd = args.regen or (
            f'"{sys.executable}" "{ROOT / "scripts" / "json_to_sch.py"}" '
            f'--json "{nl_path}" --out "{sch_path}" --format sch --quiet')
        proc = subprocess.run(gen_cmd, shell=True, capture_output=True, text=True,
                              encoding="utf-8", errors="replace")
        if proc.returncode != 0 or not sch_path.is_file():
            print(f"[E-INJECT] 生成基线原理图失败 exit={proc.returncode}\n"
                  f"{(proc.stderr or '')[-500:]}", file=sys.stderr)
            return 2
        text = sch_path.read_text(encoding="utf-8")
        text, desc = apply_sch_defect(text, args.sch_defect)
        sch_path.write_text(text, encoding="utf-8")
        notes.append(f"[原理图层] {desc}")

    manifest = {
        "base_netlist": args.netlist,
        "netlist_defect": args.netlist_defect,
        "sch_defect": args.sch_defect,
        "injected_netlist": str(nl_path),
        "injected_sch": str(sch_path) if sch_path.is_file() else "",
        "notes": notes,
    }
    (out_dir / "injection_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"注入完成: {out_dir}")
    for n in notes:
        print(f"  {n}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
