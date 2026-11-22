#!/usr/bin/env python3
"""M2 网表实验结果分析：从 netlist_validity_report.csv 生成报告用的四张表
=========================================================================

  python scripts/analyze_netlist.py                # 全部版本
  python scripts/analyze_netlist.py --versions 1 2 3
  python scripts/analyze_netlist.py --markdown     # 直接输出 Markdown 表格（贴报告）

表：
  1. 版本对比表（L1-L5 + token 均值 + 相比上版）
  2. 失败模式分布表（版本 × N1-N9）
  3. C-Lint 规则命中表（版本 × E1-E10 通过率）
  4. 逐样例 L5 表（版本 × C1-C6）
"""

import argparse
import csv
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CSV_FILE = ROOT / "experiments" / "netlist_validity_report.csv"

N_CODES = [f"N{i}" for i in range(1, 10)]


def load_rows():
    if not CSV_FILE.exists():
        raise SystemExit(f"找不到 {CSV_FILE}，先跑 eval_netlist.py")
    return list(csv.DictReader(open(CSV_FILE, encoding="utf-8-sig")))


def md_table(headers, rows):
    out = ["| " + " | ".join(headers) + " |",
           "|" + "|".join(["---"] * len(headers)) + "|"]
    for r in rows:
        out.append("| " + " | ".join(str(c) for c in r) + " |")
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser(description="M2 网表实验结果分析")
    ap.add_argument("--versions", nargs="*", default=None, help="只分析这些版本")
    ap.add_argument("--markdown", action="store_true", help="输出 Markdown 表格")
    args = ap.parse_args()

    rows = load_rows()
    if args.versions:
        want = {str(v) for v in args.versions}
        rows = [r for r in rows if r["version"] in want]

    versions = sorted({r["version"] for r in rows}, key=lambda v: (len(v), v))

    def valid_of(v):
        return [r for r in rows if r["version"] == v and r["api_failed"] != "1"]

    def rate(v, key):
        pool = valid_of(v)
        if not pool:
            return None, 0
        return sum(int(r[key]) for r in pool) / len(pool), len(pool)

    # ---------------- 表 1：版本对比 ----------------
    t1_rows = []
    prev = None
    for v in versions:
        pool = valid_of(v)
        n = len(pool)
        l1, _ = rate(v, "raw_parse")
        l2, _ = rate(v, "stripped_parse")
        l3, _ = rate(v, "schema_valid")
        l4, _ = rate(v, "consistency_ok")
        l5, _ = rate(v, "electrical_ok")
        toks = [int(r["completion_tokens"]) for r in pool if r["completion_tokens"]]
        tok_avg = f"{sum(toks)/len(toks):.0f}" if toks else "-"
        delta = "" if prev is None else f"{(l5 - prev) * 100:+.0f} pp"
        t1_rows.append([f"v{v}", n, f"{l1:.1%}", f"{l2:.1%}", f"{l3:.1%}",
                        f"{l4:.1%}", f"**{l5:.1%}**", tok_avg, delta])
        prev = l5
    print("\n## 表 1 · 版本对比（主指标 = L5 电气合理率）")
    print(md_table(["版本", "n", "L1", "L2", "L3", "L4", "L5", "token均值", "ΔL5"], t1_rows)
          if args.markdown else
          "\n".join("  " + "  ".join(str(c) for c in r) for r in t1_rows))

    # ---------------- 表 2：失败模式分布 ----------------
    t2_rows = []
    for v in versions:
        pool = [r for r in rows if r["version"] == v and r["api_failed"] != "1"]
        counts = defaultdict(int)
        for r in pool:
            if r["error_type"] != "OK":
                counts[r["error_type"]] += 1
        t2_rows.append([f"v{v}"] + [counts.get(c, 0) or "-" for c in N_CODES]
                       + [f"{sum(1 for r in pool if r['error_type']=='OK')}/{len(pool)}"])
    print("\n## 表 2 · 失败模式分布（版本 × N1-N9）")
    print(md_table(["版本"] + N_CODES + ["OK/总数"], t2_rows) if args.markdown
          else "\n".join("  " + "  ".join(str(c) for c in r) for r in t2_rows))

    # ---------------- 表 3：C-Lint 规则命中 ----------------
    t3_rows = []
    for v in versions:
        row = [f"v{v}"]
        for i in range(1, 11):
            r_, n_ = rate(v, f"e{i}")
            row.append(f"{r_:.0%}" if n_ else "-")
        t3_rows.append(row)
    print("\n## 表 3 · C-Lint 规则通过率（版本 × E1-E10）")
    print(md_table(["版本"] + [f"E{i}" for i in range(1, 11)], t3_rows) if args.markdown
          else "\n".join("  " + "  ".join(str(c) for c in r) for r in t3_rows))

    # ---------------- 表 4：逐样例 L5 ----------------
    cases = sorted({r["case_id"] for r in rows})
    t4_rows = []
    for v in versions:
        row = [f"v{v}"]
        for c in cases:
            pool = [r for r in valid_of(v) if r["case_id"] == c]
            if pool:
                row.append(f"{sum(int(r['electrical_ok']) for r in pool)/len(pool):.0%}")
            else:
                row.append("-")
        t4_rows.append(row)
    print("\n## 表 4 · 逐样例 L5（版本 × 样例）")
    print(md_table(["版本"] + cases, t4_rows) if args.markdown
          else "\n".join("  " + "  ".join(str(c) for c in r) for r in t4_rows))

    # ---------------- 附：API 失败 / 截断 ----------------
    print("\n## 附 · API 失败与截断")
    for v in versions:
        pool = [r for r in rows if r["version"] == v]
        af = sum(1 for r in pool if r["api_failed"] == "1")
        tr = sum(1 for r in pool if r["truncated"] == "1")
        print(f"  v{v}: 调用 {len(pool)} 次, API 失败 {af}, 截断 {tr}")


if __name__ == "__main__":
    main()
