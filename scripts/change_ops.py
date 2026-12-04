"""A3 受控变更模型：只允许十种白名单操作，不接受任意 JSON patch。"""
from __future__ import annotations

import copy
import re
from dataclasses import dataclass, field
from typing import Any

from change_guard import (
    ChangeError, assert_hard_redlines, component, connection_signature,
    net_by_name, pin_net_map, value_warnings,
)

KINDS = {
    "set_value", "set_footprint", "set_note", "set_pin_number",
    "set_net_note", "rename_net", "add_cap", "remove_comp",
    "move_conn", "set_cap_value",
}
STRUCTURAL_KINDS = {"add_cap", "remove_comp", "move_conn"}
REF_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*\d+$")
PIN_RE = re.compile(r"^([A-Za-z][A-Za-z0-9_]*\d+)\.([A-Za-z0-9_~+#-]+)$")


@dataclass
class Op:
    kind: str
    target: str
    value: str = ""
    args: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {"kind": self.kind, "target": self.target, "value": self.value, **self.args}


@dataclass
class ChangeResult:
    netlist: dict
    bom: dict | None
    report: dict


def parse_op(text: str) -> Op:
    if ":" not in text:
        raise ChangeError(f"操作格式错误: {text!r}；应为 kind:target[=value]")
    kind, rest = text.split(":", 1)
    kind = kind.strip().lower()
    if kind not in KINDS:
        raise ChangeError(f"未知操作符 {kind!r}；白名单: {', '.join(sorted(KINDS))}")
    if kind == "move_conn":
        if ":" not in rest:
            raise ChangeError("move_conn 语法: move_conn:C5.1:NET->GND")
        target, move = rest.split(":", 1)
        if "->" not in move:
            raise ChangeError("move_conn 缺少 ->目标网络")
        source, dest = move.split("->", 1)
        return Op(kind, target.strip(), args={"source": source.strip(), "dest": dest.strip()})
    if kind == "set_cap_value":
        target, sep, value = rest.partition("=")
        return Op(kind, target.strip(), (value if sep else target).strip())
    target, sep, tail = rest.partition("=")
    if ":" in target:
        target, inline = target.split(":", 1)
        tail = f"{inline}:{tail}" if sep else inline
        sep = "="
    op = Op(kind, target.strip(), tail.strip() if sep else "")
    if kind == "add_cap":
        if sep:
            # 兼容 add_cap:C13=100nF:between=A,B 与 add_cap:C13=100nF,between=A,B
            op.value, colon, params = op.value.partition(":")
            if not colon and "between=" in op.value:
                op.value, params = op.value.split(",between=", 1)
                params = "between=" + params
            if params.startswith("between="):
                # between 的值本身含逗号，不能按逗号拆成多个参数。
                op.args["between"] = params[len("between="):].strip()
            else:
                for part in params.split(","):
                    if "=" in part:
                        key, val = part.split("=", 1)
                        op.args[key.strip()] = val.strip()
        if not op.value or not op.args.get("between"):
            raise ChangeError("add_cap 语法: add_cap:C13=100nF:between=U1.AREF,GND")
    elif kind in {"set_value", "set_footprint", "set_note", "set_pin_number", "set_net_note", "set_cap_value"}:
        if not sep or not op.value:
            raise ChangeError(f"{kind} 需要非空值: {kind}:<target>=<value>")
    if kind != "rename_net" and kind not in {"set_net_note", "set_cap_value"}:
        valid_target = PIN_RE.match(op.target) if kind == "set_pin_number" else REF_RE.match(op.target)
        if not valid_target:
            raise ChangeError(f"非法元件位号: {op.target!r}")
    return op


def _bom_component(bom: dict, ref: str) -> dict | None:
    return next((c for c in bom.get("components", []) if c.get("id") == ref), None)


def _sync(bom: dict, ref: str, net_comp: dict, result: dict, include_pins: bool = False) -> None:
    bc = _bom_component(bom, ref)
    if bc is None:
        raise ChangeError(f"[I1] BOM 中缺少元件 {ref}，无法同步", 5, {"rule": "I1"})
    for key in ("type", "value", "manufacturer", "mpn", "footprint", "description", "quantity", "notes"):
        if key in net_comp:
            bc[key] = copy.deepcopy(net_comp[key])
    if include_pins:
        bc["pins"] = copy.deepcopy(net_comp.get("pins", []))
    result["bom_synced"].append(ref)


def _check_component_pins_preserved(before: dict, after: dict, bom: dict | None) -> None:
    if not bom:
        return
    before_pins = {c["id"]: {p.get("name") for p in c.get("pins", [])} for c in before["components"]}
    for bc in bom.get("components", []):
        ref = bc["id"]
        if ref in before_pins:
            now = {p.get("name") for c in after["components"] if c["id"] == ref
                   for p in c.get("pins", [])}
            lost = {p.get("name") for p in bc.get("pins", [])} - now
            if lost and ref in before_pins:
                raise ChangeError(f"[I2] {ref} 删除了 BOM 已列引脚 {sorted(lost)}", 5, {"rule": "I2"})


