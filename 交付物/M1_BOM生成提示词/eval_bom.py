#!/usr/bin/env python3
"""
M1 BOM 提示词批量评测脚本
==========================

用途：对 prompts/bom_prompt_v{1,2,3}.md × experiments/cases.yaml 的每个组合，
批量调用 LLM，按「四层有效率口径」统计结果，写入 experiments/validity_report.csv。

四层口径（定义见 M1_执行计划.md 决策 A）
  L1 严格 JSON 率   raw_parse      原始输出直接 json.loads
  L2 宽松解析率     stripped_parse 剥 markdown 围栏 + 截最外层 {..} 后 json.loads
  L3 Schema 合格率  schema_valid   L2 通过且通过 bom_schema.json 校验
  L4 内容合格率    coverage_ok    L3 通过且覆盖该样例 required_types / required_any

主指标 = L3；验收指标 = L4。

用法
----
  pip install openai pyyaml jsonschema
  # 在 .env 或环境中设置：
  #   LLM_API_KEY / LLM_BASE_URL / LLM_MODEL
  python scripts/eval_bom.py --version 1 --reps 10 --temperature 0.2
  python scripts/eval_bom.py --version 1 --reps 30 --temperature 0.7 --cases C1,C2 --tag stability

约定
----
  * 每次调用的原始输出落盘到 experiments/runs/，是报告「失败案例分析」的唯一素材来源。
  * API 失败 / 截断单独统计，不计入有效率分母。
  * 只允许「剥围栏 + 截最外层花括号」两种无语义修补，不做 json_repair 之类的语义修复。
"""

import argparse
import csv
import json
import os
import re
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

try:
    import yaml
except ImportError:
    sys.exit("缺少依赖: pip install pyyaml")

try:
    import jsonschema
except ImportError:
    sys.exit("缺少依赖: pip install jsonschema")

ROOT = Path(__file__).resolve().parents[1]
CASES_FILE = ROOT / "experiments" / "cases.yaml"
SCHEMA_FILE = ROOT / "schema" / "bom_schema.json"
RUNS_DIR = ROOT / "experiments" / "runs"
CSV_FILE = ROOT / "experiments" / "validity_report.csv"

CSV_FIELDS = [
    "version", "case_id", "rep", "temperature", "tag",
    "raw_parse", "stripped_parse", "schema_valid", "coverage_ok",
    "api_failed", "truncated", "error_type", "error_detail", "finish_reason",
    "latency_ms", "prompt_tokens", "completion_tokens",
    "model", "timestamp",
]


# --------------------------------------------------------------------------- #
# LLM 调用
# --------------------------------------------------------------------------- #
def build_client():
    """构造 OpenAI 兼容客户端。课程 API 一般兼容 OpenAI 协议。"""
    try:
        from openai import OpenAI
    except ImportError:
        sys.exit("缺少依赖: pip install openai")

    api_key = os.environ.get("LLM_API_KEY")
    if not api_key:
        sys.exit("未设置环境变量 LLM_API_KEY")

    base_url = os.environ.get("LLM_BASE_URL") or None
    # 超时 150s：实测网关在并发下生成 85-150s，60s 会误杀（2026-11-20 调）
    return OpenAI(api_key=api_key, base_url=base_url, timeout=150.0, max_retries=0)


def call_llm(client, model, prompt, temperature, max_tokens=4000, retries=5):
    """调用 LLM，返回 (text, usage_dict, error)。error 为 None 表示成功。

    重试 5 次指数退避——课程/个人网关存在上游抖动
    （实测出现过 'All connection attempts failed' 与流式乱码截断）。
    """
    last_err = None
    for attempt in range(retries):
        try:
            resp = client.chat.completions.create(
                model=model,
                messages=[{"role": "user", "content": prompt}],
                temperature=temperature,
                max_tokens=max_tokens,
            )
            text = resp.choices[0].message.content or ""
            usage = {
                "prompt_tokens": getattr(resp.usage, "prompt_tokens", None),
                "completion_tokens": getattr(resp.usage, "completion_tokens", None),
            }
            finish = getattr(resp.choices[0], "finish_reason", None)
            usage["finish_reason"] = finish
            if finish == "length":
                usage["truncated"] = True
            return text, usage, None
        except Exception as exc:  # noqa: BLE001
            last_err = exc
            if attempt < retries - 1:
                time.sleep(2 ** attempt * 2)
    return "", {}, last_err


