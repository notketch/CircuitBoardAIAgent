"""probe_defects.py — 缺陷 → ERC 违规类型的实测映射表（B2 步骤 8 的前置探针）

为什么需要这个探针
------------------
B2_执行计划 §4 步骤 8 列了 4 类缺陷（D1–D4）并写明了「期望 ERC 类型」。
但那份计划写于 **A2 交付之前**，当时用的生成器是「黄金图」——一个**本身就有布线缺陷**
的旧产物。注入到 JSON 里的缺陷会被那个坏生成器掩盖掉。

现在 A2 已交付，`json_to_sch.py` 会**忠实地把 JSON 渲染出来**：
JSON 说连就画线，JSON 没说连就打 no_connect。
于是「注入缺陷 → 期望 ERC 类型」的映射**必须重新实测**，不能照抄计划里的预期。

本探针的做法
------------
把同一个基线网表（`examples/netlist_arduino_minimal.json`）复制 N 份，
每份注入一种缺陷 → 用 A2 生成原理图 → 跑 `kicad-cli sch erc` → 记录违规类型。

输出 `experiments/b2/probe/defect_map.json`：
    { 缺陷 ID: { 注入描述, 生成退出码, ERC 违规类型分布, 备注 } }

这份映射表是 B2 分层器（`drc_classify.py`）与缺陷注入实验（步骤 8）的**事实依据**。
"""
from __future__ import annotations

import copy
import json
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]  # scripts/ 的上一级 = 仓库根
sys.path.insert(0, str(ROOT / "scripts"))

BASE = ROOT / "examples" / "netlist_arduino_minimal.json"
OUT_DIR = ROOT / "experiments" / "b2" / "probe"
KICAD_CLI = r"D:\KiCad8\bin\kicad-cli.exe"


# ── 缺陷注入器（全部作用于网表 JSON）────────────────────────────────────
# 每个注入器：接收 netlist dict（就地修改），返回人类可读的注入描述。
def inject_avcc_class_signal(nl: dict) -> str:
    """D4 候选：把 AVCC 网的 class 从 power 改成 signal。

    A2 对 `class ∈ {power, ground}` 用 power 符号（POWER_OUT 驱动），
    对其他 class 用局部 label。改成 signal 后该网上只剩 U1.AVCC 一个
    `power_in` 引脚、没有任何 power_out → ERC 应报 `power_pin_not_driven`。

    LLM 可修：把 class 改回 power（纯网表语义修正，不需要动布线）。

    期望 ERC：`power_pin_not_driven`。
    """
    for net in nl["nets"]:
        if net["name"] == "AVCC":
            net["class"] = "signal"
            net["name"] = "NET_AVCC_AS_SIGNAL"
            return "把 AVCC 网 class 改成 signal（并改名），使 power_in 脚失去 power_out 驱动"
    raise RuntimeError("找不到 AVCC 网")


def inject_duplicate_ref(nl: dict) -> str:
    """D3 候选：把 C12 的位号改成已存在的 C1（重复位号）。

    期望 ERC：`duplicate_reference`。
    LLM 可修：把位号改成未占用的新位号。
    """
    c12 = next(c for c in nl["components"] if c["id"] == "C12")
    c12["id"] = "C1"
    for net in nl["nets"]:
        for conn in net["connections"]:
            if conn["ref"] == "C12":
                conn["ref"] = "C1"
    return "把 C12 的位号改成 C1（与已存在的 C1 重复）"


def inject_input_loop(nl: dict) -> str:
    """D2 候选：造一个「只有输入脚、没有驱动源」的网。

    FT232RL 的 RXD(5) 与 TEST(26) 都是 `input` 类型。
    把它们单独连成一个新网（同时把 U2.TEST 从 GND 移走，
    并把 SW1.1 从 RESET 挪到 NET_U1_PD1 以维持各网的 schema 最少 2 连接点）。

    期望 ERC：`pin_not_driven`（输入脚无任何 output/bidirectional 驱动）。
    LLM 可修：把 RXD 挪回有驱动源的网络。

    """
    for net in nl["nets"]:
        if net["name"] == "GND":
            net["connections"] = [c for c in net["connections"] if not (c["ref"] == "U2" and c.get("pin_number") == "26")]
        if net["name"] == "RESET":
            net["connections"] = [c for c in net["connections"] if not (c["ref"] == "SW1" and c.get("pin_number") == "1")]
        if net["name"] == "NET_U1_PD1":
            net["connections"].append({"ref": "SW1", "pin": "1", "pin_number": "1"})
    nl["nets"].append(
        {
            "name": "NET_U2_INPUT_LOOP",
            "class": "signal",
            "connections": [
                {"ref": "U2", "pin": "RXD", "pin_number": "5"},
                {"ref": "U2", "pin": "TEST", "pin_number": "26"},
            ],
            "notes": "注入缺陷：两个 input 脚相连，无驱动源",
        }
    )
    return "新造 NET_U2_INPUT_LOOP：U2.RXD(input) ↔ U2.TEST(input)，无输出驱动"


def inject_disconnect_decoupling(nl: dict) -> str:
    """D1 候选：删掉 C11.1 与 NET_U1_AREF 网的连接（断开去耦电容的一端）。

    A2 会给「源 JSON 未声明的引脚」打 no_connect → ERC 可能**看不到**违规，
    但 parity 会报 `lost`（源侧 2 点的网在产物侧散成单点）。

    这是「生成器侧布线问题」的典型形态：改网表也解决不了。

    期望 ERC：基本无新增；parity：lost=1。
    """
    for net in nl["nets"]:
        if net["name"] == "NET_U1_AREF":
            for conn in list(net["connections"]):
                if conn["ref"] == "C11":
                    net["connections"].remove(conn)
                    # AREF 脚单独成网会违反 schema(minItems=2)，补一个被动件占位
                    net["connections"].append({"ref": "C12", "pin": "1", "pin_number": "1"})
                    # C12.2 同时要离开 GND，否则引脚会被声明在两个网里
                    for g in nl["nets"]:
                        if g["name"] == "GND":
                            g["connections"] = [c for c in g["connections"] if not (c["ref"] == "C12" and c.get("pin_number") == "2")]
                    return "删掉 C11.1 与 NET_U1_AREF 的连接（断开去耦电容一端）"
    raise RuntimeError("找不到 NET_U1_AREF 网")


