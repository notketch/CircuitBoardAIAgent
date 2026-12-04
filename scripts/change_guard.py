"""A3 歧义消解与危险变更守卫（不修改 M1-M3 校验器）。"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

POWER_RESERVED = {"VCC", "+5V", "+3V3", "VBUS", "VBUSB", "AVCC", "3V3OUT"}
GROUND_RESERVED = {"GND", "AGND"}


@dataclass
class ChangeError(Exception):
    message: str
    code: int = 1
    details: dict[str, Any] = field(default_factory=dict)


@dataclass
class AmbiguousChange(ChangeError):
    candidates: list[dict[str, Any]] = field(default_factory=list)

    def __init__(self, message: str, candidates: list[dict[str, Any]]):
        super().__init__(message, 2, {"candidates": candidates})
        self.candidates = candidates


def component(netlist: dict, ref: str) -> dict:
    for comp in netlist.get("components", []):
        if comp.get("id") == ref:
            return comp
    raise ChangeError(f"元件不存在: {ref}")


def net_by_name(netlist: dict, name: str) -> dict:
    for net in netlist.get("nets", []):
        if net.get("name") == name:
            return net
    raise ChangeError(f"网络不存在: {name}")


def connection_signature(netlist: dict) -> list[dict]:
    """连接关系指纹；忽略网名/notes，保留每个网络内的引脚集合。"""
    return sorted(
        (tuple(sorted((str(c.get("ref")), str(c.get("pin")))
                      for c in net.get("connections", [])))
         for net in netlist.get("nets", [])),
        key=repr,
    )


def pin_net_map(netlist: dict) -> dict[tuple[str, str], str]:
    out: dict[tuple[str, str], str] = {}
    for net in netlist.get("nets", []):
        for conn in net.get("connections", []):
            key = (str(conn.get("ref")), str(conn.get("pin")))
            if key in out:
                raise ChangeError(
                    f"[I5] 引脚 {key[0]}.{key[1]} 同时接到 {out[key]} 和 {net.get('name')}",
                    5, {"rule": "I5"},
                )
            out[key] = net.get("name")
    return out


def assert_hard_redlines(netlist: dict) -> None:
    """I5/I7 不可 --force 绕过；每次操作后调用。"""
    pin_net_map(netlist)
    for net in netlist.get("nets", []):
        name, cls = net.get("name"), net.get("class")
        if cls == "power" and name not in POWER_RESERVED:
            raise ChangeError(f"[I7] 电源网名 {name} 不在保留集", 5, {"rule": "I7"})
        if cls == "ground" and name not in GROUND_RESERVED:
            raise ChangeError(f"[I7] 地网名 {name} 必须是 GND 或 AGND", 5, {"rule": "I7"})
        if name in GROUND_RESERVED and cls != "ground":
            raise ChangeError(f"[I7] 网 {name} 名字是地，但 class={cls}", 5, {"rule": "I7"})
        if name in POWER_RESERVED and cls != "power":
            raise ChangeError(f"[I7] 网 {name} 名字是电源，但 class={cls}", 5, {"rule": "I7"})


def crystal_net_names(netlist: dict) -> set[str]:
    return {n["name"] for n in netlist.get("nets", []) if n.get("class") == "clock"}


def value_warnings(netlist: dict, ref: str, old: str, new: str) -> list[str]:
    comp = component(netlist, ref)
    if comp.get("type") != "CAP":
        return []
    cap_nets = {c.get("pin") for n in netlist.get("nets", []) if n["name"] in crystal_net_names(netlist)
                for c in n.get("connections", []) if c.get("ref") == ref}
    if cap_nets and old.strip().lower() != new.strip().lower():
        return [f"{ref} 是晶振负载电容，改成 {new} 会导致晶振不起振；需 --force 才进入 H-Lint H3 闸门裁决"]
    return []


def capacitor_candidates(netlist: dict, value: str) -> list[dict[str, Any]]:
    caps = [c for c in netlist.get("components", []) if c.get("type") == "CAP"]
    clock_nets = crystal_net_names(netlist)
    out = []
    for cap in caps:
        cap_clock_nets = [n["name"] for n in netlist.get("nets", [])
                          if n["name"] in clock_nets
                          and any(c.get("ref") == cap["id"] for c in n.get("connections", []))]
        out.append({
            "id": cap["id"], "value": cap.get("value"),
            "usage": cap.get("description", ""),
            "risk": "晶振负载电容" if cap_clock_nets else "",
            "already_target": str(cap.get("value", "")).strip().lower() == value.strip().lower(),
        })
    return out


def format_candidates(candidates: list[dict[str, Any]]) -> str:
    lines = []
    for item in candidates:
        flag = "已是目标值" if item["already_target"] else item["risk"] or "可修改"
        lines.append(f"  {item['id']:>4}  {item['value']:<8} {item['usage']} [{flag}]")
    return "\n".join(lines)
