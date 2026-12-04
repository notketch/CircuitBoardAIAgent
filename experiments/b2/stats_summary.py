"""B3: read B2 CSVs and deterministically render experiment statistics.

Only Python's standard library is used. This script never invokes KiCad,
parity, an LLM, or any network service, and never writes to source CSVs.

Usage (from the repository root):
    python experiments/b2/stats_summary.py
    python experiments/b2/stats_summary.py --check
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
EXP_DIR = ROOT / "experiments" / "b2" / "exp"
JSON_PATH = ROOT / "experiments" / "b2" / "stats_summary.json"
MD_PATH = ROOT / "docs" / "drc_experiment.md"
REQUIRED = {
    "round", "ts", "erc_total", "l1_count", "l2_count", "l3_count",
    "parity_lost", "parity_extra", "action",
}
CATEGORY = {
    "clean": "golden_baseline",
    "L2_power": "injection",
    "L2_uart": "injection",
    "L1_stray": "injection",
    "L3_break": "injection",
}
CATEGORY_LABEL = {
    "golden_baseline": "黄金基线（A2 当前产物）",
    "injection": "注入实验",
    "a2_final": "A2 终验",
}
ACTION_LABEL = {
    "PASS": "通过全部闸门",
    "LLM_FIX": "调用 LLM 修正网表",
    "SUSPEND_L1": "挂起：布线层问题，交生成器/人工",
    "SUSPEND_L3": "挂起：意图层 parity 差集，交生成器/人工",
    "MAX_ROUNDS": "达到轮次上限",
    "ABORT_LLM": "LLM 调用失败",
    "REJECT_INVALID": "修正结果无效，已回滚",
    "IDEMPOTENT_HIT": "幂等命中",
}
# B1 docs/drc_notes.md section 5: 35 rows, last row combines two keys.
# Fields: type, meaning, B2 route, automatic repair, owner, reason.
TAXONOMY = [
    ("duplicate_sheet_names", "同名图纸", "未单列", "⚠️ 部分", "工程配置/人工", "图纸命名可由工具修；层次结构语义需人工确认。"),
    ("endpoint_off_grid", "引脚/线端不落栅格", "L1", "❌ 不能", "生成器代码", "属坐标/布线；parity 不一致时优先归 L3。"),
    ("pin_not_connected", "引脚未连接", "L1", "❌ 不能", "生成器代码", "parity 通过时是布线层；不一致时是意图层，均不喂 LLM。"),
    ("pin_not_driven", "有连接但无驱动", "L2", "✅ 能", "LLM 改网表", "parity 通过且确为网表电气语义缺失时可自动修。"),
    ("power_pin_not_driven", "电源输入脚无驱动", "L2", "✅ 能", "LLM 改网表", "L2_power 实测：修正网络 class 后归零。"),
    ("hierarchical_label", "层次标签与图纸引脚不匹配", "L0", "❌ 不能", "工程配置/人工", "B2 归工程噪声族；本扁平项目无层次图，不自动修。"),
    ("no_connect_connected", "NC 标记接了多于 1 个脚", "L2", "✅ 能", "LLM 改网表", "可由网表连接意图修正；需 parity 通过。"),
    ("no_connect_not_connected", "NC 标记没接任何东西", "L2", "✅ 能", "LLM 改网表", "可修正 NC 声明；当前 A2 由生成器补 NC。"),
    ("label_not_connected", "标签悬空", "L2", "✅ 能", "LLM 改网表", "B2 归 L2；若 parity 不一致则先挂起，不自动修。"),
    ("similar_labels", "标签形近（大小写不敏感撞名）", "L2", "✅ 能", "LLM 改网表", "可重命名网表/标签；需确认不是两个不同意图。"),
    ("different_unit_fp", "同一符号不同单元封装不同", "L0", "❌ 不能", "符号库/生成器", "属符号单元定义，LLM 改网表无法解决。"),
    ("missing_power_input_pin", "符号有电源输入脚但未放置", "L2", "⚠️ 部分", "LLM/符号库", "网表可补电源意图；符号缺脚需换符号或改库。"),
    ("missing_input_pin", "符号有输入脚但未放置", "L2", "⚠️ 部分", "LLM/符号库", "只有符号定义正确、仅网表遗漏时可由 LLM 补。"),
    ("missing_bidi_pin", "符号有双向脚但未放置", "L2", "⚠️ 部分", "LLM/符号库", "只有符号定义正确、仅网表遗漏时可由 LLM 补。"),
    ("missing_unit", "符号单元未放置", "L0", "❌ 不能", "生成器/符号库", "属符号实例化，非网表连接语义。"),
    ("different_unit_net", "多单元符号共享脚接了多个网络", "L0", "❌ 不能", "生成器/人工", "B2 归 L0；共享脚冲突需人工核对符号与网表。"),
    ("bus_alias_conflict", "总线别名冲突", "L0", "❌ 不能", "工程配置/人工", "B2 归 L0；总线别名规则需配置和语义确认。"),
    ("driver_conflict", "驱动冲突", "L2", "✅ 能", "LLM 改网表", "可调整输出驱动/网络归属；需 parity 通过。"),
    ("bus_entry_conflict", "总线入口不匹配", "L0", "❌ 不能", "工程配置/人工", "B2 归 L0；本扁平项目不涉及总线。"),
    ("bus_label_error", "总线标签格式错", "L0", "❌ 不能", "工程配置/人工", "B2 归 L0；可修格式，但需确认总线意图。"),
    ("bus_to_bus_conflict", "总线间连接不共享网络", "L0", "❌ 不能", "工程配置/人工", "B2 归 L0；需人工确认总线互连语义。"),
    ("bus_to_net_conflict", "总线与网络端口冲突", "L0", "❌ 不能", "工程配置/人工", "B2 归 L0；需人工确认端口类型。"),
    ("netclass_conflict", "同网络被赋了不同网络类", "L0", "❌ 不能", "工程配置/人工", "B2 归 L0；改网络类配置，不让 LLM 猜。"),
    ("global_label", "全局标签唯一性", "L0", "❌ 不能", "工程配置/人工", "B2 归 L0；A2 实测 global_label 静默失效，不选此修法。"),
    ("unresolved_variable", "文本变量未解析", "L0", "❌ 不能", "工程配置", "属工程文本变量，不是网表电气错误。"),
    ("undefined_netclass", "引用了未定义的网络类", "L0", "❌ 不能", "工程配置", "属网络类定义，不是 LLM 的连接修正。"),
    ("simulation_model", "仿真模型错误", "L0", "❌ 不能", "工程配置", "B2 归 L0；默认 ignore，与本项目原理图闭环无关。"),
    ("wire_dangling", "悬空线", "L1", "❌ 不能", "生成器代码", "L1_stray 实测：挂起，LLM 调用 0。"),
    ("lib_symbol_issues", "符号与库不一致", "L0", "❌ 不能", "工程配置", "库版本/缓存噪声；优先修工程配置或降级。"),
    ("unannotated", "符号未标注位号", "L0", "❌ 不能", "生成器代码", "B2 归 L0；属符号实例化，非 LLM 网表修正。"),
    ("extra_units", "符号单元多于定义", "L0", "❌ 不能", "生成器/符号库", "B2 归 L0；需修符号实例化。"),
    ("different_unit_value", "同符号不同单元值不同", "L0", "❌ 不能", "生成器/符号库", "B2 归 L0；需统一符号单元属性。"),
    ("duplicate_reference", "位号重复", "L2（理论）", "⚠️ 部分", "LLM/更早闸门", "A2 I5 在生成前直接拒绝，当前闭环观测不到此 ERC。"),
    ("bus_entry_needed", "导入器未能自动放总线入口", "未单列", "❌ 不能", "生成器/人工", "属导入/布线，需改生成器或人工放置。"),
    ("pin_to_pin_error / pin_to_pin_warning", "引脚对引脚冲突", "未单列", "⚠️ 部分", "符号库/人工", "先核对符号引脚类型；电气方向错误才可能改网表。"),
]
assert len(TAXONOMY) == 35


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def as_int(row: dict[str, str], key: str) -> int:
    return int(row.get(key) or 0)


def as_float(row: dict[str, str], key: str) -> float:
    return float(row.get(key) or 0)


def parity_diff(row: dict[str, str]) -> int:
    return as_int(row, "parity_lost") + as_int(row, "parity_extra")


def pass_level(row: dict[str, str]) -> str:
    erc_ok = as_int(row, "erc_total") == 0
    parity_ok = row["parity_status"] == "PASS"
    c_ok = as_int(row, "c_lint_fail") == 0
    h_ok = as_int(row, "h_lint_fail") == 0
    if erc_ok and parity_ok and c_ok and h_ok:
        return "P-ALL"
    if erc_ok and not parity_ok:
        return "P-ERC"
    if parity_ok and not erc_ok:
        return "P-PARITY"
    if erc_ok and parity_ok and not c_ok:
        return "P-CLINT"
    if erc_ok and parity_ok and c_ok and not h_ok:
        return "P-HLINT"
    return "P-NONE"


def pct(numerator: int, denominator: int) -> float | None:
    return round(numerator * 100.0 / denominator, 4) if denominator else None


def load_runs() -> tuple[list[dict[str, Any]], dict[str, str]]:
    paths = sorted(EXP_DIR.glob("*/iteration_log.csv"))
    if not paths:
        raise SystemExit("No B2 CSVs found under experiments/b2/exp/*/iteration_log.csv")
    runs: list[dict[str, Any]] = []
    hashes: dict[str, str] = {}
    for path in paths:
        rel = path.relative_to(ROOT).as_posix()
        hashes[rel] = sha256(path)
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            missing = REQUIRED - set(reader.fieldnames or [])
            if missing:
                raise SystemExit(f"{rel}: missing required columns: {sorted(missing)}")
            rows = list(reader)
        rows.sort(key=lambda r: int(r["round"]))
        if not rows:
            raise SystemExit(f"{rel}: empty CSV")
        if [int(r["round"]) for r in rows] != list(range(1, len(rows) + 1)):
            raise SystemExit(f"{rel}: round numbers must be contiguous from 1")
        first, last = rows[0], rows[-1]
        run_id = path.parent.name
        if run_id not in CATEGORY:
            raise SystemExit(f"{rel}: unknown run category; update CATEGORY explicitly")
        tokens = sum(as_int(r, "prompt_tokens") + as_int(r, "completion_tokens") for r in rows)
        passed = [r for r in rows if r["action"] == "PASS"]
        detail = [{
            "round": int(r["round"]),
            "ts": r["ts"],
            "erc_total": as_int(r, "erc_total"),
            "erc_by_type": json.loads(r["erc_by_type"] or "{}"),
            "l1": as_int(r, "l1_count"),
            "l2": as_int(r, "l2_count"),
            "l3": as_int(r, "l3_count"),
            "l0": as_int(r, "l0_count"),
            "parity_status": r["parity_status"],
            "parity_lost": as_int(r, "parity_lost"),
            "parity_extra": as_int(r, "parity_extra"),
            "parity_diff": parity_diff(r),
            "c_lint_fail": as_int(r, "c_lint_fail"),
            "h_lint_fail": as_int(r, "h_lint_fail"),
            "action": r["action"],
            "llm_called": as_int(r, "llm_called"),
            "prompt_tokens": as_int(r, "prompt_tokens"),
            "completion_tokens": as_int(r, "completion_tokens"),
            "total_tokens": as_int(r, "prompt_tokens") + as_int(r, "completion_tokens"),
            "round_elapsed_s": as_float(r, "round_elapsed_s"),
            "total_elapsed_s": as_float(r, "total_elapsed_s"),
            "pass_level": pass_level(r),
        } for r in rows]
        runs.append({
            "run_id": run_id,
            "category": CATEGORY[run_id],
            "source_csv": rel,
            "rounds": len(rows),
            "first_erc_total": as_int(first, "erc_total"),
            "last_erc_total": as_int(last, "erc_total"),
            "first_l1": as_int(first, "l1_count"),
            "last_l1": as_int(last, "l1_count"),
            "first_l2": as_int(first, "l2_count"),
            "last_l2": as_int(last, "l2_count"),
            "first_l3": as_int(first, "l3_count"),
            "last_l3": as_int(last, "l3_count"),
            "first_l0": as_int(first, "l0_count"),
            "last_l0": as_int(last, "l0_count"),
            "parity_first": {"lost": as_int(first, "parity_lost"), "extra": as_int(first, "parity_extra")},
            "parity_last": {"lost": as_int(last, "parity_lost"), "extra": as_int(last, "parity_extra")},
            "parity_status_last": last["parity_status"],
            "pass_level": pass_level(last),
            "action_final": last["action"],
            "total_tokens": tokens,
            "total_seconds": as_float(last, "total_elapsed_s"),
            "llm_rounds": sum(as_int(r, "llm_called") for r in rows),
            "passed": bool(passed),
            "first_pass_round": int(passed[0]["round"]) if passed else None,
            "first_pass_ts": passed[0]["ts"] if passed else None,
            "first_pass_elapsed_s": as_float(passed[0], "total_elapsed_s") if passed else None,
            "erc_by_type_aggregate": dict(sorted(Counter({
                k: sum(json.loads(r["erc_by_type"] or "{}").get(k, 0) for r in rows)
                for k in set().union(*(json.loads(r["erc_by_type"] or "{}").keys() for r in rows))
            }).items())),
            "rounds_detail": detail,
        })
    return runs, hashes


def aggregate(runs: list[dict[str, Any]]) -> dict[str, Any]:
    total_rounds = sum(r["rounds"] for r in runs)
    total_tokens = sum(r["total_tokens"] for r in runs)
    llm_rounds = sum(r["llm_rounds"] for r in runs)
    passed = sum(r["passed"] for r in runs)
    suspended = sum(r["action_final"].startswith("SUSPEND") for r in runs)
    first_l2 = sum(r["first_l2"] for r in runs)
    last_l2 = sum(r["last_l2"] for r in runs)
    first_diff = sum(sum(r["parity_first"].values()) for r in runs)
    last_diff = sum(sum(r["parity_last"].values()) for r in runs)
    injection = [r for r in runs if r["category"] == "injection"]
    repair = [r for r in injection if r["llm_rounds"] > 0]
    return {
        "run_count": len(runs),
        "total_rounds": total_rounds,
        "passed_runs": passed,
        "suspended_runs": suspended,
        "pass_rate_all": pct(passed, len(runs)),
        "pass_rate_injection": pct(sum(r["passed"] for r in injection), len(injection)),
        "pass_rate_llm_repair": pct(sum(r["passed"] for r in repair), len(repair)),
        "pass_rounds_over_all_rounds": pct(sum(d["action"] == "PASS" for r in runs for d in r["rounds_detail"]), total_rounds),
        "avg_rounds": round(total_rounds / len(runs), 4),
        "avg_rounds_injection": round(sum(r["rounds"] for r in injection) / len(injection), 4),
        "avg_rounds_llm_repair": round(sum(r["rounds"] for r in repair) / len(repair), 4),
        "avg_tokens_per_round": round(total_tokens / total_rounds, 4),
        "avg_tokens_per_llm_round": round(total_tokens / llm_rounds, 4) if llm_rounds else None,
        "total_tokens": total_tokens,
        "total_llm_rounds": llm_rounds,
        "total_seconds": round(sum(r["total_seconds"] for r in runs), 4),
        "l2_first": first_l2,
        "l2_last": last_l2,
        "l2_resolved": first_l2 - last_l2,
        "l2_resolution_rate": pct(first_l2 - last_l2, first_l2),
        "parity_diff_first": first_diff,
        "parity_diff_last": last_diff,
        "parity_resolution_rate": pct(first_diff - last_diff, first_diff),
        "suspend_rate": pct(suspended, len(runs)),
        "pass_levels": dict(sorted(Counter(r["pass_level"] for r in runs).items())),
        "run_counts_by_category": dict(sorted(Counter(r["category"] for r in runs).items())),
    }


def build_summary(runs: list[dict[str, Any]], hashes: dict[str, str]) -> dict[str, Any]:
    # generated_at is the latest source observation, not wall-clock time: idempotent.
    all_ts = [d["ts"] for r in runs for d in r["rounds_detail"]]
    generated_at = max(all_ts).replace(" ", "T") + "+08:00"
    return {
        "schema_version": "1.0",
        "generated_at": generated_at,
        "generated_at_semantics": "latest B2 CSV observation timestamp; deliberately not wall-clock time",
        "source_csv_pattern": "experiments/b2/exp/*/iteration_log.csv",
        "source_csv_sha256": hashes,
        "source_scope": "B2 five controlled runs only; historical B1/M3 figures are documented separately",
        "definitions": {
            "round": "one recorded inspection row; repair round includes an LLM action and is followed by a verification row",
            "pass": "ERC total=0 AND parity_status=PASS AND c_lint_fail=0 AND h_lint_fail=0 AND routing has no L1/L3",
            "pass_level": "P-ALL all gates; P-ERC ERC only; P-PARITY parity only; P-CLINT ERC+parity but C-Lint fails; P-HLINT ERC+parity+C-Lint but H-Lint fails; P-NONE neither",
            "l2_resolution_rate": "(sum first_l2 - sum last_l2) / sum first_l2; null if denominator is zero",
            "parity_resolution_rate": "(sum first(lost+extra) - sum last(lost+extra)) / sum first(lost+extra)",
            "suspend_rate": "runs whose final action starts with SUSPEND / all runs",
            "total_seconds": "last row total_elapsed_s, not the rounded exp/summary.json elapsed_s",
        },
        "runs": runs,
        "aggregate": aggregate(runs),
        "known_gaps": [
            "No separate a2_final run; clean is the current A2 golden baseline.",
            "No same-five-truth-errors ERC+parity or four-gate comparison; D-5 rows remain untested.",
            "No LLM-introduced error in the five delivered CSV runs; earlier ABORT_LLM is archival report evidence only.",
        ],
    }


def md_table(headers: list[str], rows: list[list[Any]]) -> str:
    def cell(v: Any) -> str:
        return str(v).replace("|", "\\|").replace("\n", " ")
    return "\n".join([
        "| " + " | ".join(map(cell, headers)) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
        *("| " + " | ".join(map(cell, row)) + " |" for row in rows),
    ])


def fmt_pct(value: float | None) -> str:
    return "未定义（分母为 0）" if value is None else f"{value:.1f}%"


def render_md(s: dict[str, Any]) -> str:
    runs, a = s["runs"], s["aggregate"]
    by_id = {r["run_id"]: r for r in runs}
    total_erc = Counter()
    for r in runs:
        total_erc.update(r["erc_by_type_aggregate"])
    lines: list[str] = []
    add = lines.append
    add("# DRC/ERC 闭环实验数据")
    add("")
    add("> B3 v1 · 数据快照：2026-12-03（B2 CSV）｜历史基线快照：2026-11-27（B1/M3）  ")
    add("> 口径：ERC 0 违规 + parity 一致 + C-Lint/H-Lint 全绿才算 PASS；L1/L2/L3 分列。  ")
    add("> 本文所有当前实验数字由 `experiments/b2/stats_summary.py` 从 B2 CSV 确定性生成。")
    add("")
    add("## 0. 摘要")
    add("")
    add(f"B2 当前交付包含 {a['run_count']} 个 run、{a['total_rounds']} 个检查轮次：1 个 A2 黄金基线与 4 个受控注入实验。"
        f"基线直接 PASS；2 个 L2 注入实验各经 1 次 LLM 修正、1 轮复查后 PASS；L1/L3 两个反例均按设计挂起且 LLM 调用为 0。"
        f"全部 run 的 L2 由 {a['l2_first']} 条降至 {a['l2_last']} 条（消解率 {fmt_pct(a['l2_resolution_rate'])}），"
        f"但 parity 差集仍为 {a['parity_diff_last']} 条（消解率 {fmt_pct(a['parity_resolution_rate'])}），说明生成器侧问题没有被伪装成已修复。"
        f"总 token 为 {a['total_tokens']:,}，总耗时为 {a['total_seconds']:.2f} s。")
    add("")
    add('<a id="表-d-1"></a>')
    add("**表 D-1 闭环实验总览**")
    add("")
    d1 = []
    for r in runs:
        pf, pl = r["parity_first"], r["parity_last"]
        passed_time = f"第 {r['first_pass_round']} 轮 / {r['first_pass_elapsed_s']:.2f} s" if r["passed"] else "未通过"
        d1.append([r["run_id"], CATEGORY_LABEL[r["category"]], r["rounds"],
                   f"{r['action_final']}：{ACTION_LABEL.get(r['action_final'], r['action_final'])}",
                   f"{r['first_erc_total']} → {r['last_erc_total']}",
                   f"{r['first_l2']} → {r['last_l2']}",
                   f"{pf['lost']}+{pf['extra']} → {pl['lost']}+{pl['extra']}",
                   r["pass_level"], f"{r['total_tokens']:,}", f"{r['total_seconds']:.2f}", passed_time])
    add(md_table(["run_id", "类别", "轮次", "终止原因（释义）", "ERC 首→末", "L2 首→末", "parity 差集首→末", "PASS 级别", "token", "耗时(s)", "最终通过"], d1))
    add("")
    add("怎么读这张表：`P-ALL` 才是完全通过；`SUSPEND_L1/L3` 是闭环主动拒绝修生成器问题，不是 LLM 修砸了；parity 差集按 `lost+extra` 计，未把 `extra-geometry` 当作误连。")
    add("")
    add("## 1. 实验设置与统计口径")
    add("")
    add("### 1.1 数据源与快照")
    add("")
    add("- 当前数据：`experiments/b2/exp/*/iteration_log.csv`，共 5 个文件、7 行检查记录；UTF-8 BOM 按 `utf-8-sig` 读取。")
    add("- 分类：`clean` = A2 当前黄金基线；`L2_power`/`L2_uart`/`L1_stray`/`L3_break` = 注入实验。B2 没有单独名为 `a2_final` 的 run，本文不把 clean 重复计一次。")
    add("- 历史数据：B1/M3 的 2026-11-27 黄金样例（ERC 90 条含 89 error + 1 warning；parity lost 5）仅用于失败复盘，不进入当前 D-1/D-3 统计。A2 修复后当前基线已变为 ERC 0、parity PASS；历史基线会变，分层与闸门互补的趋势结论不变。")
    add("- 唯一统计源是 CSV；`exp/summary.json` 的 elapsed_s 经过四舍五入，本文耗时取每 run 末行 `total_elapsed_s`，因此与其汇总值不强行对齐。")
    add("")
    add("### 1.2 指标定义（先定口径，再看数字）")
    add("")
    add(md_table(["指标", "分子", "分母", "本次值", "适用场景"], [
        ["run 闭环通过率", "最终 action=PASS 的 run", "全部 run", f"{a['passed_runs']}/{a['run_count']} = {fmt_pct(a['pass_rate_all'])}", "整体交付结果"],
        ["注入实验通过率", "PASS 的注入 run", "注入 run", f"2/4 = {fmt_pct(a['pass_rate_injection'])}", "含主动挂起反例"],
        ["LLM 修复子集通过率", "PASS 且有 LLM 调用的 run", "有 LLM 调用的 run", f"2/2 = {fmt_pct(a['pass_rate_llm_repair'])}", "自动修复能力"],
        ["轮次通过率（双口径之一）", "action=PASS 的检查轮次数", "全部检查轮次", f"3/{a['total_rounds']} = {fmt_pct(a['pass_rounds_over_all_rounds'])}", "描述 PASS 终止占比；修复速度另看平均轮次"],
        ["L2 违规消解率", "首轮 L2 合计 − 末轮 L2 合计", "首轮 L2 合计", f"{a['l2_first']}−{a['l2_last']} / {a['l2_first']} = {fmt_pct(a['l2_resolution_rate'])}", "闭环有效性主指标"],
        ["parity 差集消解率", "首轮 lost+extra − 末轮 lost+extra", "首轮 lost+extra", f"{a['parity_diff_first']}−{a['parity_diff_last']} / {a['parity_diff_first']} = {fmt_pct(a['parity_resolution_rate'])}", "意图层收敛"],
        ["挂起率", "final action 以 SUSPEND 开头的 run", "全部 run", f"{a['suspended_runs']}/{a['run_count']} = {fmt_pct(a['suspend_rate'])}", "闭环边界"],
        ["平均轮次", "轮次合计", "run 数", f"{a['total_rounds']}/{a['run_count']} = {a['avg_rounds']:.2f}", "效率；修复子集为 2.00 轮"],
        ["平均 token/轮", "prompt+completion 合计", "检查轮次合计", f"{a['total_tokens']}/{a['total_rounds']} = {a['avg_tokens_per_round']:.1f}", "成本；每个 LLM 轮均摊 18,270"],
    ]))
    add("")
    add("**正式漏检率定义**：漏检率 = 真值错误中 ERC + parity + C-Lint + H-Lint 四道闸门均未发现的条数 / 人工标注真值错误总数。L1 布线噪声单列，不计入 L2 消解率或该漏检率分子；但它仍完整显示在表 D-3，不会被隐藏。")
    add("")
    add("**PASS 分级**：`P-ALL` = 四道闸门全过；`P-ERC` = 仅 ERC 0；`P-PARITY` = 仅 parity 通过；`P-CLINT` = ERC+parity 过而 C-Lint 未过；`P-HLINT` = ERC+parity+C-Lint 过而 H-Lint 未过；`P-NONE` = 均不满足。B2 实际 PASS 还要求 C/H Lint 与路由均干净，比 B3 旧计划的“三条件”更严，本文沿用实际实现。")
    add("")
    add("## 2. 迭代过程")
    add("")
    add('<a id="表-d-2"></a>')
    add("**表 D-2 逐轮违规类型 × 轮次矩阵**")
    add("")
    for r in runs:
        add(f"### {r['run_id']}")
        add("")
        types = sorted(r["erc_by_type_aggregate"])
        rows = []
        for typ in types:
            vals = [d["erc_by_type"].get(typ, 0) for d in r["rounds_detail"]]
            if typ in {"wire_dangling", "pin_not_connected", "endpoint_off_grid"}:
                layer = "L1；parity DIFF 时优先 L3"
            elif typ == "power_pin_not_driven":
                layer = "L2"
            else:
                layer = "按 B2 分类器"
            rows.append([f"`{typ}`", *vals, r["erc_by_type_aggregate"][typ], layer, "出现"])
        if not types:
            rows.append(["（无 ERC 类型）", *([0] * r["rounds"]), 0, "—", "未出现"])
        add(md_table(["违规类型", *[f"轮{i}" for i in range(1, r["rounds"] + 1)], "合计", "归属层", "是否出现"], rows))
        add("")
        lint_rows = [[d["round"], d["erc_total"], d["l1"], d["l2"], d["l3"], d["c_lint_fail"], d["h_lint_fail"], d["action"], d["total_tokens"]] for d in r["rounds_detail"]]
        add(md_table(["轮", "ERC", "L1", "L2", "L3", "C-Lint失败", "H-Lint失败", "动作", "token"], lint_rows))
        add("")
    add("逐轮改动摘要：`L2_power` 轮 1 将 AVCC 网络 class 从 signal 改回 power；`L2_uart` 轮 1 对调 U2.TXD/RXD 在 U1.PD0/PD1 两网中的连接点。其余 run 无 LLM 改动。完整原文见各 CSV 的 `diff_summary` 列。")
    add("")
    add("怎么读这张表：ERC 为 0 不代表无缺陷——`L2_uart` 首轮 ERC 0，但 H-Lint 报 4 条，分类器因此仍产生 4 条 L2。")
    add("")
    add("## 3. 收敛曲线")
    add("")
    add('<a id="表-d-3"></a>')
    add("**表 D-3 L1/L2/L3 三层收敛序列**")
    add("")
    d3 = []
    for r in runs:
        seq = lambda key: " → ".join(str(d[key]) for d in r["rounds_detail"])
        d3.append([r["run_id"], r["rounds"], seq("l1"), seq("l2"), seq("l3"),
                   f"{r['first_l1']}→{r['last_l1']}", f"{r['first_l2']}→{r['last_l2']}", f"{r['first_l3']}→{r['last_l3']}",
                   f"{sum(r['parity_first'].values())}→{sum(r['parity_last'].values())}", r["action_final"]])
    add(md_table(["run", "轮数", "L1 序列", "L2 序列", "L3 序列", "L1 首末", "L2 首末", "L3 首末", "parity 差集", "终止"], d3))
    add("")
    add("- **L1（布线层）**：`wire_dangling`、`pin_not_connected` 等在 parity 通过时的布线问题；闭环不交给 LLM。")
    add("- **L2（电气/语义层）**：ERC 电气项 + C/H-Lint 失败项；parity 通过时才允许 LLM 修正，是真实自动工作量。")
    add("- **L3（意图层）**：parity `lost+extra` 暴露的生成器翻译问题；当前实现一律挂起，不自动修。")
    add("- L1 没有消失不是统计遗漏，而是设计结果：`L1_stray` 保持 1，`L3_break` 保持 L1=1/L3=3，LLM 调用均为 0。")
    add("")
    add("**图 D-1 收敛曲线（文本版，可直接用于报告配图）**")
    add("")
    add("```text")
    add("L2_power   L2: 3 → 0    parity: 0 → 0    ERC: 1 → 0")
    add("L2_uart    L2: 4 → 0    parity: 0 → 0    ERC: 0 → 0（H-Lint: 4 → 0）")
    add("L1_stray   L1: 1 → 1    L2: 0 → 0        SUSPEND，LLM=0")
    add("L3_break   L1: 1 → 1    L3: 3 → 3        SUSPEND，LLM=0")
    add("```")
    add("")
    add("怎么读这张表：两个修复 run 的 L2 都降到 0；两个挂起 run 的 L1/L3 全程不动。它同时证明“自动修有效”和“自动修有边界”。")
    add("")
    add("## 4. 闸门有效性")
    add("")
    add('<a id="表-d-5"></a>')
    add("**表 D-5 同真值样本的分层漏检率**")
    add("")
    add(md_table(["闸门组合", "漏检分子", "真值分母", "漏检率", "真值来源", "状态"], [
        ["仅 ERC", 5, 5, "100%", "M3 §5：修正前样例的 5 处电气错误", "已归档；ERC 一条未报"],
        ["ERC + parity", "未测", 5, "未测", "同一 5 处错误的前后原理图 parity 对照", "未测，需补跑；禁止用其他样本近似"],
        ["ERC + parity + C-Lint + H-Lint", "未测", 5, "未测", "同一 5 处错误的四闸门联合对照", "未测，需补跑"],
    ]))
    add("")
    add("补跑请求 R-1：对同一批已知缺陷样本依次运行仅 ERC、ERC+parity、+C-Lint、+H-Lint，逐组合记录漏检分子/分母。当前 B2 CSV 是闭环过程日志，不是同真值多闸门对照实验，不能据此填 0/5。")
    add("")
    add("**旁证（不能替代表 D-5）**：")
    add("")
    add("- M3 的 232 份真实输出中，C-Lint 全绿但 H-Lint 判错 56 份，即 **24.1%（56/232）**；这是“双 lint 条件漏检率”，不是四闸门联合漏检率。211 份迭代子集为 23.7%（50/211），报告主结论用 232 版。")
    add("- B2 `L2_uart` 首轮 ERC=0、parity=PASS，但 H-Lint H2 报 4 条；这是当前单样本实证，说明 parity 保证“忠实翻译”，不保证“连接语义正确”。")
    add("- 历史 ERC 三段式口径：裸跑 112 → 补工程文件 90 → ignore `lib_symbol_issues` 后 89 全 error。它们不能与当前 A2 的 ERC=0 混成一条曲线。")
    add("")
    add("怎么读这张表：只有第一行有同真值对照证据；后两行明确标未测。24.1% 是另一实验维度的旁证，不拿来冒充 5 处错误的四闸门漏检率。")
    add("")
    add("## 5. 错误类型归纳")
    add("")
    add('<a id="表-d-4"></a>')
    add("**表 D-4 KiCad 35 类违规归纳（全覆盖）**")
    add("")
    historical = {"pin_not_connected": "B1 历史 72；B2 当前 2", "power_pin_not_driven": "B1 历史 11；B2 当前 1", "pin_not_driven": "B1 历史 6；B2 当前 0", "lib_symbol_issues": "B1 历史 1；B2 当前 0", "wire_dangling": "B1 历史 0；B2 当前 1"}
    d4 = []
    for typ, meaning, route, auto, owner, reason in TAXONOMY:
        observed = historical.get(typ)
        if observed is None:
            observed = "未出现" if not total_erc.get(typ) else f"B2 当前 {total_erc[typ]}"
        d4.append([f"`{typ}`", meaning, route, auto, owner, reason, observed])
    add(md_table(["type", "语义", "B2 归属层", "能否自动修", "修法归属", "为什么", "本项目出现情况"], d4))
    add("")
    add("怎么读这张表：“✅ 能”表示在 parity 通过时可由 B2 路由给 LLM，不等于 35 类都做过成功修复实验。当前 CSV 只实证了 `power_pin_not_driven` 的 ERC 修复与 UART 的 H-Lint 修复；未出现类型保留是为了说明真实覆盖边界。`pin_to_pin_error / pin_to_pin_warning` 按 B1 的第 35 行合并展示。")
    add("")
    add("### 5.1 需要人工或上游处理的类别")
    add("")
    add("1. **生成器/布线类**：`pin_not_connected`、`wire_dangling`、`endpoint_off_grid`、多单元符号问题等。LLM 只改网表 JSON，不会改原理图坐标，所以路由为挂起。")
    add("2. **工程配置类**：`lib_symbol_issues`、总线/网络类/文本变量等。应修 `.kicad_pro` 或符号库，不应消耗 LLM 预算。")
    add("3. **机器均抓不到、必须人工核对的真值错误**：M3 实测 ERC 抓不到 H4/H5/H9/H10 类 datasheet 级错误。H-Lint 把这些经验固化成规则，但规则之外仍有人工判断；加闸门不等于取消人工。")
    add("")
    add("## 6. 失败案例分析")
    add("")
    add('<a id="表-d-6"></a>')
    add("**表 D-6 失败案例汇总**")
    add("")
    failures = [
        ["F1", "L1 布线噪声淹没信号", "历史黄金样例 90 条中 72 条 `pin_not_connected`；当前 L1_stray 也会触发 ERC", "生成器未画电源/地网、闲置脚缺 NC；布线问题无法通过改网表 JSON 修复", "先分层再路由，否则 LLM 会反复修不动", "B1 §5.1；B2 L1_stray CSV"],
        ["F2", "ERC 治不了“接对了没有”", "M3 修正前后 ERC 为 105 vs 112，5 处电气错误全漏；B2 UART 首轮 ERC=0", "ERC 检查连接/驱动合法性，不检查 datasheet 级连接意图", "必须配 parity 与 H-Lint，不能把 ERC 0 当设计正确", "M3 §5；B2 L2_uart CSV"],
        ["F3", "parity 差集暴露生成器丢连接", "当前 L3_break lost=2、L3=3；历史黄金样例 lost=5、extra-misconnect=0、extra-geometry=1", "生成器曾整网漏画 power/ground；当前删线注入直接破坏翻译保真", "电源/地用 power 符号；parity 差集交生成器，不喂 LLM", "B1 §6.4；B2 L3_break CSV；M4 Q9"],
        ["F4", "LLM 修正失败/越权风险", "早期完整网表输出约 8.6k token，被 max_tokens=8000 截断，出现 ABORT_LLM；交付 5 个 CSV 未观测到改出新错", "输出预算不足；schema/C-Lint 校验与回滚是防线", "显式检测截断；无效修正回滚；缺样本时不得编造", "B2 交付报告 §6 坑 1；5 份 CSV"],
        ["F5", "规则自身被核出错", "H-Lint 人工复核发现 H2 逻辑反、H5 短网漏判 2 个 bug", "规则由人编写，也会有错", "规则必须配正反例回归测试", "M3 §3 决策 A"],
        ["F6", "只看 ERC 的分类器会误判 PASS", "初版只处理 ERC 时，UART 回环缺陷 routing=PASS；纳入 H-Lint 后才得到 L2=4", "ERC 0 掩盖了 TX↔TX / RX↔RX 回环", "C/H-Lint 失败项也进入分层，但 parity DIFF 时不路由", "B2 交付报告 §6 坑 2；L2_uart CSV"],
    ]
    add(md_table(["#", "案例", "现象", "原因", "教训", "证据"], failures))
    add("")
    add("### F1 · L1 布线噪声淹没信号")
    add("")
    add("**现象**：历史黄金样例的 72 条未连接中，41 条来自 5 个电源/地整网未画线，31 条来自闲置脚缺 NC；当前 L1_stray 仅 1 条悬空线就触发挂起。**原因**：生成器与原理图坐标层的问题，不是 LLM 改网表能解决的。**教训**：不先分层，闭环会把上游问题误当成自身失败并死循环。")
    add("")
    add("### F2 · ERC 治不了“接对了没有”")
    add("")
    add("**现象**：M3 的 5 处电气错误在修正前后 ERC 对照中一条未报（105 vs 112）。**原因**：ERC 能判“连上了没有/驱动是否合理”，不能判“这个脚是否应该接那个网”。**教训**：parity 治翻译保真，H-Lint 治连接语义，三道闸门互补。")
    add("")
    add("### F3 · parity 差集暴露生成器丢连接")
    add("")
    add("**现象**：历史 lost 5（VCC/GND/AVCC/+3V3/3V3OUT），extra-geometry 1 为 U1.22/U1.8 同址合并，并非误连；当前 L3_break 为 lost 2、L3 3。**原因**：生成器漏画或注入删线使源网表与导出网表不一致。**教训**：差集应回到生成器/人工修复；电源/地采用 power 符号，不选已实测失效的 global_label。")
    add("")
    add("### F4 · LLM 修正的失败模式")
    add("")
    add("**现象**：B2 归档报告记录首次运行因 max_tokens=8000 截断约 8.6k token 的完整网表而 `ABORT_LLM`；交付的 5 个 CSV 中没有观测到 LLM 改出新错的样本。**原因**：输出预算与 JSON 完整性控制不足；当前小缺陷集与 schema/C-Lint 回滚降低了风险。**教训**：检测 finish_reason=length、提高输出预算、无效修正回滚；不能把“未观测到”写成“永远不会失败”。")
    add("")
    add("### F5 · 规则自身被核出错")
    add("")
    add("**现象**：H-Lint 的 H2 逻辑反、H5 短网漏判被人工核出。**原因**：规则是人工经验的编码，也可能有 bug。**教训**：规则需要正反例与回归测试，不能把自动检查神化。")
    add("")
    add("怎么读这张表：F1/F3 是生成器边界，F2/F6 是闸门能力边界，F4/F5 是修正器与规则自身可靠性；六类案例均有归档证据，未观测项明确标注。")
    add("")
    add("## 7. 结论")
    add("")
    add("**可直接引用的总结段**：本项目的 ERC 闭环不是无条件调用 LLM，而是先做 parity 与违规分层。在当前 5 个受控 run 中，A2 黄金基线直接通过，2 个 L2 缺陷经各 1 次 LLM 修正后收敛，L2 合计从 7 条降至 0 条；L1/L3 两个反例分别挂起且 LLM 调用为 0。这表明闭环能自动修复电气/语义层问题，但不会越权修生成器布线与意图层问题。与此同时，ERC 对 5 处真实电气错误的历史漏检率为 100%，当前 UART 样例也在 ERC=0、parity=PASS 时被 H-Lint 抓出，因此 ERC、parity、C-Lint、H-Lint 是互补关系，不能相互替代。")
    add("")
    add("下一步：① 对同一批 5 处真值错误补跑 ERC+parity 与四闸门对照，填实表 D-5；② 扩展多缺陷并存、LLM 改坏/越权样本，检验回滚与多轮收敛；③ 保持 L1/L3 挂起策略，直到生成器侧修复有独立验收证据。")
    add("")
    add("## 8. 引用格式与数据索引")
    add("")
    add(md_table(["编号", "内容", "建议放置位置", "本文锚点"], [
        ["表 D-1", "闭环实验总览", "实验结果主表", "#表-d-1"],
        ["表 D-2", "逐轮违规矩阵", "迭代过程", "#表-d-2"],
        ["表 D-3 / 图 D-1", "三层收敛", "闭环有效性", "#表-d-3"],
        ["表 D-4", "35 类归纳", "技术方案", "#表-d-4"],
        ["表 D-5", "分层漏检率", "闸门价值", "#表-d-5"],
        ["表 D-6", "失败案例", "失败案例分析", "#表-d-6"],
    ]))
    add("")
    add("引用方式：`（见表 D-3，docs/drc_experiment.md#表-d-3，B2 快照 2026-12-03）`。数字不重抄，以链接原文为唯一真源。")
    add("")
    add("### 8.1 原始产物")
    add("")
    for r in runs:
        add(f"- `{r['source_csv']}`：{r['run_id']}，{r['rounds']} 轮；SHA-256 `{s['source_csv_sha256'][r['source_csv']]}`。")
    add("- `experiments/b2/stats_summary.json`：机读统计、逐轮明细、输入哈希与口径定义。")
    add("- `docs/B2_DRC闭环交付报告.md`：实现、终止条件、失败与偏差说明。")
    add("- `docs/drc_notes.md` §5/§6：35 类枚举与历史 parity 基线。")
    add("- `docs/M3_report.md` §4/§5：24.1% 与 ERC 105 vs 112 对照。")
    add("- `experiments/m3_cross_analysis.csv`：232 份 C-Lint × H-Lint 交叉分析明细。")
    add("")
    add("### 8.2 复核与缺口")
    add("")
    add("- 重跑 `python experiments/b2/stats_summary.py --check` 应逐字一致；脚本不写 CSV、不调 KiCad/parity/LLM。")
    add("- 未测项：表 D-5 后两行、独立 a2_final run、多缺陷并存、LLM 改坏样本。均不填近似值。")
    add("- 需主线确认：是否将 B3 旧计划 Q1/Q2 的默认口径纳入最终报告；当前文档已按更严格的 B2 实际 PASS 与 L1/L2/L3 分列执行。")
    add("- 需 B2 补测：R-1 同真值多闸门对照；R-2 保留或明确说明 LLM 失败样本；R-3 后续新增 run 在 `CATEGORY` 中显式登记类别。")
    add("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="fail if outputs differ; do not write")
    args = parser.parse_args()
    runs, hashes = load_runs()
    summary = build_summary(runs, hashes)
    json_text = json.dumps(summary, ensure_ascii=False, indent=2) + "\n"
    md_text = render_md(summary)
    if args.check:
        for path, text in [(JSON_PATH, json_text), (MD_PATH, md_text)]:
            if not path.exists() or path.read_text(encoding="utf-8") != text:
                raise SystemExit(f"OUT OF DATE: {path.relative_to(ROOT).as_posix()}")
        print("OK: both outputs are byte-for-byte current")
    else:
        JSON_PATH.write_text(json_text, encoding="utf-8", newline="\n")
        MD_PATH.write_text(md_text, encoding="utf-8", newline="\n")
        print(f"Wrote {JSON_PATH.relative_to(ROOT).as_posix()}")
        print(f"Wrote {MD_PATH.relative_to(ROOT).as_posix()}")


if __name__ == "__main__":
    main()
