#!/usr/bin/env python3
"""M1 补跑脚本：重跑 CSV 中 API 失败的单元格，并规范化 CSV 列宽。

背景：网关 xplt.sdu.edu.cn:4000 多次整体故障（404/401 connection failed），
导致部分单元格调用失败。失败单元格不计入有效率分母（计划决策 A），
但为保证每版 n=60 的样本量，需在网关恢复后补跑。

功能：
  1. 读取 validity_report.csv（兼容 18/19 列两种行宽）
  2. 找出 api_failed=1 的单元格，归档到 experiments/api_incident_*.csv
  3. 用规范化 19 列表头重写 CSV（v1 行补空 error_detail）
  4. 只补跑失败单元格，原始输出覆盖写入 runs/，新判定追加进 CSV

用法：
  python scripts/topup_runs.py --version 2 --list            # 只看缺哪些
  python scripts/topup_runs.py --version 2                   # 补跑 v2 失败单元格
  python scripts/topup_runs.py --version 2 --reps-limit 5    # 每格最多补 5 次
"""
import argparse
import csv
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import eval_bom as ev
import yaml

ROOT = Path(__file__).resolve().parents[1]
CSV_FILE = ROOT / "experiments" / "validity_report.csv"


def load_rows():
    """读取 CSV，统一成 19 字段 dict 列表。

    按 CSV_FIELDS 位置映射（不信文件里的表头——历史上表头曾比字段少一列，
    用 zip(header, row) 会把 19 值行的诊断列错位一位）。兼容 18 值旧行：
    旧行没有 error_detail，在第 13 位插入空值。
    """
    rows = []
    with open(CSV_FILE, encoding="utf-8-sig") as f:
        reader = csv.reader(f)
        next(reader, None)  # 跳过表头，以 ev.CSV_FIELDS 为准
        for raw in reader:
            if len(raw) == len(ev.CSV_FIELDS) - 1:  # 18 值旧行
                raw = raw[:12] + [""] + raw[12:]
            if len(raw) != len(ev.CSV_FIELDS):
                continue
            rows.append(dict(zip(ev.CSV_FIELDS, raw)))
    return rows


