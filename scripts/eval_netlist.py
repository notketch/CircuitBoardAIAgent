#!/usr/bin/env python3
"""M2 网表提示词批量评测脚本
============================

从 scripts/eval_bom.py 改造（M1 方法论迁移到 M2）：
保留 LLM 客户端、重试退避、try_parse（L1/L2）、raw 落盘、CSV 追加、汇总打印；
替换 schema 路径、覆盖率判定 → scripts/check_netlist.py 的 L4/L5（不变量 + C-Lint）。

五层口径（M2 执行计划 决策 C）
  L1 严格 JSON 率   raw_parse       原始输出直接 json.loads
  L2 宽松解析率     stripped_parse  剥 markdown 围栏 + 截最外层 {..} 后 json.loads
  L3 Schema 合格率  schema_valid    L2 通过且通过 netlist_schema.json
  L4 结构一致率     consistency_ok  L3 通过 且 I4/I5/I6/I7 全部成立
  L5 电气合理率     electrical_ok   L4 通过 且 C-Lint E1-E10 全部通过（主指标）

失败编码 N1-N9（与 M1 的 F1-F7 一一对应）：
  N1 JSON 结构错误      N2 字段缺失/多余        N3 引脚名不存在/写法不规范
  N4 元件孤立           N5 引脚重复连接         N6 电源/地缺失（E1/E2）
  N7 电气拓扑错误（E3-E8）N8 幻觉（编造元件/引脚）N9 引脚号与 pin_map 冲突

用法
----
  pip install openai pyyaml jsonschema
  # 在 .env 或环境中设置：LLM_API_KEY / LLM_BASE_URL / LLM_MODEL
  python scripts/eval_netlist.py --version 1 --reps 10 --temperature 0.2
  python scripts/eval_netlist.py --version 3 --reps 10 --temperature 0.7 --tag stability

约定（同 M1）
  * 每次调用的原始输出落盘到 experiments/netlist_runs/。
  * API 失败 / 截断单独统计，不计入有效率分母。
  * 只允许「剥围栏 + 截最外层花括号」两种无语义修补。
  * 每样例的 BOM 输入来自 experiments/netlist_boms.json（C1 为人工核对的黄金 BOM，
    其余取 M1 v4 批次中通过 bom_schema 校验的代表输出）。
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

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_netlist import check_netlist  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
CASES_FILE = ROOT / "experiments" / "cases.yaml"
SCHEMA_FILE = ROOT / "schema" / "netlist_schema.json"
BOMS_FILE = ROOT / "experiments" / "netlist_boms.json"
RUNS_DIR = ROOT / "experiments" / "netlist_runs"
CSV_FILE = ROOT / "experiments" / "netlist_validity_report.csv"

CSV_FIELDS = [
    "version", "case_id", "rep", "temperature", "tag",
    "raw_parse", "stripped_parse", "schema_valid", "consistency_ok", "electrical_ok",
    "e1", "e2", "e3", "e4", "e5", "e6", "e7", "e8", "e9", "e10",
    "api_failed", "truncated", "error_type", "error_detail", "finish_reason",
    "latency_ms", "prompt_tokens", "completion_tokens",
    "model", "timestamp",
]


# --------------------------------------------------------------------------- #
# LLM 调用（与 eval_bom.py 保持一致，保证两阶段数据可横向比较）
# --------------------------------------------------------------------------- #
def build_client():
    try:
        from openai import OpenAI
    except ImportError:
        sys.exit("缺少依赖: pip install openai")

    api_key = os.environ.get("LLM_API_KEY")
    if not api_key:
        sys.exit("未设置环境变量 LLM_API_KEY")

    base_url = os.environ.get("LLM_BASE_URL") or None
    # 超时 150s：实测网关在并发下生成 85-150s（M1 经验，2026-11-20 调）
    return OpenAI(api_key=api_key, base_url=base_url, timeout=150.0, max_retries=0)


def call_llm(client, model, prompt, temperature, max_tokens=8000, retries=5):
    """调用 LLM，返回 (text, usage_dict, error)。error 为 None 表示成功。

    max_tokens=8000：M2 输出比 M1 大 3-5 倍（12 元件 ≈ 20 网 ≈ 60+ 条连接）。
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


