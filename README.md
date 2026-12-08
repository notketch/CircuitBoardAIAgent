# AI Agent 电路板设计 · 自然语言 → KiCad 原理图

把一句自然语言需求（如「帮我设计一块 Arduino 最小系统板」）自动转成 **BOM 元器件清单 → 引脚级网表 → KiCad 8 可打开的原理图**。

统一入口：`scripts/main.py`（M4 交付的单一 CLI）。

> **当前交付状态（2026-12-08 复核）**
>
> M1–M4 与支线 A/B/C 的计划产物均已入库：`json_to_sch.py`（A2，原理图**真生成**，不再依赖兜底图）、
> `drc_loop.py`（B2，检查 → 分类 → 修正 → 复检闭环）均已交付；设计报告初稿已生成
> （§3 Prompt 设计思路、§5.5 为什么这么连接、§6.4 反思三处留白待主线本人填写）。
> GitHub `origin/main` 已推送。**课程四项提交物中，3–5 分钟演示视频尚未开始录制。**
>
> 实测数据（本机跑，非推断）：
>
> | 验收项 | 结果 |
> |---|---|
> | 生成的原理图 ERC | **0 条违规**（退出码 0，且**未抑制任何 ERC 规则**） |
> | 网表 parity | **PASS：16 nets / 71 引脚级连接点 / 0 差异** |
> | 幂等性 | 同一输入 → **字节级完全一致** |
> | 受控缺陷注入 | **5/5 符合预期**（clean PASS；2 例 LLM 自动修好收敛；2 例正确挂起且 LLM 调用数为 0） |
> | 自动化测试 | `test_json_to_sch.py` **12/12**、`test_m4_pipeline.py` **7/7**、`test_hlint.py` **14/14**、`test_drc_loop.py` **34/34** |
>
> **支线 B 已交付**：`scripts/drc_loop.py` + `parse_erc.py` + `check_parity.py` + `drc_classify.py` +
> `drc_feedback.py` + `drc_iterlog.py`，已具备「发现问题 → 反馈 LLM → 重生成 → 再检查」的自动循环，
> 不再只有单轮 ERC + parity。证据见 `docs/B2_DRC闭环交付报告.md` 与 `docs/drc_iteration_log.md`。
>
> 本仓库当前提供 **四条诚实可跑的路径**：
>
> 1. **真端到端**（推荐）：网表 JSON → 生成原理图 → ERC 0 → parity PASS（`--from-netlist`，无需 API Key）；
> 2. **离线正对照**：ERC-clean 固定件 + 手写 RC 网表 → 验证统一入口、ERC、parity、SVG 导出全部 PASS；
> 3. **黄金图负对照**：复现 ERC 89 条与 parity DIFF，证明后段检查能抓住生成器问题（历史基线，非当前生成器性能）；
> 4. **B2 闭环自检**：`scripts/drc_loop.py` 干跑 + 5 个受控缺陷注入实验（见本文 §2.5）。
>
> `--fallback-sch` 仍可用于「只验证后段检查」，但它**不是端到端生成证据**——
> `summary.json` 会如实标记 `schematic_mode=golden-fallback`、`true_end_to_end=false`。

---

## 1. 环境要求

| 项 | 要求 | 实测 |
|---|---|---|
| 操作系统 | Windows 10/11 | — |
| Python | 3.10+ | 3.11.9（项目 venv）/ 3.13.14（干净 venv 均通过） |
| KiCad | **8.0.9**（课程要求 8） | `D:\KiCad8\bin\kicad-cli.exe` |
| Shell | Git Bash 或 PowerShell | — |
| 内存 | 2 GB+ | — |

**只有自然语言路径需要 OpenAI 兼容 API 密钥；离线路径完全不需要，也不产生任何 API 花费。**

### ⚠️ 两个必踩的坑（实测）

1. **KiCad 符号库不能混用**：生成 KiCad 8 格式原理图**必须**用 `D:\KiCad8\share\kicad\symbols`（224 个 `.kicad_sym`）。
   用 KiCad 10 的符号库，即使做了版本转换，KiCad 8 仍会加载失败。
