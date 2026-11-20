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

# v2 / v3 / v4 批次同理（换 --version）
# 边际收益实验的中间版本：v31=+checklist，v32=+设计约束，v33=+选型白名单（各跑 C1+C6）
python scripts/eval_bom.py --version 31 --reps 6 --cases C1,C6 --tag marginal1

# 稳定性对照（高温 + 两个样例，验证低有效率不是低温刷出来的）
python scripts/eval_bom.py --version 4 --reps 30 --temperature 0.7 --cases C1 --tag stability
```

## 4b. 网关故障补跑

网关（xplt.sdu.edu.cn:4000）实验期间出现多次整体故障（404 / connection failed）。失败单元格不计入有效率分母，但需补跑以保证 n=60：

```bash
python scripts/topup_runs.py --version 2 --list    # 只看缺哪些单元格
python scripts/topup_runs.py --version 2           # 补跑 v2 失败单元格（可加 --cases 分批）
```

补跑会把失败行归档到 `experiments/api_incident_v{N}.csv`，从正式 CSV 移除后重跑对应 (version, case, rep)。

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
脚本优先取 ` ```text ` 代码块（要求正文以「你是一名」开头）。**注意：提示词正文里不能出现字面三个反引号**——会把围栏提前截断（v2 曾踩坑，只提取到 156 字符），要提"代码块标记"就写文字描述。

**Q: 额度不够 180 次？**
先跑冒烟（`--reps 1 --cases C1`）估算耗时与 token。本批 60 次约 60-80 分钟（2 并发）。

**Q: 网关报 404 / "All connection attempts failed"？**
网关侧故障，不是提示词问题。等几分钟用 `python scripts/probe_api.py` 探活，恢复后用 `scripts/topup_runs.py` 补跑失败单元格。**不要超过 2 并发**——3 并发会把网关打满（实测 21/21 全失败）。

**Q: `error_type` 全是 F1？**
可能是 `max_tokens` 截断。CSV 的 `truncated` 列会标出来。

**Q: 在线判定和离线分析结果不一致？**
以 `scripts/analyze_runs.py` 的离线细分为准（它能区分 F3 字段问题与 F4 枚举越界，在线分类器只记首个 schema 错误）。M1 实验曾逐条对账 60 行，0 不一致。