def inject_similar_labels(nl: dict) -> str:
    """D5 候选：把 USBDP 改名成与 USBDM 形近的名字。

    期望 ERC：`similar_labels`（KiCad 8 是否有此规则需实测）。
    """
    for net in nl["nets"]:
        if net["name"] == "USBDP":
            net["name"] = "USBOP"
            return "把 USBDP 网改名为 USBOP（与 USBDM 形近）"
    raise RuntimeError("找不到 USBDP 网")


def inject_txrx_cross(nl: dict) -> str:
    """D6 候选：把 UART 的 TX/RX 接成回环（TXD↔PD0、RXD↔PD1 不变，
    但把 U2.TXD 与 U2.RXD 对调）→ 形成「RX↔RX / TX↔TX」回环。

    期望 ERC：ERC 未必报错（都是合法信号连接），但 **H-Lint H2 必然报错**。
    这类缺陷说明「ERC 单一闸门不够」，正是 B2 需要 parity + 语义规则的理由。
    """
    for net in nl["nets"]:
        if net["name"] == "NET_U1_PD0":
            for c in net["connections"]:
                if c["ref"] == "U2" and c.get("pin_number") == "1":
                    c["pin"] = "RXD"
                    c["pin_number"] = "5"
        if net["name"] == "NET_U1_PD1":
            for c in net["connections"]:
                if c["ref"] == "U2" and c.get("pin_number") == "5":
                    c["pin"] = "TXD"
                    c["pin_number"] = "1"
    return "对调 U2.TXD / U2.RXD 的连接（UART 回环，非交叉）"


INJECTORS = {
    "D1_disconnect_decoupling": inject_disconnect_decoupling,
    "D2_input_loop": inject_input_loop,
    "D3_duplicate_ref": inject_duplicate_ref,
    "D4_power_class_signal": inject_avcc_class_signal,
    "D5_similar_labels": inject_similar_labels,
    "D6_uart_loopback": inject_txrx_cross,
}


# ── ERC 运行 ──────────────────────────────────────────────────────────────
def run_erc(sch: Path, workdir: Path) -> tuple[int, dict]:
    """在带 .kicad_pro + sym-lib-table 的工作区里跑 ERC，返回 (退出码, 报告)。"""
    tmp = workdir / f"erc_{sch.stem}"
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)
    dst = tmp / sch.name
    shutil.copy2(sch, dst)

    pro = tmp / f"{sch.stem}.kicad_pro"
    pro.write_text(
        json.dumps({"board": {}, "meta": {"filename": pro.name, "version": 1},
                    "net_settings": {}, "pcbnew": {}, "schematic": {},
                    "sheets": [], "text_variables": {}}, indent=2),
        encoding="utf-8",
    )
    table = tmp / "sym-lib-table"
    src_table = Path(r"D:\KiCad8\share\kicad\template\sym-lib-table")
    table.write_text(
        src_table.read_text(encoding="utf-8").replace(
            "${KICAD8_SYMBOL_DIR}", r"D:/KiCad8/share/kicad/symbols"),
        encoding="utf-8",
    )

    report = tmp / "erc.json"
    proc = subprocess.run(
        [KICAD_CLI, "sch", "erc", "--format", "json", "--severity-all",
         "--output", str(report), str(dst)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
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


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    base = json.loads(BASE.read_text(encoding="utf-8"))
    results: dict[str, dict] = {}

    print("=" * 76)
    print("探针：缺陷 → ERC 违规类型映射（基线 = A2 生成器 + 黄金网表）")
    print("=" * 76)

    with tempfile.TemporaryDirectory() as tmpdir:
        workdir = Path(tmpdir)
        for did, injector in INJECTORS.items():
            nl = copy.deepcopy(base)
            try:
                desc = injector(nl)
            except Exception as exc:  # noqa: BLE001
                results[did] = {"inject_error": f"{type(exc).__name__}: {exc}"}
                print(f"[{did}] 注入失败: {exc}")
                continue
            nl_path = workdir / f"{did}.json"
            nl_path.write_text(json.dumps(nl, ensure_ascii=False, indent=2), encoding="utf-8")

            sch = workdir / f"{did}.kicad_sch"
            gen = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "json_to_sch.py"),
                 "--json", str(nl_path), "--out", str(sch), "--format", "sch", "--quiet"],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
            )
            entry: dict = {"desc": desc, "gen_exit": gen.returncode}
            if gen.returncode != 0:
                entry["gen_stderr"] = (gen.stderr or "")[-400:]
                results[did] = entry
                print(f"[{did}] 生成失败 exit={gen.returncode}: {(gen.stderr or '')[-160:].strip()}")
                continue

            code, report = run_erc(sch, workdir)
            entry["erc_exit"] = code
            entry["erc_total"] = report["total"]
            entry["erc_by_type"] = report["by_type"]
            entry["erc_by_severity"] = report["by_severity"]
            results[did] = entry
            print(f"[{did}] ERC {report['total']} 条  {report['by_type']}")
            print(f"          {desc}")

    (OUT_DIR / "defect_map.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("=" * 76)
    print(f"映射表已写入: {OUT_DIR / 'defect_map.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
