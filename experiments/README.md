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

---

# M2 网表提示词评测 · 补充说明（2026-11-23）

## A. 与 M1 的差异

| 维度 | M1（BOM） | M2（网表） |
|---|---|---|
| 脚本 | `scripts/eval_bom.py` | `scripts/eval_netlist.py`（改造，行为保持一致） |
| schema | `schema/bom_schema.json` | `schema/netlist_schema.json` |
| 判定口径 | 四层（L1-L4，主指标 L3） | 五层（L1-L5，**主指标 L5 电气合理率**） |
| 失败编码 | F1-F7 | N1-N9（一一对应，新增 N5/N9） |
| 规则级归因 | 无 | e1-e10 十列（C-Lint 规则通过率） |
| 输入 | 需求句 | 需求句 + 每样例 BOM（`experiments/netlist_boms.json`） |
| max_tokens | 4000 | **8000**（输出大 3-5 倍） |
| raw 落盘 | `experiments/runs/` | `experiments/netlist_runs/`（与 BOM 分开） |
| 明细 CSV | `experiments/validity_report.csv` | `experiments/netlist_validity_report.csv` |

## B. BOM 输入来源（netlist_boms.json）

- **C1 用人工核对的黄金 BOM**（`examples/bom_arduino_minimal.json`）——验收样例的输入必须是可信的。
- C2-C6 取 M1 v4 批次中**通过 bom_schema 校验的代表输出**（每个样例取首个通过校验的 rep）。
  理由：M2 考察"给定 BOM 后能否生成正确网表"，BOM 本身的质量由 M1 保证（v4 的 L4 为 100%）。

## C. 常用命令

```bash
# v1 基线批次（6 样例 × 10 次 = 60 次调用）
python scripts/eval_netlist.py --version 1 --reps 10 --tag baseline

# v2 / v3 批次同理
python scripts/eval_netlist.py --version 2 --reps 10
python scripts/eval_netlist.py --version 3 --reps 10

# 稳定性对照（高温）
python scripts/eval_netlist.py --version 3 --reps 30 --temperature 0.7 --cases C1 --tag stability

# 规则消融（只启用部分 E 规则，测单条规则的边际收益）
python scripts/eval_netlist.py --version 3 --reps 5 --rules E4,E5 --tag ablation

# 校验单份网表（不调 LLM）
python scripts/check_netlist.py --json examples/netlist_arduino_minimal.json \
    --bom examples/bom_arduino_minimal.json --report
```

## D. 手动重判已有 raw（不调 LLM，改规则后重算 CSV 用）

```bash
python scripts/rejudge_netlist.py --version 1            # 重判 netlist_runs 里某版本全部 raw
python scripts/rejudge_netlist.py --version 3 --cases C1 # 只重判 C1
```

## E. 排雷提醒（M2 特有）

- **并发 ≤ 2**：M2 输出大（单次 completion 2000-4000 tokens），3 并发会把网关打满（M1 实测 21/21 全失败）。
- **截断**：CSV 的 `truncated` 列；若 v1 截断率高，考虑两阶段生成（先生成骨架再逐网展开）。
- **N9 静默错误**：JSON 合法、pin 名也对、只有编号错——只有对着 `references/pin_aliases.json` 查才能发现，这正是 M2 相对 M1 新增的失败维度。

> **2026-11-25 更新（M3 反馈）**：C1 的 BOM 输入已替换为**修正后的黄金 BOM**（Y2 16MHz→12MHz，
> 补 FB1/C11/C12 与 AREF/3V3OUT/TEST 引脚）。v1/v2/v31/v3 历史批次的 raw 输出保留原样（输入为旧版），
> **v4 批次起使用修正版输入**；复现历史数据时如需旧版 BOM，见
> `git log --all -- experiments/netlist_boms.json` 或 M1 报告 §12 的修正清单。
