# M1 · M2 · M3 · A2 · B1 · B2 工作产物总索引

> **快照日期**：2026-11-25（M1/M2/M3）｜ 2026-12-01 新增 B1 ｜ **2026-12-08 M3 数据同步至 n=232，补入 A2/B2 索引** ｜ **状态**：M1/M2/M3/A2/B1/B2 已完成；仓库侧 A1/A3、B3、C1–C3 与 M4 真端到端均已入库，M5 演示视频待录
> **性质**：本目录是交付快照。各文件的规范源在仓库原位目录（`prompts/`、`examples/`、`schema/`、`docs/`、`scripts/`、`experiments/`），
> 后续如有更新以原位为准；未纳入本快照的大宗数据（571 份 LLM 原始输出等）见文末「未纳入快照的内容」。
>
> ⚠️ **数字口径（2026-12-08 同步）**：本快照内的 M3 报告、`circuit_review.md`、交叉分析 CSV/MD 已与原位文件同步，
> 统一为 **n=232 / 漏检 24.1%（56/232）**（含 v4 重跑批次）。
> **211 / 23.7%（50/211）仅为 M2 提示词迭代期子集口径**，用于历史对照，勿与全集口径混用。

---

## 一、验收总览

| 里程碑 | 任务 | 状态 | 核心结果 | 报告 |
|---|---|---|---|---|
| **M1** | BOM 生成提示词 | ✅ 完成（含 v5 补丁） | 五层漏斗迭代 v1→v4：L3/L4 = **100%**（n=60，6 样例）；M3 反馈后补 v5（datasheet 器件规格约束） | `M1_BOM生成提示词/M1_bom_report.md` |
| **M2** | 网表 schema + 连接提示词 | ✅ 完成（schema v1.1 + 提示词 v4） | schema v1.0 冻结 → v1.1（纯放宽，向后兼容）；四批 **211 次**真实调用；L5 = 60%（机器口径） | `M2_网表Schema与连接提示词/M2_netlist_report.md` |
| **M3** | 电路正确性人工把关 | ✅ 主体完成（C5 答辩自测待本人） | 交叉分析 **n=232**，漏检率 **24.1%（56/232）**（C-Lint 全绿但人工判错）；黄金样例 **5 处** datasheet 级错误已修正；v4 提示词重跑：C1 漏检率 **100% → 0%** | `M3_电路正确性人工把关/M3_report.md` + `circuit_review.md` |
| **M4** | 整合流水线 | ✅ **已完成**（真端到端跑通） | `scripts/main.py` 统一入口 + A2 `json_to_sch.py` + B2 闭环；ERC 0、parity 71/71；详见 `docs/M4_report.md` | 仓库 `docs/M4_report.md` |
| **M5** | 交付整合 | 🔵 进行中（报告初稿已入库；演示视频待录） | 设计报告初稿 `docs/report_draft.md`；3–5 分钟演示视频尚未开始 | `M5_执行计划.md` |
| **A2** | JSON → KiCad 原理图生成器 | ✅ **完成**（2026-12-03） | `json_to_sch.py` + 4 个配套模块；ERC 0 违规、parity 16 nets / 71 点 / 0 差异、字节级幂等；5 个坏样例退出码契约全对 | `A2_执行计划.md` + `scripts/test_json_to_sch.py` |
| **B1** | DRC/ERC 自动化调研 | ✅ **完成**（2026-12-01） | **ERC≠DRC 已定性**（闭环走 `sch erc`，非 `pcb drc`）；ERC JSON 可机读 + 四个坑 + 退出码三态（0/3/5）；**parity 第二闸门已论证并有可复现原型**（黄金图基线：matched 11 / lost 5 / 误连 0 / 覆盖率 42.6%）；35 类违规三层归属表 | `B1_DRC-ERC自动化调研/drc_notes.md` |
| **B2** | DRC/ERC 检查闭环 | ✅ **完成**（2026-12-03） | `drc_loop.py` + 5 个配套模块；5 个受控缺陷注入实验全符合预期（2 例 LLM 自动修好收敛、2 例正确挂起且 LLM 调用 0）；回归 34/34 | `docs/B2_DRC闭环交付报告.md` + `docs/drc_iteration_log.md` |

