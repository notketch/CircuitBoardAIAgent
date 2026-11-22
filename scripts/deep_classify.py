#!/usr/bin/env python3
"""M2 深层失败分类：绕过"第一错误"掩盖，看清朴素提示词的真实失败分布
=====================================================================

问题：eval_netlist.py 在线分类只记**首个** schema 错误。v1 批次 44/44 全是
'schema_version is a required property' —— 一个字段挡住了所有深层判定，
看不到 N3-N9（引脚名乱写、元件孤立、电气拓扑错）到底有多少。

做法（离线，不调 LLM）：
  1. 解析 netlist_runs 里的 raw；
  2. 若仅缺 schema_version，打补丁注入 "1.0"（模拟"学生知道有这个字段"的世界）；
  3. 重新过 schema → 不变量 → C-Lint，统计**全部** schema 错误与深层失败编码。

用途：报告里回答"v1 到底败在契约还是败在电路"——这决定 v2/v3 各自该治什么。

  python scripts/deep_classify.py --version 1
  python scripts/deep_classify.py --version 1 --no-patch   # 不打补丁的对照
"""

import argparse
import csv
import json
import re
import sys
from collections import Counter
from pathlib import Path

import jsonschema

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_FILE = ROOT / "schema" / "netlist_schema.json"
BOMS_FILE = ROOT / "experiments" / "netlist_boms.json"
RUNS_DIR = ROOT / "experiments" / "netlist_runs"
CSV_FILE = ROOT / "experiments" / "netlist_validity_report.csv"

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_netlist import check_netlist  # noqa: E402
from eval_netlist import try_parse  # noqa: E402

_FENCE_RE = re.compile(r"```[A-Za-z]*\s*(.*?)\s*```", re.DOTALL)


def schema_error_categories(parsed, validator):
    """把全部 schema 错误归类成可读的类别计数。"""
    cats = Counter()
    for e in validator.iter_errors(parsed):
        path = "/".join(map(str, e.path))
        msg = e.message
        if "required property" in msg:
            prop = msg.split("'")[1] if "'" in msg else "?"
            cats[f"缺字段 {prop} @{path or '顶层'}"] += 1
        elif "Additional properties" in msg:
            prop = msg.split("'")[1] if "'" in msg else "?"
            cats[f"多出字段 {prop} @{path}"] += 1
        elif "is not of type" in msg or "is not one of" in msg:
            cats[f"类型/枚举错误 @{path}"] += 1
        elif "is too short" in msg:
            cats[f"长度不足 @{path}"] += 1
        elif "does not match" in msg:
            cats[f"格式不符 @{path}"] += 1
        else:
            cats[f"其他: {msg[:40]} @{path}"] += 1
    return cats


def main():
    ap = argparse.ArgumentParser(description="M2 深层失败分类（离线）")
    ap.add_argument("--version", required=True)
    ap.add_argument("--no-patch", action="store_true", help="不打 schema_version 补丁")
    args = ap.parse_args()

    schema = json.loads(SCHEMA_FILE.read_text(encoding="utf-8"))
    validator = jsonschema.Draft202012Validator(schema)
    boms = json.loads(BOMS_FILE.read_text(encoding="utf-8"))

    rows = [r for r in csv.DictReader(open(CSV_FILE, encoding="utf-8-sig"))
            if r["version"] == args.version and r["api_failed"] != "1"]
    raws = {}
    for p in RUNS_DIR.glob(f"v{args.version}_*.raw.txt"):
        m = re.match(rf"v{args.version}_(C\d)_(\d+)(?:_(.+))?\.raw\.txt$", p.name)
        if m:
            raws[(m.group(1), int(m.group(2)), m.group(3) or "")] = p

    cats = Counter()
    deep = Counter()
    l_levels = Counter()
    n = 0
    for r in rows:
        key = (r["case_id"], int(r["rep"]), r["tag"])
        p = raws.get(key)
        if not p:
            continue
        n += 1
        parsed, _ = try_parse(p.read_text(encoding="utf-8"))
        if parsed is None:
            deep["N1 解析失败"] += 1
            continue
        if not args.no_patch and parsed.get("schema_version") is None:
            parsed["schema_version"] = "1.0"  # 补丁：模拟"知道有这个字段"
        errs = list(validator.iter_errors(parsed))
        if errs:
            l_levels["L3 止步"] += 1
            cats += schema_error_categories(parsed, validator)
            deep["N2 schema 不合格"] += 1
            continue
        l_levels["L3 通过"] += 1
        result = check_netlist(parsed, bom=boms.get(r["case_id"]))
        if not result["consistency_ok"]:
            l_levels["L4 止步"] += 1
            inv = result["invariant_results"]
            for rid in ("I4", "I5", "I6", "I7"):
                if not inv[rid][0]:
                    deep[f"N{{3,4,5}} {rid} 不变量违反"] += 1
                    break
            continue
        l_levels["L4 通过"] += 1
        if not result["electrical_ok"]:
            l_levels["L5 止步"] += 1
            cl = result["clint_results"]
            failed = [rid for rid in ("E1", "E2") if not cl.get(rid, (True,))[0]]
            if failed:
                deep["N6 电源/地问题"] += 1
            else:
                deep["N7 电气拓扑问题"] += 1
            continue
        l_levels["L5 通过"] += 1
        if not result["n9_ok"]:
            deep["N9 引脚号冲突"] += 1
        else:
            deep["OK"] += 1

    print(f"\n== v{args.version} 深层分类（n={n}, patch={'off' if args.no_patch else 'on'}）==")
    print("\n漏斗深度:")
    for k in ("L3 止步", "L3 通过", "L4 止步", "L4 通过", "L5 止步", "L5 通过"):
        print(f"  {k}: {l_levels.get(k, 0)}")
    print("\n失败编码分布:")
    for k, v in deep.most_common():
        print(f"  {k}: {v}")
    if cats:
        print("\nschema 错误类别（补丁后仍存在的）:")
        for k, v in cats.most_common(12):
            print(f"  {k}: {v}")


if __name__ == "__main__":
    main()
