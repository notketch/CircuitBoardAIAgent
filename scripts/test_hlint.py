#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""H-Lint 规则的回归测试（每条规则必须有正例不报、反例必报）。

为什么需要这个文件
------------------
H-Lint 本身是「机器化的主观判断」。如果规则写错了，
它会**自信地给出错误结论**——本轮就真实发生过两次：

  · H2 早期版本把「RX 接 TX（正确的交叉）」判成错误，
    黄金样例都被误报；
  · H5 早期版本在「电源网只有 1 个连接点」时提前 return，
    导致 AVCC 悬空这类真实错误被漏掉。

所以「规则也要被人工核对」不是口号，这个文件就是它的落地形式：
**每次改规则，先跑这个测试；测试不过，不许提交。**

用法：
    python scripts/test_hlint.py
"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from hlint import NetlistIndex, check_h  # noqa: E402

# 注意：examples/netlist_arduino_minimal.json 已于 2026-11-25 替换为 v1.1 修正版（M3），
# 修正前的旧版备份在 experiments/m3_artifacts/netlist_golden_v1.0_before_fix.json
GOLDEN = ROOT / "examples" / "netlist_arduino_minimal.json"          # 交付版（= v1.1 修正版）
FIXED = ROOT / "experiments" / "m3_artifacts" / "netlist_golden_v11.json"
GOLDEN_BEFORE_FIX = ROOT / "experiments" / "m3_artifacts" / "netlist_golden_v1.0_before_fix.json"


def load(p: Path) -> dict:
    return json.loads(p.read_text(encoding="utf-8"))


def hits(nl: dict) -> set:
    """返回该网表命中的 H 规则集合（只看 error 级）。"""
    hs = check_h(NetlistIndex(nl))
    from hlint import H_RULE_SEVERITY
    return {k for k, (ok, m) in hs.items() if m and H_RULE_SEVERITY.get(k) == "error"}


