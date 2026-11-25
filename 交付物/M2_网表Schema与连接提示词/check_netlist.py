#!/usr/bin/env python3
"""M2 网表校验器
================

一次投入、长期复用。做三件事：

  ① Schema 校验   用 schema/netlist_schema.json 校验                       → L3
  ② 不变量校验     I1-I7（I1/I2/I3 需要同时传入 BOM JSON）                 → L4
  ③ C-Lint 规则    E1-E10 电气规则                                        → L5
  ④ N9 引脚号交叉校验（可选，依赖 references/pin_aliases.json）

使用场景（三个都要支持）：

  # 1) 评测时批量判定 L3/L4/L5
  python scripts/check_netlist.py --json experiments/netlist_runs/v3_C1_3.json \
      --bom examples/bom_arduino_minimal.json

  # 2) 生成人类可读的核对报告（贴进 docs/M2_netlist_report.md）
  python scripts/check_netlist.py --json examples/netlist_arduino_minimal.json \
      --bom examples/bom_arduino_minimal.json --report

  # 3) 作为支线 B 的 DRC 反馈源：只输出失败项，喂给 LLM 修
  python scripts/check_netlist.py --json ... --only-fail

脚本要求（M2 计划 §步骤4）：不依赖 LLM，纯规则，输出确定；
每条规则独立开关（--rules E1,E5），便于消融实验。

退出码：0 = 全部通过；1 = 存在失败项；2 = 输入/用法错误。

作者：主线（AI 辅助生成，模型见 docs/M2_netlist_report.md）
"""

import argparse
import json
import re
import sys
from pathlib import Path

try:
    import jsonschema
except ImportError:
    sys.exit("缺少依赖: pip install jsonschema")

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_FILE = ROOT / "schema" / "netlist_schema.json"
ALIASES_FILE = ROOT / "references" / "pin_aliases.json"

# --------------------------------------------------------------------------- #
# 常量
# --------------------------------------------------------------------------- #

POWER_RESERVED = {"VCC", "+5V", "+3V3", "VBUS", "VBUSB", "AVCC", "3V3OUT"}
GROUND_RESERVED = {"GND", "AGND"}
DECOUPLING_VALUES = {"100nf", "104", "0.1uf", "1uf", "10uf"}
E_RULE_IDS = [f"E{i}" for i in range(1, 11)]
I_RULE_IDS = [f"I{i}" for i in range(1, 8)]

# role 缺失时的名称推断（LLM 输出可能不填 role，规则不能因此失效）
_POWER_NAMES = {"VCC", "AVCC", "VDD", "VBUS", "VIN", "VI", "VOUT", "VO",
                "3V3OUT", "VCCIO", "+5V", "+3V3", "3V3", "5V"}
_GROUND_NAMES = {"GND", "AGND", "VSS"}
_CLOCK_IN_NAMES = {"XTAL1", "OSCI", "XI"}
_CLOCK_OUT_NAMES = {"XTAL2", "OSCO", "XO"}
_RESET_NAMES = {"RESET", "~{RESET}", "RESET#"}
_USB_NAMES = {"USBDP", "USBDM", "D+", "D-", "UD+", "UD-"}


def infer_role(pin_name, role):
    """role 缺失时按引脚名推断。显式 role 优先。"""
    if role:
        return role
    n = (pin_name or "").strip()
    if n.upper() in {x.upper() for x in _POWER_NAMES}:
        return "power"
    if n.upper() in {x.upper() for x in _GROUND_NAMES}:
        return "ground"
    if n.upper() in {x.upper() for x in _CLOCK_IN_NAMES}:
        return "clock_in"
    if n.upper() in {x.upper() for x in _CLOCK_OUT_NAMES}:
        return "clock_out"
    if n.upper() in {x.upper() for x in _RESET_NAMES}:
        return "reset"
    if n in _USB_NAMES:
        return "usb_dp" if n.endswith("+") else "usb_dm"
    return None


