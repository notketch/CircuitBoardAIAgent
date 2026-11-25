#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""M3 · 人工电气核对规则的机器化执行器（代号 H-Lint / Human-Lint）。

背景
----
M2 的 `check_netlist.py` 里的 C-Lint（E1–E10）做的是「结构性电气检查」：
电源脚有没有接电源网、去耦电容在不在、晶振回路对不对……

但有一类错误**结构上完全合法**，机器规则抓不到，只能靠数电知识人工判断。
典型如：USB 的 D+/D− 接反、串口 TX/RXD 没交叉、晶振负载电容取 100nF、
给 FT232RL 配了 16MHz 晶振、AVCC 悬空没有电源来源……

本脚本把「老师傅看一眼就知道对不对」的那部分判断固化成 H1–H8 八条规则，
用来：
  1. 量化「机器全绿但电路其实不对」的比例 —— 这是报告里最值钱的数据；
  2. 作为 M3 人工核对的脚手架 —— 人工只需要复核机器标红的项 + 机器抓不到的项；
  3. 反哺 M1/M2 提示词 —— 每条 H 规则对应一个提示词可落地的约束。

注意：本脚本**不替代**人工核对，只把人工核对里「可判定」的部分前置，
把人的时间留给真正需要判断的部分（取舍、合理性、权衡）。
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUNS_DIR = ROOT / "experiments" / "netlist_runs"
PIN_MAP_FILE = ROOT / "references" / "pin_map.json"

# --------------------------------------------------------------------------- #
# 器件知识表（人工查阅 datasheet / 参考设计后固化）
# --------------------------------------------------------------------------- #

# 芯片允许的晶振频率集合（MHz）。依据各芯片 datasheet。
#   ATmega328P : 8/12/16/20MHz 均可（16MHz 最常见）
#   FT232RL    : 内部集成 12MHz 振荡器；外接晶振只支持 12MHz（或经内部 PLL 的 8MHz）。
#                16MHz 明确不在支持列表内 —— 这是本项目实测到的真实错误。
#   ESP32-WROOM-32 : 板载 40MHz 晶振
CRYSTAL_FREQ_OK = {
    "ATmega328P": {8.0, 12.0, 16.0, 20.0},
    "FT232RL": {8.0, 12.0},       # 16MHz 不支持
    "FT232R": {8.0, 12.0},
    "CH340G": {12.0},
    "ESP32-WROOM-32": {40.0},   # 板载晶振 40MHz
    "ESP32": {40.0},
}

# 晶振负载电容的合理值区间（pF）。真实设计里 22pF 最常见；
# 100nF 会把晶体当负载短路，振荡必然失败。
XTAL_LOAD_CAP_OK = {"22pf", "12pf", "15pf", "18pf", "20pf", "27pf", "30pf", "33pf",
                    "10pf", "8pf", "6pf", "5pf", "3pf"}

# UART 信号方向：MCU 的 RX 必须接 USB 桥的 TX（交叉连接）。
UART_SIGNALS = {
    # 芯片类型: (RX 引脚名集合, TX 引脚名集合)
    "MCU": ({"PD0", "RXD", "RX"}, {"PD1", "TXD", "TX"}),
    "IC":  ({"RXD", "RX"},         {"TXD", "TX"}),
}

USB_DP_NAMES = {"USBDP", "D+", "UD+"}
USB_DM_NAMES = {"USBDM", "D-", "UD-"}

# 去耦电容应当匹配的值（用于识别「负载电容被错当成去耦电容」）
DECOUPLING_VALUES = {"100nf", "104", "0.1uf", "1uf", "10uf"}


# --------------------------------------------------------------------------- #
# 解析与索引
# --------------------------------------------------------------------------- #

def norm_value(v: str | None) -> str:
    """归一化元件值，便于比较：去空格、转小写、统一单位写法。"""
    if v is None:
        return ""
    s = str(v).strip().lower().replace(" ", "")
    s = s.replace("µ", "u").replace("μ", "u")
    # 统一 pf/nf/uf 写法
    s = re.sub(r"(\d+)pf", r"\1pf", s)
    return s


