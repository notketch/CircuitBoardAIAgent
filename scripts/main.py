#!/usr/bin/env python3
"""M4 unified entry point.

Examples
--------
Offline gate check (no API key):
  python scripts/main.py --from-netlist examples/netlist_arduino_minimal.json \
      --bom examples/bom_arduino_minimal.json --stage netlist --out runs/offline

Natural-language pipeline (requires LLM_* environment variables):
  python scripts/main.py --requirement "帮我设计一块 Arduino 最小系统板" --out runs/e2e

Documented fallback while A2 is absent (NOT true end-to-end generation):
  python scripts/main.py --from-netlist examples/netlist_arduino_minimal.json \
      --fallback-sch experiments/m3_artifacts/golden_v11.kicad_sch --out runs/fallback

Deterministic requirement-change validation:
  python scripts/main.py --rerun runs/offline --modify "把 C9 换成 100nF" \
      --stage netlist --out runs/change_ok
  python scripts/main.py --rerun runs/offline --modify "把 C5 换成 100nF" \
      --stage netlist --out runs/change_bad
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from pipeline.gates import (  # noqa: E402
    GateError, ensure_project_file, export_svg, feedback_text, run_c_gate,
    run_fallback_check, run_h_gate, write_hlint_csv,
)

EXIT_OK = 0
EXIT_GATE = 1
EXIT_JSON = 2
EXIT_TOOL = 3
EXIT_MODIFY = 4
EXIT_CHECK = 5


class PipelineError(RuntimeError):
    def __init__(self, message: str, code: int = EXIT_TOOL):
        super().__init__(message)
        self.code = code


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, default=str), encoding="utf-8")


def read_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise PipelineError(f"JSON 读取失败: {path}: {exc}", EXIT_JSON) from exc


def prepare_run_dir(out: str | None, requirement: str) -> Path:
    if out:
        path = Path(out).resolve()
    else:
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        digest = hashlib.sha256(requirement.encode("utf-8")).hexdigest()[:8]
        path = (ROOT / "runs" / f"{stamp}_{digest}").resolve()
    if path.exists() and any(path.iterdir()):
        raise PipelineError(f"输出目录已存在且非空，拒绝覆盖历史产物: {path}", EXIT_JSON)
    path.mkdir(parents=True, exist_ok=True)
    return path


def _llm_modules():
    try:
        import eval_bom
        import eval_netlist
    except Exception as exc:
        raise PipelineError(f"无法加载 LLM 公共模块: {exc}") from exc
    return eval_bom, eval_netlist


def call_model(bom_module, netlist_module, prompt: str, max_tokens: int,
               model: str, temperature: float) -> tuple[str, dict, str | None]:
    if not os.environ.get("LLM_API_KEY"):
        raise PipelineError("未设置环境变量 LLM_API_KEY；离线路径请使用 --from-netlist", EXIT_TOOL)
    if not model:
        raise PipelineError("未指定模型；请设置 LLM_MODEL 或传入 --model", EXIT_TOOL)
    try:
        client = bom_module.build_client()
        text, usage, error = bom_module.call_llm(
            client, model, prompt, temperature, max_tokens=max_tokens)
    except SystemExit as exc:
        raise PipelineError(str(exc), EXIT_TOOL) from exc
    except Exception as exc:
        raise PipelineError(f"LLM 客户端初始化失败: {exc}", EXIT_TOOL) from exc
    return text, usage, None if error is None else str(error)


def generate_bom(requirement: str, run_dir: Path, args) -> dict:
    bom_module, _ = _llm_modules()
    template = bom_module.load_prompt(5)
    schema = read_json(ROOT / "schema" / "bom_schema.json")
    import jsonschema
    validator = jsonschema.Draft202012Validator(schema)
    attempts: list[dict] = []
    feedback = ""
    for attempt in range(1, args.max_iters + 1):
        prompt = template.replace("{{REQUIREMENT}}", requirement).replace("{{PROMPT_VERSION}}", "5")
        if feedback:
            prompt += "\n\n" + feedback
        text, usage, error = call_model(bom_module, None, prompt, 4000, args.model, args.temperature)
        raw_path = run_dir / "attempts" / f"bom_{attempt}.raw.txt"
        raw_path.parent.mkdir(parents=True, exist_ok=True)
        raw_path.write_text(text or f"<<API_ERROR>> {error}", encoding="utf-8")
        parsed, _level = bom_module.try_parse(text)
        errors = sorted(validator.iter_errors(parsed), key=lambda e: list(e.path)) if parsed is not None else []
        record = {"attempt": attempt, "api_error": error, "usage": usage,
                  "parse_ok": parsed is not None, "schema_ok": not errors,
                  "schema_errors": [f"{'/'.join(map(str, e.path))}: {e.message}" for e in errors]}
        attempts.append(record)
        write_json(run_dir / "bom_attempts.json", attempts)
        if error is None and parsed is not None and not errors:
            write_json(run_dir / "bom.json", parsed)
            return parsed
        feedback = "上一轮 BOM 未通过 Schema。请修正后重新输出纯 JSON：\n" + "\n".join(record["schema_errors"][:20])
        if error:
            feedback = f"上一轮 API 调用失败: {error}"
    write_json(run_dir / "failure.json", {"stage": "BOM", "attempts": attempts})
    raise PipelineError(f"BOM 在 {args.max_iters} 轮内未通过 Schema，详见 {run_dir / 'bom_attempts.json'}", EXIT_GATE)


def validate_bom_schema(bom: dict) -> list[str]:
    import jsonschema
    schema = read_json(ROOT / "schema" / "bom_schema.json")
    errors = sorted(jsonschema.Draft202012Validator(schema).iter_errors(bom), key=lambda e: list(e.path))
    return [f"{'/'.join(map(str, e.path))}: {e.message}" for e in errors]


def run_gates(netlist: dict, bom: dict | None, run_dir: Path,
              prefix: str = "") -> tuple[dict, dict]:
    c_gate = run_c_gate(netlist, bom)
    h_gate = run_h_gate(netlist)
    write_json(run_dir / f"{prefix}check.json", c_gate)
    write_json(run_dir / f"{prefix}hlint.json", h_gate)
    write_hlint_csv(run_dir / f"{prefix}hlint.csv", h_gate)
    return c_gate, h_gate


def generate_netlist(requirement: str, bom: dict, run_dir: Path, args) -> dict:
    bom_module, netlist_module = _llm_modules()
    template = netlist_module.load_prompt(4)
    bom_text = json.dumps(bom, ensure_ascii=False)
    feedback = ""
    attempts: list[dict] = []
    last_netlist = None
    for attempt in range(1, args.max_iters + 1):
        prompt = template.replace("{{REQUIREMENT}}", requirement).replace("{{BOM_JSON}}", bom_text)
        if feedback:
            prompt += "\n\n" + feedback
        text, usage, error = call_model(bom_module, netlist_module, prompt, 8000, args.model, args.temperature)
        raw_path = run_dir / "attempts" / f"netlist_{attempt}.raw.txt"
        raw_path.parent.mkdir(parents=True, exist_ok=True)
        raw_path.write_text(text or f"<<API_ERROR>> {error}", encoding="utf-8")
        parsed, _level = netlist_module.try_parse(text)
        attempt_dir = run_dir / "attempts" / f"netlist_{attempt}"
        attempt_dir.mkdir(parents=True, exist_ok=True)
        record: dict[str, Any] = {"attempt": attempt, "api_error": error, "usage": usage,
                                  "parse_ok": parsed is not None}
        if parsed is not None:
            last_netlist = parsed
            write_json(attempt_dir / "candidate.json", parsed)
            c_gate, h_gate = run_gates(parsed, bom, attempt_dir)
            record.update({"c_ok": c_gate["ok"], "h_ok": h_gate["ok"],
                           "c_failures": c_gate["failures"], "h_failures": h_gate["failures"]})
            if c_gate["ok"] and h_gate["ok"]:
                write_json(run_dir / "netlist.json", parsed)
                write_json(run_dir / "check.json", c_gate)
                write_json(run_dir / "hlint.json", h_gate)
                write_hlint_csv(run_dir / "hlint.csv", h_gate)
                write_json(run_dir / "netlist_attempts.json", attempts + [record])
                return parsed
            feedback = feedback_text(c_gate, h_gate)
        else:
            record["error"] = "JSON 无法解析"
            feedback = "上一轮输出不是合法 JSON。请只输出符合 schema v1.1 的纯 JSON 对象。"
        attempts.append(record)
        write_json(run_dir / "netlist_attempts.json", attempts)
    if last_netlist is not None:
        write_json(run_dir / "netlist.rejected.json", last_netlist)
    write_json(run_dir / "failure.json", {"stage": "NETLIST", "attempts": attempts})
    raise PipelineError(f"网表在 {args.max_iters} 轮内未通过 C-Lint/H-Lint，详见 {run_dir / 'netlist_attempts.json'}", EXIT_GATE)


def apply_modification(netlist: dict, expression: str) -> tuple[dict, dict]:
    patterns = [
        r"把\s*((?:U|C|R|L|D|Q|Y|J|FB|F|K|SW|BT|TP|LED)\d+)\s*(?:换成|改为|替换为|改成了)\s*([^\s，,。；;]+)",
        r"(?:set|change)\s+((?:U|C|R|L|D|Q|Y|J|FB|F|K|SW|BT|TP|LED)\d+)\s+(?:to|=)\s*([^\s，,。；;]+)",
    ]
    match = None
    for pattern in patterns:
        match = re.search(pattern, expression, re.IGNORECASE)
        if match:
            break
    if not match:
        raise PipelineError(f"无法解析修改指令: {expression!r}；示例：把 C9 换成 100nF", EXIT_MODIFY)
    ref, value = match.group(1), match.group(2)
    modified = copy.deepcopy(netlist)
    component = next((c for c in modified.get("components", []) if c.get("id") == ref), None)
    if component is None:
        raise PipelineError(f"网表中不存在元件 {ref}", EXIT_MODIFY)
    old_value = component.get("value")
    component["value"] = value
    change = {"ref": ref, "field": "value", "old": old_value, "new": value,
              "expression": expression}
    modified.setdefault("design_notes", []).append(
        f"M4 确定性修改: {ref}.value {old_value} -> {value}（{expression}）")
    return modified, change


def find_external_generator() -> Path | None:
    for path in (SCRIPTS / "json_to_sch.py", ROOT / "src" / "json_to_sch.py"):
        if path.exists():
            return path
    return None


def generate_schematic(netlist: dict, run_dir: Path, args, modified: bool = False) -> Path:
    sch_dir = run_dir / "sch"
    sch_dir.mkdir(parents=True, exist_ok=True)
    project = netlist.get("project") or "circuit"
    out_sch = sch_dir / f"{project}.kicad_sch"
    generator = find_external_generator()
    if generator:
        # ⚠️ 必须带 --format all：否则 json_to_sch 只出 .kicad_sch，
        # 缺 .kicad_pro + sym-lib-table → ERC 会冒出 N 条 lib_symbol_issues 假告警。
        cmd = [sys.executable, str(generator), "--netlist", str(run_dir / "netlist.json"),
               "--out", str(out_sch), "--format", "all"]
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
        (run_dir / "sch_generator.log").write_text(
            f"command: {cmd}\nexit: {proc.returncode}\nstdout:\n{proc.stdout}\nstderr:\n{proc.stderr}",
            encoding="utf-8")
        if proc.returncode != 0 or not out_sch.exists():
            raise PipelineError(f"支线 A 原理图生成失败 (exit={proc.returncode})，见 sch_generator.log；stderr={proc.stderr[-500:]}", EXIT_TOOL)
        ensure_project_file(out_sch)
        write_json(run_dir / "generation.json", {"mode": "A2", "generator": str(generator),
                                                 "command": cmd, "exit_code": proc.returncode})
        return out_sch
    if args.fallback_sch:
        if modified:
            raise PipelineError("改需求重生成必须由支线 A 完成；黄金图兜底不能用于已修改网表", EXIT_TOOL)
        fallback = Path(args.fallback_sch).resolve()
        if not fallback.is_file():
            raise PipelineError(f"兜底原理图不存在: {fallback}", EXIT_TOOL)
        shutil.copy2(fallback, out_sch)
        sibling_pro = fallback.with_suffix(".kicad_pro")
        if sibling_pro.exists():
            shutil.copy2(sibling_pro, out_sch.with_suffix(".kicad_pro"))
        ensure_project_file(out_sch)
        write_json(run_dir / "generation.json", {
            "mode": "golden-fallback", "source": str(fallback),
            "warning": "A2 未交付；此文件不是由当前网表生成，不能作为 M4-1/M4-3  true-end-to-end 证据",
        })
        return out_sch
    raise PipelineError(
        "支线 A 未交付 scripts/json_to_sch.py。可传入 --fallback-sch 验证后半段，"
        "但该路径不是真正端到端生成。", EXIT_TOOL)


def run_check(netlist: dict, sch: Path, run_dir: Path, args) -> dict:
    external = SCRIPTS / "drc_loop.py"
    if not external.exists():
        external = ROOT / "src" / "drc_loop.py"
    if external.exists():
        cmd = [sys.executable, str(external), "--sch", str(sch),
               "--netlist", str(run_dir / "netlist.json"), "--max-rounds", str(args.max_iters)]
        proc = subprocess.run(cmd, cwd=run_dir, capture_output=True, text=True,
                              encoding="utf-8", errors="replace")
        (run_dir / "drc_loop.log").write_text(
            f"command: {cmd}\nexit: {proc.returncode}\nstdout:\n{proc.stdout}\nstderr:\n{proc.stderr}",
            encoding="utf-8")
        found = {name: run_dir / name for name in ("erc.json", "iter_log.csv", "parity.json", "parity_report.json")
                 if (run_dir / name).exists()}
        if proc.returncode not in (0, 5) or not found:
            raise PipelineError(f"支线 B 检查失败或未产出约定文件 (exit={proc.returncode})，见 drc_loop.log", EXIT_TOOL)
        result = {"mode": "B2", "ok": proc.returncode == 0, "exit_code": proc.returncode,
                  "erc": read_json(found["erc.json"]) if "erc.json" in found else {},
                  "artifacts": {k: str(v) for k, v in found.items()}}
        write_json(run_dir / "check_summary.json", result)
        return result
    return run_fallback_check(netlist, sch, run_dir, args.kicad_cli)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="M4 统一流水线入口（BOM → 网表 → 双闸门 → 原理图 → ERC/parity）")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--requirement", help="自然语言需求；触发 LLM 生成 BOM/网表")
    source.add_argument("--from-netlist", help="已有网表 JSON；离线路径不调用 LLM")
    source.add_argument("--from-bom", help="已有 BOM JSON；只调用 LLM 生成网表")
    source.add_argument("--rerun", help="旧 run 目录；读取其中 netlist.json 并应用 --modify")
    parser.add_argument("--modify", action="append", default=[], help="确定性修改，可重复；示例：把 C9 换成 100nF")
    parser.add_argument("--bom", help="BOM JSON；--from-netlist 时用于 I1-I3")
    parser.add_argument("--sch", help="--stage check 时指定已有原理图")
    parser.add_argument("--stage", choices=["all", "bom", "netlist", "sch", "check"], default="all")
    parser.add_argument("--check-only", action="store_true", help="等价于 --stage check")
    parser.add_argument("--out", help="产物目录；已存在且非空时拒绝覆盖")
    parser.add_argument("--max-iters", type=int, default=3, help="LLM 闸门重试上限（默认 3）")
    parser.add_argument("--model", default=os.environ.get("LLM_MODEL", ""))
    parser.add_argument("--temperature", type=float, default=0.2)
    parser.add_argument("--fallback-sch", help="A2 未交付时用于验证后半段的黄金原理图")
    parser.add_argument("--kicad-cli", help="kicad-cli 路径；也可设置 KICAD_CLI")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.check_only:
        args.stage = "check"
    if args.max_iters < 1:
        print("错误: --max-iters 必须 >= 1", file=sys.stderr)
        return EXIT_JSON
    if not any((args.requirement, args.from_netlist, args.from_bom, args.rerun)):
        print("错误: 必须提供 --requirement / --from-netlist / --from-bom / --rerun 之一", file=sys.stderr)
        return EXIT_JSON
    if args.modify and not args.rerun:
        print("错误: --modify 只能与 --rerun 一起使用", file=sys.stderr)
        return EXIT_JSON
    requirement = args.requirement or args.rerun or args.from_netlist or args.from_bom or "m4"
    try:
        run_dir = prepare_run_dir(args.out, requirement)
        summary: dict[str, Any] = {
            "run_dir": str(run_dir), "stage_requested": args.stage,
            "started_at": datetime.now().isoformat(timespec="seconds"),
            "llm_used": False, "modified": False, "true_end_to_end": False,
        }
        bom = None
        netlist = None
        changes = []
        rolled_back = False

        if args.rerun:
            old_dir = Path(args.rerun).resolve()
            netlist = read_json(old_dir / "netlist.json")
            old_bom_path = old_dir / "bom.json"
            if old_bom_path.exists():
                bom = read_json(old_bom_path)
            summary["source_run"] = str(old_dir)
            for expression in args.modify:
                netlist, change = apply_modification(netlist, expression)
                changes.append(change)
            summary["modified"] = bool(changes)
            summary["changes"] = changes
            write_json(run_dir / "changes.json", changes)
            write_json(run_dir / "netlist.candidate.json", netlist)
            c_gate, h_gate = run_gates(netlist, bom, run_dir, prefix="candidate.")
            if not (c_gate["ok"] and h_gate["ok"]):
                write_json(run_dir / "netlist.rejected.json", netlist)
                write_json(run_dir / "rollback.json", {
                    "status": "ROLLED_BACK", "reason": "C-Lint/H-Lint failed",
                    "changes": changes, "old_run": str(old_dir),
                    "old_artifacts_touched": False,
                })
                # The new run directory keeps the old valid netlist as the authoritative result.
                old_netlist = read_json(old_dir / "netlist.json")
                write_json(run_dir / "netlist.json", old_netlist)
                run_gates(old_netlist, bom, run_dir)
                summary.update({"status": "ROLLED_BACK", "exit_code": EXIT_CHECK,
                                "failure": "modified netlist rejected by gates"})
                write_json(run_dir / "summary.json", summary)
                print(f"[ROLLED_BACK] 修改被闸门拦下，旧 run 未被修改：{old_dir}")
                print(f"诊断: {run_dir / 'candidate.check.json'} / {run_dir / 'candidate.hlint.json'}")
                return EXIT_CHECK
            write_json(run_dir / "netlist.json", netlist)
            write_json(run_dir / "check.json", c_gate)
            write_json(run_dir / "hlint.json", h_gate)
            write_hlint_csv(run_dir / "hlint.csv", h_gate)
        elif args.from_netlist:
            netlist = read_json(Path(args.from_netlist).resolve())
            if args.bom:
                bom = read_json(Path(args.bom).resolve())
            elif netlist.get("project") == "arduino_minimal":
                default_bom = ROOT / "examples" / "bom_arduino_minimal.json"
                if default_bom.exists():
                    bom = read_json(default_bom)
            write_json(run_dir / "netlist.json", netlist)
            run_gates(netlist, bom, run_dir)
        elif args.from_bom:
            bom = read_json(Path(args.from_bom).resolve())
            errors = validate_bom_schema(bom)
            if errors:
                raise PipelineError("BOM Schema 校验失败: " + "; ".join(errors[:5]), EXIT_JSON)
            write_json(run_dir / "bom.json", bom)
            summary["llm_used"] = True
            netlist = generate_netlist(bom.get("requirement", requirement), bom, run_dir, args)
        else:
            summary["llm_used"] = True
            bom = generate_bom(args.requirement, run_dir, args)
            if args.stage == "bom":
                summary.update({"status": "PASS", "exit_code": EXIT_OK})
                write_json(run_dir / "summary.json", summary)
                print(f"[PASS] BOM: {run_dir / 'bom.json'}")
                return EXIT_OK
            netlist = generate_netlist(args.requirement, bom, run_dir, args)

        # A supplied netlist still has to pass both gates before schematic work.
        if args.from_netlist or args.from_bom:
            c_gate = read_json(run_dir / "check.json")
            h_gate = read_json(run_dir / "hlint.json")
            if not (c_gate.get("ok") and h_gate.get("ok")) and args.stage != "check":
                summary.update({"status": "GATE_FAILED", "exit_code": EXIT_GATE})
                write_json(run_dir / "summary.json", summary)
                print(f"[GATE_FAILED] 见 {run_dir / 'check.json'} / {run_dir / 'hlint.json'}", file=sys.stderr)
                return EXIT_GATE

        if args.stage == "netlist":
            summary.update({"status": "PASS", "exit_code": EXIT_OK})
            write_json(run_dir / "summary.json", summary)
            print(f"[PASS] BOM/网表/双闸门: {run_dir}")
            return EXIT_OK

        if args.stage == "check":
            if not args.sch:
                raise PipelineError("--stage check 需要 --sch 指定原理图", EXIT_JSON)
            sch = Path(args.sch).resolve()
            if not sch.is_file():
                raise PipelineError(f"原理图不存在: {sch}", EXIT_JSON)
        else:
            sch = generate_schematic(netlist, run_dir, args, modified=bool(changes))
            generation = read_json(run_dir / "generation.json")
            summary["schematic_mode"] = generation.get("mode")
            summary["true_end_to_end"] = generation.get("mode") == "A2" and summary["llm_used"]
            if args.stage == "sch":
                # Prove KiCad 8 can load the file without waiting for ERC.
                export_svg(sch, run_dir / "sch" / "preview.svg", args.kicad_cli)
                summary.update({"status": "PASS", "exit_code": EXIT_OK, "schematic": str(sch)})
                write_json(run_dir / "summary.json", summary)
                print(f"[PASS] 原理图已生成并可由 KiCad 载入: {sch}")
                return EXIT_OK

        check = run_check(netlist, sch, run_dir, args)
        summary.update({
            "status": "PASS" if check["ok"] else "CHECK_FAILED",
            "exit_code": check["exit_code"], "schematic": str(sch),
            "check_mode": check["mode"],
            "erc_total": check.get("erc", {}).get("total"),
            "parity_status": check.get("parity", {}).get("status"),
        })
        if check.get("mode", "").startswith("M4 single-pass"):
            summary["warning"] = "B2 未交付：本轮为单次 ERC+parity，不是自动修复闭环"
        if summary.get("schematic_mode") == "golden-fallback":
            summary["warning"] = (summary.get("warning", "") + "；A2 未交付：使用黄金图兜底，不是真正端到端生成").strip("；")
        write_json(run_dir / "summary.json", summary)
        if check["ok"]:
            print(f"[PASS] 全流程: {run_dir}")
        else:
            print(f"[CHECK_FAILED] ERC/parity 未通过，产物与诊断已保留: {run_dir}", file=sys.stderr)
        print(f"原理图: {sch}")
        print(f"ERC: {check.get('erc', {}).get('total')} 条；parity: {check.get('parity', {}).get('status')}")
        return check["exit_code"]
    except PipelineError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return exc.code
    except GateError as exc:
        print(f"[TOOL_ERROR] {exc}", file=sys.stderr)
        return EXIT_TOOL
    except KeyboardInterrupt:
        print("[INTERRUPTED] 用户中断；已写出的中间产物保留", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
