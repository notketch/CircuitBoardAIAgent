#!/usr/bin/env python3
"""A3 改需求重生成入口：受控变更 → A2 生成 → 四闸门回归 → 快照/回滚。

主路径为结构化 CLI；自然语言到结构化操作由主线 M2 负责。
对外导出 apply_change() / run_cycle()，供 M4 main.py 复用。
"""
from __future__ import annotations

import argparse
import copy
import json
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from change_guard import (  # noqa: E402
    AmbiguousChange, ChangeError, capacitor_candidates, format_candidates,
)
from change_ops import Op, apply_ops, parse_op  # noqa: E402
from rerun_checks import checks_passed, run_checks  # noqa: E402
from snapshot import normalize_sch, rollback, snapshot_schematic  # noqa: E402

EXIT_OK, EXIT_CHANGE, EXIT_AMBIGUOUS, EXIT_GATE, EXIT_GENERATE, EXIT_REDLINE = range(6)


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _read_json(path: Path, code: int = 1) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise ChangeError(f"JSON 读取失败: {path}: {exc}", code) from exc


def apply_change(netlist: dict, bom: dict | None, ops: list[Op | str], force: bool = False) -> dict:
    """M4 库接口：返回改后网表、BOM 与变更报告，不写文件、不生成原理图。"""
    result = apply_ops(netlist, bom, ops, force=force)
    return {"netlist": result.netlist, "bom": result.bom, "report": result.report}


def _report_md(change: dict, checks: dict, status: str, exit_code: int) -> str:
    lines = [
        "# A3 改需求重生成报告", "",
        f"- 状态：**{status}**（退出码 {exit_code}）",
        f"- 变更路由：{change.get('route')}；连接关系变化：{change.get('network_structure_changed')}",
        f"- 操作：`{json.dumps(change.get('ops', []), ensure_ascii=False)}`", "",
        "## 元件变更", "```json", json.dumps(change.get("changed_components", []), ensure_ascii=False, indent=2), "```", "",
        "## 网络变更", "```json", json.dumps(change.get("changed_nets", []), ensure_ascii=False, indent=2), "```", "",
        f"- BOM 同步：{change.get('bom_synced', [])}",
        f"- UUID 归一化幂等：{checks.get('idempotent', '未执行')}", "",
        "## 警告", *([f"- {w}" for w in change.get("warnings", [])] or ["- 无"]), "",
        "## 闸门结果", "",
        "| 闸门 | 结果 | 关键证据 |", "|---|---|---|",
    ]
    for name, item in checks.items():
        if name == "baseline_checks":
            continue
        summary = {k: v for k, v in item.items() if k in {"exit", "passed", "total", "pin_not_connected", "endpoint_off_grid", "skipped", "mismatches", "failures", "error"}}
        lines.append(f"| {name} | {'PASS' if item.get('ok') else 'FAIL'} | `{json.dumps(summary, ensure_ascii=False)}` |")
    if exit_code == EXIT_GATE:
        lines += ["", "## 结论", "改动未通过回归闸门，已拒绝提交并回滚到 A2 现场生成的 baseline；原输入文件未修改。"]
    elif exit_code == EXIT_OK:
        lines += ["", "## 结论", "改动通过全部适用闸门，原理图与 BOM 已同步，实验产物已保留。"]
    return "\n".join(lines) + "\n"


