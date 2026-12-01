#!/usr/bin/env python3
"""M4 gate adapters and the no-B2 fallback for ERC + parity.

The module deliberately imports the frozen M2/M3 validators instead of
reimplementing their rules.  The fallback checker is equivalent only for the
M4 integration contract; it does not claim to be branch B's closed-loop DRC.
"""
from __future__ import annotations

import csv
import json
import os
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import check_netlist as c_lint  # noqa: E402
import hlint as h_lint  # noqa: E402

PIN_RE = re.compile(r"\b((?:U|C|R|L|D|Q|Y|J|FB|F|K|SW|BT|TP|LED)\d+)\.([A-Za-z0-9_~+#-]+)")
REF_RE = re.compile(r"\b((?:U|C|R|L|D|Q|Y|J|FB|F|K|SW|BT|TP|LED)\d+)(?=[=:])")


class GateError(RuntimeError):
    """A gate could not run because its input or tool was unusable."""


def _failure(stage: str, rule_id: str, message: str, severity: str = "error") -> dict[str, str]:
    match = PIN_RE.search(message)
    ref_match = match or REF_RE.search(message)
    return {
        "stage": stage,
        "rule_id": rule_id,
        "ref": ref_match.group(1) if ref_match else "",
        "pin": match.group(2) if match else "",
        "severity": severity,
        "message": message,
    }


def run_c_gate(netlist: dict, bom: dict | None = None) -> dict[str, Any]:
    """Run frozen C-Lint and normalize failures for feedback prompts."""
    adapter_errors: list[dict[str, str]] = []
    try:
        result = c_lint.check_netlist(netlist, bom=bom)
    except Exception as exc:
        # Some historical negative cases trigger an M2 bug only in the BOM
        # comparison branch.  Re-run without BOM to preserve rule-level
        # diagnostics, but keep the gate red through an explicit adapter error.
        try:
            result = c_lint.check_netlist(netlist, bom=None)
            adapter_errors.append(_failure(
                "C-Lint", "BOM_CHECK", f"BOM 比较分支异常，已降级重跑规则: {exc}"))
        except Exception as fallback_exc:
            return {
                "ok": False,
                "result": {},
                "failures": [_failure("C-Lint", "INPUT", f"校验器无法读取网表: {fallback_exc}")],
            }
    failures: list[dict[str, str]] = list(adapter_errors)
    if not result["schema_ok"]:
        failures.extend(_failure("C-Lint", "SCHEMA", m) for m in result["schema_errors"])
    for rule_id, (ok, messages) in result["invariant_results"].items():
        if not ok:
            failures.extend(_failure("C-Lint", rule_id, m) for m in messages)
    for rule_id, (ok, messages) in result["clint_results"].items():
        if not ok:
            failures.extend(_failure("C-Lint", rule_id, m) for m in messages)
    if not result["n9_ok"]:
        failures.extend(_failure("C-Lint", "N9", m) for m in result["n9_msgs"])
    ok = (not adapter_errors and result["schema_ok"] and result["consistency_ok"]
          and result["electrical_ok"] and result["n9_ok"])
    return {"ok": ok, "result": result, "failures": failures}


def run_h_gate(netlist: dict) -> dict[str, Any]:
    """Run frozen H-Lint and normalize failures for feedback prompts."""
    try:
        idx = h_lint.NetlistIndex(netlist)
        result = h_lint.check_h(idx)
    except Exception as exc:
        return {
            "ok": False,
            "result": {},
            "failures": [_failure("H-Lint", "INPUT", f"校验器无法读取网表: {exc}")],
        }
    failures: list[dict[str, str]] = []
    for rule_id, (ok, messages) in result.items():
        if messages:
            severity = h_lint.H_RULE_SEVERITY.get(rule_id, "error")
            failures.extend(_failure("H-Lint", rule_id, m, severity) for m in messages)
    return {"ok": all(ok for ok, _ in result.values()),
            "result": result, "failures": failures}


def write_hlint_csv(path: Path, h_gate: dict[str, Any], source: str = "netlist.json") -> None:
    """Write the C4-compatible CSV using H-Lint's existing column convention."""
    path.parent.mkdir(parents=True, exist_ok=True)
    result = h_gate.get("result", {})
    counts = {rid: len(messages) for rid, (_ok, messages) in result.items() if messages}
    with path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.writer(handle)
        writer.writerow(["file", "project", "h_ok", *[f"H{i}" for i in range(1, 11)]])
        writer.writerow([source, "1" if h_gate.get("ok") else "0",
                         *[counts.get(f"H{i}", 0) for i in range(1, 11)]])