**回归测试**：`scripts/test_hlint.py` 14/14（2026-11-25）、`scripts/test_json_to_sch.py` 12/12（A2）、`scripts/test_drc_loop.py` 34/34（B2）。
**学术诚信**：提示词/schema/脚本为 AI 辅助生成；黄金样例电气正确性对照 datasheet 与 KiCad 8.0.9 核对；实验数据全部来自真实 API 调用，未修改。

---

## 二、目录导航

### 📁 M1_BOM生成提示词/ — BOM 生成提示词与黄金 BOM

| 文件 | 说明 |
|---|---|
| `M1_BOM生成提示词/bom_prompt.md` | 合订本：v1–v5 全文 + 版本路线与选型理由 |
| `M1_BOM生成提示词/bom_prompt_v4.md` | 格式定稿：L3/L4 = 100%（n=60） |
| `M1_BOM生成提示词/bom_prompt_v5.md` | **投产版**：v4 + 器件规格约束（FT232RL/CH340G 晶振必须 12MHz、AVCC 磁珠、AREF/3V3OUT 去耦、TEST 接地） |
| `M1_BOM生成提示词/bom_arduino_minimal.json` | 黄金 BOM（23 元件，M3 修正后：Y2=12MHz、补 FB1/C11/C12） |
| `M1_BOM生成提示词/bom_schema.json` / `.md` | BOM schema v1.0.1（位号正则新增 FB） |
| `M1_BOM生成提示词/eval_bom.py` | BOM 评测脚本（L1–L4 漏斗） |
| `M1_BOM生成提示词/M1_bom_report.md` | M1 报告（§12 为 M3 补丁记录：新增 F8 失败维度） |

### 📁 M2_网表Schema与连接提示词/ — schema、连接提示词、C-Lint

| 文件 | 说明 |
|---|---|
| `M2_网表Schema与连接提示词/netlist_prompt.md` | 合订本：v1/v2/v31/v3/v4 全文 + 选型理由 |
| `M2_网表Schema与连接提示词/netlist_prompt_v4.md` | 定稿：v3 + H-Lint 反向「器件规格约束」11 条 + 修正版 few-shot |
| `M2_网表Schema与连接提示词/netlist_arduino_minimal.json` | 黄金网表 **v1.1 修正版**（23 元件 / 16 网；C-Lint + H-Lint 双全绿；KiCad 8.0.9 实测可开） |
| `M2_网表Schema与连接提示词/netlist_schema.json` / `.md` | 网表 schema v1.1（纯放宽：FB 位号 + 3V3OUT 保留集） |
| `M2_网表Schema与连接提示词/schema_CHANGELOG.md` | schema 变更日志（v1.0 / v1.0.1 / v1.1） |
| `M2_网表Schema与连接提示词/check_netlist.py` | **C-Lint**：结构 + 电气校验（I1–I7 / E1–E10 / N9） |
| `M2_网表Schema与连接提示词/eval_netlist.py` | 网表评测脚本（L1–L5 漏斗） |
| `M2_网表Schema与连接提示词/M2_netlist_report.md` | M2 报告（§9 为 M3 人工复核注记，机器/人口径并列） |
| `M2_网表Schema与连接提示词/M2_schema_release.md` | **发给支线 A/B 的发布说明**（含 v1.1 更新头） |

### 📁 M3_电路正确性人工把关/ — H-Lint、人工核对结论、v4 验证