def norm_value(v):
    return re.sub(r"[\s]", "", str(v or "")).lower().replace("µ", "u")


# --------------------------------------------------------------------------- #
# 索引构建
# --------------------------------------------------------------------------- #

class NetlistIndex:
    """把网表 JSON 整理成规则好用的索引。"""

    def __init__(self, netlist):
        self.nl = netlist
        self.comps = {}          # id -> component dict
        for c in netlist.get("components", []):
            self.comps[c.get("id")] = c
        self.comp_pins = {}      # id -> {pin_name: pin dict}
        self.pin_role = {}       # (id, pin) -> effective role
        for cid, c in self.comps.items():
            pmap = {}
            for p in c.get("pins", []) or []:
                pmap[p.get("name")] = p
                self.pin_role[(cid, p.get("name"))] = infer_role(
                    p.get("name"), p.get("role"))
            self.comp_pins[cid] = pmap
        self.nets = netlist.get("nets", []) or []
        self.net_conns = {}      # net name -> [(ref, pin)]
        for n in self.nets:
            self.net_conns[n.get("name")] = [
                (c.get("ref"), c.get("pin")) for c in n.get("connections", [])
            ]
        self.conn_net = {}       # (ref, pin) -> net name（首次出现）
        self.conn_count = {}     # (ref, pin) -> 出现次数
        for n in self.nets:
            for c in n.get("connections", []):
                key = (c.get("ref"), c.get("pin"))
                self.conn_count[key] = self.conn_count.get(key, 0) + 1
                self.conn_net.setdefault(key, n.get("name"))
        self.notes_text = " ".join(netlist.get("design_notes", []) or [])

    # ---- 查询辅助 ----
    def role(self, ref, pin):
        return self.pin_role.get((ref, pin))

    def comp_type(self, ref):
        c = self.comps.get(ref) or {}
        return c.get("type")

    def comp_value(self, ref):
        c = self.comps.get(ref) or {}
        return norm_value(c.get("value"))

    def net_class(self, name):
        for n in self.nets:
            if n.get("name") == name:
                return n.get("class")
        return None

    def net_names(self):
        return [n.get("name") for n in self.nets]

    def caps_bridging(self, net_name):
        """返回跨接 net_name 与某个 ground 网的电容 ref 列表。"""
        out = []
        for ref, pin in self.net_conns.get(net_name, []):
            if self.comp_type(ref) != "CAP":
                continue
            other = self._other_pin_net(ref, pin, net_name)
            if other and self.net_class(other) == "ground":
                out.append(ref)
        return out

    def _other_pin_net(self, ref, pin, exclude_net):
        for n in self.nets:
            if n.get("name") == exclude_net:
                continue
            for c in n.get("connections", []):
                if c.get("ref") == ref and c.get("pin") != pin:
                    return n.get("name")
        # 同元件另一引脚可能就在被排除的网里（容差），再宽松找一次
        for n in self.nets:
            if n.get("name") == exclude_net:
                continue
            for c in n.get("connections", []):
                if c.get("ref") == ref:
                    return n.get("name")
        return None

    def nets_with_comp_pin(self, ref, pin):
        return [n.get("name") for n in self.nets
                for c in n.get("connections", [])
                if c.get("ref") == ref and c.get("pin") == pin]


# --------------------------------------------------------------------------- #
# 校验实现
# --------------------------------------------------------------------------- #

def check_schema(netlist):
    """L3：netlist_schema.json 校验。返回 (ok, errors[list[str]])。"""
    schema = json.loads(SCHEMA_FILE.read_text(encoding="utf-8"))
    validator = jsonschema.Draft202012Validator(schema)
    errors = sorted(validator.iter_errors(netlist), key=lambda e: list(e.path))
    return (not errors), [f"{'/'.join(map(str, e.path))}: {e.message}" for e in errors]