def feedback_text(c_gate: dict[str, Any], h_gate: dict[str, Any]) -> str:
    lines = ["上一轮网表未通过闸门。请只修正以下失败项，保持 schema v1.1 和 BOM 不变："]
    for item in [*c_gate.get("failures", []), *h_gate.get("failures", [])]:
        location = f"{item['ref']}.{item['pin']}" if item["ref"] else ""
        lines.append(f"- [{item['stage']} {item['rule_id']}] {location} {item['message']}".strip())
    return "\n".join(lines)


def _pin_key(ref: str, pin: str) -> tuple[str, str]:
    return ref, str(pin)


def _expected_components(netlist: dict) -> tuple[set[frozenset[tuple[str, str]]], set[tuple[str, str]], dict]:
    components = {c["id"]: c for c in netlist.get("components", [])}
    pin_numbers: dict[tuple[str, str], str] = {}
    for ref, comp in components.items():
        for pin in comp.get("pins", []):
            name = pin.get("name")
            if name is not None:
                pin_numbers[(ref, str(name))] = str(pin.get("number") or name)
    expected: set[frozenset[tuple[str, str]]] = set()
    all_expected: set[tuple[str, str]] = set()
    for net in netlist.get("nets", []):
        keys = set()
        for conn in net.get("connections", []):
            ref = conn.get("ref")
            name = conn.get("pin")
            if ref is None or name is None:
                continue
            keys.add(_pin_key(ref, pin_numbers.get((ref, str(name)), str(name))))
        if len(keys) > 1:
            expected.add(frozenset(keys))
            all_expected.update(keys)
    return expected, all_expected, pin_numbers


def parity_report(netlist: dict, kicadxml: Path) -> dict[str, Any]:
    """Compare multi-pin connectivity equivalence classes, not net names.

    `dangling` follows the M4 historical definition: actual exported pins that
    do not belong to any multi-node net.  `coverage_geometry` reproduces the
    plan's 29/68 accounting; `coverage_expected` excludes undeclared pins such
    as U1.22 and is therefore the stricter semantic coverage.
    """
    try:
        root = ET.parse(kicadxml).getroot()
    except Exception as exc:
        raise GateError(f"无法读取导出的 KiCad XML 网表 {kicadxml}: {exc}") from exc
    actual: set[frozenset[tuple[str, str]]] = set()
    all_actual: set[tuple[str, str]] = set()
    for net in root.findall(".//net"):
        keys = {_pin_key(node.get("ref", ""), node.get("pin", ""))
                for node in net.findall("node")}
        all_actual.update(keys)
        if len(keys) > 1:
            actual.add(frozenset(keys))
    expected, all_expected, pin_numbers = _expected_components(netlist)
    actual_multi_pins = set().union(*actual) if actual else set()
    lost = expected - actual
    extra = actual - expected
    matched_expected = all_expected & actual_multi_pins
    denominator = len(all_expected)
    return {
        "status": "PASS" if not lost and not extra else "DIFF",
        "expected_multi_nets": len(expected),
        "actual_multi_nets": len(actual),
        "expected_pin_points": denominator,
        "actual_pin_points": len(all_actual),
        "actual_multi_pin_points": len(actual_multi_pins),
        "matched_expected_pin_points": len(matched_expected),
        "lost": len(lost),
        "extra": len(extra),
        "dangling": len(all_actual - actual_multi_pins),
        "coverage_geometry": round(len(actual_multi_pins) / denominator, 6) if denominator else 1.0,
        "coverage_expected": round(len(matched_expected) / denominator, 6) if denominator else 1.0,
        "lost_components": [sorted(component) for component in sorted(lost, key=lambda x: sorted(x))],
        "extra_components": [sorted(component) for component in sorted(extra, key=lambda x: sorted(x))],
        "note": "net names are ignored; connectivity equivalence classes are compared",
    }


def ensure_project_file(sch: Path) -> Path:
    """Create the minimal KiCad 8 project file needed for stable ERC counts."""
    project = sch.with_suffix(".kicad_pro")
    if not project.exists():
        data = {
            "board": {}, "meta": {"filename": project.name, "version": 1},
            "net_settings": {}, "pcbnew": {}, "schematic": {}, "sheets": [],
            "text_variables": {},
            "erc": {"rule_severities": {
                "lib_symbol_issues": "ignore",
                "pin_not_connected": "error",
            }},
        }
        project.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return project


def find_kicad_cli(explicit: str | None = None) -> str:
    candidates = [explicit, os.environ.get("KICAD_CLI"), "kicad-cli"]
    if os.name == "nt":
        candidates.extend([r"D:\KiCad8\bin\kicad-cli.exe", r"D:\KiCad\bin\kicad-cli.exe"])
    for candidate in candidates:
        if not candidate:
            continue
        found = shutil.which(candidate)
        if found:
            return found
        if Path(candidate).is_file():
            return candidate
    raise GateError("找不到 kicad-cli；请设置 KICAD_CLI 或传入 --kicad-cli")