| 文件 | 说明 |
|---|---|
| `M3_电路正确性人工把关/circuit_review.md` | **核心交付物**：方法论、黄金样例 5 处修正、五类错误剖析、三分类统计、KiCad ERC 对照、12 条关键连接的「为什么」 |
| `M3_电路正确性人工把关/M3_report.md` | M3 执行报告（验收对照、三个关键决策、交叉分析、v4 重跑、**答辩自测 5 题单**） |
| `M3_电路正确性人工把关/hlint.py` | **H-Lint**：人工知识固化的 H1–H10 规则（datasheet 依据） |
| `M3_电路正确性人工把关/test_hlint.py` | H-Lint 回归测试（14/14 通过） |
| `M3_电路正确性人工把关/m3_cross_analysis.py` | C-Lint × H-Lint 交叉分析脚本 |
| `M3_电路正确性人工把关/m3_cross_analysis.csv` / `.md` | 四象限数据（n=232）与解读 |
| `M3_电路正确性人工把关/m3_hlint_report.csv` | H-Lint 逐份判定明细 |
| `M3_电路正确性人工把关/netlist_validity_report.csv` | 全部批次（v1–v4）L1–L5 判定总表 |
| `M3_电路正确性人工把关/v4_batch.log` | v4 批次日志（C1/C2 ×10，T=0.2） |
| | `m3_negative_cases/` | | 6 个负例（验证 H-Lint 能抓住的典型错误） |
| | `m3_artifacts/` | | 黄金样例修正前后对照（JSON + KiCad ERC 报告 + 导出 SVG） |

### 📇 A2 · KiCad 原理图生成器（索引式条目，文件在仓库原位）

> 本组未复制快照；以下路径均相对仓库根目录，规范源即所列文件。

| 文件 | 说明 |
|---|---|
| `scripts/json_to_sch.py` | **主生成器**：网表 JSON → KiCad 8 `.kicad_sch`；23 元件 / 16 网，ERC 0 违规 |
| `scripts/pin_resolver.py` | 三级引脚解析（符号默认引脚 → `pin_map` → 引脚名），同名多引脚展开（U1.8/U1.22 等） |
| `scripts/symbol_lib.py` | KiCad 8 符号库展平（`D:\KiCad8\share\kicad\symbols`，224 个 `.kicad_sym`） |
| `scripts/layout.py` | 规则网格布局（5 列 × 45 mm）；未做按网络智能分组（README L8 已知限制） |
| `scripts/kicad8_compat.py` | KiCad 9 → 8 格式转换（A1 产物，A2 依赖；`kicad-sch-api` 锁 0.5.6） |
| `scripts/parity_check.py` | **parity 独立校验器**：16 nets / 71 引脚级连接点 / 0 差异 |
| `scripts/test_json_to_sch.py` | A2 回归测试 **12/12**；覆盖 5 个坏样例退出码契约（1/2/3/4/1）与失败不残留半成品 |
| `experiments/a2/badcases/` | 5 个坏样例：缺字段 / 未知符号 / 引脚冲突 / 不可解析引脚 / 单点网 |
| `experiments/a1/pipeline_wired_k8.kicad_sch` | A2 生成的 ERC-clean 固定件，B1/B2 正对照基准（在 `experiments/a1/`，非 `experiments/b1/`） |
| `runs/a2_full/` | 真端到端 run：`erc.json`（0 违规）、`parity.json`（PASS）、`exported.net`、`sch/`、日志 |
| `runs/a2_c9/` | 改需求成功样例：C9 10uF → 100nF，全流程 PASS |
| `runs/a2_c5/` | 改需求被拒样例：C5 22pF → 100nF，H-Lint H3 拦下并以 `rollback.json` 回滚 |
| `docs/kicad_integration_notes.md` / `docs/A1_环境核查报告.md` | A1 前置调研：JSON → 原理图路径、KiCad 8 无原理图 Python API、格式兼容与坐标三陷阱 |
| `A2_执行计划.md` | 计划 + 实测记录（§0/§4/§9 含布线层缺陷定位与配方） |
| `docs/A2_布线层缺陷报告.md` | **已成文**（2026-12-08 补齐）：§0 72 条分解（41+31）对 B 支线的正式答复、§1 定位路径、§2 修复五动作与 ERC 112→0、§3 黄金图处置建议、§4 B2 交棒清单；关键数字已实跑复核 |