def save_rows(rows):
    with open(CSV_FILE, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=ev.CSV_FIELDS)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in ev.CSV_FIELDS})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", required=True)
    ap.add_argument("--list", action="store_true", help="只列出缺失单元格，不补跑")
    ap.add_argument("--reps-limit", type=int, default=5, help="每个失败单元格最多补跑次数")
    ap.add_argument("--cases", default="", help="只补跑指定样例，逗号分隔，如 C1,C2")
    args = ap.parse_args()

    rows = load_rows()
    failed = [r for r in rows if r["version"] == args.version and r["api_failed"] == "1"]
    if args.cases:
        wanted = {c.strip() for c in args.cases.split(",")}
        failed = [r for r in failed if r["case_id"] in wanted]
    print(f"v{args.version}: 总行 {sum(1 for r in rows if r['version']==args.version)}, "
          f"API 失败 {len(failed)}")

    if not failed:
        print("没有需要补跑的单元格")
        return

    # 归档失败行（仅本进程负责的 cases）
    inc = ROOT / "experiments" / f"api_incident_v{args.version}.csv"
    mode = "a" if inc.exists() else "w"
    with open(inc, mode, newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=ev.CSV_FIELDS, extrasaction="ignore")
        if mode == "w":
            w.writeheader()
        for r in failed:
            w.writerow(r)
    print(f"失败行已归档: {inc}")

    if args.list:
        for r in failed:
            print(f"  缺: {r['case_id']}#{r['rep']} (T={r['temperature']}, tag={r['tag']})")
        return

    # 从 CSV 移除本进程负责的失败行，规范化重写（不动其他进程的行）
    mine = {(r["case_id"], r["rep"], r["temperature"], r["tag"]) for r in failed}
    rows = [r for r in rows
            if (r["case_id"], r["rep"], r["temperature"], r["tag"] or "") not in mine
            or r["version"] != args.version]
    save_rows(rows)
    print(f"已从正式 CSV 移除 {len(failed)} 条失败行并规范化列宽")

    cases = {c["id"]: c for c in yaml.safe_load((ROOT / "experiments" / "cases.yaml").read_text(encoding="utf-8"))}
    schema = json.loads((ROOT / "schema" / "bom_schema.json").read_text(encoding="utf-8"))
    validator = ev.jsonschema.Draft202012Validator(schema)
    prompt_template = ev.load_prompt(int(args.version))
    client = ev.build_client()
    model = os_model = __import__("os").environ.get("LLM_MODEL", "")
    if not model:
        sys.exit("未设置 LLM_MODEL")

    ev.RUNS_DIR.mkdir(parents=True, exist_ok=True)
    new_rows = []
    for r in failed:
        case_id, rep = r["case_id"], int(r["rep"])
        temperature = float(r["temperature"])
        tag = r["tag"] or ""
        case = cases[case_id]
        prompt = prompt_template.replace("{{REQUIREMENT}}", case["requirement"])
        prompt = prompt.replace("{{PROMPT_VERSION}}", args.version)
        text, usage, err = ev.call_llm(client, model, prompt, temperature)
        tag_suffix = f"_{tag}" if tag else ""
        (ev.RUNS_DIR / f"v{args.version}_{case_id}_{rep}{tag_suffix}.raw.txt").write_text(
            text or f"<<API_ERROR>> {err}", encoding="utf-8")
        api_failed = err is not None
        if api_failed:
            parsed, level, raw_ok, strip_ok, schema_ok, cover_ok = None, None, 0, 0, 0, 0
            etype, emsg = "API_ERROR", str(err)[:120]
        else:
            parsed, level = ev.try_parse(text)
            raw_ok, strip_ok = int(level == "raw"), int(parsed is not None)
            schema_ok = cover_ok = 0
            etype, emsg = ev.classify_error(text, parsed)
            if parsed is not None:
                errs = sorted(validator.iter_errors(parsed), key=lambda e: list(e.path))
                if errs:
                    etype, emsg = "F3", "schema: " + errs[0].message[:110]
                else:
                    schema_ok = 1
                    cover_ok, missing = ev.check_coverage(parsed, case)
                    cover_ok = int(cover_ok)
                    if not cover_ok:
                        etype, emsg = "F5", "缺 " + ",".join(missing)
        row = {
            "version": args.version, "case_id": case_id, "rep": rep,
            "temperature": temperature, "tag": tag,
            "raw_parse": raw_ok, "stripped_parse": strip_ok,
            "schema_valid": schema_ok, "coverage_ok": cover_ok,
            "api_failed": int(api_failed),
            "truncated": int(bool(usage.get("truncated"))),
            "error_type": etype, "error_detail": emsg[:200],
            "finish_reason": usage.get("finish_reason") or "",
            "latency_ms": "", "prompt_tokens": usage.get("prompt_tokens") or "",
            "completion_tokens": usage.get("completion_tokens") or "",
            "model": model, "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        }
        new_rows.append(row)
        with open(CSV_FILE, "a", newline="", encoding="utf-8-sig") as f:
            csv.DictWriter(f, fieldnames=ev.CSV_FIELDS).writerow(row)
        flag = "OK " if cover_ok else "-- "
        print(f"  {flag}v{args.version} {case_id}#{rep} schema={schema_ok} cover={cover_ok} {etype}")

    ok = sum(1 for r in new_rows if r["coverage_ok"] == 1)
    print(f"\n补跑完成: {len(new_rows)} 格, L4 通过 {ok}, 仍失败 "
          f"{sum(1 for r in new_rows if r['api_failed'] == 1)}")


if __name__ == "__main__":
    main()
