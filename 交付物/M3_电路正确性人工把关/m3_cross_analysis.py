#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""M3 · C-Lint × H-Lint 交叉分析 —— 量化「机器全绿但电路其实不对」。

这是 M3 最核心的一组实验数据。

M2 的 C-Lint（E1–E10）回答的是「这个网表的结构电不电气」，
M3 的 H-Lint（H1–H8）回答的是「这个网表在真实电路里对不对」。

两者交叉，得到四象限：

| 象限 | C-Lint | H-Lint | 含义 |
|---|---|---|---|
| ①  | ❌ | ❌ | 机器已抓出，人工只需复核理由 |
| ②  | ❌ | ✅ | 机器误报（规则太严），人工需裁决 |
| ③  | ✅ | ❌ | **机器漏检**—— 这就是 M3 存在的意义 |
| ④  | ✅ | ✅ | 真正全对 |

象限③的占比，是本项目最值钱的一个数字：它直接证明
「电路正确性必须有人工把关，不能只靠机器校验」。
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from hlint import NetlistIndex, check_h, scan_file  # noqa: E402

CSV_PATH = ROOT / "experiments" / "netlist_validity_report.csv"
RUNS_DIR = ROOT / "experiments" / "netlist_runs"
OUT_CSV = ROOT / "experiments" / "m3_cross_analysis.csv"
OUT_MD = ROOT / "experiments" / "m3_cross_analysis.md"


def build_filename_map(runs_dir: Path) -> dict[tuple, str]:
    """(version, case_id, rep, tag) -> 原始文件名。"""
    m = {}
    for f in sorted(runs_dir.glob("*.raw.txt")):
        stem = f.stem.replace(".raw", "")
        # v3_C1_10_stability / v31_C1_1_marginal / v1_C1_1
        parts = stem.split("_")
        if len(parts) < 3 or not parts[0].startswith("v"):
            continue
        version = parts[0][1:]
        case_id = parts[1]
        rep = parts[2]
        tag = "_".join(parts[3:]) if len(parts) > 3 else ""
        m[(version, case_id, rep, tag)] = f.name
    return m


def main():
    rows = list(csv.DictReader(CSV_PATH.open(encoding="utf-8-sig")))
    fmap = build_filename_map(RUNS_DIR)

    records = []
    unmatched = 0
    for r in rows:
        key = (r["version"], r["case_id"], r["rep"], r.get("tag", ""))
        fname = fmap.get(key)
        if fname is None:
            unmatched += 1
            continue
        h = scan_file(RUNS_DIR / fname)
        if h is None:
            unmatched += 1
            continue

        # C-Lint 结论
        elec_ok = r.get("electrical_ok", "") == "1"
        schema_ok = r.get("schema_valid", "") == "1"
        # L5（电气合理）= E1–E10 全过
        l5 = elec_ok
        # H-Lint 结论：只有 error 级命中才算「电路真的不对」
        h_ok = h["h_ok"]
        h_err = h.get("h_err", False)
        h_fail = list(h.get("err_rules", []))

        if not l5 and not h_err:
            quadrant = 1
        elif not l5 and h_err:
            quadrant = 2
        elif l5 and h_err:
            quadrant = 3
        else:
            quadrant = 4

        records.append({
            "version": r["version"],
            "case_id": r["case_id"],
            "rep": r["rep"],
            "tag": r.get("tag", ""),
            "file": fname,
            "schema_valid": int(schema_ok),
            "clint_l5": int(l5),
            "hlint_ok": int(h_ok),
            "quadrant": quadrant,
            "h_rules": "|".join(h_fail),
            "h_msg": " ; ".join(
                f"{k}: {h['h_msgs'][k][0]}" for k in h_fail
            )[:400],
        })

    # 写 CSV
    with OUT_CSV.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(records[0].keys()))
        w.writeheader()
        w.writerows(records)

    # 汇总
    n = len(records)
    print(f"匹配 {n} 条记录（未匹配 {unmatched} 条）")
    print()
    print("## 四象限分布（C-Lint L5 × H-Lint）")
    print()
    qname = {
        1: "① 机器已抓出，人工只需复核",
        2: "② C-Lint 抓出但 H-Lint 也判错（规则重叠）",
        3: "③ C-Lint 全绿、H-Lint 判错 —— 机器漏检",
        4: "④ C-Lint 与 H-Lint 都通过",
    }
    for q in (1, 2, 3, 4):
        c = sum(1 for r in records if r["quadrant"] == q)
        print(f"  {qname[q]}: {c}/{n} ({c/n*100:.1f}%)")
    print()

    # 按版本看象限③
    print("## 象限③（机器漏检）按版本分布")
    print()
    print("| 版本 | n | L5 通过 | 象限③ 漏检 | 漏检率 |")
    print("|---|---|---|---|---|")
    for v in sorted({r["version"] for r in records}, key=lambda x: int(x)):
        vr = [r for r in records if r["version"] == v]
        l5c = sum(1 for r in vr if r["clint_l5"])
        q3 = sum(1 for r in vr if r["quadrant"] == 3)
        rate = f"{q3/l5c*100:.1f}%" if l5c else "—"
        print(f"| v{v} | {len(vr)} | {l5c} | {q3} | {rate} |")
    print()

    # H 规则在象限③里的贡献
    print("## 象限③ 中 H 规则命中分布（漏检原因归因）")
    print()
    from collections import Counter
    cnt = Counter()
    for r in records:
        if r["quadrant"] == 3:
            for h in r["h_rules"].split("|"):
                if h:
                    cnt[h] += 1
    for k, v in sorted(cnt.items()):
        print(f"  {k}: {v}")
    print()

    # 逐样例
    print("## 逐样例：象限③（漏检）分布")
    print()
    cases = sorted({r["case_id"] for r in records})
    print("| 样例 | n | L5 通过 | 象限③ | 象限④ |")
    print("|---|---|---|---|---|")
    for c in cases:
        cr = [r for r in records if r["case_id"] == c]
        l5c = sum(1 for r in cr if r["clint_l5"])
        q3 = sum(1 for r in cr if r["quadrant"] == 3)
        q4 = sum(1 for r in cr if r["quadrant"] == 4)
        print(f"| {c} | {len(cr)} | {l5c} | {q3} | {q4} |")
    print()
    print(f"CSV 已写入：{OUT_CSV}")

    # 导出 markdown 摘要
    md = []
    md.append("# M3 · C-Lint × H-Lint 交叉分析\n")
    md.append(f"> 样本：{n} 条 M2 实验真实输出（版本 v1/v2/v31/v3）\n")
    md.append("## 四象限分布\n")
    md.append("| 象限 | 含义 | 数量 | 占比 |")
    md.append("|---|---|---|---|")
    for q in (1, 2, 3, 4):
        c = sum(1 for r in records if r["quadrant"] == q)
        md.append(f"| {'①②③④'[q-1]} | {qname[q]} | {c} | {c/n*100:.1f}% |")
    md.append("")
    OUT_MD.write_text("\n".join(md), encoding="utf-8")
    print(f"MD 已写入：{OUT_MD}")


if __name__ == "__main__":
    main()
