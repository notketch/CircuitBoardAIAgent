#!/usr/bin/env python3
"""M1 API 探测：对比候选模型的稳定性 / 速度 / 输出完整度。带重试。"""
import os, sys, time, json
sys.path.insert(0, "scripts")
import eval_bom as ev
import yaml
from openai import OpenAI

c = OpenAI(api_key=os.environ["LLM_API_KEY"], base_url=os.environ["LLM_BASE_URL"], timeout=300)
cases = {x["id"]: x for x in yaml.safe_load(open("experiments/cases.yaml", encoding="utf-8"))}
prompt_v1 = ev.load_prompt(1).replace("{{REQUIREMENT}}", cases["C1"]["requirement"])

CANDIDATES = [
    "SDU-AI/Qwen3-235B-A22B-Instruct-2507",
    "Ali-dashscope/Qwen3.5-Plus",
    "ByteDance-volcengine/Doubao-Seed-2.0-pro",
    "SDU-AI/GLM-5",
]

def attempt(model, max_retries=4):
    for i in range(max_retries):
        t0 = time.time()
        try:
            r = c.chat.completions.create(model=model,
                messages=[{"role": "user", "content": prompt_v1}],
                max_tokens=4000, temperature=0.2)
            dt = time.time() - t0
            txt = r.choices[0].message.content or ""
            parsed, level = ev.try_parse(txt)
            return dict(ok=True, retries=i, sec=round(dt, 1),
                        finish=r.choices[0].finish_reason,
                        ct=r.usage.completion_tokens, pt=r.usage.prompt_tokens,
                        parse=level or "FAIL", nchars=len(txt), txt=txt)
        except Exception as e:
            err = f"{type(e).__name__}: {str(e)[:100]}"
            if i < max_retries - 1:
                time.sleep(3 * (i + 1))
    return dict(ok=False, retries=max_retries, sec=round(time.time() - t0, 1), err=err)

results = {}
for m in CANDIDATES:
    print(f"\n===== {m} =====", flush=True)
    rs = [attempt(m) for _ in range(3)]
    results[m] = rs
    for j, r in enumerate(rs, 1):
        if r["ok"]:
            print(f"  #{j} {r['sec']:6.1f}s finish={r['finish']} ct={r['ct']:5d} parse={r['parse']:8s} chars={r['nchars']}", flush=True)
        else:
            print(f"  #{j} FAILED after {r['retries']} retries: {r['err']}", flush=True)
    oks = [r for r in rs if r["ok"]]
    if oks:
        avg = sum(r["sec"] for r in oks) / len(oks)
        print(f"  --> 成功 {len(oks)}/3, 平均 {avg:.1f}s", flush=True)

# 保存最佳模型的完整输出供人工检查
best = None
for m, rs in results.items():
    oks = [r for r in rs if r["ok"] and r["parse"] != "FAIL"]
    if oks and (best is None or oks[0]["sec"] < results[best][0]["sec"]):
        best = m
if best:
    open("experiments/runs/probe_best.txt", "w", encoding="utf-8").write(
        f"# model: {best}\n" + results[best][0]["txt"])
    print(f"\n最佳候选: {best} -> 输出已存 experiments/runs/probe_best.txt")
else:
    print("\n所有候选均失败或输出不可解析")