def check_invariants(idx, bom):
    """I1-I7。bom 为 None 时跳过 I1-I3。返回 {id: (ok, [msg])}。"""
    res = {}

    # I1: netlist.components 的 id 集合 ⊇ bom.components 的 id 集合
    if bom is not None:
        bom_ids = {c.get("id") for c in bom.get("components", [])}
        missing = sorted(bom_ids - set(idx.comps))
        res["I1"] = (not missing,
                     [f"BOM 元件 {m} 在网表中缺失"] if missing else [])
    else:
        res["I1"] = (True, ["跳过（未提供 BOM）"])

    # I2: netlist.pins ⊇ bom.pins；双方 number 均非 null 时必须相同
    if bom is not None:
        msgs = []
        for c in bom.get("components", []):
            cid = c.get("id")
            if cid not in idx.comp_pins:
                continue  # I1 已报
            for p in c.get("pins", []) or []:
                name = p.get("name")
                np = idx.comp_pins[cid].get(name)
                if np is None:
                    msgs.append(f"{cid}.{name} 在 BOM 中存在，网表删除/改名了")
                elif (p.get("number") and np.get("number")
                      and p["number"] != np["number"]):
                    msgs.append(f"{cid}.{name} 引脚号冲突: BOM={p['number']} 网表={np['number']}")
        res["I2"] = (not msgs, msgs)
    else:
        res["I2"] = (True, ["跳过（未提供 BOM）"])

    # I3: 网表新增元件必须在 design_notes 声明
    if bom is not None:
        bom_ids = {c.get("id") for c in bom.get("components", [])}
        extra = sorted(set(idx.comps) - bom_ids)
        undeclared = [e for e in extra if e not in idx.notes_text]
        res["I3"] = (not undeclared,
                     [f"新增元件 {u} 未在 design_notes 声明理由" for u in undeclared]
                     or [f"新增元件 {extra} 已在 design_notes 声明"] if extra else [])
    else:
        res["I3"] = (True, ["跳过（未提供 BOM）"])

    # I4: 每个 (ref,pin) 能在 components[].pins 中找到
    msgs = []
    for (ref, pin) in idx.conn_count:
        if ref not in idx.comps:
            msgs.append(f"连接引用不存在的元件 {ref}")
        elif pin not in idx.comp_pins.get(ref, {}):
            msgs.append(f"{ref}.{pin} 不在该元件 pins 列表中")
    res["I4"] = (not msgs, msgs)

    # I5: 每个 (ref,pin) 最多出现在一个网中
    dup = [f"{r}.{p} 出现在 {n} 个网中" for (r, p), n in idx.conn_count.items() if n > 1]
    res["I5"] = (not dup, dup)

    # I6: 每个元件至少出现在一个网中
    orphan = [cid for cid in idx.comps
              if not any(r == cid for (r, _p) in idx.conn_count)]
    res["I6"] = (not orphan, [f"元件 {o} 孤立（未出现在任何网中）" for o in orphan])

    # I7: 电源网名取自保留集；地网名为 GND/AGND
    msgs = []
    for name in idx.net_names():
        cls = idx.net_class(name)
        if cls == "power" and name not in POWER_RESERVED:
            msgs.append(f"电源网名 {name} 不在保留集 {sorted(POWER_RESERVED)}")
        if cls == "ground" and name not in GROUND_RESERVED:
            msgs.append(f"地网名 {name} 必须是 GND 或 AGND")
        if name in GROUND_RESERVED and cls != "ground":
            msgs.append(f"网 {name} 名字是地，但 class={cls}")
        if name in POWER_RESERVED and cls not in ("power",):
            msgs.append(f"网 {name} 名字是电源，但 class={cls}")
    res["I7"] = (not msgs, msgs)
    return res