2. **脚本只读环境变量，不解析 `.env`**（未使用 `python-dotenv`）。
   Git Bash 下 `source .env` **不会**把变量传给子进程（实测 `LLM_API_KEY` 不可见），
   必须写成 `set -a; . ./.env; set +a`（`scripts/run_netlist_batches.sh` 已采用此写法）。

### 安装

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt
```

`requirements.txt` 只含离线路径与评测脚本所需的三件套：

```txt
openai>=1.0        # 课程网关 API 调用（eval_bom.py / eval_netlist.py / probe_api.py）
jsonschema>=4.0    # schema 校验（check_netlist.py / deep_classify.py / rejudge_netlist.py）
PyYAML>=6.0        # 样例定义读取（eval_*.py / analyze_runs.py / topup_runs.py / probe_api.py）
```

> **为什么只有三个包**：整条离线链路（Tier 0 → 统一入口 → ERC → parity → SVG 导出）实测**只依赖这三个**。
> 另有 1 个包（`kicad-sch-api`）仅供 KiCad 域的辅助脚本使用，**不在 README 的 5 分钟路径上**，按需另装：
>
> ```bash
> .venv/Scripts/python -m pip install -r requirements-kicad.txt
> ```
>
> `kicad-sch-api==0.5.6`（MIT）用于 `scripts/build_pin_map.py` / `scripts/test_kicad8_pipeline.py`。
> **必须锁 0.5.6**：该版本输出 KiCad 9 格式（`version 20250114`），需经 `scripts/kicad8_compat.py`
> 转成 KiCad 8 的 `version 20231120` 并删除 `embedded_fonts` 节点才能被 KiCad 8 载入；
> 换版本会变更输出结构（风险 R9，见 `docs/A1_环境核查报告.md` §5.2）。

### 配置 KiCad 路径（若不在 `PATH`）

```bash
export KICAD_CLI="D:/KiCad8/bin/kicad-cli.exe"
```

> ⚠️ **不要把 KiCad 的 `bin` 目录加进 `PATH`。**
> KiCad 8 自带一套 Python 3.11（`D:\KiCad8\bin\python.exe` + `Lib\site-packages`），
> 一旦 `D:\KiCad8\bin` 进了 `PATH`，Python 的 `sys.path` 会优先解析到 KiCad 的
> `site-packages`，**你装的 `jsonschema` / `PyYAML` 会被「看不见」**，
> 表现为 `缺少依赖: pip install jsonschema` —— 而实际上你明明装了。
>
> **正确做法**：只用 `KICAD_CLI` 环境变量指向 `kicad-cli.exe`（脚本已内置
> `D:\KiCad8\bin\kicad-cli.exe` 与 `D:\KiCad\bin\kicad-cli.exe` 的自动探测，
> 通常连这个都不用设）。
>
> 若已经误改过 `PATH`，症状排查：
> `python -c "import sys; print(sys.path[:6])"` —— 若看到 `D:\KiCad8\bin\Lib\site-packages`，
> 就是这个原因，把 `D:\KiCad8\bin` 从 `PATH` 里去掉即可。

### 配置 API 密钥（仅自然语言路径需要）

```bash
cp .env.example .env      # Windows: copy .env.example .env
# 编辑 .env 填入 LLM_API_KEY / LLM_BASE_URL / LLM_MODEL
set -a; . ./.env; set +a  # 关键：不加 set -a 密钥传不进 Python
```

`.env` 已被 `.gitignore` 屏蔽，不会进 Git。密钥只从环境变量读取，脚本不会自己解析 `.env` 文件。

---

## 2. 5 分钟离线验收（不需要 API Key）

以下命令均在**仓库根目录**执行。前四层都不调用 LLM。

### 2.1 Tier 0 · 入口与既有校验器（< 5 秒）

```bash
.venv/Scripts/python scripts/main.py --help
.venv/Scripts/python scripts/check_netlist.py \
  --json examples/netlist_arduino_minimal.json \
  --bom examples/bom_arduino_minimal.json
