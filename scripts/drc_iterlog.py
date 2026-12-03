"""drc_iterlog.py — 闭环迭代日志（CSV 机读 + Markdown 人读）

为什么两份
----------
任务书产出物写的是 `docs/drc_iteration_log.md`（人读，给报告用），
但 B3 的统计必须靠机读数据 → B2 同时产出两份，**Markdown 由 CSV 渲染而来，不手写**。

纪律
----
Markdown 里的**每一个数字都从 CSV 读**。任何手写的数字都会在数据更新后变成谎言。

CSV 表头（B3 的输入契约）
------------------------
    round, ts, sch_path, netlist_path,
    erc_exit_code, erc_total, erc_error, erc_warning, erc_by_type,
    l1_count, l2_count, l3_count, l0_count,
    parity_status, parity_lost, parity_extra, parity_dangling, parity_matched,
    c_lint_fail, h_lint_fail,
    action, llm_called, prompt_tokens, completion_tokens, llm_latency_s,
    diff_summary, next_result, round_elapsed_s, total_elapsed_s, notes

编码用 `utf-8-sig` —— 与 `hlint.py` 的做法一致，保证 Excel 打开不乱码。
"""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

CSV_HEADER = [
    "round", "ts", "sch_path", "netlist_path",
    "erc_exit_code", "erc_total", "erc_error", "erc_warning", "erc_by_type",
    "l1_count", "l2_count", "l3_count", "l0_count",
    "parity_status", "parity_lost", "parity_extra", "parity_dangling", "parity_matched",
    "c_lint_fail", "h_lint_fail",
    "action", "llm_called", "prompt_tokens", "completion_tokens", "llm_latency_s",
    "diff_summary", "next_result", "round_elapsed_s", "total_elapsed_s", "notes",
]

ACTION_LABELS = {
    "INIT": "初始评估",
    "LLM_FIX": "调用 LLM 修正网表",
    "SUSPEND_L1": "挂起（布线层 · 等支线 A）",
    "SUSPEND_L3": "挂起（意图层 · 等支线 A）",
    "MAX_ROUNDS": "达到轮次上限",
    "NO_PROGRESS": "连续两轮无改善",
    "PASS": "通过全部闸门",
    "ABORT_LOAD": "原理图加载失败",
    "ABORT_LLM": "LLM 调用失败",
    "REJECT_INVALID": "修正结果违反 schema，已回滚",
    "IDEMPOTENT_HIT": "修正未改变网表，命中幂等",
}


