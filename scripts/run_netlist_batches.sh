#!/usr/bin/env bash
# M2 提示词批次补跑脚本（API 预算恢复后一键执行）
# 背景：v2 批次因课程网关预算耗尽（$30 上限）全部 400 失败，
#       详见 docs/M2_netlist_report.md §5。
# 用法：bash scripts/run_netlist_batches.sh            # 全量（约 200 次调用，4-5 小时）
#       bash scripts/run_netlist_batches.sh --slim     # 额度紧张：C2-C6 降为 5 次/版
set -e
cd "$(dirname "$0")/.."

# 从 .env 读凭证（eval_netlist.py 读环境变量）
if [ -f .env ]; then set -a; . ./.env; set +a; fi

SLIM=""
if [ "$1" = "--slim" ]; then
    # 额度紧张：C1 全量 10 次；C2-C6 各 5 次（v2/v3 两批）
    SLIM="--reps 5"
fi

echo "=== [1/4] v2 结构类批次（治 N1-N5）==="
.venv/Scripts/python.exe scripts/eval_netlist.py --version 2 --reps 10 --temperature 0.2
if [ -n "$SLIM" ]; then
    .venv/Scripts/python.exe scripts/eval_netlist.py --version 2 --reps 5 --cases C2,C3,C4,C5,C6 --temperature 0.2
fi

echo "=== [2/4] v31 边际收益批次（v2 + 仅 checklist，C1+C6）==="
.venv/Scripts/python.exe scripts/eval_netlist.py --version 31 --reps 10 --cases C1,C6 --tag marginal

echo "=== [3/4] v3 内容类批次（checklist + 黄金样例 few-shot）==="
.venv/Scripts/python.exe scripts/eval_netlist.py --version 3 --reps 10 --temperature 0.2
if [ -n "$SLIM" ]; then
    .venv/Scripts/python.exe scripts/eval_netlist.py --version 3 --reps 5 --cases C2,C3,C4,C5,C6 --temperature 0.2
fi

echo "=== [4/4] v3 稳定性对照（T=0.7）==="
.venv/Scripts/python.exe scripts/eval_netlist.py --version 3 --reps 10 --temperature 0.7 --cases C1 --tag stability

echo "=== 汇总（报告四张表）==="
.venv/Scripts/python.exe scripts/analyze_netlist.py --markdown