.venv/Scripts/python scripts/test_hlint.py
```

预期：C-Lint 输出 `总判定: ALL PASS`；H-Lint 回归 `通过 14 / 14，失败 0`。

> `check_netlist.py` 退出码 `0` = 全绿，`1` = 有失败项，可直接用于 CI 闸门。
> 若要对**单个网表文件**跑 H-Lint，注意 `hlint.py` 只扫目录里的 `*.raw.txt`（没有单文件入口）：
>
> ```bash
> mkdir -p /tmp/hlint_demo && cp examples/netlist_arduino_minimal.json /tmp/hlint_demo/golden.raw.txt
> .venv/Scripts/python scripts/hlint.py --dir /tmp/hlint_demo --out /tmp/hlint_demo/report.csv
> ```

### 2.2 Tier 1 · M4 正对照：ERC 0 + parity PASS（< 10 秒）

```bash
# 先把固定件复制到 runs/ —— 流水线会在原理图旁自动生成配套 .kicad_pro，
# 直接指向 experiments/ 会在只读资产目录里留下未跟踪文件
mkdir -p runs/ta_clean
cp experiments/a1/pipeline_wired_k8.kicad_sch runs/ta_clean/

.venv/Scripts/python scripts/main.py \
  --from-netlist experiments/m4/fixtures/rc_netlist.json \
  --stage check \
  --sch runs/ta_clean/pipeline_wired_k8.kicad_sch \
  --out runs/ta_clean_out
```

预期关键输出：

```text
[PASS] 全流程: .../runs/ta_clean_out
ERC: 0 条；parity: PASS
```

退出码 `0`。产物包含 `erc.json`、`parity.json`、`iter_log.csv`、`sch/preview.svg` 和 `summary.json`。

> `experiments/a1/pipeline_wired_k8.kicad_sch` 是已入库的 ERC-clean 固定件。
> 流水线会自动为它生成配套 `.kicad_pro`（忽略 `lib_symbol_issues`、把 `pin_not_connected` 降级），
> 因此 **ERC 计数口径稳定为 0**；直接裸跑 `kicad-cli sch erc` 会得到 2 条
> `lib_symbol_issues` warning，属未配符号库所致，非原理图缺陷。

### 2.3 Tier 2 · M4 负对照：黄金图必须被判 DIFF（< 10 秒）

```bash
.venv/Scripts/python scripts/main.py \
  --from-netlist examples/netlist_arduino_minimal.json \
  --fallback-sch experiments/m3_artifacts/golden_v11.kicad_sch \
  --out runs/ta_golden
```

预期关键输出：

```text
[CHECK_FAILED] ERC/parity 未通过，产物与诊断已保留: .../runs/ta_golden
ERC: 89 条；parity: DIFF
```

退出码 `5`，这是**正确的拦截结果，不是程序崩溃**。
`parity.json` 应为 `lost=5`、`dangling=71`；`extra` 需分两档看：
`extra-misconnect=0`（真误连）/ `extra-geometry=1`（`U1.22` 与 `U1.8` 符号同址被 KiCad 合并所致，**不是生成器缺陷**）。

> 黄金图的 89 条 ERC 违规**全部是布线/连接层产物**（`pin_not_connected` 72 条等），
> **没有一条是网表语义错误**——这正是 B1 论证「必须加 parity 第二闸门、不能只靠 ERC」的实证。
> 详见 `docs/M4_report.md` §3；ERC≠DRC 的术语澄清见 `docs/drc_notes.md`（随支线 B 交付入库）。

### 2.4 Tier 3 · 回归测试（< 20 秒）

```bash
.venv/Scripts/python scripts/test_m4_pipeline.py
.venv/Scripts/python scripts/test_json_to_sch.py
.venv/Scripts/python scripts/test_drc_loop.py
```

预期：`Ran 7 tests ... OK`、`Ran 12 tests ... OK`、`Ran 34 tests ... OK`。

### 2.5 Tier 4 · B2 闭环自检（干跑，< 20 秒，不需要 API Key）

```bash
# 正对照：干净基线应 PASS（退出码 0，LLM 调用 0）
.venv/Scripts/python scripts/drc_loop.py \
  --netlist examples/netlist_arduino_minimal.json \
  --sch experiments/b2/probe/base.kicad_sch --dry-run