### 📇 B2 · DRC/ERC 检查闭环（索引式条目，文件在仓库原位）

> 本组未复制快照；以下路径均相对仓库根目录，规范源即所列文件。

| 文件 | 说明 |
|---|---|
| `scripts/drc_loop.py` | **闭环主控 CLI**：ERC → 三层分类 → LLM 修正 → 复检；退出码 0/1/2/3/4/5 |
| `scripts/parse_erc.py` | ERC JSON → 结构化违规列表（继承 B1 的 `parse_json_report`） |
| `scripts/check_parity.py` | **第二闸门**：matched / lost / extra-misconnect / extra-geometry / dangling，单点网单独计数 |
| `scripts/drc_classify.py` | L1/L2/L3 三层归属：L1 布线层不喂 LLM，L3 意图层挂起 |
| `scripts/drc_feedback.py` | 把违规组装成 LLM 修正提示词（只让 L2 进入修正） |
| `scripts/drc_iterlog.py` | 迭代日志：CSV 机读 + MD 人读 |
| `scripts/inject_defect.py` / `scripts/run_b2_experiments.py` | 受控缺陷注入 + 5 用例实验执行器 |
| `scripts/probe_sch_defects.py` / `scripts/render_b2_logs.py` | 缺陷探针 / 日志渲染 |
| `scripts/test_drc_loop.py` | B2 回归测试 **34/34** |
| `prompts/drc_fix_prompt.md` | LLM 修正提示词模板本体 |
| `docs/B2_DRC闭环交付报告.md` | **交付报告**：分层判据、5 个缺陷注入实验、踩坑、与计划的偏差 |
| `docs/drc_iteration_log.md` | **重点交付物**：迭代日志正文（由 CSV 渲染） |
| `docs/drc_experiment.md` | B3 整理后的实验数据与统计口径（L1/L2/L3 分列） |
| `experiments/b2/README.md` | 实验目录说明与复现入口 |
| `experiments/b2/exp/summary.json` | 5 用例汇总（clean / L2_power / L2_uart / L1_stray / L3_break） |
| `experiments/b2/exp/<case>/iteration_log.csv` / `.md` | 每个用例逐轮日志：报错 / 动作 / 是否通过 / token / 耗时 |
| `experiments/b2/probe/` | 固定件 ERC/parity 基线：`base.kicad_sch`、`base_parity.json`、`defect_map.json`、`sch_defect_map.json`、`sym-lib-table` |
| `experiments/b2/injected/L1_stray/injected.kicad_sch` | 布线层缺陷负对照固定件（README §2.5 的负对照命令用） |
| `experiments/b2/stats_summary.py` / `.json` | B3 统计脚本与结果 |

### 📁 B1_DRC-ERC自动化调研/ — ERC/DRC 自动化调研（支线 B）

| 文件 | 说明 |
|---|---|
| `B1_DRC-ERC自动化调研/drc_notes.md` | **核心交付物**：调研小结八章 —— 结论先行（ERC≠DRC + 双闸门 + 两处自我修正）／CLI 能力清单与边界／CLI 选项矩阵／ERC JSON 结构 + 解析契约 + **四个坑** + `rule_severities` 键名／退出码三态 + 闸门控制流 + **ERC 条数统一口径（112/90/89）**／**35 类违规分类表**（默认级别 + 可否自动修 + 三层归属）／**parity 方案**（五类产出 + 黄金图基线 + 双覆盖率口径 + 负控 + 修正后验收标准）／风险 R1–R8 + 未解决项 U1–U5／给 B2 的接口建议 |
| `B1_DRC-ERC自动化调研/probe_erc.py` | ERC 行为探针（可复现）：CLI 能力 / JSON 结构 / 退出码 / 四个坑 / 降噪 / 网表导出 |
| `B1_DRC-ERC自动化调研/parity_probe.py` | **parity 原型**（可复现）：matched / lost / extra-misconnect / extra-geometry / dangling + 双覆盖率口径 |
| `B1_DRC-ERC自动化调研/probe_report.json` | ERC 探针实测原始数据 |
| `B1_DRC-ERC自动化调研/parity_report.json` | 黄金原理图 parity 基线实测数据 |
| `B1_DRC-ERC自动化调研/parity_selftest.json` | **负控自测**：探针不误报失败（100% 覆盖、0 误报） |