def write_csv(path: Path, rows: list[dict[str, Any]]) -> Path:
    """写迭代日志 CSV（utf-8-sig，Excel 不乱码）。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_HEADER, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: row.get(k, "") for k in CSV_HEADER})
    return path


def read_csv(path: Path) -> list[dict[str, str]]:
    """读回 CSV（B3 的消费入口）。"""
    with Path(path).open("r", newline="", encoding="utf-8-sig") as handle:
        return list(csv.DictReader(handle))


def _num(row: dict[str, str], key: str, default: float = 0) -> float:
    try:
        return float(row.get(key, "") or default)
    except (TypeError, ValueError):
        return default


def render_markdown(csv_path: Path, out_path: Path, *,
                    subject: str = "", run_id: str = "",
                    terminate_reason: str = "", notes: list[str] | None = None) -> Path:
    """由 CSV 渲染 Markdown 日志。**不手写任何数字。**"""
    rows = read_csv(csv_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    total_prompt = sum(int(_num(r, "prompt_tokens")) for r in rows)
    total_completion = sum(int(_num(r, "completion_tokens")) for r in rows)
    total_llm_calls = sum(int(_num(r, "llm_called")) for r in rows)
    total_elapsed = _num(rows[-1], "total_elapsed_s") if rows else 0.0

    lines: list[str] = []
    lines.append("# DRC/ERC 闭环迭代日志")
    lines.append("")
    lines.append("> 本文件由 `scripts/drc_iterlog.py` 从 `iteration_log.csv` **渲染生成**。")
    lines.append("> 表中每个数字都来自 CSV，请勿手改本文件 —— 改 CSV 后重新渲染。")
    lines.append("")

    # ── §0 本次运行概览 ────────────────────────────────────────────
    lines.append("## 0. 本次运行概览")
    lines.append("")
    lines.append("| 项 | 值 |")
    lines.append("|---|---|")
    lines.append(f"| 被测样例 | {subject or rows[0].get('netlist_path', '?') if rows else '?'} |")
    lines.append(f"| 运行 ID | {run_id or '?'} |")
    lines.append(f"| 轮次数 | {len(rows)} |")
    lines.append(f"| 终止原因 | {ACTION_LABELS.get(terminate_reason, terminate_reason) or '?'} |")
    lines.append(f"| LLM 调用次数 | {total_llm_calls} |")
    lines.append(f"| 总 token（prompt + completion） | {total_prompt} + {total_completion} "
                 f"= {total_prompt + total_completion} |")
    lines.append(f"| 总耗时 | {total_elapsed:.1f} s |")
    lines.append("")

    # ── §1 逐轮明细表 ──────────────────────────────────────────────
    lines.append("## 1. 逐轮明细表")
    lines.append("")
    lines.append("| 轮 | ERC 退出码 | 违规数 | L1/L2/L3 | parity | 差集(lost/多/dangling) | "
                 "动作 | token | 耗时(s) |")
    lines.append("|---|---|---|---|---|---|---|---|---|---|")
    for r in rows:
        erc_total = r.get("erc_total", "0")
        by_type = r.get("erc_by_type", "")
        type_str = ""
        if by_type:
            try:
                type_str = " " + json.dumps(json.loads(by_type), ensure_ascii=False)
            except (json.JSONDecodeError, TypeError):
                type_str = f" {by_type}"
        lines.append(
            f"| {r.get('round','')} | {r.get('erc_exit_code','')} | {erc_total}{type_str} | "
            f"{r.get('l1_count','')}/{r.get('l2_count','')}/{r.get('l3_count','')} | "
            f"{r.get('parity_status','')} | "
            f"{r.get('parity_lost','')}/{r.get('parity_extra','')}/{r.get('parity_dangling','')} | "
            f"{ACTION_LABELS.get(r.get('action',''), r.get('action',''))} | "
            f"{int(_num(r, 'prompt_tokens'))}+{int(_num(r, 'completion_tokens'))} | "
            f"{_num(r, 'round_elapsed_s'):.1f} |"
        )
    lines.append("")

    # ── §2 收敛曲线 ────────────────────────────────────────────────
    lines.append("## 2. 收敛曲线")
    lines.append("")
    lines.append("```text")
    for r in rows:
        bar = "█" * min(40, int(_num(r, "erc_total")))
        lines.append(f"轮 {r.get('round',''):>2} | ERC {r.get('erc_total',''):>3} 条 "
                     f"| {bar}")
    lines.append("```")
    lines.append("")

    # ── §3 每一轮的改动摘要与「是否奏效」 ──────────────────────────
    lines.append("## 3. 每一轮的改动摘要与「是否奏效」")
    lines.append("")
    for r in rows:
        lines.append(f"### 轮 {r.get('round','')} · {r.get('action','')}")
        lines.append("")
        summary = r.get("diff_summary", "") or "（无改动）"
        lines.append(f"- **改动摘要**：{summary}")
        lines.append(f"- **是否奏效**：{r.get('next_result','') or '?'}"
                     f"（LLM 调用 {r.get('llm_called','0')} 次）")
        if r.get("notes"):
            lines.append(f"- **备注**：{r['notes']}")
        lines.append("")

    # ── §4 终止原因分析 ────────────────────────────────────────────
    lines.append("## 4. 终止原因分析")
    lines.append("")
    lines.append(f"- **终止动作**：`{terminate_reason or (rows[-1].get('action') if rows else '?')}`")
    lines.append(f"- **说明**：{ACTION_LABELS.get(terminate_reason, terminate_reason) or ''}")
    if notes:
        lines.append("- **补充**：")
        for n in notes:
            lines.append(f"  - {n}")
    lines.append("")

    # ── §5 附：原始产物路径 ────────────────────────────────────────
    lines.append("## 5. 附：原始产物路径")
    lines.append("")
    if rows:
        lines.append(f"- 迭代日志 CSV：`{csv_path}`")
        lines.append(f"- 每轮的 erc.json / netlist.xml / 分类结果 / 提示词均在运行目录下，"
                     f"见 `runs/` 下对应子目录")
    lines.append("")

    out_path.write_text("\n".join(lines), encoding="utf-8")
    return out_path


def render_experiments_markdown(summary_path: Path, out_path: Path, *,
                                title: str = "DRC/ERC 闭环迭代日志",
                                preamble: str = "") -> Path:
    """把多个用例的迭代日志汇总渲染成一份 Markdown（仍由 CSV 渲染，不手写数字）。

    `summary_path` 指向 `run_b2_experiments.py` 产出的 `summary.json`，
    每个用例的逐轮明细从同目录下的 `<case>/iteration_log.csv` 读。
    """
    summary = json.loads(Path(summary_path).read_text(encoding="utf-8"))
    exp_dir = Path(summary_path).parent

    lines: list[str] = []
    lines.append(f"# {title}")
    lines.append("")
    lines.append("> 本文件由 `scripts/drc_iterlog.py` 从各用例的 `iteration_log.csv` "
                 "**渲染生成**。")
    lines.append("> 表中每个数字都来自 CSV，请勿手改本文件 —— 改 CSV 后重新渲染。")
    lines.append("")
    if preamble:
        lines.append(preamble)
        lines.append("")

    # ── §0 实验总览 ────────────────────────────────────────────────
    lines.append("## 0. 实验总览")
    lines.append("")
    lines.append("| 用例 | 期望 | 退出码 | 轮次 | LLM 调用 | 末轮 ERC | 末轮 parity | 判定 |")
    lines.append("|---|---|---|---|---|---|---|---|")
    for name, rec in summary.items():
        lines.append(
            f"| `{name}` | {rec.get('expect', '?')} | {rec.get('exit_code', '?')} | "
            f"{rec.get('rounds', '?')} | {rec.get('llm_calls', '?')} | "
            f"{rec.get('erc_total_final', '?')} | {rec.get('parity_final', '?')} | "
            f"**{rec.get('verdict', '?')}** |"
        )
    lines.append("")

    total_llm = sum(int(r.get("llm_calls", 0)) for r in summary.values())
    total_rounds = sum(int(r.get("rounds", 0)) for r in summary.values())
    total_time = sum(float(r.get("elapsed_s", 0)) for r in summary.values())
    passed = sum(1 for r in summary.values() if r.get("verdict") == "PASS")
    lines.append(f"- **用例通过率**：{passed}/{len(summary)}")
    lines.append(f"- **总轮次**：{total_rounds}　**LLM 总调用**：{total_llm}　"
                 f"**总耗时**：{total_time:.1f} s")
    lines.append("")

    # ── §1 逐用例明细 ──────────────────────────────────────────────
    lines.append("## 1. 逐用例明细")
    lines.append("")
    for name, rec in summary.items():
        csv_path = exp_dir / name / "iteration_log.csv"
        lines.append(f"### 用例 `{name}`")
        lines.append("")
        if not csv_path.is_file():
            lines.append("（无迭代日志）")
            lines.append("")
            continue
        rows = read_csv(csv_path)
        lines.append("| 轮 | ERC 退出码 | 违规类型 | L1/L2/L3 | parity | 动作 | token | 耗时(s) |")
        lines.append("|---|---|---|---|---|---|---|---|")
        for r in rows:
            by_type = r.get("erc_by_type", "")
            try:
                type_str = json.dumps(json.loads(by_type), ensure_ascii=False) if by_type else "{}"
            except (json.JSONDecodeError, TypeError):
                type_str = by_type
            lines.append(
                f"| {r.get('round','')} | {r.get('erc_exit_code','')} | {type_str} | "
                f"{r.get('l1_count','')}/{r.get('l2_count','')}/{r.get('l3_count','')} | "
                f"{r.get('parity_status','')} | "
                f"{ACTION_LABELS.get(r.get('action',''), r.get('action',''))} | "
                f"{int(_num(r, 'prompt_tokens'))}+{int(_num(r, 'completion_tokens'))} | "
                f"{_num(r, 'round_elapsed_s'):.1f} |"
            )
        lines.append("")
        # 改动摘要
        summaries = [(r.get("round", ""), r.get("diff_summary", ""))
                     for r in rows if r.get("diff_summary")]
        if summaries:
            lines.append("**改动摘要**：")
            lines.append("")
            for rd, s in summaries:
                lines.append(f"- 轮 {rd}：{s}")
            lines.append("")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines), encoding="utf-8")
    return out_path


def main(argv: list[str] | None = None) -> int:
    import argparse

    ap = argparse.ArgumentParser(prog="drc_iterlog.py", description="闭环迭代日志（B2）")
    ap.add_argument("--csv", required=True, help="iteration_log.csv")
    ap.add_argument("--md", required=True, help="输出 Markdown 路径")
    ap.add_argument("--subject", default="")
    ap.add_argument("--run-id", default="")
    ap.add_argument("--terminate", default="")
    args = ap.parse_args(argv)

    render_markdown(Path(args.csv), Path(args.md), subject=args.subject,
                    run_id=args.run_id, terminate_reason=args.terminate)
    print(f"Markdown 已渲染: {args.md}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