def load_pin_types() -> dict:
    """从 references/pin_map.json 载入符号引脚类型（权威来源：KiCad 8 官方库）。

    键为 "symbol:pin_name"，值为 KiCad 的 pin_type 字符串
    （POWER_IN / POWER_OUT / INPUT / OUTPUT / BIDIRECTIONAL / PASSIVE）。
    """
    if not PIN_MAP_FILE.exists():
        return {}
    data = json.loads(PIN_MAP_FILE.read_text(encoding="utf-8"))
    syms = data.get("symbols", data)
    out = {}
    for sym, info in syms.items():
        for p in info.get("pins", []):
            out[f"{sym}:{p.get('name')}"] = p.get("pin_type", "")
    return out


PIN_TYPES = load_pin_types()


def parse_freq_mhz(value: str) -> float | None:
    """从 '16MHz' / '12 MHz' / '16' 中解析 MHz 数值。"""
    if not value:
        return None
    m = re.search(r"(\d+(?:\.\d+)?)", value)
    if not m:
        return None
    return float(m.group(1))


class NetlistIndex:
    """把网表 JSON 索引成便于规则查询的形式。"""

    def __init__(self, nl: dict):
        self.nl = nl
        self.comps = {c["id"]: c for c in nl.get("components", [])}
        self.nets = nl.get("nets", [])
        self.net_by_name = {n["name"]: n for n in self.nets}
        # (ref, pin) -> net name
        self.conn_net: dict[tuple[str, str], str] = {}
        # (ref, pin) -> net object
        self.conn_count: dict[tuple[str, str], int] = {}
        for n in self.nets:
            for c in n.get("connections", []):
                key = (c.get("ref"), c.get("pin"))
                self.conn_net[key] = n["name"]
                self.conn_count[key] = self.conn_count.get(key, 0) + 1
        # ref -> {pin_name: pin_obj}
        self.comp_pins = {
            ref: {p.get("name"): p for p in c.get("pins", [])}
            for ref, c in self.comps.items()
        }
        # net name -> [(ref, pin)]
        self.net_conns = {
            n["name"]: [(c.get("ref"), c.get("pin")) for c in n.get("connections", [])]
            for n in self.nets
        }

    def comp_type(self, ref: str) -> str:
        return (self.comps.get(ref) or {}).get("type", "")

    def comp_value(self, ref: str) -> str:
        return (self.comps.get(ref) or {}).get("value", "")

    def net_class(self, net: str) -> str:
        return (self.net_by_name.get(net) or {}).get("class", "")

    def role(self, ref: str, pin: str) -> str:
        p = self.comp_pins.get(ref, {}).get(pin) or {}
        r = p.get("role")
        if r:
            return r
        pn = str(pin).upper()
        if pn in ("VCC", "AVCC", "VIN", "VOUT", "VCCIO", "VBUS"):
            return "power"
        if pn in ("GND", "AGND"):
            return "ground"
        if pn in ("XTAL1", "OSCI", "XTAL_IN"):
            return "clock_in"
        if pn in ("XTAL2", "OSCO", "XTAL_OUT"):
            return "clock_out"
        if pn in ("RESET", "RESET#"):
            return "reset"
        return "io"

    def pin_type(self, ref: str, pin: str) -> str:
        """返回 KiCad 引脚类型；查不到返回空串。"""
        sym = (self.comps.get(ref) or {}).get("symbol", "")
        return PIN_TYPES.get(f"{sym}:{pin}", "")

    def is_power_output(self, ref: str, pin: str) -> bool:
        """该脚是否为「电源输出」（即它本身就是电源来源）。"""
        # pin_map 里存的是 "PinType.POWER_OUT" 形式
        if self.pin_type(ref, pin).endswith("POWER_OUT"):
            return True
        # pin_map 缺失时退回名称判断
        pu = str(pin).upper()
        return (self.comp_type(ref) == "REGULATOR" and pu in ("VOUT", "VO", "OUT")) or \
               (self.comp_type(ref) == "USB_CONNECTOR" and pu == "VBUS")

    def nets_of(self, ref: str) -> list[str]:
        return sorted({self.conn_net[(r, p)] for (r, p) in self.conn_count if r == ref})

    def other_pin_net(self, ref: str, pin: str, exclude_net: str) -> str | None:
        for p in self.comp_pins.get(ref, {}):
            if p == pin:
                continue
            n = self.conn_net.get((ref, p))
            if n and n != exclude_net:
                return n
        return None


# --------------------------------------------------------------------------- #
# H1–H8 规则
# --------------------------------------------------------------------------- #

