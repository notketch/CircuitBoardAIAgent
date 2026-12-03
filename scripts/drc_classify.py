"""drc_classify.py — ERC 违规的三层分类与处置路由（B2 核心）

为什么必须分层
--------------
M3 实测：KiCad ERC 对「修正前 / 修正后」两份样例**判定几乎一致（105 vs 112 条）**，
5 处真实电气错误一条都没报。**ERC 治「连上了没有」，不治「接对了没有」。**

如果把所有 ERC 违规一股脑喂给 LLM，会出现：
- LLM 去「修布线」→ 布线是坐标问题，改网表改不动 → 重生成还是同样违规 → **死循环**
- LLM 去「给 GND 加驱动」→ 但根因是 GND 网根本没画线 → 报数不减 → **死循环**

所以必须分层，判据要**可执行**。

分层的判据（parity 先行）
------------------------
| 层 | 判据 | 处置 | 喂 LLM？ | 责任方 |
|---|---|---|---|---|
| **L0 工程噪声** | 规则类型属工程/层次/总线族 | `.kicad_pro` 降级 | ❌ | B2 配置 |
| **L1 布线层** | parity 一致 + ERC 报布线类（pin_not_connected / wire_dangling / endpoint_off_grid / label_dangling） | 报警 + 挂起 | ❌ | 支线 A |
| **L2 电气层** | parity 一致 + ERC 报电气类（power_pin_not_driven / pin_not_driven / driver_conflict / duplicate_reference …） | 修正提示词 → 改网表 → 重生成 | ✅ | B2 + LLM |
| **L3 意图层** | parity 不一致（源侧网络在产物侧没落全） | 报警 + 挂起 | ❌（默认） | 支线 A |

**parity 先行**是防死循环的第 0 道防线：只要 parity 不一致就永远不喂 LLM，
LLM 调用数天然为 0，不可能死循环。

实测依据
--------
本模块的类型分档不是照抄 B2 计划，而是**实测**出来的（见
`experiments/b2/probe/defect_map.json` 与 `sch_defect_map.json`）：

| 注入方式 | 缺陷 | 实测 ERC | 实测 parity | 归层 |
|---|---|---|---|---|
| 原理图插入悬空线 | 两端不落引脚 | `wire_dangling`(error) | PASS | **L1** |
| 原理图线端点偏栅格 | +0.01mm | `pin_not_connected`(error) + `endpoint_off_grid`(warning) | DIFF | **L3** |
| 原理图删连线 | 丢一根线 | `pin_not_connected`×2(error) | DIFF | **L3** |
| 原理图挪 label | 标签飘走 | `pin_not_connected` + `label_dangling`(error) | DIFF | **L3** |
| 网表 class power→signal | 电源脚失去驱动 | `power_pin_not_driven`(error) | PASS | **L2** |

⚠️ 一个反直觉但重要的实测结论：**「线端点偏栅格」实测落到 L3 而非 L1**——
因为偏移 0.01mm 后 KiCad 认不出这条线连接了谁，导出网表里该引脚就成了孤立点，
parity 随之 DIFF。**parity 先行判据自动把它归到 L3**，不需要额外的启发式。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

# ── 规则类型分档 ─────────────────────────────────────────────────────────
# L0：工程噪声 / 层次化 / 总线特性 / 版本告警 —— 不进 LLM，走 .kicad_pro 降级
L0_TYPES = frozenset({
    "lib_symbol_issues", "simulation_model", "unannotated", "extra_units",
    "different_unit_fp", "global_label", "hierarchical_label",
    "bus_alias_conflict", "bus_entry_conflict", "bus_label_error",
    "bus_to_bus_conflict", "bus_to_net_conflict", "netclass_conflict",
    "undefined_netclass", "unresolved_variable", "missing_unit",
    "different_unit_net", "different_unit_value",
})

# L1：布线层 —— 网表对，KiCad 说没接上。parity 一致时才有资格进这一档
L1_TYPES = frozenset({
    "pin_not_connected", "wire_dangling", "endpoint_off_grid",
    "label_dangling", "label_dangling_better_label",
})

# L2：电气层 —— JSON 本身电气不合理，LLM 改网表能修
L2_TYPES = frozenset({
    "power_pin_not_driven", "pin_not_driven", "driver_conflict",
    "similar_labels", "duplicate_reference", "no_connect_connected",
    "no_connect_not_connected", "label_not_connected",
    "missing_power_input_pin", "missing_input_pin", "missing_bidi_pin",
})

POWER_CLASSES = frozenset({"power", "ground"})


@dataclass
class Classified:
    """一条违规的分层结果。"""

    layer: str                      # "L0" | "L1" | "L2" | "L3"
    type: str
    severity: str
    description: str
    ref: str = ""
    pin: str = ""
    pin_name: str = ""
    reason: str = ""                # 为什么归这一层（写进日志，供报告引用）
    source_net: str = ""            # L3 时：该违规涉及的源网络
    source_net_class: str = ""      # L3 时：源网络的 class（power/ground → lost-power）
    items: list[dict] = field(default_factory=list)


@dataclass
class ClassifyResult:
    """一次分层的结果。"""

    classified: list[Classified]
    parity_status: str
    routing: str                    # "LLM" | "SUSPEND" | "PASS"
    counts: dict[str, int]
    lost_nets: list[dict] = field(default_factory=list)
    extra_misconnect: list[dict] = field(default_factory=list)
    extra_geometry: list[dict] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def l0(self) -> list[Classified]:
        return [c for c in self.classified if c.layer == "L0"]

    @property
    def l1(self) -> list[Classified]:
        return [c for c in self.classified if c.layer == "L1"]

    @property
    def l2(self) -> list[Classified]:
        return [c for c in self.classified if c.layer == "L2"]

    @property
    def l3(self) -> list[Classified]:
        return [c for c in self.classified if c.layer == "L3"]

    def to_dict(self) -> dict[str, Any]:
        return {
            "parity_status": self.parity_status,
            "routing": self.routing,
            "counts": self.counts,
            "classified": [
                {
                    "layer": c.layer, "type": c.type, "severity": c.severity,
                    "description": c.description, "ref": c.ref, "pin": c.pin,
                    "pin_name": c.pin_name, "reason": c.reason,
                    "source_net": c.source_net, "source_net_class": c.source_net_class,
                }
                for c in self.classified
            ],
            "lost_nets": self.lost_nets,
            "extra_misconnect": self.extra_misconnect,
            "extra_geometry": self.extra_geometry,
            "notes": self.notes,
        }


def _ref_pin_key(v: dict) -> str:
    """违规涉及的引脚标识，形如 "U1.7"。"""
    if not v.get("ref"):
        return ""
    return f"{v['ref']}.{v['pin']}" if v.get("pin") else v["ref"]


def classify(violations: list[dict], parity: dict, netlist: dict | None = None,
             c_gate: dict | None = None, h_gate: dict | None = None) -> ClassifyResult:
    """把 ERC 违规分层，并给出处置路由。

    参数:
        violations: `parse_erc.parse_report` 的 violations 列表
        parity:     `check_parity.check` 的返回
        netlist:    源网表 JSON（用于判断电源/地网络，可选）
        c_gate:     `pipeline.gates.run_c_gate` 的返回（可选）—— C-Lint 失败项
        h_gate:     `pipeline.gates.run_h_gate` 的返回（可选）—— H-Lint 失败项

    返回: ClassifyResult

    ⚠️ **为什么要把 lint 失败项也纳入分层**：
    M3 实测 ERC 治不了「接对了没有」。实测注入 UART 回环缺陷后，
    **ERC 报 0 条违规**，只有 H-Lint H2 抓得到（"U1.PD0(RX) 与 U2.RXD(RX) 直连，未交叉"）。
    若分层器只看 ERC，这类缺陷会永远 routing=PASS → **漏检**。
    所以 lint 失败项一律归 L2（可由 LLM 改网表修好），但**只在 parity 一致时才允许路由**。
    """
    classified: list[Classified] = []
    notes: list[str] = []

    parity_status = parity.get("status", "DIFF")
    point_net: dict[str, str] = parity.get("point_net", {})
    src_net_class: dict[str, str] = parity.get("src_net_class", {})

    lost = parity.get("lost", [])
    extra_mis = parity.get("extra_misconnect", [])
    extra_geo = parity.get("extra_geometry", [])
    dangling = parity.get("dangling", [])

    # ── 建索引：哪些引脚「丢了连接」 ────────────────────────────────
    # lost 网络里的全部引脚 → 属于「意图层」范围
    lost_points: set[str] = set()
    lost_net_of: dict[str, str] = {}
    for item in lost:
        net_name = item.get("source_net", "?")
        for p in item.get("expected", []):
            key = f"{p[0]}.{p[1]}"
            lost_points.add(key)
            lost_net_of[key] = net_name
    # extra_misconnect 的引脚 → 也是「意图层」（真误连，比 lost 更严重）
    mis_points: set[str] = set()
    for item in extra_mis:
        for p in item.get("points", []):
            mis_points.add(f"{p[0]}.{p[1]}")
    # dangling 里「源侧声明过」的引脚 → 丢了连接
    for item in dangling:
        if item.get("declared"):
            p = item.get("point") or []
            if len(p) == 2:
                key = f"{p[0]}.{p[1]}"
                lost_points.add(key)
                lost_net_of.setdefault(key, point_net.get(key, "?"))

    # ── 逐条违规走判据 ─────────────────────────────────────────────
    for v in violations:
        vtype = v.get("type") or "unknown"
        severity = v.get("severity") or ""
        ref, pin, pin_name = v.get("ref", ""), v.get("pin", ""), v.get("pin_name", "")
        key = _ref_pin_key(v)

        # 【第 3 步】L0 工程噪声：规则类型属工程/层次/总线族
        if vtype in L0_TYPES:
            classified.append(Classified(
                layer="L0", type=vtype, severity=severity,
                description=v.get("description", ""), ref=ref, pin=pin, pin_name=pin_name,
                reason="规则类型属工程/层次/总线族，走 .kicad_pro 降级，不进 LLM",
                items=v.get("items", []),
            ))
            continue

        # 【第 0 步】parity 不一致 且 该违规涉及「丢了连接」的引脚 → L3 意图层
        if parity_status != "PASS" and (key in lost_points or key in mis_points):
            net_name = lost_net_of.get(key, point_net.get(key, "?"))
            net_class = src_net_class.get(net_name, "")
            sub = "lost-power" if net_class in POWER_CLASSES else "lost-signal"
            if key in mis_points:
                sub = "misconnect"
            classified.append(Classified(
                layer="L3", type=vtype, severity=severity,
                description=v.get("description", ""), ref=ref, pin=pin, pin_name=pin_name,
                reason=(f"parity 不一致（{sub}）：引脚 {key} 在源侧属于网络 "
                        f"{net_name}(class={net_class or '?'})，"
                        f"但产物侧未落在同一网络 → 生成器侧问题，改网表解决不了"),
                source_net=net_name, source_net_class=net_class,
                items=v.get("items", []),
            ))
            continue

        # parity 一致 → 布线类归 L1、电气类归 L2
        # parity 不一致 但该违规**不涉及**丢失的引脚 → 布线类是「原理图层的直接症状」，
        #   仍归 L1（不是 L0）；电气类是独立的语义问题，仍归 L2。
        if vtype in L1_TYPES:
            reason = ("parity 一致（网表意图已实现）但 KiCad 报布线类违规 → "
                      "坐标/连线问题，改网表改不动，等支线 A")
            if parity_status != "PASS":
                reason = ("parity 不一致，本条是布线层的直接症状（不涉及丢失的引脚）→ "
                          "坐标/连线问题，等支线 A")
            classified.append(Classified(
                layer="L1", type=vtype, severity=severity,
                description=v.get("description", ""), ref=ref, pin=pin, pin_name=pin_name,
                reason=reason,
                items=v.get("items", []),
            ))
            continue

        if vtype in L2_TYPES:
            classified.append(Classified(
                layer="L2", type=vtype, severity=severity,
                description=v.get("description", ""), ref=ref, pin=pin, pin_name=pin_name,
                reason="电气规则违规 → 网表语义问题，可由 LLM 改网表修正",
                source_net=point_net.get(key, ""),
                items=v.get("items", []),
            ))
            continue

        # 未归类的类型：保守处理 —— 不喂 LLM，归 L0 并记一条备注
        classified.append(Classified(
            layer="L0", type=vtype, severity=severity,
            description=v.get("description", ""), ref=ref, pin=pin, pin_name=pin_name,
            reason="未知规则类型，保守归入 L0（不喂 LLM）",
            items=v.get("items", []),
        ))
        notes.append(f"未归类的 ERC 规则类型: {vtype}")

    # ── parity 的差集本身也是「意图层」证据（即便没有对应的 ERC 违规）──
    for item in lost:
        net_name = item.get("source_net", "?")
        net_class = src_net_class.get(net_name, "")
        sub = "lost-power" if net_class in POWER_CLASSES else "lost-signal"
        classified.append(Classified(
            layer="L3", type="parity_lost", severity="error",
            description=f"源网络 {net_name} 在产物侧未落全",
            reason=f"parity 差集 lost（{sub}）：期望 {item.get('expected')}，"
                   f"被 {item.get('covering')} 部分覆盖 → 生成器侧问题",
            source_net=net_name, source_net_class=net_class,
        ))
    for item in extra_mis:
        classified.append(Classified(
            layer="L3", type="parity_extra_misconnect", severity="error",
            description=f"产物网络 {item.get('product_net')} 含源侧分属不同网络的引脚",
            reason=f"parity 差集 extra-misconnect：{item.get('points')} 在源侧分属 "
                   f"{item.get('source_nets')} → 真误连，生成器缺陷",
        ))
    # extra-geometry 不归任何层，只作证据项记进日志
    if extra_geo:
        notes.append(f"extra-geometry {len(extra_geo)} 个（符号几何副作用，不阻断、不归层）")

    # ── lint 失败项也纳入分层（都是「改网表能修」的语义问题 → L2）────
    # ⚠️ 但只有 parity 一致时它们才有资格路由到 LLM：
    #    parity 不一致时，根因在生成器侧，先修生成器再谈 lint。
    for gate_name, gate in (("C-Lint", c_gate), ("H-Lint", h_gate)):
        if not gate:
            continue
        for item in gate.get("failures", []):
            rule = item.get("rule_id", "?")
            msg = item.get("message", "")
            sev = item.get("severity", "error")
            # H-Lint 的 H6 是「建议级」，不作为阻断项，但可作为提示素材
            is_advisory = (gate_name == "H-Lint" and rule == "H6")
            layer = "L2" if not is_advisory else "L2"
            reason = (f"{gate_name} {rule} 失败：{msg} → 网表语义问题，可由 LLM 改网表修正")
            if parity_status != "PASS":
                reason = (f"{gate_name} {rule} 失败：{msg}；"
                          f"但 parity 不一致（根因在生成器侧），先修生成器")
            classified.append(Classified(
                layer=layer, type=f"{gate_name.lower()}_{rule}", severity=sev,
                description=msg, reason=reason,
            ))

    counts = {
        "L0": len([c for c in classified if c.layer == "L0"]),
        "L1": len([c for c in classified if c.layer == "L1"]),
        "L2": len([c for c in classified if c.layer == "L2"]),
        "L3": len([c for c in classified if c.layer == "L3"]),
    }

    # ── 处置路由 ───────────────────────────────────────────────────
    # 决策 C：L0/L1/L3 → SUSPEND（不喂 LLM）；只有 L2 → LLM
    if counts["L3"] > 0:
        routing = "SUSPEND"
    elif counts["L1"] > 0:
        routing = "SUSPEND"
    elif counts["L2"] > 0:
        routing = "LLM"
    else:
        routing = "PASS"

    return ClassifyResult(
        classified=classified,
        parity_status=parity_status,
        routing=routing,
        counts=counts,
        lost_nets=lost,
        extra_misconnect=extra_mis,
        extra_geometry=extra_geo,
        notes=notes,
    )


def main(argv: list[str] | None = None) -> int:
    import argparse

    ap = argparse.ArgumentParser(prog="drc_classify.py", description="ERC 违规三层分类（B2）")
    ap.add_argument("--erc", required=True, help="parse_erc 的输出 JSON")
    ap.add_argument("--parity", required=True, help="check_parity 的输出 JSON")
    ap.add_argument("--netlist", default="", help="源网表 JSON（可选）")
    ap.add_argument("--json-out", default="")
    args = ap.parse_args(argv)

    erc = json.loads(open(args.erc, encoding="utf-8").read())
    parity = json.loads(open(args.parity, encoding="utf-8").read())
    netlist = json.loads(open(args.netlist, encoding="utf-8").read()) if args.netlist else None

    res = classify(erc.get("violations", []), parity, netlist)
    print(f"路由={res.routing}  parity={res.parity_status}  分层={res.counts}")
    for c in res.classified:
        where = f" {c.ref}.{c.pin}" if c.ref else ""
        print(f"  [{c.layer}] {c.type}{where}: {c.reason[:110]}")
    if args.json_out:
        open(args.json_out, "w", encoding="utf-8").write(
            json.dumps(res.to_dict(), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
