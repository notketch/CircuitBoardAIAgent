#!/usr/bin/env python3
"""M2 离线重判脚本：不调 LLM，用当前规则重算已有 raw 的判定列
================================================================

用途：C-Lint 规则或 schema 变更后，把 experiments/netlist_runs/ 里的原始输出
按新规则重新判定，重写 experiments/netlist_validity_report.csv 中对应版本的行。
**不再消耗任何 API 额度**，也保证"规则改了，历史数据跟着改"而不是两套口径。

用法：
  python scripts/rejudge_netlist.py --version 1             # 重判 v1 全部
  python scripts/rejudge_netlist.py --version 3 --cases C1  # 只重判 C1
  python scripts/rejudge_netlist.py --version 3 --tag stability
"""

import argparse
import csv
import json
import sys
from pathlib import Path

import jsonschema

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_FILE = ROOT / "schema" / "netlist_schema.json"
BOMS_FILE = ROOT / "experiments" / "netlist_boms.json"
RUNS_DIR = ROOT / "experiments" / "netlist_runs"
CSV_FILE = ROOT / "experiments" / "netlist_validity_report.csv"

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_netlist import check_netlist  # noqa: E402
from eval_netlist import try_parse, classify_error, CSV_FIELDS  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description="M2 离线重判（不调 LLM）")
    ap.add_argument("--version", required=True, help="要重判的提示词版本")
    ap.add_argument("--cases", default="", help="只重判指定样例，逗号分隔")
    ap.add_argument("--tag", default=None, help="只重判指定 tag 的行")
    args = ap.parse_args()

    if not CSV_FILE.exists():
        sys.exit(f"找不到 {CSV_FILE}")

    rows = list(csv.DictReader(open(CSV_FILE, encoding="utf-8-sig")))
    boms = json.loads(BOMS_FILE.read_text(encoding="utf-8"))
    schema = json.loads(SCHEMA_FILE.read_text(encoding="utf-8"))
    validator = jsonschema.Draft202012Validator(schema)

    wanted_cases = {c.strip() for c in args.cases.split(",") if c.strip()} or None
    changed = 0
    for row in rows:
        if str(row["version"]) != str(args.version):
            continue
        if wanted_cases and row["case_id"] not in wanted_cases:
            continue
        if args.tag is not None and row["tag"] != args.tag:
            continue
        if row["api_failed"] == "1":
            continue  # API 失败行没有 raw 内容可判，保持原样

        tag_suffix = f"_{row['tag']}" if row["tag"] else ""
        raw_path = RUNS_DIR / f"v{row['version']}_{row['case_id']}_{row['rep']}{tag_suffix}.raw.txt"
        if not raw_path.exists():
            print(f"[缺] {raw_path.name} 不存在，跳过")
            continue
        text = raw_path.read_text(encoding="utf-8")
        parsed, _level = try_parse(text)

        bom = boms.get(row["case_id"])
        schema_ok = cons_ok = elec_ok = False
        e_results = {f"e{i}": 0 for i in range(1, 11)}
        result = None
        if parsed is not None:
            errors = sorted(validator.iter_errors(parsed), key=lambda e: list(e.path))
            if errors:
                result = {"schema_ok": False,
                          "schema_errors": [f"{'/'.join(map(str, e.path))}: {e.message}" for e in errors],
                          "invariant_results": {}, "clint_results": {},
                          "n9_ok": True, "n9_msgs": [],
                          "consistency_ok": False, "electrical_ok": False}
            else:
                schema_ok = True
                result = check_netlist(parsed, bom=bom)
                cons_ok = result["consistency_ok"]
                elec_ok = result["electrical_ok"]
                e_results = {f"e{i}": int(result["clint_results"].get(f"E{i}", (True,))[0])
                             for i in range(1, 11)}
        etype, emsg = classify_error(text, parsed, result or {})

        row.update({
            "raw_parse": int(_level == "raw"),
            "stripped_parse": int(parsed is not None),
            "schema_valid": int(schema_ok),
            "consistency_ok": int(cons_ok),
            "electrical_ok": int(elec_ok),
            **e_results,
            "error_type": etype,
            "error_detail": emsg[:200],
        })
        changed += 1
        print(f"  v{row['version']} {row['case_id']}#{row['rep']}: {etype} L5={int(elec_ok)}")

    with open(CSV_FILE, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    print(f"\n已重判 {changed} 行，写回 {CSV_FILE}")


if __name__ == "__main__":
    main()