def check_clint(idx):
    """E1-E10。返回 {id: (ok, [msg])}。"""
    res = {}

    def power_pins(ref):
        return [(r, p) for (r, p) in idx.conn_count
                if r == ref and idx.role(r, p) == "power"]

    def ground_pins(ref):
        return [(r, p) for (r, p) in idx.conn_count
                if r == ref and idx.role(r, p) == "ground"]

    # E1 电源完整性：MCU/IC/REGULATOR 的 power 引脚都接到 class=power 的网
    msgs = []
    for ref, c in idx.comps.items():
        if c.get("type") not in ("MCU", "IC", "REGULATOR"):
            continue
        for (r, p) in power_pins(ref):
            net = idx.conn_net[(r, p)]
            if idx.net_class(net) != "power":
                msgs.append(f"{r}.{p}（电源脚）接在 {net}（class={idx.net_class(net)}）上")
    res["E1"] = (not msgs, msgs)

    # E2 地完整性：ground 引脚接到 class=ground 的网；全板只一个地网（GND+AGND 需说明）
    msgs = []
    for (r, p) in idx.conn_count:
        if idx.role(r, p) == "ground":
            net = idx.conn_net[(r, p)]
            if idx.net_class(net) != "ground":
                msgs.append(f"{r}.{p}（地脚）接在 {net}（class={idx.net_class(net)}）上")
    ground_nets = [n for n in idx.net_names() if idx.net_class(n) == "ground"]
    if len(ground_nets) > 1:
        if set(ground_nets) == {"GND", "AGND"} and "AGND" in idx.notes_text:
            res.setdefault("_e2_note", []).append("GND+AGND 双地已在 design_notes 说明")
        else:
            msgs.append(f"存在多个地网 {ground_nets}（单点接地或显式说明 AGND）")
    res["E2"] = (not msgs, msgs)

    # E3 无电源短路：
    #  (a) 任何网同时包含电源脚与地脚；
    #  (b) 二脚无源件（CAP/RES/INDUCTOR/DIODE/LED/CRYSTAL）两脚接在同一网 = 短接。
    msgs = []
    for name, conns in idx.net_conns.items():
        has_p = any(idx.role(r, p) == "power" for r, p in conns)
        has_g = any(idx.role(r, p) == "ground" for r, p in conns)
        if has_p and has_g:
            msgs.append(f"网 {name} 同时包含电源脚与地脚（短路）")
    for ref, c in idx.comps.items():
        if c.get("type") not in ("CAP", "RES", "INDUCTOR", "DIODE", "LED", "CRYSTAL"):
            continue
        nets = {idx.conn_net[(r, p)] for (r, p) in idx.conn_count if r == ref}
        if len(nets) == 1 and len(idx.comp_pins.get(ref, {})) >= 2:
            msgs.append(f"{ref}（{c.get('type')}）两个引脚接在同一网 {nets.pop()}（短接）")
    res["E3"] = (not msgs, msgs)

    # E4 去耦电容：MCU/IC 的每个电源脚所在网至少有一个去耦容跨接到 GND
    msgs = []
    for ref, c in idx.comps.items():
        if c.get("type") not in ("MCU", "IC"):
            continue
        for (r, p) in power_pins(ref):
            net = idx.conn_net[(r, p)]
            caps = [cap for cap in idx.caps_bridging(net)
                    if idx.comp_value(cap) in DECOUPLING_VALUES]
            if not caps:
                msgs.append(f"{r}.{p} 所在网 {net} 没有去耦电容跨接到 GND")
    res["E4"] = (not msgs, msgs)

    # E5 晶振回路（BOM 无 CRYSTAL 时规则不适用，跳过）
    # 引脚定位：优先 role（clock_in/clock_out），其次 XTAL1/XTAL2，最后 1/2
    crystals = [ref for ref, c in idx.comps.items() if c.get("type") == "CRYSTAL"]
    msgs = []
    if not crystals:
        res["E5"] = (True, ["跳过（无 CRYSTAL 元件）"])
    else:
        for ref in crystals:
            pins = idx.comp_pins.get(ref, {})

            def _find(role, alt):
                for p in pins:
                    if idx.role(ref, p) == role or p.upper() == alt:
                        return p
                for p in pins:
                    if p in ("1", "2"):
                        return "1" if role == "clock_in" else "2"
                return None

            p1 = _find("clock_in", "XTAL1")
            p2 = _find("clock_out", "XTAL2")
            if not p1 or not p2 or p1 == p2:
                msgs.append(f"{ref} 无法区分两个时钟引脚（应可定位 clock_in/clock_out）")
                continue
            n1 = idx.conn_net.get((ref, p1))
            n2 = idx.conn_net.get((ref, p2))
            if not n1 or not n2:
                msgs.append(f"{ref}.{p1}/{p2} 未完全连接")
                continue
            if n1 == n2:
                msgs.append(f"{ref} 两脚接在同一网 {n1}")
            for net, tag in ((n1, p1), (n2, p2)):
                caps = idx.caps_bridging(net)
                if len(caps) != 1:
                    msgs.append(f"{ref}.{tag} 所在网 {net} 的负载电容数 = {len(caps)}（应为 1）")
                has_clk = any(idx.role(r, p) in ("clock_in", "clock_out")
                              for r, p in idx.net_conns.get(net, [])
                              if (r, p) != (ref, tag))
                if not has_clk:
                    msgs.append(f"{ref}.{tag} 所在网 {net} 未接到任何时钟输入/输出脚")
        res["E5"] = (not msgs, msgs)

    # E6 复位回路：MCU 的 RESET 网既有上拉电阻到电源，又有开关/电阻到地
    msgs = []
    for ref, c in idx.comps.items():
        if c.get("type") != "MCU":
            continue
        reset_pin = None
        for (r, p) in idx.conn_count:
            if r == ref and (idx.role(r, p) == "reset" or p in _RESET_NAMES):
                reset_pin = p
                break
        if reset_pin is None:
            continue
        net = idx.conn_net.get((ref, reset_pin))
        conns = idx.net_conns.get(net, [])
        pullup = [r for r, p in conns
                  if idx.comp_type(r) == "RES" and r != ref
                  and any(idx.conn_net.get((r, pp)) and idx.net_class(idx.conn_net[(r, pp)]) == "power"
                          for pp in idx.comp_pins.get(r, {})
                          if (r, pp) in idx.conn_net)]
        pulldown = [r for r, p in conns
                    if idx.comp_type(r) in ("SWITCH", "RES") and r != ref
                    and any(idx.conn_net.get((r, pp)) and idx.net_class(idx.conn_net[(r, pp)]) == "ground"
                            for pp in idx.comp_pins.get(r, {})
                            if (r, pp) in idx.conn_net)]
        if not pullup:
            msgs.append(f"{ref}.RESET 网 {net} 缺少到电源的上拉电阻")
        if not pulldown:
            msgs.append(f"{ref}.RESET 网 {net} 缺少到地的开关/下拉电阻")
    res["E6"] = (not msgs, msgs)

    # E7 LED 支路：阳极经 RES 到电源/IO，阴极接地
    msgs = []
    for ref, c in idx.comps.items():
        if c.get("type") != "LED":
            continue
        pins = idx.comp_pins.get(ref, {})
        if "A" not in pins or "K" not in pins:
            msgs.append(f"{ref} 缺少 A/K 引脚命名（LED 必须写 A/K）")
            continue
        net_a = idx.conn_net.get((ref, "A"))
        net_k = idx.conn_net.get((ref, "K"))
        if not net_a or not net_k:
            msgs.append(f"{ref} 的 A 或 K 未连接")
            continue
        if idx.net_class(net_k) != "ground":
            msgs.append(f"{ref}.K 接在 {net_k}（非地网）上")
        res_in_series = [r for r, p in idx.net_conns.get(net_a, [])
                         if idx.comp_type(r) == "RES" and r != ref]
        if not res_in_series:
            msgs.append(f"{ref}.A 所在网 {net_a} 没有串联限流电阻")
    res["E7"] = (not msgs, msgs)

    # E8 稳压回路：IN 有输入电容到 GND，OUT 有输出电容到 GND，OUT 只在一个电源网
    msgs = []
    for ref, c in idx.comps.items():
        if c.get("type") != "REGULATOR":
            continue
        pins = idx.comp_pins.get(ref, {})
        vin = next((p for p in pins if p.upper() in ("VIN", "VI", "IN")), None)
        vout = next((p for p in pins if p.upper() in ("VOUT", "VO", "OUT")), None)
        if not vin or not vout:
            msgs.append(f"{ref} 缺少 VIN/VOUT 引脚命名")
            continue
        net_in = idx.conn_net.get((ref, vin))
        net_out = idx.conn_net.get((ref, vout))
        if not net_in or not net_out:
            msgs.append(f"{ref} 的 VIN 或 VOUT 未连接")
            continue
        if not idx.caps_bridging(net_in):
            msgs.append(f"{ref}.VIN 所在网 {net_in} 没有输入电容到 GND")
        if not idx.caps_bridging(net_out):
            msgs.append(f"{ref}.VOUT 所在网 {net_out} 没有输出电容到 GND")
        vout_nets = idx.nets_with_comp_pin(ref, vout)
        if len(vout_nets) != 1:
            msgs.append(f"{ref}.VOUT 出现在 {len(vout_nets)} 个网中（应为 1）")
        elif idx.net_class(vout_nets[0]) != "power":
            msgs.append(f"{ref}.VOUT 所在网 {vout_nets[0]} 不是电源网")
    res["E8"] = (not msgs, msgs)

    # E9 引脚唯一性（同 I5）
    dup = [f"{r}.{p} 出现在 {n} 个网中" for (r, p), n in idx.conn_count.items() if n > 1]
    res["E9"] = (not dup, dup)

    # E10 无悬空 IO：LED/USB_CONNECTOR/HEADER 至少出现在一个非电源/非地网
    msgs = []
    for ref, c in idx.comps.items():
        if c.get("type") not in ("LED", "USB_CONNECTOR", "HEADER"):
            continue
        nets = {idx.conn_net[(r, p)] for (r, p) in idx.conn_count if r == ref}
        functional = [n for n in nets if idx.net_class(n) not in ("power", "ground")]
        if not functional:
            msgs.append(f"{ref}（{c.get('type')}）只出现在电源/地网中，功能未引出")
    res["E10"] = (not msgs, msgs)
    return res