> **复现**：`python scripts/probe_erc.py` / `python scripts/parity_probe.py`（只读原理图，不污染仓库）。

---

## 三、四个最值得在答辩/报告里讲的数字

1. **24.1%**（n=232，含 v4 重跑批次）：真实输出中，C-Lint 全绿但人工判错 56 份——**机器校验全过 ≠ 电路正确**，这是 M3 存在的理由。历史子集口径 211 / 23.7%（50/211）仅用于迭代期对照。
2. **100% → 0%**：v4 提示词（H-Lint 反向约束 + 修正版 few-shot）把 C1 样例的漏检率降到零，双口径全绿；残余漏检全部可溯源到上游 BOM 质量。
3. **5 处**：人工核对自己写的黄金样例，发现 5 处 datasheet 级错误（FT232RL 配 16MHz 晶振等）——**few-shot 会把示例里的错误一并示范**，这是 v1–v4 从未覆盖的失败维度（F8）。
4. **89 / 0**：黄金原理图的 **89 条 ERC 违规，0 条是网表语义错**（100% 归生成器布线/缺符号/缺 no_connect）——**只跑 ERC 抓不住真正的电路错误**，这是 B1 论证「必须加 parity 第二闸门」的实证。

---

## 四、复现方式

```bash
# 环境：Python 3.10+（实测 3.11.9 / 3.13.14 均可），依赖见仓库根 requirements.txt
python -m venv .venv && .venv/Scripts/pip install -r requirements.txt
# 脚本读的是环境变量，不会自动解析 .env；Git Bash 下用：set -a; . ./.env; set +a

# 1. 校验黄金样例（C-Lint 双闸门全绿）
python scripts/check_netlist.py --json examples/netlist_arduino_minimal.json --bom examples/bom_arduino_minimal.json
# H-Lint 单文件：hlint.py 只扫目录里的 *.raw.txt，没有单文件入口 → 复制成 .raw.txt 再扫
mkdir -p /tmp/hlint_demo && cp examples/netlist_arduino_minimal.json /tmp/hlint_demo/golden.raw.txt
python scripts/hlint.py --dir /tmp/hlint_demo --out /tmp/hlint_demo/report.csv

# 2. H-Lint 回归测试（14/14）
python scripts/test_hlint.py

# 3. 重跑 v4 批次（20 次真实调用，约 30 分钟）
python scripts/eval_netlist.py --version 4 --reps 10 --cases C1,C2 --temperature 0.2

# 4. 交叉分析（样本数随已入库批次增长，引用时须注明快照日期）
python scripts/m3_cross_analysis.py

# 5. A2 真端到端（离线，不调 LLM）：ERC 0 条 + parity PASS
python scripts/main.py --from-netlist examples/netlist_arduino_minimal.json --bom examples/bom_arduino_minimal.json --out runs/offline_e2e

# 6. B2 闭环自检（干跑，不调 LLM）：正对照 PASS / 负对照 SUSPEND_L1
python scripts/drc_loop.py --netlist examples/netlist_arduino_minimal.json --sch experiments/b2/probe/base.kicad_sch --dry-run
```

> 完整的 5 分钟离线验收路径见**仓库根 `README.md`** §2；A2 生成与改需求见 §3–§4，B2 正负对照见 §2.5。

---

## 五、接下来需要做什么

> 按优先级排序。**第 1 项不可外包**，其余可并行推进。

### 1. 【本人必须做】C5 答辩自测（M3 验收的最后一项）

- 按 `M3_report.md` §8 的 5 道题，每题 3 分钟录音自测，回放检查；
- 逐条复核 `circuit_review.md` §6 的 12 条关键连接解释（datasheet 依据），**能脱稿讲清才算真正验收**；
- 讲不清的题 = 知识缺口，回去补对应 datasheet 章节。
- 提示：第 4 题「few-shot 的黄金样例你自己核对过吗」是加分题——诚实回答「核对过，而且发现它自己错了 5 处」比「完美无缺」有说服力。

