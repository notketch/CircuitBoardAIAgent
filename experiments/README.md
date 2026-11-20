# BOM 提示词评测 · 使用说明

## 1. 装依赖

```bash
pip install openai pyyaml jsonschema
```

## 2. 配密钥

课程 API 一般兼容 OpenAI 协议。Windows Git Bash：

```bash
export LLM_API_KEY="你的密钥"
export LLM_BASE_URL="https://课程给的地址/v1"   # 如果是标准 OpenAI 可不设
export LLM_MODEL="课程给的模型名"
```

或在项目根目录建 `.env`（**记得加进 `.gitignore`**）：

```
LLM_API_KEY=sk-xxxx
LLM_BASE_URL=https://xxx/v1
LLM_MODEL=xxx-chat
```

> 注意：脚本读的是**环境变量**，不会自动解析 `.env`。要么用 `export`，要么在 IDE 的运行配置里注入。
> 想省事可以先试 `source .env`（需文件是 `export KEY=值` 格式）。

## 3. 冒烟测试（先花 2 次调用确认链路通了）

```bash
python scripts/eval_bom.py --version 1 --reps 1 --cases C1 --tag smoke
```

检查三件事：
1. 没有报"缺少依赖"或"未设置 LLM_API_KEY"
2. `experiments/runs/v1_C1_1.raw.txt` 里有内容
3. `experiments/validity_report.csv` 有一行

## 4. 正式批次

```bash
# v1 基线批次（6 样例 × 10 次 = 60 次调用）
python scripts/eval_bom.py --version 1 --reps 10 --temperature 0.2 --tag baseline

# v2 批次
python scripts/eval_bom.py --version 2 --reps 10 --temperature 0.2 --tag baseline

# v3 批次
python scripts/eval_bom.py --version 3 --reps 10 --temperature 0.2 --tag baseline

# 稳定性对照（高温 + 两个样例，验证低有效率不是低温刷出来的）
python scripts/eval_bom.py --version 3 --reps 30 --temperature 0.7 --cases C1,C2 --tag stability
```

## 5. 输出物

| 文件 | 内容 |
|---|---|
| `experiments/validity_report.csv` | 每一次调用的完整判定记录，报告直接引用 |
| `experiments/runs/v{V}_{case}_{rep}.raw.txt` | 原始输出，**失败案例分析的唯一素材** |

## 6. 跑完 v1 之后

1. 打开 `experiments/runs/` 里失败的那些 `.raw.txt`，逐条归类到 F1–F7
2. 把分布记进 `docs/M1_bom_report.md`
3. 按分布决定 v2 加哪些格式约束（**只治 F1–F4**）
4. 写 `prompts/bom_prompt_v2.md`，注意里面要有一个 ```text 代码块，正文以「你是一名」开头（脚本靠这个特征切出提示词正文）

## 7. 常见问题

**Q: 提示词正文提取不到？**
脚本优先取 ` ```text ` 代码块（要求正文以「你是一名」开头）。若你的 v2/v3 写法不同，改 `load_prompt()` 里的判定条件即可。

**Q: 额度不够 180 次？**
降 reps（6 样例 × 5 次 = 30 次/版）。**优先保 v3 和 stability 批次**，v1 可以只跑 C1+C4 各 10 次拿基线趋势。

**Q: 有效率一直上不去？**
检查 raw 文件：如果大部分是 F2（混解释文字），v2 加"只输出 JSON"硬约束通常立刻见效；如果是 F5/F6（内容问题），说明 v1 的电路知识约束缺失，需要走 v3 的 checklist 路线。

**Q: `error_type` 全是 F1？**
可能是 `max_tokens` 截断。CSV 的 `truncated` 列会标出来，调大 max_tokens 或在提示词里限制 description 长度。