# 负对照：布线层缺陷应挂起（退出码 4，LLM 调用 0 —— 证明不把改不动的活喂给 LLM）
.venv/Scripts/python scripts/drc_loop.py \
  --netlist examples/netlist_arduino_minimal.json \
  --sch experiments/b2/injected/L1_stray/injected.kicad_sch --dry-run
```

预期：正对照 `终止原因=PASS 退出码=0`；负对照 `终止原因=SUSPEND_L1 退出码=4`，
且两者的 `LLM 调用=0`。

> 完整闭环（含真实 LLM 调用）见 `experiments/b2/README.md`：
> `python scripts/run_b2_experiments.py`（5 个验收用例，约 4 分钟）。

---

## 3. 自然语言端到端路径

```bash
set -a; . ./.env; set +a
.venv/Scripts/python scripts/main.py \
  --requirement "帮我设计一块 Arduino 最小系统板" \
  --out runs/e2e
```

流程：BOM v5 → 网表 v4 → C-Lint → H-Lint → `json_to_sch.py` → `drc_loop.py` → KiCad 8 原理图。
任一网表闸门失败时，失败项会反馈给 LLM，最多重试 3 轮；超限保留全部中间产物并非零退出。

**✅ 2026-12-03 更新**：`scripts/json_to_sch.py` 已交付（A2），原理图阶段现在**真生成**，
不再需要 `--fallback-sch`。离线验证（不需要 API Key）：

```bash
# 从现成网表生成原理图 → ERC 0 条 → parity PASS
.venv/Scripts/python scripts/main.py \
  --from-netlist examples/netlist_arduino_minimal.json \
  --bom examples/bom_arduino_minimal.json \
  --out runs/offline_e2e
# 预期：[PASS] 全流程 / ERC: 0 条；parity: PASS
```

也可以直接调生成器：

```bash
.venv/Scripts/python scripts/json_to_sch.py \
  --json examples/netlist_arduino_minimal.json \
  --out experiments/a2/out/arduino_minimal.kicad_sch --format all
```

> **API 预算提示**：v4 单次调用 prompt ≈ 87k tokens（few-shot 较大）。
> 批量前先冒烟 2 次估算；网关并发**不要超过 2**（3 并发实测 21/21 全失败）。

---

## 4. 改需求重生成（确定性、不调用 LLM）

```bash
# 前置：先造一个种子 run（离线，秒级）
.venv/Scripts/python scripts/main.py \
  --from-netlist examples/netlist_arduino_minimal.json \
  --bom examples/bom_arduino_minimal.json \
  --stage netlist --out runs/m4_seed

# 成功：C9 10uF → 100nF，双闸门仍通过
.venv/Scripts/python scripts/main.py \
  --rerun runs/m4_seed --modify "把 C9 换成 100nF" \
  --stage netlist --out runs/change_ok

# 失败：C5 22pF → 100nF，被 H-Lint H3 拦下并回滚
.venv/Scripts/python scripts/main.py \
  --rerun runs/m4_seed --modify "把 C5 换成 100nF" \
  --stage netlist --out runs/change_bad