def check_n9(idx):
    """N9：pin_number 与 pin_aliases.json 冲突（名称对、编号错）。"""
    if not ALIASES_FILE.exists():
        return True, ["跳过（无 pin_aliases.json）"]
    aliases = json.loads(ALIASES_FILE.read_text(encoding="utf-8"))["symbols"]
    msgs = []
    for n in idx.nets:
        for c in n.get("connections", []):
            num = c.get("pin_number")
            if not num:
                continue
            comp = idx.comps.get(c.get("ref")) or {}
            sym = aliases.get(comp.get("symbol"), {})
            expected = sym.get("pins", {}).get(c.get("pin"))
            if expected and num not in expected:
                msgs.append(f"{c['ref']}.{c['pin']} 的 pin_number={num}，"
                            f"符号库反查应为 {expected}（以引脚名为准）")
    return (not msgs), msgs


# --------------------------------------------------------------------------- #
# 汇总入口
# --------------------------------------------------------------------------- #

def check_netlist(netlist, bom=None, rules=None):
    """完整校验。rules: 要启用的 E 规则集合（None = 全部）。
    返回 dict：schema_ok / invariant_results / clint_results / n9 / consistency_ok / electrical_ok
    """
    schema_ok, schema_errs = check_schema(netlist)
    idx = NetlistIndex(netlist)
    inv = check_invariants(idx, bom)
    clint = check_clint(idx)
    if rules:
        clint = {k: v for k, v in clint.items() if k in rules}
    n9_ok, n9_msgs = check_n9(idx)

    # L4 结构一致率 = I4/I5/I6/I7（M2 计划 决策 C）
    consistency_ok = all(inv[k][0] for k in ("I4", "I5", "I6", "I7"))
    # L5 电气合理率 = E1-E10
    electrical_ok = all(v[0] for v in clint.values())
    return {
        "schema_ok": schema_ok,
        "schema_errors": schema_errs,
        "invariant_results": inv,
        "clint_results": clint,
        "n9_ok": n9_ok,
        "n9_msgs": n9_msgs,
        "consistency_ok": consistency_ok,
        "electrical_ok": electrical_ok,
    }