def _erc_counts(document: dict) -> dict[str, Any]:
    violations = [v for sheet in document.get("sheets", []) for v in sheet.get("violations", [])]
    by_type = Counter(v.get("type", "unknown") for v in violations)
    by_severity = Counter(v.get("severity", "unknown") for v in violations)
    l1_types = {"pin_not_connected", "power_pin_not_driven", "pin_not_driven"}
    l1 = sum(by_type[t] for t in l1_types)
    return {
        "total": len(violations),
        "errors": by_severity.get("error", 0),
        "warnings": by_severity.get("warning", 0),
        "by_type": dict(by_type),
        "l1_layout_or_connection": l1,
        "l2_l3_or_other": len(violations) - l1,
        "violations": violations,
    }


def run_erc(sch: Path, out_json: Path, kicad_cli: str | None = None) -> dict[str, Any]:
    """Run one ERC pass.  This is the documented fallback when B2 is absent."""
    cli = find_kicad_cli(kicad_cli)
    ensure_project_file(sch)
    out_json.parent.mkdir(parents=True, exist_ok=True)
    cmd = [cli, "sch", "erc", "--format", "json", "--exit-code-violations",
           "--output", str(out_json), str(sch)]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if not out_json.exists():
        raise GateError(f"KiCad ERC 未生成报告 (exit={proc.returncode}): {proc.stderr[-500:]}")
    try:
        document = json.loads(out_json.read_text(encoding="utf-8"))
    except Exception as exc:
        raise GateError(f"KiCad ERC JSON 无法解析: {exc}") from exc
    summary = _erc_counts(document)
    summary.update({
        "kicad_exit_code": proc.returncode,
        "pipeline_exit_code": 0 if summary["total"] == 0 else 5,
        "command": cmd,
        "stdout_tail": proc.stdout[-1000:],
        "stderr_tail": proc.stderr[-1000:],
    })
    return summary


def export_netlist(sch: Path, out_xml: Path, kicad_cli: str | None = None) -> None:
    cli = find_kicad_cli(kicad_cli)
    out_xml.parent.mkdir(parents=True, exist_ok=True)
    cmd = [cli, "sch", "export", "netlist", "--format", "kicadxml",
           "--output", str(out_xml), str(sch)]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0 or not out_xml.exists():
        raise GateError(f"KiCad 网表导出失败 (exit={proc.returncode}): {proc.stderr[-500:]}")


def export_svg(sch: Path, out_svg: Path, kicad_cli: str | None = None) -> None:
    cli = find_kicad_cli(kicad_cli)
    out_svg.parent.mkdir(parents=True, exist_ok=True)
    cmd = [cli, "sch", "export", "svg", "--output", str(out_svg), str(sch)]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0 or not out_svg.exists():
        raise GateError(f"KiCad SVG 导出失败 (exit={proc.returncode}): {proc.stderr[-500:]}")


def write_iter_log(path: Path, rows: list[dict]) -> None:
    fields = ["iteration", "input", "erc_exit_code", "violation_layer", "parity_diff",
              "action", "result", "elapsed_s", "tokens"]
    with path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def run_fallback_check(netlist: dict, sch: Path, run_dir: Path,
                       kicad_cli: str | None = None) -> dict[str, Any]:
    """M4 equivalent of C2 when scripts/drc_loop.py has not been delivered."""
    erc_path = run_dir / "erc.json"
    erc = run_erc(sch, erc_path, kicad_cli)
    xml_path = run_dir / "exported.net"
    export_netlist(sch, xml_path, kicad_cli)
    parity = parity_report(netlist, xml_path)
    (run_dir / "parity.json").write_text(
        json.dumps(parity, ensure_ascii=False, indent=2), encoding="utf-8")
    svg_path = run_dir / "sch" / "preview.svg"
    export_svg(sch, svg_path, kicad_cli)
    passed = erc["pipeline_exit_code"] == 0 and parity["status"] == "PASS"
    write_iter_log(run_dir / "iter_log.csv", [{
        "iteration": 1,
        "input": sch.name,
        "erc_exit_code": erc["pipeline_exit_code"],
        "violation_layer": "L1" if erc["l1_layout_or_connection"] else "L2/L3",
        "parity_diff": f"lost={parity['lost']};extra={parity['extra']};dangling={parity['dangling']}",
        "action": "single-pass fallback; no LLM repair for L1",
        "result": "PASS" if passed else "FAIL",
        "elapsed_s": "",
        "tokens": 0,
    }])
    return {
        "mode": "M4 single-pass ERC + parity fallback (B2 not delivered)",
        "ok": passed,
        "exit_code": 0 if passed else 5,
        "erc": erc,
        "parity": parity,
        "erc_json": str(erc_path),
        "parity_json": str(run_dir / "parity.json"),
        "iter_log": str(run_dir / "iter_log.csv"),
        "svg": str(svg_path),
    }
