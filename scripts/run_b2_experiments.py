"""run_b2_experiments.py — B2 受控缺陷注入实验的执行器（步骤 8）

一条命令跑完 B2 的全部验收实验，产出：
    experiments/b2/exp/<case>/iteration_log.csv   每例的机读日志
    experiments/b2/exp/<case>/iteration_log.md    每例的人读日志
    experiments/b2/exp/summary.json               汇总（供 B3 直接消费）

四个验收用例（对应 B2 计划 §4 步骤 8 的三条验收 + 一条新增）
----------------------------------------------------------
| 用例 | 缺陷 | 期望 | 实测 |
|---|---|---|---|
| `clean` | 无（干净基线） | PASS，LLM 调用 0 | |
| `L2_power` | 电源网 class 被误标为 signal | 找出来 → LLM 修 → PASS | |
| `L2_uart` | UART TX/RX 对调（ERC 报 0 条） | H-Lint 抓到 → LLM 修 → PASS | |
| `L1_stray` | 原理图插入悬空线（布线层） | **挂起**，LLM 调用 0 | |
| `L3_break` | 原理图删掉连线（意图层） | **挂起**，LLM 调用 0 | |

用法：
    python scripts/run_b2_experiments.py                # 全部用例
    python scripts/run_b2_experiments.py --case L2_power
    python scripts/run_b2_experiments.py --no-llm       # 只干跑，不调 LLM
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

EXP_DIR = ROOT / "experiments" / "b2" / "exp"
INJ_DIR = ROOT / "experiments" / "b2" / "injected"

REGEN = ('python "' + str(ROOT / "scripts" / "json_to_sch.py") +
         '" --json {netlist} --out {sch} --format sch --quiet')

CASES = [
    {"name": "clean", "kind": "baseline", "expect": "PASS", "expect_llm": 0},
    {"name": "L2_power", "kind": "netlist", "defect": "power_class_to_signal",
     "expect": "PASS", "expect_llm": 1},
    {"name": "L2_uart", "kind": "netlist", "defect": "uart_loopback",
     "expect": "PASS", "expect_llm": 1},
    {"name": "L1_stray", "kind": "sch", "defect": "stray_wire",
     "expect": "SUSPEND", "expect_llm": 0},
    {"name": "L3_break", "kind": "sch", "defect": "break_connection",
     "expect": "SUSPEND", "expect_llm": 0},
]


def run(cmd: list[str]) -> tuple[int, str]:
    proc = subprocess.run(cmd, capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def prepare_case(case: dict) -> tuple[Path, Path]:
    """准备该用例的（网表, 原理图），返回二者路径。"""
    INJ_DIR.mkdir(parents=True, exist_ok=True)
    inj_dir = INJ_DIR / case["name"]

    if case["kind"] == "baseline":
        netlist = ROOT / "examples" / "netlist_arduino_minimal.json"
        sch = inj_dir / "injected.kicad_sch"
        inj_dir.mkdir(parents=True, exist_ok=True)
        code, out = run([sys.executable, str(ROOT / "scripts" / "json_to_sch.py"),
                         "--json", str(netlist), "--out", str(sch),
                         "--format", "sch", "--quiet"])
        if code != 0:
            raise RuntimeError(f"基线原理图生成失败:\n{out[-400:]}")
        return netlist, sch

    if case["kind"] == "netlist":
        code, out = run([sys.executable, str(ROOT / "scripts" / "inject_defect.py"),
                         "--netlist-defect", case["defect"], "--out-dir", str(inj_dir)])
        if code != 0:
            raise RuntimeError(f"缺陷注入失败:\n{out[-400:]}")
        netlist = inj_dir / "injected_netlist.json"
        return netlist, netlist  # 原理图由 --regen 每轮生成

    # 原理图层缺陷
    code, out = run([sys.executable, str(ROOT / "scripts" / "inject_defect.py"),
                     "--sch-defect", case["defect"], "--out-dir", str(inj_dir)])
    if code != 0:
        raise RuntimeError(f"缺陷注入失败:\n{out[-400:]}")
    return (ROOT / "examples" / "netlist_arduino_minimal.json"), inj_dir / "injected.kicad_sch"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="run_b2_experiments.py", description="B2 缺陷注入实验")
    ap.add_argument("--case", default="", help="只跑指定用例")
    ap.add_argument("--no-llm", action="store_true", help="只干跑，不调 LLM")
    ap.add_argument("--max-rounds", type=int, default=4)
    args = ap.parse_args(argv)

    EXP_DIR.mkdir(parents=True, exist_ok=True)
    summary: dict[str, dict] = {}

    for case in CASES:
        if args.case and case["name"] != args.case:
            continue
        name = case["name"]
        print("=" * 78)
        print(f"实验用例：{name}（期望 {case['expect']}，LLM 调用 {case['expect_llm']}）")
        print("=" * 78)

        try:
            netlist, sch = prepare_case(case)
        except Exception as exc:  # noqa: BLE001
            print(f"  准备失败: {exc}")
            summary[name] = {"status": "PREPARE_FAILED", "error": str(exc)}
            continue

        out_dir = EXP_DIR / name
        cmd = [sys.executable, str(ROOT / "scripts" / "drc_loop.py"),
               "--netlist", str(netlist),
               "--max-rounds", str(args.max_rounds),
               "--out-dir", str(out_dir)]
        if case["kind"] == "netlist":
            cmd += ["--regen", REGEN]
        else:
            cmd += ["--sch", str(sch)]
        if args.no_llm:
            cmd.append("--dry-run")

        t0 = time.time()
        code, out = run(cmd)
        elapsed = time.time() - t0

        # 解析迭代日志
        csv_path = out_dir / "iteration_log.csv"
        rows: list[dict] = []
        if csv_path.is_file():
            import csv
            with csv_path.open("r", newline="", encoding="utf-8-sig") as fh:
                rows = list(csv.DictReader(fh))

        llm_calls = sum(int(float(r.get("llm_called") or 0)) for r in rows)
        last_action = rows[-1]["action"] if rows else "?"
        rec = {
            "expect": case["expect"],
            "expect_llm": case["expect_llm"],
            "exit_code": code,
            "rounds": len(rows),
            "llm_calls": llm_calls,
            "last_action": last_action,
            "elapsed_s": round(elapsed, 1),
            "erc_total_final": rows[-1]["erc_total"] if rows else "?",
            "parity_final": rows[-1]["parity_status"] if rows else "?",
            "l1": rows[-1]["l1_count"] if rows else "?",
            "l2": rows[-1]["l2_count"] if rows else "?",
            "l3": rows[-1]["l3_count"] if rows else "?",
        }
        ok_exit = {"PASS": 0, "SUSPEND": 4}.get(case["expect"])
        rec["verdict"] = ("PASS" if (ok_exit is not None and code == ok_exit
                                     and llm_calls == case["expect_llm"])
                          else "FAIL")
        summary[name] = rec
        print(f"  → 退出码 {code}（期望 {ok_exit}）| 轮次 {len(rows)} | "
              f"LLM 调用 {llm_calls}（期望 {case['expect_llm']}）| "
              f"判定 {rec['verdict']}")

    (EXP_DIR / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    print("=" * 78)
    print("汇总：")
    for name, rec in summary.items():
        print(f"  {name:12s} 期望={rec.get('expect','?'):8s} "
              f"退出码={rec.get('exit_code','?'):>3} "
              f"LLM={rec.get('llm_calls','?'):>2} 判定={rec.get('verdict','?')}")
    print(f"\n汇总已写入: {EXP_DIR / 'summary.json'}")
    all_ok = all(r.get("verdict") == "PASS" for r in summary.values())
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