### 2. 【短期】提示词迭代收尾（v5 改进项，已识别未排期）

- **netlist_prompt v4 约束 10 补「冲突申报」机制**：约束 1（晶振频率）规定了「与 BOM 冲突时在 design_notes 申报」，约束 10（稳压压差）没有——v4 批次 C2 的 6/6 漏检中，模型对上游 BOM 的 AMS1117-5.0 压差错误选择沉默，与此缺口直接相关；
- **bom_prompt v5 可补稳压器压差约束**（输入 ≥ 输出 + 压差，AMS1117 约 1.1V），治 C2 类 H8 的根因；
- （可选验证）C2 的 BOM 经人工核对修正后重跑 v4，预期漏检率归零——可作「迭代有效性」的补充证据。

### 3. 【中期】M4 整合流水线（✅ 已完成，以下为历史原始计划）

- 架构已定稿：**四道闸门** `check_netlist.py`（C-Lint）→ `hlint.py`（H-Lint）→ 生成 `.kicad_sch` → **ERC + parity**（B1 已定，见 `docs/drc_notes.md`）；
- **支线 A**：以修正版 `examples/netlist_arduino_minimal.json` 重跑 `json_to_sch.py`（schema v1.1 纯放宽，解析逻辑零改动；注意 FB1 的 `type=INDUCTOR` + `symbol=Device:FerriteBead`）。
  ⚠️ **B1 已定位根因**：生成器对 `net.class ∈ {power, ground}` 的网络**空实现**（5 条网络整网没画 = 41 个连接点）+ **闲置引脚缺 `no_connect`**（31 个位置）= 72 条 `pin_not_connected`。
  修法：**电源/地改用 `power:` 电源符号 + 局部 label**（`global_label` 已实测失效），并给未声明的闲置脚补 NC 标记；
- **支线 B**：H-Lint 失败项可作语义化修正提示喂给 LLM（比 ERC 原始报错有用）；
  **B1 已完成**：`docs/drc_notes.md` 八章成文 + `scripts/probe_erc.py` / `scripts/parity_probe.py` 可复现原型，B2 可直接继承；
  ⚠️ **B2 开工约束**：黄金样例上闭环会 0 轮结束 → 必须走三段式（ERC-clean 固定件验 PASS / 人工构造错例验修复 / A2 交付后终验）；
- **支线 C**：`circuit_review.md` §0/§3/§4.3 可直接进最终报告；§6 十二问须本人复核后使用。

### 4. 【交付前】M5 整合

- 宣讲 PPT 更新：换上 M3 新数据（24.1% 漏检率四象限 / n=232、C1 100%→0%、黄金样例自我修正 5 处）；
- 汇总各支线产出，按大作业要求整合交付。

---

## 六、未纳入快照的内容（均在仓库原位）

| 内容 | 位置 | 说明 |
|---|---|---|
| 571 份 LLM 原始输出 | `experiments/netlist_runs/`（232 份）、`experiments/runs/`（339 份） | 体量大，按批次用 `version_case_rep` 命名留痕 |
| A1 环境核查报告 | `docs/A1_环境核查报告.md` | 前置任务 |
| 项目门户页 | `website/index.html` | 课程展示用 |
| 各任务执行计划 | 仓库根目录 `M1–M5 / A1–A3 / B1–B3 / C1–C3_执行计划.md` | 过程文档 |
| KiCad 8 集成笔记 | `docs/kicad_integration_notes.md` | 支线 A 参考 |
| 其余支撑脚本 | `scripts/`（analyze_*、build_pin_map、kicad8_compat 等） | 过程工具 |

---

*本索引由 2026-11-25 整理生成，2026-12-08 补入 A2/B2 索引并同步 M3 至 n=232；git 历史以 `git log` 为准。*