def classify_error(text, parsed, result):
    """把失败归入 N1-N9。返回 (error_type, message)。"""
    if parsed is None:
        has_fence = _FENCE_RE.search(text or "") is not None
        if has_fence:
            return "N1", "markdown 围栏包裹但内部非法 JSON"
        stripped = _FENCE_RE.sub("", text or "")
        if stripped.lstrip()[:1] not in ("{", "["):
            return "N1", "输出并非以 JSON 开头，混入了说明文字"
        return "N1", "JSON 语法错误"

    if not result["schema_ok"]:
        return "N2", "schema: " + result["schema_errors"][0][:110]

    inv = result["invariant_results"]
    # N8 幻觉：引用了不存在的元件（先于 N3 判定）
    comp_ids = {c.get("id") for c in parsed.get("components", [])}
    for n in parsed.get("nets", []):
        for c in n.get("connections", []):
            if c.get("ref") not in comp_ids:
                return "N8", f"连接引用不存在的元件 {c.get('ref')}"
    if not inv["I4"][0]:
        return "N3", "; ".join(inv["I4"][1])[:110]
    if not inv["I6"][0]:
        return "N4", "; ".join(inv["I6"][1])[:110]
    if not inv["I5"][0]:
        return "N5", "; ".join(inv["I5"][1])[:110]
    if not result["clint_results"].get("E1", (True,))[0]:
        return "N6", "; ".join(result["clint_results"]["E1"][1])[:110]
    if not result["clint_results"].get("E2", (True,))[0]:
        return "N6", "; ".join(result["clint_results"]["E2"][1])[:110]
    for rid in ("E3", "E4", "E5", "E6", "E7", "E8"):
        ok, msgs = result["clint_results"].get(rid, (True, []))
        if not ok:
            return "N7", f"{rid}: " + "; ".join(msgs)[:100]
    if not result["n9_ok"]:
        return "N9", "; ".join(result["n9_msgs"])[:110]
    return "OK", ""


def load_prompt(version):
    """从 prompts/netlist_prompt_v{version}.md 提取提示词正文（```text 块，以「你是一名」开头）。"""
    path = ROOT / "prompts" / f"netlist_prompt_v{version}.md"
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