def check_h(idx: NetlistIndex) -> dict:
    """返回 {规则号: (ok, [消息])}。"""
    res: dict[str, tuple[bool, list[str]]] = {}

    def put(rule: str, msgs: list[str], ok_when_empty: bool = True):
        prev = res.get(rule, (True, []))[1]
        res[rule] = (not msgs, prev + msgs)

    # ---- H1 USB 差分对极性：D+ 必须对 USBDP，D- 必须对 USBDM ----
    msgs = []
    for net in idx.nets:
        names = {p.upper() for (r, p) in idx.net_conns.get(net["name"], [])}
        has_dp = bool(names & USB_DP_NAMES)
        has_dm = bool(names & USB_DM_NAMES)
        # 同一个网里同时出现 DP 与 DM => 短路
        if has_dp and has_dm:
            msgs.append(f"网 {net['name']} 同时含 D+ 与 D-（USB 差分对短路）")
        # 芯片侧 USBDP 与连接器侧 D- 被接在一起 => 极性接反
        chip_dp = names & {"USBDP"}
        chip_dm = names & {"USBDM"}
        conn_dp = names & {"D+"}
        conn_dm = names & {"D-"}
        if chip_dp and conn_dm:
            msgs.append(f"网 {net['name']}：USBDP 接到了 D-（USB 极性接反）")
        if chip_dm and conn_dp:
            msgs.append(f"网 {net['name']}：USBDM 接到了 D+（USB 极性接反）")
    put("H1", msgs)

    # ---- H2 串口 TX/RXD 必须交叉（RX↔TX 对接才正确；RX↔RX / TX↔TX 是回环，不通） ----
    msgs = []
    for ref, c in idx.comps.items():
        if c.get("type") not in UART_SIGNALS:
            continue
        rx_names, tx_names = UART_SIGNALS[c["type"]]
        pins = set(idx.comp_pins.get(ref, {}))
        rx_pins = pins & rx_names
        tx_pins = pins & tx_names
        if not rx_pins or not tx_pins:
            continue
        for rp in rx_pins | tx_pins:
            net = idx.conn_net.get((ref, rp))
            if not net:
                continue
            # 本端信号方向
            side_a = "rx" if rp in rx_names else ("tx" if rp in tx_names else None)
            if side_a is None:
                continue
            for (pr, pp) in idx.net_conns.get(net, []):
                if (pr, pp) == (ref, rp):
                    continue
                ptype = idx.comp_type(pr)
                if ptype not in UART_SIGNALS:
                    continue
                prx, ptx = UART_SIGNALS[ptype]
                ppins = set(idx.comp_pins.get(pr, {}))
                if pp in (prx & ppins):
                    side_b = "rx"
                elif pp in (ptx & ppins):
                    side_b = "tx"
                else:
                    continue
                # 两端同向 => 没交叉；异向(RX-TX)才是正确接法
                if side_a == side_b:
                    msgs.append(f"{ref}.{rp}({side_a.upper()}) 与 {pr}.{pp}({side_b.upper()}) "
                                f"直连，未交叉（{side_a.upper()} 必须接对端 "
                                f"{'TX' if side_a == 'rx' else 'RX'}）")
    put("H2", msgs)

    # ---- H3 晶振负载电容值合理性 ----
    msgs = []
    for ref, c in idx.comps.items():
        if c.get("type") != "CRYSTAL":
            continue
        for (r, p) in idx.conn_count:
            if r != ref:
                continue
            net = idx.conn_net[(r, p)]
            if idx.net_class(net) != "clock":
                continue
            for (cr, cp) in idx.net_conns.get(net, []):
                if cr == ref:
                    continue
                if idx.comp_type(cr) != "CAP":
                    continue
                val = norm_value(idx.comp_value(cr))
                if val in XTAL_LOAD_CAP_OK or val.replace(".0", "") in XTAL_LOAD_CAP_OK:
                    continue
                if val in DECOUPLING_VALUES:
                    msgs.append(f"{ref} 的负载电容 {cr}={idx.comp_value(cr)} 是去耦值，"
                                f"应取十几~三十几 pF（晶振负载电容）")
                else:
                    msgs.append(f"{ref} 的负载电容 {cr}={idx.comp_value(cr)} 取值可疑")
    put("H3", msgs)

    # ---- H4 晶振频率与芯片匹配 ----
    msgs = []
    for ref, c in idx.comps.items():
        if c.get("type") != "CRYSTAL":
            continue
        freq = parse_freq_mhz(c.get("value", ""))
        if freq is None:
            continue
        # 找出这个晶振连到了哪些芯片
        for (r, p) in idx.conn_count:
            if r != ref:
                continue
            net = idx.conn_net[(r, p)]
            for (cr, cp) in idx.net_conns.get(net, []):
                if cr == ref:
                    continue
                cval = idx.comp_value(cr)
                ok_set = None
                for key, allowed in CRYSTAL_FREQ_OK.items():
                    if key.lower() in cval.lower():
                        ok_set = allowed
                        break
                if ok_set is None:
                    continue
                if freq not in ok_set:
                    msgs.append(f"{ref}={c.get('value')} 接在 {cr}({cval}) 上，"
                                f"但该芯片只支持 {sorted(ok_set)} MHz")
    put("H4", msgs)

    # ---- H5 电源轨必须有来源（AVCC/VCC/+3V3 不能悬空） ----
    msgs = []
    for net in idx.nets:
        if net.get("class") != "power":
            continue
        conns = idx.net_conns.get(net["name"], [])
        if not conns:
            continue
        # 判断是否有「源头」：某个引脚本身就是电源输出
        # （稳压器 VOUT / USB VBUS / 芯片内部 LDO 输出如 FT232RL 的 3V3OUT）
        has_source = False
        for (r, p) in conns:
            if idx.is_power_output(r, p):
                has_source = True
            if idx.comp_type(r) in ("HEADER", "USB_CONNECTOR") and \
                    p.upper() in ("VCC", "VBUS", "+5V"):
                has_source = True
        if has_source:
            continue
        # 通过磁珠/电感连到另一条电源轨 —— 也是合法来源
        via_inductor = False
        for (r, p) in conns:
            if idx.comp_type(r) != "INDUCTOR":
                continue
            other = idx.other_pin_net(r, p, net["name"])
            if other and idx.net_class(other) == "power":
                via_inductor = True
        if via_inductor:
            continue
        # 只有被动件 => 无源
        passive_only = all(
            idx.comp_type(r) in ("CAP", "RES", "INDUCTOR") for (r, p) in conns
        )
        if passive_only:
            msgs.append(f"电源网 {net['name']} 只有被动元件接入，没有电源来源")
            continue
        # 有消费端（MCU/IC 的电源脚）但没有任何上游 —— 例如 AVCC 只接了去耦电容
        sinks = [(r, p) for (r, p) in conns
                 if idx.comp_type(r) in ("MCU", "IC", "REGULATOR", "LED")]
        if sinks:
            msgs.append(f"电源网 {net['name']} 没有电源来源"
                        f"（{sinks[0][0]}.{sinks[0][1]} 只接了去耦电容，未接电源轨）")
    put("H5", msgs)

    # ---- H6 AREF 需要有去耦（ATmega328P 家族） ----
    # 分两级：
    #   [错误] AREF 引出但没对地去耦 —— 参考悬空，ADC 读数漂
    #   [建议] AREF 完全未引出 —— 严格说可以不要（默认用 VCC 做参考），
    #          但标准做法是引出并加 100nF；未声明就算设计遗漏
    msgs = []
    for ref, c in idx.comps.items():
        if "ATmega" not in (c.get("value") or "") and "ATmega" not in (c.get("mpn") or ""):
            continue
        pins = idx.comp_pins.get(ref, {})
        if "AREF" not in pins:
            msgs.append(f"[建议] {ref}(ATmega328P) 未引出 AREF 引脚，"
                        f"标准做法是引出并对地加 100nF 基准电容")
            continue
        aref_nets = idx.nets_of(ref)
        if not aref_nets:
            msgs.append(f"[错误] {ref}.AREF 已声明但未连接（参考悬空）")
            continue
        has_cap = False
        for net in aref_nets:
            for (r, p) in idx.net_conns.get(net, []):
                if r == ref:
                    continue
                if idx.comp_type(r) == "CAP" and \
                        idx.net_class(idx.other_pin_net(r, p, net) or "") == "ground":
                    has_cap = True
        if not has_cap:
            msgs.append(f"[错误] {ref}.AREF 没有对地去耦电容"
                        f"（ATmega328P 建议 100nF，参考悬空会导致 ADC 读数漂移）")
    put("H6", msgs)

    # ---- H7 I2C 上拉（SDA/SCL 各需一个到电源的上拉电阻） ----
    msgs = []
    i2c_nets = []
    for net in idx.nets:
        names = {p.upper() for (r, p) in idx.net_conns.get(net["name"], [])}
        if names & {"SDA", "SCL"}:
            i2c_nets.append(net["name"])
    for net_name in i2c_nets:
        has_pullup = False
        for (r, p) in idx.net_conns.get(net_name, []):
            if idx.comp_type(r) != "RES":
                continue
            other = idx.other_pin_net(r, p, net_name)
            if other and idx.net_class(other) == "power":
                has_pullup = True
        if not has_pullup:
            msgs.append(f"I2C 网络 {net_name} 没有到电源的上拉电阻")
    put("H7", msgs)

    # ---- H8 电源输入端电压合理性（AMS1117-3.3 的 VIN 至少 ~4.1V） ----
    msgs = []
    for ref, c in idx.comps.items():
        if c.get("type") != "REGULATOR":
            continue
        v = c.get("value", "")
        pins = idx.comp_pins.get(ref, {})
        vin = next((p for p in pins if p.upper() in ("VIN", "VI", "IN")), None)
        vout = next((p for p in pins if p.upper() in ("VOUT", "VO", "OUT")), None)
        if not vin or not vout:
            continue
        # 输入电压应高于输出电压
        m_in = re.search(r"(\d+(?:\.\d+)?)\s*V", v.replace("-", ".").split("3.")[0]) \
            if False else None
        out_v = None
        mm = re.match(r"^AMS1117-(\d+\.\d+)", v)
        if mm:
            out_v = float(mm.group(1))
        if out_v is None:
            continue
        vin_net = idx.conn_net.get((ref, vin))
        if not vin_net:
            continue
        # 找 VIN 所在网的最大标称电压
        rail_v = {"VCC": 5.0, "+5V": 5.0, "+3V3": 3.3, "VBUS": 5.0,
                  "AVCC": 5.0, "3V3OUT": 3.3}
        src = rail_v.get(vin_net)
        if src is None:
            continue
        if src <= out_v + 1.1:
            msgs.append(f"{ref}({v}) 输入 {vin_net}({src}V) 低于输出 {out_v}V + 压差，"
                        f"稳压器无法工作")
    put("H8", msgs)

    # ---- H9 FT232RL 的 3V3OUT 必须有 100nF 去耦（datasheet 明确要求） ----
    # 「即使不把 3.3V 轨引到外部，也必须在该脚就近对地接 100nF」——
    # 它为内部 USB 收发器与 USBDP 的 1.5k 上拉供电。
    msgs = []
    for ref, c in idx.comps.items():
        if "FT232" not in (c.get("value") or "").upper():
            continue
        pins = idx.comp_pins.get(ref, {})
        if "3V3OUT" not in pins:
            msgs.append(f"{ref}(FT232RL) 未声明 3V3OUT 引脚")
            continue
        net = idx.conn_net.get((ref, "3V3OUT"))
        if not net:
            msgs.append(f"{ref}.3V3OUT 未连接（datasheet 要求 100nF 对地去耦）")
            continue
        has_cap = False
        for (r, p) in idx.net_conns.get(net, []):
            if r == ref:
                continue
            if idx.comp_type(r) == "CAP" and \
                    idx.net_class(idx.other_pin_net(r, p, net) or "") == "ground":
                has_cap = True
        if not has_cap:
            msgs.append(f"{ref}.3V3OUT 没有对地去耦电容"
                        f"（datasheet 明确要求 100nF，内部 USB 收发器靠它供电）")
    put("H9", msgs)

    # ---- H10 FT232RL 的 TEST 脚必须接 GND（否则芯片不工作） ----
    # datasheet: "Must be tied to GND for normal operation,
    #            otherwise the device will appear to fail."
    msgs = []
    for ref, c in idx.comps.items():
        if "FT232" not in (c.get("value") or "").upper():
            continue
        pins = idx.comp_pins.get(ref, {})
        if "TEST" not in pins:
            msgs.append(f"{ref}(FT232RL) 未声明 TEST 引脚"
                        f"（datasheet 要求 TEST 接 GND，否则芯片表现异常）")
            continue
        net = idx.conn_net.get((ref, "TEST"))
        if not net:
            msgs.append(f"{ref}.TEST 未连接（必须接 GND）")
            continue
        if idx.net_class(net) != "ground":
            msgs.append(f"{ref}.TEST 接在 {net}（非地网）上，必须接 GND")
    put("H10", msgs)

    return res