def apply_ops(netlist: dict, bom: dict | None, ops: list[Op | str], force: bool = False,
              validate_each: bool = False) -> ChangeResult:
    """纯函数：深拷贝输入并执行操作；原 netlist/bom 不被修改。"""
    after = copy.deepcopy(netlist)
    bom_after = copy.deepcopy(bom) if bom is not None else None
    parsed = [parse_op(op) if isinstance(op, str) else op for op in ops]
    if not parsed:
        raise ChangeError("至少需要一个 --op 操作")
    result: dict[str, Any] = {
        "ops": [op.to_dict() for op in parsed], "changed_components": [], "changed_nets": [],
        "bom_synced": [], "warnings": [], "rejected": [],
        "network_structure_changed": False, "route": "T1",
    }
    before_sig = connection_signature(after)
    for op in parsed:
        if op.kind not in KINDS:
            raise ChangeError(f"非白名单操作: {op.kind}", 5)
        snapshot = copy.deepcopy(after)
        try:
            if op.kind == "set_cap_value":
                from change_guard import capacitor_candidates
                candidates = capacitor_candidates(after, op.value)
                result["warnings"].append(
                    f"电容目标不唯一，共 {len(candidates)} 个候选：\n" +
                    "\n".join(f"{c['id']}={c['value']}" for c in candidates)
                )
                raise ChangeError("请显式指定电容位号，例如 --op set_value:C9=100nF", 2,
                                  {"candidates": candidates})
            if op.kind in {"set_value", "set_footprint", "set_note", "set_pin_number"}:
                component_ref = op.target.split(".", 1)[0] if op.kind == "set_pin_number" else op.target
                comp = component(after, component_ref)
                field_name = {"set_value": "value", "set_footprint": "footprint",
                              "set_note": "notes", "set_pin_number": "pins"}[op.kind]
                if op.kind == "set_pin_number":
                    match = PIN_RE.match(op.target)
                    if not match:
                        raise ChangeError("set_pin_number 目标应为 REF.PINNAME，例如 U1.VCC")
                    pin = next((p for p in comp.get("pins", []) if p.get("name") == match.group(2)), None)
                    if pin is None:
                        raise ChangeError(f"引脚不存在: {op.target}")
                    old = pin.get("number")
                    pin["number"] = op.value
                    changed = {"id": comp["id"], "field": f"pins.{match.group(2)}.number",
                               "old": old, "new": op.value}
                else:
                    old = comp.get(field_name)
                    if str(old or "") == op.value:
                        raise ChangeError(f"[E-NOOP] {op.target} 已经是 {op.value}，无需修改")
                    if op.kind == "set_value":
                        warns = value_warnings(after, op.target, str(old or ""), op.value)
                        if warns and not force:
                            raise ChangeError("；".join(warns) + "；确认风险请加 --force", 1, {"warnings": warns})
                        result["warnings"].extend(warns)
                    comp[field_name] = op.value
                    changed = {"id": comp["id"], "field": field_name, "old": old, "new": op.value}
                result["changed_components"].append(changed)
                if bom_after is not None:
                    _sync(bom_after, component_ref, comp, result, include_pins=op.kind == "set_pin_number")
                if connection_signature(after) != before_sig:
                    raise ChangeError("属性操作符改变了连接关系", 5)
            elif op.kind in {"set_net_note", "rename_net"}:
                net = net_by_name(after, op.target)
                if op.kind == "rename_net":
                    if net["name"] in {"GND", "AGND"} or any(
                            n.get("name") == op.value for n in after["nets"]):
                        raise ChangeError(f"不允许改名为保留网名或已存在网名: {op.value}", 5)
                    old = net["name"]
                    net["name"] = op.value
                    result["changed_nets"].append({"field": "name", "old": old, "new": op.value})
                else:
                    old = net.get("notes")
                    net["notes"] = op.value
                    result["changed_nets"].append({"name": net["name"], "field": "notes", "old": old, "new": op.value})
            elif op.kind == "add_cap":
                if not REF_RE.match(op.target) or any(c["id"] == op.target for c in after["components"]):
                    raise ChangeError(f"新增位号非法或已存在: {op.target}")
                ends = [x.strip() for x in op.args["between"].split(",")]
                if len(ends) != 2:
                    raise ChangeError("--between 需要两个网络或 REF.PIN，以逗号分隔")
                resolved = []
                for end in ends:
                    if "." in end:
                        ref, pin = end.split(".", 1)
                        comp = component(after, ref)
                        if not any(p.get("name") == pin for p in comp.get("pins", [])):
                            raise ChangeError(f"引脚不存在: {end}")
                        mapping = pin_net_map(after)
                        if (ref, pin) not in mapping:
                            raise ChangeError(f"引脚未连接，无法加入电容: {end}")
                        resolved.append(mapping[(ref, pin)])
                    else:
                        net_by_name(after, end)
                        resolved.append(end)
                if resolved[0] == resolved[1]:
                    raise ChangeError("新增电容两端不能是同一网络（短路）")
                new_comp = {
                    "id": op.target, "type": "CAP", "value": op.value,
                    "footprint": op.args.get("footprint", "0805_2012Metric"),
                    "symbol": "Device:C", "quantity": 1,
                    "description": op.args.get("description", "A3 新增去耦电容"),
                    "pins": [{"number": "1", "name": "1"}, {"number": "2", "name": "2"}],
                    "notes": "由 A3 --add-cap 新增",
                }
                after["components"].append(new_comp)
                for idx, net_name in enumerate(resolved, 1):
                    net_by_name(after, net_name)["connections"].append(
                        {"ref": op.target, "pin": str(idx), "pin_number": str(idx)})
                note = f"A3 新增 {op.target}（{op.value}），连接 {resolved[0]} 与 {resolved[1]}"
                notes = after.setdefault("design_notes", [])
                if note not in notes:
                    notes.append(note)
                result["changed_components"].append({"id": op.target, "field": "component", "old": None, "new": op.value})
                result["changed_nets"].append({"added": op.target, "between": resolved})
                result["warnings"].append(f"已自动补充 design_notes: {note}")
                if bom_after is not None:
                    bom_after.setdefault("components", []).append(copy.deepcopy(new_comp))
                    result["bom_synced"].append(op.target)
            elif op.kind == "remove_comp":
                comp = component(after, op.target)
                after["components"] = [c for c in after["components"] if c["id"] != op.target]
                for net in after["nets"]:
                    net["connections"] = [c for c in net.get("connections", []) if c.get("ref") != op.target]
                after["nets"] = [n for n in after["nets"] if n.get("connections")]
                result["changed_components"].append({"id": op.target, "field": "component", "old": comp.get("value"), "new": None})
                if bom_after is not None:
                    bom_after["components"] = [c for c in bom_after.get("components", []) if c["id"] != op.target]
                    result["bom_synced"].append(op.target)
            elif op.kind == "move_conn":
                match = PIN_RE.match(op.target)
                if not match:
                    raise ChangeError("move_conn 目标应为 REF.PIN")
                ref, pin = match.groups()
                component(after, ref)
                dest = op.args.get("dest")
                net_by_name(after, dest)
                old_net = None
                original_conn = None
                for net in after["nets"]:
                    for idx, conn in enumerate(net["connections"]):
                        if conn.get("ref") == ref and conn.get("pin") == pin:
                            old_net = net["name"]
                            original_conn = copy.deepcopy(conn)
                            net["connections"].pop(idx)
                            break
                if old_net is None:
                    raise ChangeError(f"引脚未连接: {op.target}")
                if old_net == dest:
                    raise ChangeError(f"[E-NOOP] {op.target} 已经在 {dest}")
                moved = original_conn or {"ref": ref, "pin": pin, "pin_number": pin}
                if op.args.get("pin_number"):
                    moved["pin_number"] = op.args["pin_number"]
                net_by_name(after, dest)["connections"].append(moved)
                result["changed_nets"].append({"pin": op.target, "old": old_net, "new": dest})
            assert_hard_redlines(after)
            _check_component_pins_preserved(snapshot, after, bom_after)
            if validate_each:
                # 冻结 M2 校验器：批次中的每个中间状态也必须是合法网表。
                import check_netlist
                gate = check_netlist.check_netlist(after, bom=bom_after)
                failures = []
                failures.extend(gate.get("schema_errors", []))
                for group in ("invariant_results", "clint_results"):
                    for rule, (ok, messages) in gate.get(group, {}).items():
                        if not ok:
                            failures.extend(f"{rule}: {m}" for m in messages)
                failures.extend(gate.get("n9_msgs", []))
                if failures:
                    raise ChangeError("中间网表校验失败: " + "；".join(failures), 1,
                                      {"rule": "intermediate_c_lint"})
        except ChangeError as exc:
            result["rejected"].append({"op": op.to_dict(), "code": exc.code, "message": exc.message})
            raise
    after_sig = connection_signature(after)
    result["network_structure_changed"] = after_sig != before_sig
    # 属性操作不得改变连接；结构操作按实际指纹分类，不靠启发式。
    if any(op.kind not in STRUCTURAL_KINDS for op in parsed) and not result["network_structure_changed"]:
        result["route"] = "T1"
    else:
        result["route"] = "T2" if result["network_structure_changed"] else "T1"
    result["connection_signature_unchanged"] = after_sig == before_sig
    return ChangeResult(after, bom_after, result)