# --------------------------------------------------------------------------- #
# 解析与校验
# --------------------------------------------------------------------------- #
_FENCE_RE = re.compile(r"```[A-Za-z]*\s*(.*?)\s*```", re.DOTALL)


def try_parse(text):
    """返回 (parsed_dict_or_None, level) —— level 为 'raw' 或 'stripped'，失败为 None。"""
    if not text:
        return None, None
    try:
        return json.loads(text), "raw"
    except Exception:
        pass
    # 仅剥围栏 + 截最外层花括号，无语义修复
    m = _FENCE_RE.search(text)
    candidate = m.group(1) if m else text
    start = candidate.find("{")
    end = candidate.rfind("}")
    if start != -1 and end != -1 and end > start:
        candidate = candidate[start:end + 1]
    try:
        return json.loads(candidate), "stripped"
    except Exception:
        return None, None


def classify_error(text, parsed):
    """把失败归入 F1-F7 编码。返回 (error_type, message)。"""
    if parsed is None:
        stripped = _FENCE_RE.sub("", text or "")
        has_fence = _FENCE_RE.search(text or "") is not None
        if has_fence:
            return "F1", "markdown 围栏包裹但内部非法 JSON"
        if stripped.lstrip()[:1] not in ("{", "["):
            return "F2", "输出并非以 JSON 开头，混入了说明文字"
        return "F1", "JSON 语法错误"
    return "OK", ""


def check_coverage(parsed, case):
    """检查是否覆盖 required_types / required_any。返回 (bool, 缺失类型列表)。"""
    comps = parsed.get("components") or []
    types = {c.get("type") for c in comps if isinstance(c, dict)}
    missing = [t for t in case.get("required_types", []) if t not in types]
    any_list = case.get("required_any") or []
    if any_list and not (types & set(any_list)):
        missing.append("|".join(any_list))
    return (not missing), missing


# --------------------------------------------------------------------------- #
# 主流程
# --------------------------------------------------------------------------- #
def load_prompt(version):
    """从 prompts/bom_prompt_v{version}.md 中提取提示词正文。

    正文位于 ```text 代码块内。优先选以「你是一名」开头的块；
    若没有，则退回到整篇 Markdown（提示词写在文件正文里）。
    """
    path = ROOT / "prompts" / f"bom_prompt_v{version}.md"
    if not path.exists():
        sys.exit(f"找不到提示词文件: {path}")
    text = path.read_text(encoding="utf-8")

    blocks = [b.strip() for b in _FENCE_RE.findall(text)]
    for b in blocks:
        if b.startswith("你是一名"):
            return b
    if blocks:
        print(f"[警告] v{version} 未找到以「你是一名」开头的代码块，使用第一个代码块。")
        return blocks[0]
    print(f"[警告] v{version} 未找到代码块，使用整篇 Markdown 作为提示词。")
    return text