```

预期：成功场景退出 `0`；失败场景退出 `5`，打印 `[ROLLED_BACK]`，
新目录保留 rejected 候选与诊断，**旧 run 不被修改**。

> 完整原理图重生成需要 A2；黄金图兜底**不用于**已修改网表，避免「值改了但图没变」的假成功。

---

## 5. 项目结构与职责

```text
.
├── scripts/
│   ├── main.py                 # M4 唯一 CLI 入口，只做编排
│   ├── pipeline/gates.py       # C/H 闸门适配、ERC/parity 兜底、KiCad 导出
│   ├── run_gate_matrix.py      # M4 闸门矩阵实跑复现
│   ├── test_m4_pipeline.py     # M4 离线回归测试
│   ├── check_netlist.py        # M2 冻结接口：Schema + I1–I7 + E1–E10 + N9
│   ├── hlint.py                # M3 冻结接口：H1–H10
│   ├── kicad8_compat.py        # KiCad 9 格式 → KiCad 8 格式转换
│   ├── eval_bom.py / eval_netlist.py  # M1/M2 公共 LLM 调用与提示词加载
│   └── m3_cross_analysis.py    # C-Lint × H-Lint 四象限交叉分析
├── prompts/                    # M1/M2 投产提示词（只读资产）
├── schema/                     # BOM/网表 Schema + CHANGELOG（只读资产）
├── examples/                   # 黄金 BOM 与黄金网表（只读资产）
├── references/                 # 引脚别名表、pin_map、KiCad 符号笔记
├── experiments/
│   ├── a1/                     # KiCad 格式解剖与 ERC-clean 固定件
│   ├── m3_artifacts/           # 黄金样例修正前后对照 + KiCad ERC 报告
│   ├── m3_negative_cases/      # 6 个负例（验证校验器能抓错）
│   ├── m4/fixtures/            # M4 新增 RC parity 正对照
│   └── netlist_runs/           # M2 真实 API 输出留痕
├── docs/                       # 各阶段报告与调研（见 §10 索引）
├── 交付物/                      # M1/M2/M3/B1 交付快照（见 交付物/README.md）
└── runs/<run_id>/              # 每次运行的不可覆盖产物
```

`runs/<run_id>/` 约定产物：`bom.json`、`netlist.json`、`check.json`、`hlint.csv`、
`sch/`、`erc.json`、`iter_log.csv`、`parity.json`、`summary.json`。

> `runs/` 是**运行时产物目录**，不入 Git（见 `.gitignore`）。§4 的「种子 run」因此用命令现造，而不是引用仓库内路径。

---

## 6. 系统架构与数据流

```text
自然语言需求
  │
  ├─[S1 BOM v5]──► bom.json
  │                  │
  │                  ▼
  ├─[S2 网表 v4]─► netlist.json
  │                  │
  │                  ├─[G1 C-Lint] Schema/I1–I7/E1–E10/N9 ─┐
  │                  └─[G2 H-Lint] H1–H10 ───────────────┤
  │                                                       ▼
  │                                      失败 → 结构化反馈 → LLM 重生成
  │                                                       │ 最多 3 轮
  │                                                       ▼
  ├─[S3 支线 A]──► .kicad_sch
  │                  │
  │                  ▼
  └─[S4 支线 B]──► ERC + parity + iter_log.csv
                     │
                     ├─ L1 布线/连接错误：不喂 LLM，直接挂起
                     └─ 通过 → KiCad 8 可打开的原理图
