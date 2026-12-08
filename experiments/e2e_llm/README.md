# 自然语言全链实跑证据（2026-12-08）

**来源**：本机实跑命令（会消耗 API 额度，故原 `runs/e2e/` 按仓库约定不入库，此处为逐字节一致的入库副本）：

```bash
set -a; . ./.env; set +a
.venv/Scripts/python scripts/main.py \
  --requirement "帮我设计一块 Arduino 最小系统板" \
  --out runs/e2e
# 退出码 1：网表在 3 轮内未通过 C-Lint/H-Lint
```

**结果**：BOM 1 轮通过（Schema PASS）；网表 3 轮全部被 C-Lint **N9**（引脚号与符号库反查不符）拦下，H-Lint 3 轮均全过；未进入原理图阶段。4 次 LLM 调用共 **52,002 tokens**（prompt 36,535 + completion 15,467），API 错误 0、截断 0。

| 文件 | 内容 |
|---|---|
| `bom_attempts.json` | BOM 阶段 1 轮记录（`parse_ok` / `schema_ok` / usage） |
| `netlist_attempts.json` | 网表阶段 3 轮记录（逐轮 `c_failures` / `h_failures` / usage） |
| `failure.json` | 流水线失败汇总（stage=NETLIST，含 3 轮明细） |
| `netlist.rejected.json` | 第 3 轮被拒的网表产物 |
| `bom.json` | 通过的 BOM 产物 |
| `attempts/*.raw.txt` | 4 份 LLM 原始输出（BOM 1 + 网表 3），可复核解析与判定 |

**解读**：这不是 bug，而是闸门按设计工作。N9 失败与 M2 v3 残余失败模式（27/60）同源，证明「引脚名主键、引脚号仅校验」的规则拦住了 LLM 的系统性引脚号幻觉；H-Lint 全过而 C-Lint 失败，印证两道闸门互补。详见 `docs/report_draft.md` §2.6 层级②。
