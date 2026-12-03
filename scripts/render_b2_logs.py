"""render_b2_logs.py — 渲染 B2 的交付文档（迭代日志 + 提示词模板契约）

用法：
    python scripts/render_b2_logs.py
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import drc_feedback  # noqa: E402
import drc_iterlog  # noqa: E402

PREAMBLE = """本日志覆盖 B2 的 5 个受控缺陷注入实验。**每个数字都来自 `experiments/b2/exp/*/iteration_log.csv`**，
由 `scripts/drc_iterlog.py` 渲染生成，不手写。

实验的完整说明（分层判据、踩坑记录、与计划的偏差）见 `docs/B2_DRC闭环交付报告.md`。

| 用例 | 注入缺陷 | 期望闭环行为 |
|---|---|---|
| `clean` | 无（干净基线） | PASS，LLM 调用 0 |
| `L2_power` | 电源网 class 被误标为 signal | ERC 抓到 → LLM 改网表 → 重生成 → PASS |
| `L2_uart` | UART TX/RX 对调（**ERC 报 0 条**） | H-Lint H2 抓到 → LLM 改网表 → 重生成 → PASS |
| `L1_stray` | 原理图插入悬空线（布线层） | **挂起，LLM 调用 0** |
| `L3_break` | 原理图删掉连线（意图层） | **挂起，LLM 调用 0** |
"""


def main() -> int:
    summary = ROOT / "experiments" / "b2" / "exp" / "summary.json"
    out = ROOT / "docs" / "drc_iteration_log.md"
    if not summary.is_file():
        print(f"[FAIL] 缺少实验汇总: {summary}\n请先跑: python scripts/run_b2_experiments.py",
              file=sys.stderr)
        return 2
    drc_iterlog.render_experiments_markdown(summary, out,
                                            title="DRC/ERC 闭环迭代日志",
                                            preamble=PREAMBLE)
    print(f"已渲染: {out}")

    tpl = ROOT / "prompts" / "drc_fix_prompt.md"
    drc_feedback.write_template(tpl)
    print(f"已写入: {tpl}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