```

四道闸门职责互补：

| 闸门 | 能查什么 | 不能查什么 |
|---|---|---|
| C-Lint | Schema、BOM 一致性、电源地、去耦、复位等结构电气规则 | USB 极性、UART 同向、晶振负载电容取 100nF 等语义错误 |
| H-Lint | 人工数电知识：USB/UART/晶振/电源来源等 | 生成器是否把 JSON 忠实画进原理图 |
| ERC | 引脚未连接、电源驱动、布线层问题 | 「接对了没有」的网表语义；黄金图实测 89 条全为 L1 |
| parity | JSON 与导出网表的连通分量是否一致 | 两边都「一致地错」的语义错误 |

ERC 计数统一口径：裸跑 `112 = 89 error + 23 warning`；补 `.kicad_pro` 后 `90 = 89 error + 1 warning`；
在 `.kicad_pro` 顶层 `erc.rule_severities` 忽略 `lib_symbol_issues` 后 `89` 全 error。

---

## 7. 核心设计决策

- **目录统一 `scripts/`**：与仓库现状一致，避免 M1–M3 报告路径漂移。
- **单入口 + 阶段状态机**：`--stage bom/netlist/sch/check` 可单独定位失败阶段。
- **分级重试**：C/H 失败反馈重生成，默认 3 轮；L1 布线错误不喂 LLM。
- **改需求确定性修改**：自然语言到结构化操作由提示词负责，`--modify` 只做可测试的 JSON 变更。
- **A2/B2 未交付时显式降级**：黄金图兜底和单轮 ERC+parity 都写入 `summary.json`，不冒充端到端或自动修复闭环。
- **双闸门而非单闸门**：M3 实测 C-Lint 全绿输出仍有 24.1% 在人工标准下是错（quadrant③ 56/232；
  迭代期子集口径为 23.7% / 50/211），而 KiCad ERC 对 5 处电气错误一条都不报——
  **DRC 治「连上了没有」，H-Lint 治「接对了没有」**。

> ⏳ **待主线补充**：「为什么这么连」（12 条关键连接的 datasheet 依据）与
> 「为什么这么写 Prompt」（v1→v5 的迭代逻辑）两节见 `docs/circuit_review.md` §6 与
> `docs/M1_bom_report.md`，**由主线本人在答辩前亲自定稿**。

---

## 8. 退出码

| 退出码 | 含义 |
|---:|---|
| 0 | 当前阶段通过 |
| 1 | 网表闸门重试耗尽 |
| 2 | JSON/参数/输出目录错误 |
| 3 | 缺少 A2、KiCad 或 B2 工具/加载失败 |
| 4 | 修改指令无法解析 |
| 5 | ERC/parity 未通过，或修改被回滚 |

---

## 9. 已知限制与待完成

| # | 限制 | 影响 | 状态 |
|---|---|---|---|
| L1 | ~~端到端自动生成未通~~ | ✅ 已解决：`json_to_sch.py` 已交付，ERC 0 + parity PASS | — |
| L2 | ~~DRC 自动修复闭环未通（`drc_loop.py` 缺失）~~ | ✅ 已解决：B2 已交付闭环，5 个受控缺陷注入实验全绿（2 例 LLM 自动修好收敛，2 例正确挂起） | — |
| L3 | 任务书写「DRC」，实际 KiCad 的 `drc` 只管 PCB；本项目只产原理图 → 应走 `sch erc` | 术语已澄清 | 见 `docs/drc_notes.md`（随支线 B 入库） |
| L4 | 黄金原理图 ERC 89 条违规，72+ 条为布线层产物 | 不能宣称「ERC 全绿」 | ✅ 已分层；A2 生成的新图 ERC 0 |
| L5 | ~~交叉分析样本数随批次增长（211 → 232）~~ | ✅ 已同步：统一用 **n=232 / 漏检 24.1%（56/232）**（含 v4 重跑批次）；211 / 23.7% 仅为 M2 迭代期子集口径，历史对照用，勿混用 | 见 `docs/M3_report.md` §4 与 `docs/circuit_review.md` §0 |
| L6 | ~~仓库无 git remote~~ | ✅ 已解决：`origin` = `https://github.com/notketch/CircuitBoardAIAgent.git`，67 个 commit 已推送，助教可直接 clone；本地 bare 仓库仅作备份 | — |
| L7 | 课程模板工程代码未到手 | 未能对照模板做能力标注 | 见 `docs/A1_环境核查报告.md` §6.2 |
| L8 | A2 布局是规则网格（5 列 × 45 mm），未做按网络分组的智能布局 | 元件数上百时连线会变长 | 23 个元件够用；后续可优化 |

---

## 10. 文档索引