def print_report(result, only_fail=False, verbose=True):
    def line(rid, ok, msgs):
        mark = "PASS" if ok else "FAIL"
        show = (not ok) if only_fail else True
        if not show:
            return
        print(f"  [{mark}] {rid}")
        if not ok:
            for m in msgs[:8]:
                print(f"         - {m}")

    print("== L3 Schema ==")
    line("schema", result["schema_ok"], result["schema_errors"])
    print("== 不变量 I1-I7（L4 结构一致 = I4/I5/I6/I7）==")
    for rid in I_RULE_IDS:
        ok, msgs = result["invariant_results"][rid]
        line(rid, ok, msgs)
    print("== C-Lint E1-E10（L5 电气合理）==")
    for rid in E_RULE_IDS:
        if rid in result["clint_results"]:
            ok, msgs = result["clint_results"][rid]
            line(rid, ok, msgs)
    print("== N9 引脚号交叉校验 ==")
    line("N9", result["n9_ok"], result["n9_msgs"])
    print(f"\n  L4 结构一致: {'PASS' if result['consistency_ok'] else 'FAIL'}")
    print(f"  L5 电气合理: {'PASS' if result['electrical_ok'] else 'FAIL'}")
    all_ok = (result["schema_ok"] and result["consistency_ok"]
              and result["electrical_ok"] and result["n9_ok"])
    print(f"  总判定    : {'ALL PASS' if all_ok else 'HAS FAILURES'}")
    return all_ok


