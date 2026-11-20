#!/usr/bin/env python3
"""M1 离线分析：从 experiments/runs/ 的原始输出重新判定四层口径 + F1-F7 归类。

用途：
  1. 与 eval_bom.py 的在线判定对账（计划要求的「双轮复核」中的规则脚本轮）
  2. 从 raw 文件提取具体 schema 错误信息（error_detail），失败案例分析素材

用法：
  python scripts/analyze_runs.py                # 分析所有版本
  python scripts/analyze_runs.py --version 1    # 只看 v1
"""
import argparse
import csv
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import eval_bom as ev

try:
    import yaml
except ImportError:
    sys.exit("缺少依赖: pip install pyyaml")

ROOT = Path(__file__).resolve().parents[1]
RUNS_DIR = ROOT / "experiments" / "runs"

# F1-F7 归类的规则脚本部分（F6/F7 内容类需人工复核，脚本只做候选标注）
TYPE_ENUM = None  # 从 schema 读取


def load_schema_enum():
    global TYPE_ENUM
    schema = json.loads((ROOT / "schema" / "bom_schema.json").read_text(encoding="utf-8"))
    TYPE_ENUM = set(schema["$defs"]["component"]["properties"]["type"]["enum"])


def classify_schema_error(errors):
    """把 jsonschema 错误列表归为 F3/F4，返回 (code, detail)。"""
    for e in errors:
        msg = e.message
        path = "/".join(str(p) for p in e.absolute_path)
        if "is not one of" in msg and path.endswith("type"):
            return "F4", f"{path}: {msg[:90]}"
        if "is not valid under any of the given schemas" in msg and "type" in path:
            return "F4", f"{path}: {msg[:90]}"
        if "Additional properties" in msg:
            return "F3", f"{path}: {msg[:90]}"
        if "is a required property" in msg:
            return "F3", f"{path}: {msg[:90]}"
        if "does not match" in msg:
            return "F3", f"{path}: {msg[:90]}"
    e = errors[0]
    return "F3", f"{'/'.join(str(p) for p in e.absolute_path)}: {e.message[:90]}"


def analyze_file(path, case):
    text = path.read_text(encoding="utf-8", errors="replace")
    if text.startswith("<<API_ERROR>>"):
        return dict(api_failed=1, error_type="API_ERROR", detail=text[:100])
    parsed, level = ev.try_parse(text)
    if parsed is None:
        code, msg = ev.classify_error(text, None)
        return dict(api_failed=0, raw_parse=0, stripped_parse=0, schema_valid=0,
                    coverage_ok=0, error_type=code, detail=msg)
    schema = json.loads((ROOT / "schema" / "bom_schema.json").read_text(encoding="utf-8"))
    errors = sorted(ev.jsonschema.Draft202012Validator(schema).iter_errors(parsed),
                    key=lambda e: list(e.path))
    if errors:
        code, detail = classify_schema_error(errors)
        return dict(api_failed=0, raw_parse=int(level == "raw"), stripped_parse=1,
                    schema_valid=0, coverage_ok=0, error_type=code, detail=detail)
    cover_ok, missing = ev.check_coverage(parsed, case)
    if not cover_ok:
        return dict(api_failed=0, raw_parse=int(level == "raw"), stripped_parse=1,
                    schema_valid=1, coverage_ok=0, error_type="F5",
                    detail="缺 " + ",".join(missing))
    # L4 通过：做 F6/F7 候选扫描（人工复核用）
    flags = []
    for c in parsed.get("components", []):
        v, fp = str(c.get("value", "")), str(c.get("footprint", ""))
        if re.search(r"328P|328", v) and re.search(r"QFN|LQFP", fp):
            flags.append(f"{c['id']}: {v} 配 {fp} 封装矛盾")
        if c.get("mpn") and not re.search(r"[A-Za-z]{2,}", str(c["mpn"])):
            flags.append(f"{c['id']}: mpn 可疑 {c['mpn']}")
    return dict(api_failed=0, raw_parse=int(level == "raw"), stripped_parse=1,
                schema_valid=1, coverage_ok=1, error_type="OK",
                detail="; ".join(flags) if flags else "")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", default="")
    args = ap.parse_args()
    load_schema_enum()

    cases = {c["id"]: c for c in yaml.safe_load((ROOT / "experiments" / "cases.yaml").read_text(encoding="utf-8"))}
    pat = re.compile(r"^v(\d+)_(C\d)_(\d+)(?:_(\w+))?\.raw\.txt$")

    records = defaultdict(list)
    for p in sorted(RUNS_DIR.glob("v*_*.raw.txt")):
        m = pat.match(p.name)
        if not m:
            continue
        ver, cid, rep, tag = m.group(1), m.group(2), int(m.group(3)), m.group(4) or ""
        if args.version and ver != args.version:
            continue
        r = analyze_file(p, cases[cid])
        r.update(version=ver, case_id=cid, rep=rep, tag=tag, file=p.name)
        records[ver].append(r)

    if not records:
        print("没有找到 raw 文件")
        return

    out_rows = []
    for ver in sorted(records):
        rows = records[ver]
        valid = [r for r in rows if not r.get("api_failed")]
        n = len(valid)
        l1 = sum(r.get("raw_parse", 0) for r in valid) / n if n else 0
        l2 = sum(r.get("stripped_parse", 0) for r in valid) / n if n else 0
        l3 = sum(r.get("schema_valid", 0) for r in valid) / n if n else 0
        l4 = sum(r.get("coverage_ok", 0) for r in valid) / n if n else 0
        print(f"\n===== v{ver} (n={n}, API 失败 {len(rows)-n}) =====")
        print(f"  L1 严格JSON {l1:.0%} | L2 宽松 {l2:.0%} | L3 Schema {l3:.0%} | L4 内容 {l4:.0%}")
        hist = Counter(r["error_type"] for r in rows if r["error_type"] != "OK")
        print("  失败分布:", dict(hist.most_common()) or "无")
        by_case = defaultdict(list)
        for r in valid:
            by_case[r["case_id"]].append(r.get("coverage_ok", 0))
        print("  逐样例 L4:", {c: f"{sum(v)/len(v):.0%}" for c, v in sorted(by_case.items())})
        out_rows.extend(rows)

    out = ROOT / "experiments" / "failure_analysis.csv"
    with open(out, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["version", "case_id", "rep", "tag",
                                          "error_type", "detail", "file"])
        w.writeheader()
        for r in out_rows:
            w.writerow({k: r.get(k, "") for k in w.fieldnames})
    print(f"\n逐条失败明细已写入: {out}")

    # 打印典型失败样本（每类前 2 条）
    print("\n===== 典型失败样本 =====")
    seen = Counter()
    for r in out_rows:
        et = r["error_type"]
        if et in ("OK", "API_ERROR") or seen[et] >= 2:
            continue
        seen[et] += 1
        print(f"  [{et}] v{r['version']} {r['case_id']}#{r['rep']} ({r['file']}): {r['detail'][:100]}")


if __name__ == "__main__":
    main()