| 文档 | 内容 |
|---|---|
| [`docs/M4_report.md`](docs/M4_report.md) | **M4 整合报告**：接口契约、架构、闸门有效性矩阵、端到端验收记录 |
| [`docs/M1_bom_report.md`](docs/M1_bom_report.md) | M1 BOM 提示词报告（v1–v5 迭代与有效率数据） |
| [`docs/M2_netlist_report.md`](docs/M2_netlist_report.md) | M2 网表提示词报告（五层漏斗与规则级归因） |
| [`docs/M2_schema_release.md`](docs/M2_schema_release.md) | 发给支线 A/B 的 schema 发布说明 |
| [`docs/M3_report.md`](docs/M3_report.md) | M3 人工把关报告（交叉分析、v4 重跑、答辩自测题单） |
| [`docs/circuit_review.md`](docs/circuit_review.md) | **电路正确性核对结论**：黄金样例 5 处修正、五类错误剖析、12 条关键连接「为什么」 |
| `docs/drc_notes.md` | 支线 B 调研：ERC≠DRC、CLI 能力、35 类违规、parity 方案 |
| [`docs/B2_DRC闭环交付报告.md`](docs/B2_DRC闭环交付报告.md) | **B2 闭环交付报告**：分层判据、5 个缺陷注入实验、踩坑记录、与计划的偏差 |
| [`docs/drc_iteration_log.md`](docs/drc_iteration_log.md) | **闭环迭代日志**（由 CSV 渲染）：逐轮 ERC 违规 / 分层 / 动作 / token / 耗时 |
| [`docs/A1_环境核查报告.md`](docs/A1_环境核查报告.md) | KiCad 8 安装核查、格式兼容坑、坐标三陷阱 |
| [`docs/kicad_integration_notes.md`](docs/kicad_integration_notes.md) | 支线 A 技术调研：JSON → 原理图的实现路径 |
| [`experiments/README.md`](experiments/README.md) | 评测脚本用法、样例定义、故障排除 |
| [`交付物/README.md`](交付物/README.md) | M1/M2/M3/B1 交付快照总索引 |
| [`团队任务清单.md`](团队任务清单.md) | 任务分工、进度总览、公共接口 schema |

---

## 11. 学术诚信与引用

按课程宣讲 PPT 第 12 页「学术诚信与 AI 使用规范」如实申报：

- **AI 辅助范围**：本仓库的提示词、schema、校验脚本、报告与本 README，
  均为 AI 辅助生成（模型：`ByteDance-volcengine/Doubao-Seed-2.0-pro`）。
- **实验数据**：全部来自真实 API 调用，未修改；原始输出留痕在 `experiments/runs/` 与
  `experiments/netlist_runs/`（571 份）。
- **人工核对部分**：黄金样例的电气正确性由人工对照 ATmega328P / FT232RL / AMS1117
  datasheet 与 KiCad 8.0.9 官方符号库核对，修正处逐条注明依据（见 `docs/circuit_review.md`）。
- **参考他人代码**：**未复制他人仓库**。使用第三方开源库一处：
  - `kicad-sch-api` 0.5.6（MIT）—— <https://pypi.org/project/kicad-sch-api/>，
    仅用于 KiCad 符号库读取与原理图生成域（`build_pin_map.py` / `test_kicad8_pipeline.py`）。
  - KiCad 官方符号库与 `kicad-cli` 为 KiCad 项目产物（GPL）。
- **课程模板**：课程提供的模板工程代码**本轮未取得**，因此本项目未基于模板开发；
  模板能力对照见 `docs/A1_环境核查报告.md` §6.2 的待办项。
- **关键设计决策可口头解释**：「为什么这么连」「为什么这么写 Prompt」两节见
  `docs/circuit_review.md` §6 与 `docs/M1_bom_report.md`，由主线本人负责答辩。

---

## 12. 复现实验（可选，需要 API 配额）

```bash
# M1：BOM 提示词批量评测（v1–v5）
.venv/Scripts/python scripts/eval_bom.py --version 5 --reps 10 --cases C1 --tag baseline

# M2：网表提示词批量评测（v1–v4）
.venv/Scripts/python scripts/eval_netlist.py --version 4 --reps 10 --cases C1,C2 --temperature 0.2

# M3：C-Lint × H-Lint 四象限交叉分析（纯离线，读已有 raw）
.venv/Scripts/python scripts/m3_cross_analysis.py

# 版本对比表（纯离线）
.venv/Scripts/python scripts/analyze_netlist.py --markdown
```

> 交叉分析脚本会重写 `experiments/m3_cross_analysis.{csv,md}`，样本数随已入库批次增长
> （211 → 232）。**引用其中的统计数字时必须注明快照日期**。