def main():
    ap = argparse.ArgumentParser(description="M2 网表校验器（Schema + I1-I7 + C-Lint E1-E10 + N9）")
    ap.add_argument("--json", required=True, help="待校验网表 JSON")
    ap.add_argument("--bom", default="", help="BOM JSON（提供才校验 I1-I3）")
    ap.add_argument("--report", action="store_true", help="人类可读完整报告（默认即是）")
    ap.add_argument("--only-fail", action="store_true", help="只输出失败项（支线 B 反馈源）")
    ap.add_argument("--rules", default="", help="只启用指定 E 规则，逗号分隔，如 E1,E5")
    ap.add_argument("--json-out", default="", help="把校验结果写成 JSON 文件")
    args = ap.parse_args()

    netlist = json.loads(Path(args.json).read_text(encoding="utf-8"))
    bom = None
    if args.bom:
        bom = json.loads(Path(args.bom).read_text(encoding="utf-8"))
    rules = {r.strip().upper() for r in args.rules.split(",") if r.strip()} or None

    result = check_netlist(netlist, bom=bom, rules=rules)
    all_ok = print_report(result, only_fail=args.only_fail)

    if args.json_out:
        Path(args.json_out).write_text(
            json.dumps(result, ensure_ascii=False, indent=2, default=str),
            encoding="utf-8")
        print(f"  结果已写入: {args.json_out}")
    sys.exit(0 if all_ok else 1)


if __name__ == "__main__":
    main()