# 规则严重级别：
#   error  —— 板子做出来就是坏的（实物不会工作 / 振荡不起 / 电源悬空）
#   warn   —— 偏离标准做法但板子仍能工作（设计遗漏、需在 assumptions 声明）
H_RULE_SEVERITY = {
    "H1": "error",   # USB 极性接反 —— USB 完全无法枚举
    "H2": "error",   # 串口不交叉 —— 收不到数据
    "H3": "error",   # 晶振负载电容取值错 —— 晶振不起振
    "H4": "error",   # 晶振频率与芯片不匹配 —— USB 时钟不对
    "H5": "error",   # 电源轨无来源 —— MCU 某路供电悬空
    "H6": "warn",    # AREF 未去耦 —— 建议级
    "H7": "error",   # I2C 无上拉 —— 总线不工作
    "H8": "error",   # 稳压器输入电压不足 —— 稳压器不工作
    "H9": "error",   # 3V3OUT 未去耦 —— 内部 USB 收发器无电
    "H10": "error",  # TEST 未接地 —— FT232RL 不工作
}

H_RULE_IDS = [f"H{i}" for i in range(1, 11)]


# --------------------------------------------------------------------------- #
# 批量扫描
# --------------------------------------------------------------------------- #

def scan_file(path: Path) -> dict | None:
    """扫描单个原始输出文件。返回 None 表示无法解析。"""
    try:
        txt = path.read_text(encoding="utf-8", errors="ignore").strip()
        if txt.startswith("```"):
            txt = re.sub(r"^```[a-zA-Z]*\n?", "", txt)
            txt = re.sub(r"\n?```$", "", txt)
        nl = json.loads(txt)
    except Exception:
        return None
    if not isinstance(nl, dict) or "nets" not in nl:
        return None
    idx = NetlistIndex(nl)
    hs = check_h(idx)
    # 错误级与建议级分开计：只有 error 级才算「电路真的不对」
    err_rules = [k for k, v in hs.items() if v[1] and H_RULE_SEVERITY.get(k) == "error"]
    warn_rules = [k for k, v in hs.items() if v[1] and H_RULE_SEVERITY.get(k) != "error"]
    return {
        "file": path.name,
        "project": nl.get("project", ""),
        "h_fail": {k: len(v[1]) for k, v in hs.items() if v[1]},
        "h_msgs": {k: v[1] for k, v in hs.items() if v[1]},
        "h_ok": all(v[0] for v in hs.values()),
        "h_err": bool(err_rules),
        "err_rules": err_rules,
        "warn_rules": warn_rules,
    }