def main():
    ap = argparse.ArgumentParser(description="M1 BOM 提示词批量评测")
    ap.add_argument("--version", required=True, help="提示词版本，如 1 / 2 / 3")
    ap.add_argument("--reps", type=int, default=10, help="每个样例重复次数")
    ap.add_argument("--temperature", type=float, default=0.2, help="采样温度")
    ap.add_argument("--cases", default="", help="只跑指定样例，逗号分隔，如 C1,C2")
    ap.add_argument("--tag", default="", help="批次标签，如 stability / baseline")
    ap.add_argument("--model", default=os.environ.get("LLM_MODEL", ""))
    args = ap.parse_args()

    if not args.model:
        sys.exit("未指定模型: 设置环境变量 LLM_MODEL 或用 --model 指定")

    cases = yaml.safe_load(CASES_FILE.read_text(encoding="utf-8"))
    if args.cases:
        wanted = {c.strip() for c in args.cases.split(",")}
        cases = [c for c in cases if c["id"] in wanted]

    schema = json.loads(SCHEMA_FILE.read_text(encoding="utf-8"))
    validator = jsonschema.Draft202012Validator(schema)

    prompt_template = load_prompt(args.version)
    client = build_client()

    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    CSV_FILE.parent.mkdir(parents=True, exist_ok=True)
    file_exists = CSV_FILE.exists()

    rows = []
    total_calls = 0
    print(f"\n=== v{args.version} | T={args.temperature} | reps={args.reps} | cases={[c['id'] for c in cases]} ===")

    with open(CSV_FILE, "a", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_FIELDS)
        if not file_exists:
            writer.writeheader()

        for case in cases:
            prompt = prompt_template.replace("{{REQUIREMENT}}", case["requirement"])
            prompt = prompt.replace("{{PROMPT_VERSION}}", str(args.version))
            for rep in range(1, args.reps + 1):
                total_calls += 1
                t0 = time.time()
                text, usage, err = call_llm(
                    client, args.model, prompt, args.temperature
                )
                latency = int((time.time() - t0) * 1000)

                tag_suffix = f"_{args.tag}" if args.tag else ""
                raw_path = RUNS_DIR / f"v{args.version}_{case['id']}_{rep}{tag_suffix}.raw.txt"
                raw_path.write_text(text or f"<<API_ERROR>> {err}", encoding="utf-8")

                api_failed = err is not None
                truncated = bool(usage.get("truncated")) or (
                    "截断" in (text or "") and not (text or "").rstrip().endswith("}")
                )

                if api_failed:
                    parsed, level = None, None
                    raw_ok = stripped_ok = schema_ok = cover_ok = False
                    etype, emsg = "API_ERROR", str(err)[:120]
                else:
                    parsed, level = try_parse(text)
                    raw_ok = level == "raw"
                    stripped_ok = parsed is not None
                    schema_ok = False
                    cover_ok = False
                    etype, emsg = classify_error(text, parsed)
                    if parsed is not None:
                        errors = sorted(
                            validator.iter_errors(parsed), key=lambda e: list(e.path)
                        )
                        if errors:
                            schema_ok = False
                            etype = "F3"
                            emsg = "schema: " + errors[0].message[:110]
                        else:
                            schema_ok = True
                            cover_ok, missing = check_coverage(parsed, case)
                            if not cover_ok:
                                etype = "F5"
                                emsg = "缺 " + ",".join(missing)

                row = {
                    "version": args.version,
                    "case_id": case["id"],
                    "rep": rep,
                    "temperature": args.temperature,
                    "tag": args.tag,
                    "raw_parse": int(raw_ok),
                    "stripped_parse": int(stripped_ok),
                    "schema_valid": int(schema_ok),
                    "coverage_ok": int(cover_ok),
                    "api_failed": int(api_failed),
                    "truncated": int(truncated),
                    "error_type": etype,
                    "error_detail": (emsg if not api_failed else str(err)[:120])[:200],
                    "finish_reason": usage.get("finish_reason") or "",
                    "latency_ms": latency,
                    "prompt_tokens": usage.get("prompt_tokens"),
                    "completion_tokens": usage.get("completion_tokens"),
                    "model": args.model,
                    "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
                }
                writer.writerow(row)
                rows.append(row)
                f.flush()

                flag = "OK " if cover_ok else "-- "
                print(f"  {flag}v{args.version} {case['id']}#{rep:<3} "
                      f"raw={int(raw_ok)} strip={int(stripped_ok)} "
                      f"schema={int(schema_ok)} cover={int(cover_ok)} {etype}")

    # ---------------- 汇总 ----------------
    def rate(key, subset=None):
        pool = subset if subset is not None else rows
        pool = [r for r in pool if not r["api_failed"]]
        if not pool:
            return 0.0, 0
        return sum(r[key] for r in pool) / len(pool), len(pool)

    valid = [r for r in rows if not r["api_failed"]]
    api_fail_rate = 1 - (len(valid) / len(rows)) if rows else 0.0

    print(f"\n===== v{args.version} 汇总 (T={args.temperature}) =====")
    print(f"  调用总数        : {len(rows)}   API 失败率: {api_fail_rate:.1%}")
    print(f"  L1 严格 JSON 率 : {rate('raw_parse')[0]:.1%}")
    print(f"  L2 宽松解析率   : {rate('stripped_parse')[0]:.1%}")
    print(f"  L3 Schema 合格率: {rate('schema_valid')[0]:.1%}   <-- 主指标")
    print(f"  L4 内容合格率   : {rate('coverage_ok')[0]:.1%}   <-- 验收指标")

    print("\n  失败模式分布:")
    for et, n in Counter(r["error_type"] for r in rows if r["error_type"] != "OK").most_common():
        print(f"    {et}: {n}")

    print("\n  逐样例 L4:")
    by_case = defaultdict(list)
    for r in valid:
        by_case[r["case_id"]].append(r["coverage_ok"])
    for cid in sorted(by_case):
        vals = by_case[cid]
        print(f"    {cid}: {sum(vals)/len(vals):.0%}  (n={len(vals)})")

    print(f"\n  明细已写入: {CSV_FILE}")
    print(f"  原始输出已存: {RUNS_DIR}\n")


if __name__ == "__main__":
    main()