def build_cases() -> list[tuple[str, dict, set, str]]:
    """构造 (用例名, 网表, 期望命中的规则, 说明) 列表。"""
    base = load(GOLDEN_BEFORE_FIX)   # 修正前（含 4 处 error 级错误）
    fixed = load(FIXED)
    delivered = load(GOLDEN)         # 交付版 examples/（应与 FIXED 等价）
    cases: list[tuple[str, dict, set, str]] = []

    # ---------- 基准 ----------
    # 修正前的黄金样例：含 3 处真实错误（H4 晶振、H5 AVCC 悬空、H6 AREF 缺失）
    # 修正前的黄金样例：含 4 处真实 error 级错误
    #   H4  晶振频率错（FT232RL 配 16MHz）
    #   H5  AVCC 无电源来源
    #   H9  3V3OUT 未去耦（datasheet 强制 100nF）
    #   H10 TEST 未接地（datasheet 强制接地）
    cases.append((
        "基准·修正前黄金样例", copy.deepcopy(base), {"H4", "H5", "H9", "H10"},
        "修正前样例的 4 处 error 级电气错误",
    ))
    # 修正后的黄金样例：应当零 error 级命中
    cases.append((
        "基准·修正后黄金样例", copy.deepcopy(fixed), set(),
        "全部电气错误已修掉，应零 error 命中",
    ))
    # 交付版黄金样例（examples/，2026-11-25 起为 v1.1 修正版）：同样应零 error 级命中
    cases.append((
        "基准·交付版黄金样例（examples/）", copy.deepcopy(delivered), set(),
        "examples/netlist_arduino_minimal.json 已替换为 v1.1 修正版，应零 error 命中",
    ))

    # ---------- H1 USB 差分对极性接反 ----------
    nl = copy.deepcopy(fixed)
    for n in nl["nets"]:
        if n["name"] == "USBDP":
            n["connections"] = [{"ref": "J1", "pin": "D-", "pin_number": "2"},
                                 {"ref": "U2", "pin": "USBDP", "pin_number": "15"}]
        if n["name"] == "USBDM":
            n["connections"] = [{"ref": "J1", "pin": "D+", "pin_number": "3"},
                                 {"ref": "U2", "pin": "USBDM", "pin_number": "16"}]
    cases.append(("H1 USB D+/D- 极性接反", nl, {"H1"}, "差分对接反必须被抓"))

    # ---------- H2 串口未交叉（RX 接 RX）----------
    nl = copy.deepcopy(fixed)
    for n in nl["nets"]:
        if n["name"] == "NET_U1_PD0":
            n["connections"] = [{"ref": "U1", "pin": "PD0", "pin_number": "2"},
                                 {"ref": "U2", "pin": "RXD", "pin_number": "5"}]
        if n["name"] == "NET_U1_PD1":
            n["connections"] = [{"ref": "U1", "pin": "PD1", "pin_number": "3"},
                                 {"ref": "U2", "pin": "TXD", "pin_number": "1"}]
    cases.append(("H2 串口 TX/RXD 未交叉", nl, {"H2"}, "两端同向必须被抓"))

    # ---------- H3 晶振负载电容取值错 ----------
    nl = copy.deepcopy(fixed)
    for c in nl["components"]:
        if c["id"] in ("C5", "C6", "C7", "C8"):
            c["value"] = "100nF"
    cases.append(("H3 晶振负载电容取去耦值", nl, {"H3"}, "负载电容不能取 100nF"))

    # ---------- H4 晶振频率与芯片不匹配 ----------
    nl = copy.deepcopy(fixed)
    for c in nl["components"]:
        if c["id"] == "Y2":
            c["value"] = "16MHz"
    cases.append(("H4 FT232RL 配 16MHz 晶振", nl, {"H4"}, "FT232RL 只支持 12MHz"))

    # ---------- H5 电源轨无来源 ----------
    # 注意：要同时摘掉 U1.AVCC 与磁珠 FB1，只剩一颗去耦电容，才是真正的「悬空」。
    # 若只摘 U1.AVCC，AVCC 仍经 FB1 从 VCC 取电，属于合法接法，H5 不应报（防误报用例）。
    nl = copy.deepcopy(fixed)
    for n in nl["nets"]:
        if n["name"] == "AVCC":
            n["connections"] = [c for c in n["connections"]
                                if not (c["ref"] in ("U1", "FB1"))]
    cases.append(("H5 AVCC 悬空", nl, {"H5"}, "电源轨必须有来源"))

    # 防误报：只摘 U1.AVCC，AVCC 仍经磁珠从 VCC 取电 —— 不应报 H5
    nl = copy.deepcopy(fixed)
    for n in nl["nets"]:
        if n["name"] == "AVCC":
            n["connections"] = [c for c in n["connections"] if not (c["ref"] == "U1")]
    cases.append(("H5 防误报·AVCC 经磁珠取电", nl, set(),
                  "AVCC 经 FB1 从 VCC 取电是合法接法，不应报"))

    # ---------- H6 AREF 未去耦（warn 级，不计入 error 集合）----------
    nl = copy.deepcopy(fixed)
    for c in nl["components"]:
        if c["id"] == "U1":
            c["pins"] = [p for p in c["pins"] if p["name"] != "AREF"]
    for n in nl["nets"]:
        if n["name"] == "NET_U1_AREF":
            n["connections"] = [c for c in n["connections"] if not (c["ref"] == "U1")]
    cases.append(("H6 AREF 未引出（warn）", nl, set(), "warn 级不计入 error 命中集合"))

    # ---------- H7 I2C 无上拉 ----------
    nl = copy.deepcopy(fixed)
    for c in nl["components"]:
        if c["id"] == "U2":
            c["pins"].append({"number": "30", "name": "SDA"})
    nl["nets"].append({"name": "NET_I2C_SDA", "class": "signal",
                       "connections": [{"ref": "U1", "pin": "PD2"}, {"ref": "U2", "pin": "SDA"}]})
    cases.append(("H7 I2C 无上拉电阻", nl, {"H7"}, "I2C 必须有上拉"))

    # ---------- H8 稳压器输入电压不足 ----------
    # 把 U3.VIN 挪到 3V3OUT（3.3V），而 U3 输出 3.3V → 输入不高于输出+压差
    nl = copy.deepcopy(fixed)
    for n in nl["nets"]:
        if n["name"] == "VCC":
            n["connections"] = [c for c in n["connections"] if c["ref"] != "U3"]
        if n["name"] == "3V3OUT":
            n["connections"].append({"ref": "U3", "pin": "VIN", "pin_number": "3"})
    cases.append(("H8 稳压器输入电压不足", nl, {"H8"}, "输入必须高于输出+压差"))

    # ---------- H9 3V3OUT 未去耦 ----------
    nl = copy.deepcopy(fixed)
    for n in nl["nets"]:
        if n["name"] == "3V3OUT":
            n["connections"] = [c for c in n["connections"] if c["ref"] != "C12"]
    cases.append(("H9 3V3OUT 未接去耦电容", nl, {"H9"}, "datasheet 强制 100nF"))

    # ---------- H10 TEST 未接地 ----------
    nl = copy.deepcopy(fixed)
    for n in nl["nets"]:
        if n["name"] == "GND":
            n["connections"] = [c for c in n["connections"]
                                if not (c["ref"] == "U2" and c["pin"] == "TEST")]
    cases.append(("H10 TEST 未接地", nl, {"H10"}, "datasheet 强制接地"))

    return cases


def main() -> int:
    cases = build_cases()
    print("=" * 72)
    print("H-Lint 规则回归测试")
    print("=" * 72)
    passed = failed = 0
    for name, nl, expect, note in cases:
        got = hits(nl)
        ok = got == expect
        if ok:
            passed += 1
            mark = "PASS"
        else:
            failed += 1
            mark = "FAIL"
        print(f"[{mark}] {name}")
        print(f"        期望 {sorted(expect) or '无'} / 实得 {sorted(got) or '无'}")
        print(f"        {note}")
        if not ok:
            print(f"        ^^^ 差异：多出 {sorted(got - expect)}，缺失 {sorted(expect - got)}")
    print("-" * 72)
    print(f"通过 {passed} / {len(cases)}，失败 {failed}")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