def _run(cmd: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")


def _patch_value(sch: Path, ref: str, field: str, old: Any, new: str) -> None:
    """仅属性 patch：保留 UUID/坐标；Value 与 Footprint 各只允许唯一匹配。"""
    text = sch.read_text(encoding="utf-8")
    prop = {"value": "Value", "footprint": "Footprint"}.get(field)
    if prop is None:
        raise ChangeError(f"--patch 只支持 value/footprint，不支持 {field}")
    # 以顶层 symbol 为边界，避免跨符号误替换。
    blocks = re.split(r"(?=^\t\(symbol$)", text, flags=re.MULTILINE)
    hits = 0
    for idx, block in enumerate(blocks):
        if not re.search(r'\(property\s+"Reference"\s+"' + re.escape(ref) + r'"', block):
            continue
        pattern = r'(\(property\s+"' + prop + r'"\s+")' + re.escape(str(old)) + r'(")'
        block, count = re.subn(pattern, lambda m: m.group(1) + new + m.group(2), block, count=1)
        if count != 1:
            raise ChangeError(f"patch 失败：{ref}.{field} 在原理图中不是唯一匹配")
        blocks[idx] = block
        hits += 1
    if hits != 1:
        raise ChangeError(f"patch 失败：原理图中 {ref} 不是唯一匹配")
    sch.write_text("".join(blocks), encoding="utf-8")


def run_cycle(netlist_path: str | Path, ops: list[Op | str], workdir: str | Path,
              bom_path: str | Path | None = None, *, dry_run: bool = False,
              force: bool = False, patch: bool = False, out_path: str | Path | None = None,
              interactive_handler: Callable[[str], list[str]] | None = None) -> dict[str, Any]:
    """完整一轮：baseline → 快照 → 改 JSON → patch/重生成 → 闸门 → 提交/回滚。

    返回机器可读结果，不直接 sys.exit；CLI 负责映射退出码。
    """
    netlist_path = Path(netlist_path).resolve()
    workdir = Path(workdir).resolve()
    before_dir = workdir / "00-before"
    before_dir.mkdir(parents=True, exist_ok=True)
    # 已存在的 demo 目录允许重跑，但先把上次产物保留为历史副本，避免静默覆盖。
    if any(p.name != "00-before" for p in workdir.iterdir()):
        archive = workdir / ("history-" + datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
        archive.mkdir(parents=True, exist_ok=True)
        for item in list(workdir.iterdir()):
            if item.name not in {"00-before", archive.name}:
                shutil.move(str(item), str(archive / item.name))
    netlist = _read_json(netlist_path)
    bom = _read_json(Path(bom_path).resolve()) if bom_path else None
    _write_json(before_dir / "netlist_before.json", netlist)
    if bom is not None:
        _write_json(before_dir / "bom_before.json", bom)

    def finish(status: str, code: int, checks: dict | None = None, change: dict | None = None,
               error: str = "") -> dict:
        change = change or {"ops": [], "changed_components": [], "changed_nets": [], "bom_synced": [], "warnings": []}
        checks = checks or {}
        _write_json(workdir / "06-checks.json", {"status": status, "exit_code": code, "checks": checks})
        (workdir / "05-report.md").write_text(_report_md(change, checks, status, code), encoding="utf-8")
        result = {"status": status, "exit_code": code, "workdir": str(workdir),
                  "change": change, "checks": checks}
        if error:
            result["error"] = error
        return result

    try:
        parsed_ops = [parse_op(op) if isinstance(op, str) else op for op in ops]
    except ChangeError as exc:
        _write_json(workdir / "01-request.json", {"ops": ops, "error": exc.message})
        return finish("rejected", exc.code, error=exc.message)

    # 歧义操作进入交互解析；结构化明确目标不经过 LLM。
    if any(op.kind == "set_cap_value" for op in parsed_ops):
        if not interactive_handler:
            cap_op = next(op for op in parsed_ops if op.kind == "set_cap_value")
            candidates = capacitor_candidates(netlist, cap_op.value)
            msg = f"目标不唯一，共 {len(candidates)} 个电容：\n{format_candidates(candidates)}\n请显式指定位号。"
            _write_json(workdir / "01-request.json", {"ops": [op.to_dict() for op in parsed_ops], "candidates": candidates})
            return finish("ambiguous", EXIT_AMBIGUOUS, error=msg)
        parsed_ops = [parse_op(text) for text in interactive_handler(
            "请输入要修改的电容位号（逗号分隔）: ")]
        force = True  # 交互确认等同于显式确认；H-Lint 仍有最终否决权。

    _write_json(workdir / "01-request.json", {"ops": [op.to_dict() for op in parsed_ops], "force": force, "patch": patch})
    try:
        changed = apply_ops(netlist, bom, parsed_ops, force=force, validate_each=True)
    except AmbiguousChange as exc:
        return finish("ambiguous", EXIT_AMBIGUOUS, error=exc.message)
    except ChangeError as exc:
        return finish("rejected", exc.code, error=exc.message)
    change = changed.report
    net_after = workdir / "02-netlist_after.json"
    bom_after = workdir / "03-bom_after.json"
    _write_json(net_after, changed.netlist)
    if changed.bom is not None:
        _write_json(bom_after, changed.bom)

    if dry_run:
        checks = run_checks(net_after, bom_after if changed.bom is not None else None, None, workdir, dry_run=True)
        return finish("dry_run", EXIT_OK if checks_passed(checks) else EXIT_GATE, checks, change)

    # 基线必须由 A2 当场生成，绝不使用 golden_v11。
    baseline = before_dir / "arduino_minimal.kicad_sch"
    cmd = [sys.executable, str(SCRIPTS / "json_to_sch.py"), "--json", str(netlist_path),
           "--out", str(baseline), "--format", "all", "--no-erc", "--quiet"]
    if bom_path:
        cmd += ["--bom", str(Path(bom_path).resolve())]
    proc = _run(cmd)
    _write_json(workdir / "baseline-generation.json", {"command": cmd, "exit": proc.returncode,
                                                       "stdout": proc.stdout, "stderr": proc.stderr})
    if proc.returncode != 0 or not baseline.is_file():
        return finish("baseline_generation_failed", EXIT_GENERATE, error=proc.stderr or proc.stdout)
    shutil.copy2(baseline, workdir / "02-schematic_before.kicad_sch")
    baseline_bom = Path(bom_path).resolve() if bom_path else None
    baseline_checks = run_checks(netlist_path, baseline_bom, baseline, before_dir)
    if not checks_passed(baseline_checks):
        return finish("baseline_invalid", EXIT_GATE, {"baseline_checks": baseline_checks}, change,
                      "A2 baseline 未通过回归，不能作为改前基线")

    sch_after = workdir / "04-schematic_after.kicad_sch"
    if patch:
        # patch 只覆盖单步 value/footprint，且网络必须不变。
        if change["network_structure_changed"] or len(parsed_ops) != 1 or parsed_ops[0].kind not in {"set_value", "set_footprint"}:
            return finish("rejected", EXIT_REDLINE, error="--patch 仅支持单步 value/footprint 属性修改")
        shutil.copy2(baseline, sch_after)
        for suffix in (".kicad_pro",):
            source = baseline.with_suffix(suffix)
            if source.is_file():
                shutil.copy2(source, sch_after.with_suffix(suffix))
        if (before_dir / "sym-lib-table").is_file():
            shutil.copy2(before_dir / "sym-lib-table", workdir / "sym-lib-table")
        item = change["changed_components"][0]
        try:
            _patch_value(sch_after, item["id"], item["field"], item["old"], item["new"])
        except ChangeError as exc:
            return finish("patch_failed", EXIT_GENERATE, error=exc.message)
    else:
        cmd = [sys.executable, str(SCRIPTS / "json_to_sch.py"), "--json", str(net_after),
               "--out", str(sch_after), "--format", "all", "--no-erc", "--quiet"]
        if bom_after.is_file():
            cmd += ["--bom", str(bom_after)]
        proc = _run(cmd)
        _write_json(workdir / "generation-after.json", {"command": cmd, "exit": proc.returncode,
                                                       "stdout": proc.stdout, "stderr": proc.stderr})
        if proc.returncode != 0 or not sch_after.is_file():
            return finish("generation_failed", EXIT_GENERATE, error=proc.stderr or proc.stdout)

    checks = run_checks(net_after, bom_after if changed.bom is not None else None, sch_after, workdir)
    # A2 已改为确定性 UUID；仍按 A3 约定验证归一化后的语义一致（只允许目标属性差异）。
    before_text = baseline.read_text(encoding="utf-8")
    after_text = sch_after.read_text(encoding="utf-8")
    before_count = len(re.findall(r"[0-9a-f-]{36}", before_text))
    after_count = len(re.findall(r"[0-9a-f-]{36}", after_text))
    checks["uuid_normalized"] = {"ok": before_count == after_count, "before_uuids": before_count,
                                 "after_uuids": after_count,
                                 "byte_identical": before_text == after_text,
                                 "normalized_identical": normalize_sch(before_text) == normalize_sch(after_text)}
    if out_path and checks_passed(checks):
        destination = Path(out_path).resolve()
        if destination.exists():
            return finish("rejected", EXIT_CHANGE, checks, change, f"拒绝覆盖已有输出: {destination}")
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(sch_after, destination)
        for suffix in (".kicad_pro",):
            source = sch_after.with_suffix(suffix)
            if source.is_file():
                shutil.copy2(source, destination.with_suffix(suffix))
        table = workdir / "sym-lib-table"
        if table.is_file():
            shutil.copy2(table, destination.parent / table.name)
    if not checks_passed(checks):
        # 候选不是提交产物；删除本次生成文件，快照保持不动，再显式恢复一次。
        for path in [sch_after, sch_after.with_suffix(".kicad_pro"), workdir / "sym-lib-table"]:
            if path.is_file():
                path.unlink()
        restored = rollback(before_dir, workdir)
        checks["rollback"] = {"ok": True, "restored": restored}
        return finish("rolled_back", EXIT_GATE, checks, change)
    return finish("success", EXIT_OK, checks, change)


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="A3 改需求重生成（受控变更 + 四道闸门 + 自动回滚）",
                                 epilog="退出码: 0 成功 / 1 变更失败 / 2 歧义 / 3 校验失败已回滚 / 4 生成失败 / 5 红线拒绝")
    ap.add_argument("--netlist", required=True, help="当前网表 JSON（只读，不会原地修改）")
    ap.add_argument("--op", action="append", default=[], help="受控操作，可重复；如 set_value:C9=100nF")
    ap.add_argument("--bom", help="对应 BOM JSON（提供则同步并校验）")
    ap.add_argument("--workdir", help="实验目录，默认 experiments/a3/runs/<时间戳>/")
    ap.add_argument("--out", help="成功后额外复制原理图到指定路径（拒绝覆盖）")
    ap.add_argument("--dry-run", action="store_true", help="只做变更和 JSON 闸门，不调 A2")
    ap.add_argument("--force", action="store_true", help="允许警告级风险；不可绕过 I5/I7/I2")
    ap.add_argument("--patch", action="store_true", help="单步 value/footprint 走属性 patch，保留 UUID/摆放")
    ap.add_argument("--interactive", action="store_true", help="set_cap_value 歧义时询问候选")
    ap.add_argument("--json", action="store_true", help="输出机器可读 JSON")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    workdir = args.workdir or str(ROOT / "experiments" / "a3" / "runs" / datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
    handler = None
    if args.interactive:
        def handler(_prompt: str) -> list[str]:
            candidates = capacitor_candidates(_read_json(Path(args.netlist)), "100nF")
            print(f"[歧义] 共 {len(candidates)} 个电容：\n{format_candidates(candidates)}")
            answer = input(_prompt).strip()
            refs = [x.strip() for x in answer.split(",") if x.strip()]
            if not refs:
                raise ChangeError("用户取消交互，未应用任何修改", EXIT_AMBIGUOUS)
            return [f"set_value:{ref}=100nF" for ref in refs]
    try:
        result = run_cycle(args.netlist, args.op, workdir, args.bom, dry_run=args.dry_run,
                           force=args.force, patch=args.patch, out_path=args.out,
                           interactive_handler=handler)
    except ChangeError as exc:
        result = {"status": "rejected", "exit_code": exc.code, "error": exc.message, "workdir": workdir}
    except Exception as exc:  # CLI 边界：任何未预期错误都不能伪装为成功
        result = {"status": "internal_error", "exit_code": EXIT_GENERATE, "error": repr(exc), "workdir": workdir}
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"[{result['status']}] exit={result['exit_code']} workdir={result['workdir']}")
        if result.get("error"):
            print(result["error"], file=sys.stderr)
        for name, item in result.get("checks", {}).items():
            if name == "baseline_checks":
                continue
            print(f"  {name}: {'PASS' if item.get('ok') else 'FAIL'}")
        print(f"报告: {Path(result['workdir']) / '05-report.md'}")
    return result["exit_code"]


if __name__ == "__main__":
    raise SystemExit(main())