def main():
    import argparse
    ap = argparse.ArgumentParser(description="M3 人工电气核对规则批量扫描")
    ap.add_argument("--dir", default=str(RUNS_DIR), help="原始输出目录")
    ap.add_argument("--out", default=str(ROOT / "experiments" / "m3_hlint_report.csv"),
                    help="输出 CSV")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()

    d = Path(args.dir)
    files = sorted(d.glob("*.raw.txt"))
    rows = []
    for f in files:
        r = scan_file(f)
        if r:
            rows.append(r)

    # 写 CSV
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    lines = ["file,project,h_ok," + ",".join(f"h{i}" for i in range(1, 11))]
    for r in rows:
        lines.append(",".join([
            r["file"], r["project"], "1" if r["h_ok"] else "0",
            *[str(r["h_fail"].get(f"H{i}", 0)) for i in range(1, 11)],
        ]))
    out.write_text("\n".join(lines) + "\n", encoding="utf-8-sig")

    if args.quiet:
        return
    n = len(rows)
    print(f"扫描 {n} 份可解析输出（目录 {d.name}）")
    print(f"H-Lint 全通过：{sum(1 for r in rows if r['h_ok'])}/{n} "
          f"({sum(1 for r in rows if r['h_ok'])/n*100:.1f}%)")
    print()
    print("规则命中统计：")
    for i in range(1, 11):
        rid = f"H{i}"
        hit = sum(1 for r in rows if rid in r["h_fail"])
        print(f"  {rid}: {hit}/{n} ({hit/n*100:.1f}%)")
    print()
    print(f"报告已写入：{out}")


if __name__ == "__main__":
    main()