# --------------------------------------------------------------------------- #
# 主流程
# --------------------------------------------------------------------------- #
def main():
    ap = argparse.ArgumentParser(description="M2 网表提示词批量评测（五层口径 + 规则级归因）")
    ap.add_argument("--version", required=True, help="提示词版本，如 1 / 2 / 3")
    ap.add_argument("--reps", type=int, default=10, help="每个样例重复次数")
    ap.add_argument("--temperature", type=float, default=0.2, help="采样温度")
    ap.add_argument("--cases", default="", help="只跑指定样例，逗号分隔，如 C1,C2")
    ap.add_argument("--tag", default="", help="批次标签，如 stability / baseline")
    ap.add_argument("--model", default=os.environ.get("LLM_MODEL", ""))
    ap.add_argument("--rules", default="", help="只启用指定 E 规则（消融实验），如 E4,E5")
    args = ap.parse_args()

    if not args.model:
        sys.exit("未指定模型: 设置环境变量 LLM_MODEL 或用 --model 指定")

    cases = yaml.safe_load(CASES_FILE.read_text(encoding="utf-8"))
    if args.cases:
        wanted = {c.strip() for c in args.cases.split(",")}
        cases = [c for c in cases if c["id"] in wanted]

    boms = json.loads(BOMS_FILE.read_text(encoding="utf-8"))
    schema = json.loads(SCHEMA_FILE.read_text(encoding="utf-8"))
    rules = {r.strip().upper() for r in args.rules.split(",") if r.strip()} or None

    prompt_template = load_prompt(args.version)
    client = build_client()

    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    CSV_FILE.parent.mkdir(parents=True, exist_ok=True)
    file_exists = CSV_FILE.exists()

    rows = []
    print(f"\n=== v{args.version} | T={args.temperature} | reps={args.reps} "
          f"| cases={[c['id'] for c in cases]} ===")

    with open(CSV_FILE, "a", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_FIELDS)
        if not file_exists:
            writer.writeheader()

        for case in cases:
            bom = boms.get(case["id"])
            if bom is None:
                sys.exit(f"experiments/netlist_boms.json 缺少样例 {case['id']} 的 BOM")
            bom_text = json.dumps(bom, ensure_ascii=False)
            prompt = prompt_template.replace("{{REQUIREMENT}}", case["requirement"])
            prompt = prompt.replace("{{BOM_JSON}}", bom_text)
            for rep in range(1, args.reps + 1):
                t0 = time.time()
                text, usage, err = call_llm(
                    client, args.model, prompt, args.temperature, max_tokens=8000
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
                    parsed = None
                    raw_ok = stripped_ok = schema_ok = cons_ok = elec_ok = False
                    e_results = {f"e{i}": 0 for i in range(1, 11)}
                    etype, emsg = "API_ERROR", str(err)[:120]
                else:
                    parsed, level = try_parse(text)
                    raw_ok = level == "raw"
                    stripped_ok = parsed is not None
                    schema_ok = cons_ok = elec_ok = False
                    e_results = {f"e{i}": 0 for i in range(1, 11)}
                    result = None
                    if parsed is not None:
                        errors = sorted(
                            jsonschema.Draft202012Validator(schema).iter_errors(parsed),
                            key=lambda e: list(e.path))
                        if errors:
                            result = {"schema_ok": False,
                                      "schema_errors": [f"{'/'.join(map(str, e.path))}: {e.message}" for e in errors],
                                      "invariant_results": {}, "clint_results": {},
                                      "n9_ok": True, "n9_msgs": [],
                                      "consistency_ok": False, "electrical_ok": False}
                        else:
                            schema_ok = True
                            result = check_netlist(parsed, bom=bom, rules=rules)
                            cons_ok = result["consistency_ok"]
                            elec_ok = result["electrical_ok"]
                            e_results = {f"e{i}": int(result["clint_results"].get(f"E{i}", (True,))[0])
                                         for i in range(1, 11)}
                    etype, emsg = classify_error(text, parsed, result or {})

                row = {
                    "version": args.version,
                    "case_id": case["id"],
                    "rep": rep,
                    "temperature": args.temperature,
                    "tag": args.tag,
                    "raw_parse": int(raw_ok),
                    "stripped_parse": int(stripped_ok),
                    "schema_valid": int(schema_ok),
                    "consistency_ok": int(cons_ok),
                    "electrical_ok": int(elec_ok),
                    **e_results,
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

                flag = "OK " if elec_ok else "-- "
                print(f"  {flag}v{args.version} {case['id']}#{rep:<3} "
                      f"raw={int(raw_ok)} strip={int(stripped_ok)} "
                      f"schema={int(schema_ok)} L4={int(cons_ok)} "
                      f"L5={int(elec_ok)} {etype}")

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
    print(f"  L3 Schema 合格率: {rate('schema_valid')[0]:.1%}")
    print(f"  L4 结构一致率   : {rate('consistency_ok')[0]:.1%}")
    print(f"  L5 电气合理率   : {rate('electrical_ok')[0]:.1%}   <-- 主指标")

    print("\n  失败模式分布:")
    for et, n in Counter(r["error_type"] for r in rows if r["error_type"] != "OK").most_common():
        print(f"    {et}: {n}")

    print("\n  C-Lint 规则通过率（规则级归因）:")
    for i in range(1, 11):
        key = f"e{i}"
        r_, n_ = rate(key)
        print(f"    E{i}: {r_:.0%} (n={n_})")

    print("\n  逐样例 L5:")
    by_case = defaultdict(list)
    for r in valid:
        by_case[r["case_id"]].append(r["electrical_ok"])
    for cid in sorted(by_case):
        vals = by_case[cid]
        print(f"    {cid}: {sum(vals)/len(vals):.0%}  (n={len(vals)})")

    print(f"\n  明细已写入: {CSV_FILE}")
    print(f"  原始输出已存: {RUNS_DIR}\n")


if __name__ == "__main__":
    main()
