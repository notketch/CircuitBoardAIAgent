# 基于 Agent 的 Arduino 最小系统板设计报告（初稿）

> **文档性质**：设计报告初稿；除三处明确留白外，正文已完成。  
> **核心实验快照**：2026-11-27，C-Lint × H-Lint 交叉分析 **n=232**。  
> **后续交付快照**：A2/B2/B3 与 M4 材料更新至 2026-12-03；B2 闭环实验为 **5 个 run / 7 个检查轮次**。  
> **实验模型**：`ByteDance-volcengine/Doubao-Seed-2.0-pro`。  
> **当前状态（2026-12-08 实跑复核）**：**网表→原理图端到端已验收**（A2 生成：ERC 0、parity PASS，`schematic_mode=A2`）；**自然语言→网表→原理图全链已实跑但未通过**——BOM 1 轮通过，网表 3 轮均被 C-Lint N9（引脚号错误）拦下，未进入原理图阶段（详见 `experiments/e2e_llm/` 与 §2.6）。两者分层表述，不互相替代。

---

## 0. 摘要与一页纸结论

### 0.1 一句话结论

本项目把数电与器件知识固化为可执行规则，再让规则反向约束提示词：**机器校验回答“格式与结构对不对”，人工知识校验回答“连接与参数能不能用”，原理图生成后再用 parity 与 ERC 检查翻译保真和布线合法性**。

### 0.2 三个关键数字

| 关键数字 | 含义 | n / 版本 / 口径 / 来源 |
|---|---|---|
| **24.1%（56/232）** | C-Lint 全绿、但 H-Lint 判错的样本占比 | n=232；v1–v4 全量；H-Lint 人工知识口径；[交叉分析 CSV](../experiments/m3_cross_analysis.csv)，快照 2026-11-27 |
| **100% → 0%** | C1 样例在 C-Lint 全绿样本中的漏检率变化 | v3：10/10；v4：0/10；均为 T=0.2、C1、人工口径；[M3 报告](M3_report.md) §7、[交叉分析 CSV](../experiments/m3_cross_analysis.csv) |
| **5 处** | 旧黄金样例中发现的 datasheet 级错误/遗漏 | 1 份黄金网表；v1.0 修正前；人工核对口径；[电路核对结论](circuit_review.md) §2 |

### 0.3 系统总览

```text
自然语言需求
  ├─→ BOM 提示词 v5 ─→ BOM JSON ─┐
  └─→ 网表提示词 v4 ─→ 网表 JSON ─┤
                                  ▼
                       G1 C-Lint：Schema/I1–I7/E1–E10/N9
                                  ▼
                       G2 H-Lint：H1–H10 器件知识
                                  ▼
                       A2 json_to_sch.py → .kicad_sch
                                  ▼
                       parity：源网表 ↔ 导出网表
                                  ▼
                       ERC：原理图电气与布线检查
                                  ▼
                 B2 分层路由：L2 自动修正；L1/L3 挂起
                                  ▼
                   KiCad 8 可打开的原理图 + 校验报告
```

> 该图描述当前模块与接口的实际形态。M4 已提供集成骨架，A2/B2 已交付；**网表→原理图路径已实测跑通**（ERC 0、parity PASS），**自然语言→网表→原理图全链已于 2026-12-08 实跑但被 C-Lint N9 闸门拦下**（未生成原理图）。相关状态见 §2.6。

---

## 1. 需求分析

> 对应评分维度：需求拆解与方案合理性。主要素材：[样例集](../experiments/cases.yaml)、[M1 报告](M1_bom_report.md) §2/§5、[M3 报告](M3_report.md) §4。

### 1.1 项目目标与边界

项目输入是一句自然语言需求，输出是可供 KiCad 8 打开的原理图及可复核的 JSON 数据。目标不是让模型“列出元器件”，而是建立一条**可解析、可校验、可复现、可追责**的设计链路：

1. 自然语言转为 BOM 与网表 JSON；
2. JSON 在进入原理图生成器前通过结构与电气规则；
3. 原理图生成后检查是否忠实翻译源网表；
4. 对可自动修正的语义缺陷进行有限迭代，对生成器/布线缺陷明确挂起；
5. 保留原始输出、判定明细与失败案例，支持答辩时逐项溯源。

本项目当前只覆盖**原理图级设计**，不包含 PCB 布线、制造文件导出与实物测试。

### 1.2 四级需求拆解

| 层级 | 需求内容 | 可校验落点 | 当前证据 |
|---|---|---|---|
| **功能需求** | 生成 Arduino 最小系统板；支持换型、替换 USB 转串口芯片、增加 LED 等 | 6 个样例 C1–C6；需求句与输出假设对照 | [cases.yaml](../experiments/cases.yaml) |
| **器件需求** | MCU、晶振、电容、稳压、USB 接口、电阻及可选 LED 等类别齐全 | BOM Schema；L3 结构合格；L4 必需类别覆盖 | [validity_report.csv](../experiments/validity_report.csv) |
| **引脚级连接需求** | 电源/地、时钟、复位、USB 差分对、UART 交叉、去耦、稳压与 LED 限流正确 | C-Lint I/E/N 规则；H-Lint H1–H10 | [check_netlist.py](../scripts/check_netlist.py)、[hlint.py](../scripts/hlint.py) |
| **校验需求** | 输出可解析、连接可验证、生成保真、错误可定位、失败可复现 | 四象限分析、parity、ERC、B2 迭代日志 | [m3_cross_analysis.csv](../experiments/m3_cross_analysis.csv)、[B3 实验报告](drc_experiment.md) |

### 1.3 六个样例的设计意图

| 样例 | 需求 | 设计意图 |
|---|---|---|
| C1 | Arduino 最小系统板 | 主验收样例，覆盖完整最小系统 |
| C2 | Arduino Nano 兼容开发板 | 同族换形态，检验泛化能力 |
| C3 | ESP32-WROOM-32 最小系统板 | 模组自带晶振与 Flash，检验是否机械套用 ATmega 结构 |
| C4 | Uno 最小系统板，USB 转串口改为 CH340G | 检验替换约束与指令跟随 |
| C5 | 3.3V / 8MHz Arduino Pro Mini | 多参数约束；无板载 USB，需外接 FTDI |
| C6 | Arduino 最小系统板 + 电源指示 LED | 加法需求，检验是否破坏基础结构并补限流电阻 |

### 1.4 样例定义修正留痕

C5 最初把 `USB_CONNECTOR` 列为必需类别，但 Arduino Pro Mini **没有板载 USB 接口**，这是样例集定义错误，而非模型失败。修正后按原始输出重判：C5 从 **0/10 提升到 8/10**，v2 的 L4 从 **63.3% 提升到 76.7%**。

该修正说明：评测口径本身也是实验资产，必须接受电路知识复核。完整记录见 [M1 报告](M1_bom_report.md) §5。

---

## 2. Agent 架构

> 对应评分维度：系统架构、模块接口与工程可行性。架构素材：[M4 交接](M4_handoff.md) §2、[M4 报告](M4_report.md) §2、[B2 交付报告](B2_DRC闭环交付报告.md) §3–§5。

### 2.1 当前架构与数据流

```text
自然语言需求
  → BOM v5 → bom.json
  → 网表 v4 → netlist.json
  → G1 C-Lint（Schema / I1–I7 / E1–E10 / N9）
  → G2 H-Lint（H1–H10）
  → 失败项结构化反馈 → LLM 重生成（M4 上限 3 轮）
  → S3 json_to_sch.py → .kicad_sch
  → S4 parity_check.py：源网表与导出网表比对
  → S5 kicad-cli sch erc：原理图电气检查
  → B2 drc_loop.py：L1/L2/L3 分层与路由
      ├─ L2 电气/语义：允许 LLM 修正网表后重生成
      ├─ L1 布线：挂起，交生成器/人工
      └─ L3 意图：挂起，交生成器/人工
  → 原理图、ERC JSON、parity 报告、迭代日志
```

> **状态更新（2026-12-08）**：A2/B2 已按现有形态交付并入库，图中模块与接口均已实测存在。`--from-netlist` 路径端到端 PASS；自然语言入口已实跑但被闸门拦下，不作为已验收能力。

### 2.2 模块职责与输入输出

| 模块 | 计划中的职责（已有实现/素材） | 输入 → 输出 | 2026-12-08 复核状态 |
|---|---|---|---|
| BOM 提示词 v5 | 生成器件级设计，包含规格约束与修正版示例 | 需求 → BOM JSON | 已实跑：1 轮 Schema PASS |
| 网表提示词 v4 | 生成连接关系，约束与 H-Lint 对齐 | 需求 + BOM → 网表 JSON | 已实跑：3 轮均被 N9 拦下 |
| `check_netlist.py` | G1：Schema、不变量、C-Lint、引脚号校验 | JSON + BOM → 规则结果 | 已接入 |
| `hlint.py` | G2：器件知识、方向、参数与 datasheet 强制项 | 网表 → H1–H10 结果 | 已接入 |
| `json_to_sch.py` | A2：网表转原理图，处理布局、符号、电源与 NC | JSON + BOM → `.kicad_sch` | 已交付，M4 子进程契约一致 |
| `parity_check.py` | 比较源网表与导出网表的连通分量 | 原理图 + JSON → 差集报告 | 已交付，`extra` 分档口径已统一 |
| `drc_loop.py` | B2：ERC 解析、分层、L2 修正、终止与回滚 | 原理图 + JSON → 迭代日志 | 已交付，调用方式已对齐（`--max-rounds`） |
| `main.py` | M4：阶段状态机、LLM 编排、确定性修改与回滚 | CLI → run 目录 | **`--from-netlist` 端到端 PASS；自然语言全链已实跑但闸门未通过** |

> **状态更新（2026-12-08）**：模块级 PASS 不等于一句话端到端 PASS。已验收路径为 `--from-netlist`（网表→原理图，ERC 0 / parity PASS）；`--requirement` 全链已实跑，BOM 通过、网表闸门 3 轮未收敛。本报告与演示统一使用已验收路径。

### 2.3 公共接口：Schema 与引脚真值表

- 黄金网表使用 `schema_version=1.1`，包含 **23 个元件、16 个网络、68 个连接点**；schema v1.1 是纯放宽、向后兼容。
- BOM 与网表通过 `components` 公共段衔接；BOM 是网表的上游输入。
- 引脚采用**功能名主键**，引脚号由符号库反查并作为校验字段；同名多引脚按名称展开。
- `references/pin_map.json` 与 `references/pin_aliases.json` 提供符号库真值，避免把 LLM 生成的数字当作权威。

### 2.4 KiCad 落地路径

KiCad 8 没有原理图 Python API：`pcbnew` 只管 PCB，`kicad-cli api-server` 不存在。因此采用：

1. Python 读取 KiCad 符号库并计算引脚坐标；
2. 直写 `.kicad_sch` S-expression；
3. 用 `kicad8_compat.to_kicad8()` 处理版本号与 `embedded_fonts`；
4. 用 `kicad-cli sch erc` 与 `sch export netlist` 做后端验证。

技术依据见 [KiCad 集成笔记](kicad_integration_notes.md) §0/§4。

### 2.5 为什么需要多道闸门

| 闸门 | 能回答的问题 | 不能回答的问题 | 实证 |
|---|---|---|---|
| C-Lint | JSON 结构与预编码电气规则是否满足 | 器件规格、方向、参数是否合理 | 晶振负载电容改为 100nF 仍 ALL PASS |
| H-Lint | 连接方向、器件规格、参数与 datasheet 强制项 | 生成器是否忠实翻译 JSON | H3 能抓住 C5=100nF |
| parity | 原理图是否忠实表达源网表 | 源网表本身是否正确 | 网络不变时值错误仍可能 PASS |
| ERC | 原理图连接、驱动与布线是否合法 | 这个脚是否应该接这个网 | UART 回环 ERC=0，H-Lint 报错 |

> **状态更新（2026-12-08）**：闸门顺序与退出码已按最终实现核对（见 §4.4 与 A2/B2 交付报告）。模块实验、网表端到端与自然语言端到端属三个层级，下面分别标注。

### 2.6 当前完成度与诚实边界（2026-12-08 实跑复核）

本报告把「端到端」拆成两个**不同层级**，避免用一个词概括两种证据强度：

| 层级 | 定义 | 当前状态 | 证据 |
|---|---|---|---|
| **① 网表→原理图端到端** | 网表 JSON 经 A2 生成原理图 → ERC → parity → B2 闭环 | ✅ **已验收** | `runs/a2_full/`、`runs/a2_e2e/`：`schematic_mode=A2`、`status=PASS`、ERC 0、parity PASS；B2 5 run / 7 轮、3/5 PASS |
| **② 自然语言→网表→原理图全链** | 一句需求经 LLM 生成网表，再走完整链路 | ❌ **已实跑·闸门未通过** | `experiments/e2e_llm/`：BOM 1 轮通过，网表 3 轮均被 C-Lint N9 拦下，未进入原理图阶段；退出码 1 |

- A2 已提供 `json_to_sch.py` 与 `parity_check.py`；B2 已提供 `drc_loop.py` 及 5 个受控 run；M4 统一入口与双闸门适配均已入库。
- **层级①已通过**：`--from-netlist` 是真生成（非黄金图兜底），ERC 0 违规且 parity 16 nets / 71 引脚级连接点 / 0 差异；黄金图兜底仅用于「只验证后段检查」的负对照，其 `summary.json` 如实标记 `schematic_mode=golden-fallback`、`true_end_to_end=false`。
- **层级②已实跑但未通过**（2026-12-08，命令 `scripts/main.py --requirement "帮我设计一块 Arduino 最小系统板" --out runs/e2e`）：
  - **BOM 阶段 1 轮通过**：`parse_ok=true`、`schema_ok=true`，无 API 错误、无截断。
  - **网表阶段 3 轮全部被 C-Lint **N9**（引脚号错误）拦下**：第 1/3 轮各 3 条（`LED1.K/A`、`U2.RXD` 引脚号与符号库反查不符），第 2 轮 2 条（`U2.XTAL1/XTAL2`）；**H-Lint 三轮均全过**（`h_ok=true`、`h_failures=[]`）。
  - 4 次 LLM 调用合计 **52,002 tokens**（prompt 36,535 + completion 15,467），API 错误 0、截断 0；流水线按设计在网表闸门失败处终止，未生成原理图、未调用 `json_to_sch.py`，退出码 1。
  - 证据（`runs/e2e/` 已按仓库约定复制到可入库的 `experiments/e2e_llm/`，内容逐字节一致）：`experiments/e2e_llm/failure.json`、`netlist_attempts.json`、`bom_attempts.json`、`netlist.rejected.json` 与 4 份 `attempts/*.raw.txt`。
- **这次失败是正向证据，不是倒退**：它实证了三件事——① C-Lint N9「引脚名主键、引脚号仅校验」的规则确实拦住了 LLM 的系统性引脚号幻觉（与 M2 v3 残余 N9 27/60 同源）；② H-Lint 全过而 C-Lint 失败，说明两道闸门互补、不可互相替代；③ 失败反馈重试 3 轮仍未收敛，印证 §6.2「闸门重试上限」的必要性。此前 M4 报告写「端到端未验收」针对的正是这一层级，结论仍然成立。
- 因此本文不再使用笼统的「整链待最终验收」，而按上表分层表述：**网表端到端已验收、自然语言全链已实跑但闸门未通过**。演示与答辩须使用同一分层口径，且不得用层级①的成绩冒充层级②。

---

## 3. Prompt 设计思路

<!-- 占位：§3 Prompt 设计思路，由主线本人填写。C 支线不代写设计决策。 -->

> **⏳ 待主线填写**
>
> 本节是课程学术诚信要求中的核心设计决策，必须由主线本人结合真实迭代过程撰写，并能脱稿解释“为什么这么写 Prompt”。
>
> **素材提示（不是答案）**：
>
> - [M1 报告](M1_bom_report.md) §10：已整理“问题定义—迭代逻辑—设计哲学”三段式素材。
> - [M1 报告](M1_bom_report.md) §6：checklist、设计约束、白名单、few-shot 的边际收益实验。
> - [M2 报告](M2_netlist_report.md) §4.3：格式、电气 checklist、few-shot 三类约束的分离归因。
> - [M3 报告](M3_report.md) §6–§7：H-Lint 反向约束、修正版 few-shot 与 v4 重跑。
> - [电路核对结论](circuit_review.md) §7：提示词与校验规则的对应关系。
>
> **建议主线写清**：每次改动针对哪类失败、为何只改这一类、如何用同口径实验证明收益、few-shot 错误传播带来了什么修正。正文与口头解释均须由主线完成。

---

## 4. 实验结果

> 本章所有比例均由 CSV 重新计算。机器口径与人工口径并列出现，避免把“机器全绿”误读为“电路正确”。

### 4.1 M1：BOM 生成有效率

**表 4-1 M1 四层漏斗**

| 版本 | n | 温度 | L1 严格 JSON | L3 Schema（主指标） | L4 类别覆盖（验收） | 归因 |
|---|---:|---:|---:|---:|---:|---|
| v1 | 60 | 0.2 | 100% | 1.7%（1/60） | 1.7%（1/60） | 基线；59/60 为结构类失败 |
| v2 | 60 | 0.2 | 100% | 96.7%（58/60） | 76.7%（46/60） | 结构类约束；L3 +95.0pp |
| v3 | 60 | 0.2 | 100% | 95.0%（57/60） | 95.0%（57/60） | 内容类约束；L4 +18.3pp |
| v4 | 60 | 0.2 | 100% | 100%（60/60） | 100%（60/60） | null 补丁收尾 |
| v4 | 60 | 0.7 | 100% | 100%（60/60） | 100%（60/60） | 稳定性对照，C1/C2 各 30 次 |

> **口径**：机器判定；`scripts/eval_bom.py`；来源 [validity_report.csv](../experiments/validity_report.csv)；快照 2026-11-27。正式批次 API 失败 0、截断 0。

**表 4-2 M1 边际收益**

| 版本/改动 | n | L4 | 相对基线 |
|---|---:|---:|---:|
| v2 基线（C1+C6） | 20 | 40.0%（8/20） | — |
| v31：+设计 checklist | 12 | 100%（12/12） | +60.0pp |
| v32：+常见设计约束 | 12 | 91.7%（11/12） | −8.3pp |
| v33：+型号白名单 | 12 | 100%（12/12） | +8.3pp |

> **口径**：C1+C6，T=0.2；来源 [M1 报告](M1_bom_report.md) §6 与 [validity_report.csv](../experiments/validity_report.csv)。小样本边际仅用于归因，不外推为总体显著效应。

**读出什么**：结构类约束先解决“程序能不能消费”，内容类 checklist 再解决“必需品类齐不齐”。v4 在 T=0.7 下仍四层全绿，说明主批次的 100% 不是单次低温巧合。

**故障排除项**：M1 的 21 次三并发压测与 51 次网关故障均已补跑；正式 338 条 CSV 记录中 `api_failed=0`、`truncated=0`。失败调用没有从分母中静默消失，而是归档在 `api_incident_*.csv`。

### 4.2 M2：网表生成有效率

**表 4-3 M2 五层漏斗**

| 版本 | n | 温度 | L1 | L3 | L4 | L5（机器主指标） | 归因 |
|---|---:|---:|---:|---:|---:|---:|---|
| v1 | 61 | 0.2 | 100% | 0% | 0% | 0% | 契约字段缺失 |
| v2 | 60 | 0.2 | 100% | 100% | 0% | 8.3%（5/60） | 结构治好，电气仍弱 |
| v31 | 20 | 0.2 | 100% | 100% | 0% | 50%（10/20） | +电气 checklist |
| v3 | 60 | 0.2 | 100% | 98.3% | 46.7% | 60%（36/60） | +修正前 few-shot |
| v3 稳定性 | 10 | 0.7 | 100% | 100% | 100% | 100%（10/10） | 仅 C1 |
| v4 | 20 | 0.2 | 100% | 100% | 75% | 80%（16/20） | H-Lint 反向约束 + 修正版 few-shot |

> **口径**：机器判定；来源 [netlist_validity_report.csv](../experiments/netlist_validity_report.csv)；v1 含 1 条 smoke，正式主批次为 60。v1/v2/v31/v3 四批合计 **211** 份真实输出；加入 v4 后全集 **232** 份。

**表 4-4 同口径边际收益（C1+C6，T=0.2）**

| 版本 | n | L5 | 变化 |
|---|---:|---:|---:|
| v2 | 20 | 20% | 基线 |
| v31 | 20 | 50% | +30pp |
| v3 | 20 | 80% | +30pp |

> 来源：[M2 报告](M2_netlist_report.md) §4.3、[netlist_validity_report.csv](../experiments/netlist_validity_report.csv)。

**表 4-5 v3 主批次规则通过率（n=60，T=0.2）**

| 规则 | E1 | E2 | E3 | E4 | E5 | E6 | E7 | E8 | E9 | E10 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 通过率 | 98.3% | 98.3% | 93.3% | 98.3% | 98.3% | 98.3% | 98.3% | 98.3% | **78.3%** | **76.7%** |

> 本表由 CSV 的 `e1–e10` 列按 `version=3, tag='', temperature=0.2` 自算，**不引用 M2 原表中混入稳定性批次的 n=70 行**。v3 残余 N9 引脚号错误 27/60，是“引脚名主键、引脚号仅校验”决策的直接依据。

**读出什么**：L3 从 0% 到 100% 说明契约知识可以快速教会；L5 仍只有 8.3% 说明“会写 JSON”不等于“会接电路”。后续 checklist 与 few-shot 的收益可以分离量化。

### 4.3 C-Lint × H-Lint 交叉分析

**表 4-6 四象限（本报告核心表）**

| 象限 | C-Lint（机器） | H-Lint（人工知识） | 数量 | 占比 |
|---|---|---|---:|---:|
| ① | 报错 | 机器已抓出，人工复核 | 70 | 30.2% |
| ② | 报错 | 也错，重叠命中 | 84 | 36.2% |
| ③ | **全绿** | **判错（漏检）** | **56** | **24.1%** |
| ④ | 全绿 | 也对 | 22 | 9.5% |

> **口径**：n=232；v1–v4 全量；C-Lint 为 `check_netlist.py`，H-Lint 为 `hlint.py`；来源 [m3_cross_analysis.csv](../experiments/m3_cross_analysis.csv)；快照 2026-11-27。

**表 4-7 按版本看机器漏检率**

| 版本 | n | L5 通过数 | 其中 H-Lint 判错 | 漏检率 |
|---|---:|---:|---:|---:|
| v1 | 61 | 0 | 0 | 不适用 |
| v2 | 60 | 5 | 4 | 80.0% |
| v31 | 20 | 10 | 10 | 100.0% |
| v3 | 70 | 46 | 36 | 78.3% |
| v4 | 21 | 17 | 6 | 35.3% |

**表 4-8 按样例看机器漏检率**

| 样例 | n | L5 通过数 | 漏检数 | 漏检率 | 备注 |
|---|---:|---:|---:|---:|---|
| C1 | 62 | 45 | 34 | 75.6% | 含 v3/v4 不同输入版本 |
| C2 | 40 | 10 | 10 | 100.0% | 上游 BOM 压差问题 |
| C3 | 30 | 11 | 0 | **0%** | ESP32 模组，11 份象限④ |
| C4 | 30 | 4 | 4 | 100.0% | — |
| C5 | 30 | 2 | 2 | 100.0% | — |
| C6 | 40 | 6 | 6 | 100.0% | — |

> 表 4-7/4-8 的来源与口径同表 4-6。小分母样例的比例仅描述本批样本，不作稳定性结论。

**表 4-9 象限③ 的 H 规则归因**

| 规则 | H4 | H5 | H9 | H10 | H8 |
|---|---:|---:|---:|---:|---:|
| 命中份数 | 34 | 29 | 34 | 34 | 11 |

> 同一份可命中多条规则，故不可相加为 56。H4+H5 同命 18 份，全部位于 v3；对应旧黄金样例的两处错误被 few-shot 复制。来源：[m3_cross_analysis.csv](../experiments/m3_cross_analysis.csv)。

**表 4-10 v3 → v4 同口径对比（C1/C2 各 10 次，T=0.2）**

| 指标 | v3 | v4 | 变化 |
|---|---:|---:|---:|
| L3 Schema | 100%（20/20） | 100%（20/20） | — |
| L4 结构一致 | 70%（14/20） | 75%（15/20） | +5pp |
| L5 电气合理（机器） | 70%（14/20） | 80%（16/20） | +10pp |
| L5 通过但 H-Lint 判错 | 14/14 = 100% | 6/16 = 37.5% | −62.5pp |
| C1 漏检率 | 10/10 = 100% | **0/10 = 0%** | −100pp |
| C2 漏检率 | 4/4 = 100% | 6/6 = 100% | 未改善，根因转向上游 BOM |

> **口径**：正式批次 `tag=''`，排除 v4 smoke；来源 [netlist_validity_report.csv](../experiments/netlist_validity_report.csv) 与 [m3_cross_analysis.csv](../experiments/m3_cross_analysis.csv)。本表按 CSV 的 `hlint_ok` 重算；其与 M3 报告 §7.2.1 的 H-Lint 通过数存在差异，见附录 D 的 D3。

**读出什么**：v4 对 C1 的改进是双口径同时成立；C2 残余 6 份漏检全部为 H8，输入 BOM 使用 `AMS1117-5.0` 接 5V VBUS，压差为零。**上游 BOM 质量决定下游网表质量的上限**。

### 4.4 机器与人工的分工：ERC、parity 与 B2 闭环

**表 4-11 修正前后黄金图的 ERC 对照（裸跑口径）**

| 样例 | ERC 总数 | pin_not_connected | lib_symbol_issues | power_pin_not_driven | pin_not_driven |
|---|---:|---:|---:|---:|---:|
| 修正前（5 处错误/遗漏） | 105 | 68 | 20 | 11 | 6 |
| 修正后（v1.1） | 112 | 72 | 23 | 11 | 6 |

> **口径**：KiCad 8.0.9，无 `.kicad_pro`、无 `sym-lib-table` 的裸跑；来源 [erc_before_fix.rpt](../experiments/m3_artifacts/erc_before_fix.rpt)、[erc_v11.rpt](../experiments/m3_artifacts/erc_v11.rpt)。修正后 ERC 条数反而增加，且没有一条指向那 5 处 datasheet 级错误/遗漏。

**表 4-12 黄金图的 ERC 三种工程配置口径**

| 配置 | 总数 | 构成 | 说明 |
|---|---:|---|---|
| 裸跑 | 112 | 89 error + 23 warning | 23 条均为 `lib_symbol_issues` |
| 补 `.kicad_pro` + `sym-lib-table` | 90 | 89 error + 1 warning | 仍不归零 |
| 再 ignore `lib_symbol_issues` | 89 | 89 error | 72 条 `pin_not_connected` 为布线层产物 |

> 来源：[probe_report.json](../experiments/b1/probe_report.json)、[DRC/ERC 笔记](drc_notes.md) §4.4。不能把 112、90、89 与 A2 当前基线的 ERC=0 混成一条收敛曲线。

**表 4-13 B2 闭环实验总览（快照 2026-12-03）**

| run | 类别 | 轮次 | ERC 首→末 | L2 首→末 | parity 差集首→末 | 最终动作 | 结果 |
|---|---|---:|---:|---:|---:|---|---|
| clean | A2 黄金基线 | 1 | 0→0 | 0→0 | 0→0 | PASS | 通过 |
| L1_stray | 布线注入 | 1 | 1→1 | 0→0 | 0→0 | SUSPEND_L1 | 按设计挂起 |
| L2_power | 电源 class 注入 | 2 | 1→0 | 3→0 | 0→0 | PASS | LLM 修正 1 次 |
| L2_uart | UART 回环注入 | 2 | 0→0 | 4→0 | 0→0 | PASS | H-Lint 抓出后修正 |
| L3_break | 原理图删线注入 | 1 | 2→2 | 0→0 | 2→2 | SUSPEND_L3 | 按设计挂起 |

> **口径**：5 个受控 run、7 个检查轮次；PASS 要求 ERC=0、parity=PASS、C-Lint/H-Lint 全绿且无 L1/L3；来源 [B3 实验报告](drc_experiment.md) 表 D-1、[stats_summary.json](../experiments/b2/stats_summary.json)。

**汇总结果**：3/5 run 最终 PASS；2 个 L2 注入 run 各经 1 次 LLM 修正后通过；L2 合计 **7→0**；两个 L1/L3 反例均挂起且 LLM 调用为 0；总 token **36,540**，总耗时 **251.46 s**。这些数字证明“自动修有效”与“自动修有边界”同时成立。

### 4.5 提示词与校验器的对应关系

现有素材表明，v4 网表提示词把 H1–H10 反向写成器件规格约束，并替换为修正版 few-shot；v5 BOM 提示词把晶振频率、AVCC、AREF、3V3OUT、TEST 等规格前移到器件选型阶段。此处仅记录对应关系，**设计动机与取舍由主线在 §3 亲自阐述**。

---

## 5. 失败案例分析

> 对应评分维度：问题定位、根因分析与修正。每个案例按“现象 → 为什么错 → 怎么改 → 提示词/流程怎么改”组织。

### 5.1 案例 A：黄金样例自己错了 5 处

**现象**：人工编写的黄金 BOM/网表曾包含 5 处 datasheet 级错误/遗漏；v3 又把它整段内嵌为 few-shot。交叉分析中，v3 的 36 份漏检输出有 **18 份同时命中 H4+H5**；T=0.7 稳定性批次 **10/10** 带 H4 错误。

| # | 错误/遗漏 | 依据 | 修正 |
|---|---|---|---|
| 1 | FT232RL 配 16MHz 晶振 | FT232RL 外接晶振仅支持 12MHz | Y2 → 12MHz |
| 2 | AVCC 无电源来源 | ATmega328P datasheet；Uno R3 用磁珠隔离 | 新增 FB1，VCC→AVCC |
| 3 | AREF 未引出、无去耦 | ATmega328P 建议 100nF | 补 AREF(21) + C11 |
| 4 | 3V3OUT 未接 100nF | FT232RL datasheet 强制 | 补 3V3OUT(17) + C12 |
| 5 | TEST 未接地 | FT232RL datasheet 强制 | 补 TEST(26) 接 GND |

**为什么错**：few-shot 不只是格式示范，也是“标准答案”的权威来源；示例自身错误会被模型忠实复制。

**怎么改**：先修黄金 BOM/网表，再更新 few-shot；schema v1.1 与 BOM schema v1.0.1 均采用向后兼容放宽，并保留旧版备份与 CHANGELOG。

**提示词/流程怎么改**：新增 F8“器件规格与 datasheet 冲突”失败维度；把规格约束前移到 BOM v5；网表 v4 同步约束；修正后以 C1 的 C-Lint/H-Lint 双全绿作为回归。

**证据**：[电路核对结论](circuit_review.md) §2、[M1 报告](M1_bom_report.md) §12、[m3_cross_analysis.csv](../experiments/m3_cross_analysis.csv)。

### 5.2 案例 B：ERC 对 5 处错误一条都没报

**现象**：修正前 ERC 105 条，修正后 112 条；新增元件带来更多未连接告警，但两条报告都没有指向晶振频率、AVCC 来源、AREF、3V3OUT 去耦或 TEST 接地问题。

**为什么错**：ERC 检查连接存在性、驱动与布线合法性，不检查“这个器件在这个场景下应该怎样接”。这 5 处问题在电气网络上可能都“连上了”，只是连接意图错误。

**怎么改**：在 ERC 之前加入 C-Lint 与 H-Lint；在生成后加入 parity，区分源网表错误与生成器翻译错误。

**提示词/流程怎么改**：不允许把“ERC=0”作为设计正确性的最终判据；B2 的 PASS 判据因此扩展为 ERC + parity + C-Lint + H-Lint 全绿。

**证据**：[M3 报告](M3_report.md) §5、[erc_before_fix.rpt](../experiments/m3_artifacts/erc_before_fix.rpt)、[erc_v11.rpt](../experiments/m3_artifacts/erc_v11.rpt)。

### 5.3 案例 C：四层校验全绿，电路仍然错

**现象**：原始输出 [v3_C1_1.raw.txt](../experiments/netlist_runs/v3_C1_1.raw.txt) 的 L1/L2/L3/L5 全绿，但 H-Lint 同时报告：

```text
H4: Y2=16MHz 接在 U2(FT232RL) 上，但该芯片只支持 [8.0, 12.0] MHz
H5: 电源网 AVCC 没有电源来源（U1.AVCC 只接了去耦电容，未接电源轨）
H9: U2(FT232RL) 未声明 3V3OUT 引脚
H10: U2(FT232RL) 未声明 TEST 引脚（datasheet 要求 TEST 接 GND）
```

**为什么错**：结构化输出只证明字段与预编码规则成立，不证明器件级知识正确。C-Lint 对极性、参数取值、器件规格存在结构性盲区。

**怎么改**：保留 C-Lint 作为快速结构闸门，增加 H-Lint 作为知识闸门；失败项结构化反馈给模型，而不是仅返回“校验失败”。

**提示词/流程怎么改**：v4 用修正版示例替换旧示例，并把 H-Lint 规则反向写入约束；C1 同口径漏检率从 100% 降至 0%。

**证据**：[交叉分析 CSV](../experiments/m3_cross_analysis.csv) 中 `file=v3_C1_1.raw.txt` 行、[电路核对结论](circuit_review.md) §4.3。

### 5.4 案例 D：API 预算事故与恢复

**现象**：M2 v2 批次 60/60 返回 `400 Budget has been exceeded!`，课程网关硬预算上限为 $30；事故记录 [api_incident_netlist_v2.csv](../experiments/api_incident_netlist_v2.csv) 共 60 条。

**为什么错**：这不是提示词或电路设计失败，而是实验资源规划不足：M1 多版本批次与 M2 大体量输出累计耗尽额度。

**怎么改**：换新密钥后按 v2→v31→v3→稳定性顺序补跑；四批 211 份输出全部落盘，API 失败 0、截断 0。

**提示词/流程怎么改**：正式批次前先做 2 次冒烟并估算 token；失败调用归档、补跑同一单元格，不修改正式批次分母；并发不超过 2。

**证据**：[M2 报告](M2_netlist_report.md) §5、[实验说明](../experiments/README.md) §4b。

### 5.5 为什么这么连接

<!-- 占位：§5.5 为什么这么连接，由主线本人填写。C 支线只提供素材位置，不代写连接理由。 -->

> **⏳ 待主线填写**
>
> 本节必须由主线逐条复核后用自己的话解释，确保能够脱稿说明每条关键连接的“为什么”。
>
> **素材提示（不是答案）**：
>
> - [电路核对结论](circuit_review.md) §6：12 条关键连接、datasheet 依据与复核勾选框。
> - [M3 报告](M3_report.md) §8：5 道答辩自测题，建议每题录音自查 3 分钟。
> - [电路核对结论](circuit_review.md) §3：五类典型错误的 datasheet 依据。
>
> **复核要求**：至少覆盖 VCC/AVCC、时钟、复位、USB 差分对、UART 交叉、3V3OUT 去耦、TEST 接地、稳压压差与 LED 限流；每条须能说明“不这样接会发生什么”。

### 5.6 案例 E：双闸门与回滚的最小实证

**现象**：把黄金样例 C5 从 22pF 改为 100nF，C-Lint 仍 ALL PASS；H-Lint H3 报错。M4 的确定性修改路径随后回滚，保留被拒网表与校验报告。

**为什么错**：晶振负载电容是参数取值问题，不属于 C-Lint 的预编码结构规则；parity 也无法发现值错误，因为网络划分未变。

**怎么改**：任何修改后重跑 C-Lint、H-Lint、parity 与 ERC；H-Lint 失败即拒绝提交并回滚。

**提示词/流程怎么改**：把“改值”视为高风险语义变更，不让 LLM 无校验地直接修改网表；B2 进一步只允许 L2 进入修正，L1/L3 挂起。

**证据**：[M4 报告](M4_report.md) §3/§5、[A3 执行计划](../A3_执行计划.md) §0.1–§0.2。

---

## 6. 结论与展望

### 6.1 客观结论

1. **分层漏斗有效**：M1/M2 的数据表明，结构类约束与内容类约束可以分离归因，版本对比能够对应到具体失败类别。
2. **机器全绿不等于电路正确**：232 份样本中，C-Lint 全绿但 H-Lint 判错 56 份，占 24.1%。
3. **多道闸门互补而非重复**：C-Lint 查结构与预编码规则，H-Lint 查器件知识，parity 查翻译保真，ERC 查原理图连接与布线。
4. **上游质量决定下游上限**：C1 使用人工核对 BOM 后双口径全绿；C2 使用未人工核对的 LLM BOM，残余漏检全部可追溯到稳压器压差。
5. **自动修正必须有边界**：B2 的两个 L2 用例收敛，两个 L1/L3 用例主动挂起；这比“所有错误都交给 LLM”更可靠。
6. **网表端到端已验收**：A2 生成路径在黄金样例上达到 ERC 0 违规、parity 16 nets / 71 点 / 0 差异，且 `_full` 与 `_e2e` 两个 run 均为 PASS，`schematic_mode=A2`。
7. **自然语言全链已实跑、闸门拦截有效**：`experiments/e2e_llm/` 中 BOM 1 轮通过、网表 3 轮被 C-Lint N9 拦下，H-Lint 3 轮全过；失败模式与 M2 v3 残余 N9 同源，证明闸门拦住了真实缺陷而非误报。

### 6.2 当前局限

- **自然语言→网表→原理图全链已实跑但未通过**：3 轮网表均因 N9 引脚号错误被拦下，未生成原理图；已验收的是网表→原理图层级，不等于一句话端到端通过。
- 样本集中在 Arduino 族 6 个样例，C3 之外的分母较小，不能外推为所有电路。
- 未覆盖 PCB 层设计、制造导出与实物验证。
- B2 只验证了单缺陷修正，多缺陷并存、LLM 改坏与回滚样本仍不足。
- 同一批 5 处真值错误的 ERC+parity 与四闸门联合漏检率尚未补测，不能用 24.1% 代替。

### 6.3 后续展望

修复自然语言全链的 N9 引脚号系统性错误（如把已验证的引脚真值表作为 few-shot 或后处理自动校正），使 `--requirement` 路径通过网表闸门并进入原理图阶段；随后补测同真值多闸门对照、多缺陷并存与 LLM 改坏样本；再把受控修改、BOM 同步与回归测试扩展到更多器件族。

### 6.4 反思

<!-- 占位：§6.4 反思段，由主线本人填写。客观结论与局限已由 C 支线写完，此处不代写个人反思。 -->

> **⏳ 待主线填写**
>
> 请结合 [M3 报告](M3_report.md) §8 第 5 题“如果重做一遍会怎么改”，用自己的话总结：哪些判断做对了、哪些假设被实验推翻、下次会先做什么。可参考 §5 的失败案例，但不要把素材提示直接当作个人反思提交。

---

## 附录 A：素材索引与数字溯源

| # | 报告要用的结论 | 数据来源 | 关键数字/事实 | 章节 |
|---|---|---|---|---|
| S1 | M1 四层漏斗 | [M1](M1_bom_report.md) §5–§7、[CSV](../experiments/validity_report.csv) | L3 1.7→96.7→95.0→100%；v4@T=0.7 全 100% | §4.1 |
| S2 | M1 边际收益 | [M1](M1_bom_report.md) §6 | checklist +60pp；v32 −8.3pp；v33 +8.3pp | §4.1 |
| S3 | M1 失败分布 | [failure_analysis.csv](../experiments/failure_analysis.csv) | v1：F4×40、F3×19、OK×1 | §4.1 |
| S4 | M2 五层漏斗 | [M2](M2_netlist_report.md) §4、[CSV](../experiments/netlist_validity_report.csv) | L5 0→8.3→50→60→80% | §4.2 |
| S5 | M2 三类约束收益 | [M2](M2_netlist_report.md) §4.3 | C1+C6：20→50→80% | §4.2 |
| S6 | v3 残余 N9 | [M2](M2_netlist_report.md) §4.4、[CSV](../experiments/netlist_validity_report.csv) | N9 27/60；E9 78.3%、E10 76.7%（n=60） | §4.2 |
| S7 | 四象限 | [交叉 CSV](../experiments/m3_cross_analysis.csv)、[M3](M3_report.md) §4 | 70/84/56/22；n=232 | §4.3 |
| S8 | 版本漏检率 | 同上 | v2 4/5、v31 10/10、v3 36/46、v4 6/17 | §4.3 |
| S9 | 样例漏检率 | 同上 | C1 34/45、C2 10/10、C3 0/11 | §4.3 |
| S10 | 象限③ H 规则 | 同上 | H4/H9/H10 各 34、H5 29、H8 11 | §4.3 |
| S11 | v4 对 C1 的改进 | [M3](M3_report.md) §7、[交叉 CSV](../experiments/m3_cross_analysis.csv) | C1 漏检 100%→0%；整体 100%→37.5% | §4.3 |
| S12 | C2 根因在上游 | [M3](M3_report.md) §7.2.2 | 6/6 漏检全部 H8；AMS1117-5.0 接 5V | §4.3/§5 |
| S13 | 黄金样例 5 处修正 | [核对结论](circuit_review.md) §2、[M1](M1_bom_report.md) §12 | 12MHz、FB1、AREF/C11、3V3OUT/C12、TEST | §5.1 |
| S14 | few-shot 错误传播 | [核对结论](circuit_review.md) §0.3、[交叉 CSV](../experiments/m3_cross_analysis.csv) | H4+H5 同命 18；稳定性 10/10 带 H4 | §5.1 |
| S15 | 典型失败原文 | [v3_C1_1.raw.txt](../experiments/netlist_runs/v3_C1_1.raw.txt) | L1/L2/L3/L5 全绿；H4/H5/H9/H10 全中 | §5.3 |
| S16 | ERC 对照 | [M3](M3_report.md) §5、[RPT](../experiments/m3_artifacts/erc_before_fix.rpt) | 105 vs 112；5 处错误未报 | §4.4/§5.2 |
| S17 | C/H-Lint 盲区 | [核对结论](circuit_review.md) §1.1 | 极性/方向、参数取值、器件规格 | §2.5 |
| S18 | 机器与人工分工 | [核对结论](circuit_review.md) §4.2 | 机器抓多余/结构；人工抓错误/遗漏 | §4.4 |
| S19 | API 预算事故 | [M2](M2_netlist_report.md) §5、[事故 CSV](../experiments/api_incident_netlist_v2.csv) | 60/60 返回 400；上限 $30；补跑 0 失败 | §5.4 |
| S20 | 网关排除项 | [实验说明](../experiments/README.md) §4b | 21 次并发压测 + 51 次故障，均补跑 | §4.1 |
| S21 | H-Lint 自身 bug | [核对结论](circuit_review.md) §1.3 | H2 逻辑反、H5 短网漏判；14/14 回归 | §5 |
| S22 | 提示词与规则对应 | [核对结论](circuit_review.md) §7.1 | v4 对齐 H1–H10；v5 前移规格约束 | §4.5 |
| S23 | 示例权威性 | [M1](M1_bom_report.md) §12.3 | 示例正确性决定 few-shot 上限 | §5.1 |
| S24 | KiCad 技术路线 | [集成笔记](kicad_integration_notes.md) §0/§4 | 无原理图 Python API；直写 + 兼容转换 | §2.4 |
| S25 | ERC/DRC 术语 | [DRC 笔记](drc_notes.md) §0 | 本项目闭环是 ERC + parity，不是 PCB DRC | §2/§4.4 |
| S26 | ERC 三口径 | [probe_report.json](../experiments/b1/probe_report.json) | 裸跑 112 / 补工程 90 / 降噪 89 error | §4.4 |
| S27 | 12 条关键连接 | [核对结论](circuit_review.md) §6 | 12 条，须主线逐条复核 | §5.5 素材 |
| S28 | 答辩题单 | [M3](M3_report.md) §8 | 5 题；黄金样例自错为加分题 | 交接 |
| S29 | 历史黄金图 parity | [DRC 笔记](drc_notes.md) §6.4 | lost 5 / extra-misconnect 0 / extra-geometry 1 / dangling 71 | §2.5 |
| S30 | parity 的能力边界 | [DRC 笔记](drc_notes.md) §6.1 | 只查翻译保真，不查源语义 | §2.5 |
| S31 | C5=100nF 双闸门实证 | [A3 计划](../A3_执行计划.md) §0.1、[M4](M4_report.md) §3 | C-Lint PASS；H-Lint H3 FAIL | §2.5/§5.6 |
| S32 | B2 闭环实验 | [B3](drc_experiment.md)、[stats](../experiments/b2/stats_summary.json) | 5 run / 7 轮；L2 7→0；2 次挂起 | §4.4 |
| S33 | M4 集成状态 | [M4 报告](M4_report.md) §0/§4、`runs/a2_full/summary.json`、`runs/a2_e2e/summary.json` | 网表→原理图端到端 PASS（ERC 0 / parity PASS / `schematic_mode=A2`） | §2.6 |
| S35 | 自然语言全链实跑 | `experiments/e2e_llm/failure.json`、`netlist_attempts.json`、`bom_attempts.json` | BOM 1 轮 PASS；网表 3 轮被 C-Lint N9 拦下（H-Lint 3 轮全过）；4 次 LLM 调用 52,002 tokens；退出码 1 | §2.6 |
| S34 | 当前黄金样例规模 | [黄金网表](../examples/netlist_arduino_minimal.json) | 23 元件 / 16 网络 / 68 连接点 / v1.1 | §2.3 |

---

## 附录 B：数字核对与复现命令

### B.1 核对清单

| # | 报告数字 | 核对方式 | 期望 | 状态 |
|---|---|---|---|---|
| 1 | 四象限 70/84/56/22 | Python `csv` 按 `quadrant` 分组 | 70/84/56/22 | ✅ |
| 2 | 象限③ 56（24.1%） | 56/232 | 24.1% | ✅ |
| 3 | 版本漏检率 | 按 `version` 统计 L5 通过且 H-Lint 错 | 4/5、10/10、36/46、6/17 | ✅ |
| 4 | H 规则命中 | 象限③ 对 `h_rules` 去重后计数 | H4/H9/H10=34、H5=29、H8=11 | ✅ |
| 5 | M1 L3/L4 | 按 `version/tag/temperature` 分组 | 1.7/1.7→96.7/76.7→95/95→100/100 | ✅ |
| 6 | M2 L5 | 按 `version/tag/temperature` 分组 | 0→8.3→50→60→80% | ✅ |
| 7 | v3 稳定性 | `tag=stability` | n=10，L5=100% | ✅ |
| 8 | ERC 105/112 | 正则计数 RPT 类型行 | 105/112 | ✅ |
| 9 | 黄金样例规模 | 解析 JSON | 23 元件/16 网络/68 连接点 | ✅ |
| 10 | 失败样例规则 | 查 `file=v3_C1_1.raw.txt` | quadrant=3；H4/H5/H9/H10 | ✅ |
| 11 | M2 四批调用数 | CSV 与 raw 文件计数 | 211；全集 232 | ✅ |
| 12 | API 事故行数 | CSV 行数减表头 | 60 | ✅ |
| 13 | v3/v4 C1+C2 同口径 | 排除 smoke，按 C1/C2 分组 | 漏检 14/14→6/16；C1 10/10→0/10 | ✅ |
| 14 | B2 汇总 | `stats_summary.py --check` | 与当前 JSON 逐字一致 | ✅ |

### B.2 一键复现核心统计

在仓库根目录执行：

```bash
.venv/Scripts/python.exe - <<'PY'
import csv, collections, re, json, glob

rows = list(csv.DictReader(open('experiments/m3_cross_analysis.csv', encoding='utf-8-sig')))
print('n =', len(rows))
print('quadrants =', dict(sorted(collections.Counter(r['quadrant'] for r in rows).items())))

for key in ('version', 'case_id'):
    g = collections.defaultdict(lambda: [0, 0, 0])
    for r in rows:
        g[r[key]][0] += 1
        if r['clint_l5'] == '1':
            g[r[key]][1] += 1
            if r['hlint_ok'] == '0':
                g[r[key]][2] += 1
    print(key, {k: {'n': v[0], 'L5': v[1], 'miss': v[2]} for k, v in sorted(g.items())})

c = collections.Counter()
for r in rows:
    if r['quadrant'] == '3':
        for h in set(re.findall(r'H\d+', r['h_rules'] or '')):
            c[h] += 1
print('q3 H rules =', dict(sorted(c.items())))

m1 = list(csv.DictReader(open('experiments/validity_report.csv', encoding='utf-8-sig')))
for v in ('1', '2', '3', '4'):
    rs = [r for r in m1 if r['version'] == v and r['tag'] == 'baseline' and r['temperature'] == '0.2']
    print('M1', v, len(rs), sum(r['schema_valid'] == '1' for r in rs), sum(r['coverage_ok'] == '1' for r in rs))

m2 = list(csv.DictReader(open('experiments/netlist_validity_report.csv', encoding='utf-8-sig')))
for v, tag, temp in [('1','','0.2'), ('2','','0.2'), ('31','marginal','0.2'), ('3','','0.2'), ('3','stability','0.7'), ('4','','0.2')]:
    rs = [r for r in m2 if r['version'] == v and r['tag'] == tag and r['temperature'] == temp]
    print('M2', v, tag, temp, len(rs), sum(r['electrical_ok'] == '1' for r in rs))

for p in ('experiments/m3_artifacts/erc_before_fix.rpt', 'experiments/m3_artifacts/erc_v11.rpt'):
    text = open(p, encoding='utf-8', errors='replace').read()
    print(p, collections.Counter(re.findall(r'^\[([a-z_]+)\]', text, re.M)))

d = json.load(open('examples/netlist_arduino_minimal.json', encoding='utf-8'))
print('golden =', d['schema_version'], len(d['components']), len(d['nets']), sum(len(n['connections']) for n in d['nets']))
print('raw counts =', len(glob.glob('experiments/runs/*.raw.txt')), len(glob.glob('experiments/netlist_runs/*.raw.txt')))
PY
```

### B.3 B2 统计复现

```bash
.venv/Scripts/python.exe experiments/b2/stats_summary.py --check
```

期望输出：`OK: both outputs are byte-for-byte current`。

---

## 附录 C：学术诚信与 AI 辅助范围

1. **实验模型固定**：M1/M2/M3 的 API 实验均使用 `ByteDance-volcengine/Doubao-Seed-2.0-pro`，未在中途更换模型，保证版本间可横向比较。
2. **实验数据未修改**：报告比例由 CSV/RPT/JSON 重新计算；失败调用、smoke、稳定性批次与正式批次分别标注，未删除不利样本。
3. **AI 辅助范围**：提示词、schema、校验脚本、实验分析与报告文字由 AI 辅助完成；黄金网表、引脚真值表与关键电路判断须由主线对照 datasheet、KiCad 符号库和参考设计复核。
4. **不可外包部分**：§3「Prompt 设计思路」、§5.5「为什么这么连接」、§6.4「反思」由主线本人填写；12 条关键连接须逐条脱稿解释。
5. **当前边界**：模块级 PASS、网表→原理图端到端 PASS、受控注入闭环与自然语言全链（已实跑·闸门未通过）是不同层级，报告已在 §2.6 分别标注，不用一种证据替代另一种；A2/B2 与自然语言实跑素材均为 AI 辅助生成的工程实现，关键电路判断仍由主线复核。

---

## 附录 D：快照、口径演进与拍板记录（2026-12-08）

### D.1 211 与 232 的关系

- **211 份**：M2 提示词迭代期子集，包含 v1/v2/v31/v3，不包含 v4 重跑。
- **232 份**：加入 v4 后的全集，也是本报告交叉分析主口径，快照 2026-11-27。
- 211 份子集的漏检数为 50，比例为 **23.7%**；232 份全集为 56，比例为 **24.1%**。两者都曾是正确的阶段性口径，但**本报告正文只使用 232/24.1%**。

### D.2 D1：M2 的调用总数

执行计划曾发现 M2 报告写“四批共 151 次调用”，与算式和文件数矛盾。**当前源文件已增加勘误**：61+60+20+70=**211**。本报告使用 211；不再把该问题视为未修正项，但仍保留此记录以说明数字核对过程。

### D.3 D2：M2 规则表混用 n=70 与 n=60

M2 §4.0 的 v3 E 规则通过率对应 n=70（含稳定性 10 份），而 L5=60% 对应 n=60。按 Q2/Q3 拍板，M2 原表保持原件不改，口径差异在此记录。本报告表 4-5 使用自算的 **n=60**：E9=78.3%、E10=76.7%，不照抄 n=70 的 81%/80%。

### D.4 D3：M3 的 H-Lint 通过数与交叉 CSV 不一致

[M3 报告](M3_report.md) §7.2.1 写 v3 同口径 H-Lint 通过 6/20；但按 [m3_cross_analysis.csv](../experiments/m3_cross_analysis.csv) 的 `hlint_ok` 列，v3 的 C1/C2 正式 20 份均为 0，v4 为 10/20。漏检率 14/14→6/16 在两处材料中一致。

**本报告处理（Q6 已拍板）**：表 4-10 不引用存在争议的“6/20”，只使用可复算的 L5 通过与漏检数。经复核 CSV：`hlint_ok` 是二值严格口径（v3 的 C1/C2 正式 20 份均为 0、v4 为 10/20），与「warn 计入」无关；M3 表格的 6/20 与其同表漏检率 14/14=100% 不自洽（若 14 份中 6 份通过，漏检率应为 8/14），判定为**表格笔误**。不修改 M3 资产，以 CSV 为唯一可复算依据。

### D.5 六项口径拍板结果（2026-12-08）

> 原「待主线确认清单」六项已逐项核对原始 CSV / JSON 并拍板，结论如下。整体原则：**不修改 M2/M3 历史资产**（保留实验原始面貌），口径差异统一在本报告附录 D 记录，正文只用一个确定口径。

| # | 事项 | 拍板结论 | 依据与落地 |
|---|---|---|---|
| **Q1** | M2 调用总数 151→211 | ✅ **确认 211，无需再改** | 源文件 `M2_netlist_report.md` §4.0 已勘误为 61+60+20+70=211；本报告 D.2 沿用，不再视为未修正项 |
| **Q2** | M2 v3 E 规则表 n=70/n=60 | ✅ **统一 n=60；不改 M2 原表** | `netlist_validity_report.csv` 中 v3 `tag=''` 为 60 份、另 10 份 `stability`；表 4-5 按 n=60 自算 E9=78.3%、E10=76.7%，D.3 已记录混用来源 |
| **Q3** | 是否修改 M2/M3 资产 | ✅ **不修改，保留历史原件** | 学术诚信：实验原始输出不因口径对齐而回写；D2/D3 的差异以本报告附录说明，M2/M3 文件保持原样 |
| **Q4** | M4 最终架构与端到端状态 | ✅ **按分层口径定稿，已更新** | §2.6 改为两层：①网表→原理图端到端 **PASS**（`runs/a2_full`、`a2_e2e`：`schematic_mode=A2`、ERC 0、parity PASS）；②自然语言全链 **2026-12-08 已实跑但闸门未通过**（`experiments/e2e_llm/`：BOM 1 轮 PASS、网表 3 轮被 N9 拦下）。头部状态、§0.3 图注、§6、附录 A S33/S35 已同步 |
| **Q5** | B2/B3 实验数据整合与 PASS 判据 | ✅ **统一采用 B3 的 P-ALL 判据** | 表 4-13 已整合 5 run / 7 轮；PASS = ERC=0 ∧ parity=PASS ∧ C-Lint/H-Lint 全绿 ∧ 无 L1/L3；`SUSPEND_L1/L3` 不算 PASS（按设计挂起、LLM 调用 0）。最终演示与本报告使用同一判据 |
| **Q6** | D3 的 H-Lint 通过数 6/20 | ✅ **以 CSV `hlint_ok` 为准，判定 M3 表格笔误** | CSV 二值严格口径：v3 C1/C2 正式 20 份 hlint_ok 全为 0、v4 为 10/20；6/20 与同表漏检率 14/14=100% 不自洽（若 6 份通过则漏检应为 8/14）。表 4-10 避开争议数字，M3 资产不改 |

### D.6 历史与当前基线不能混用

2026-11-27 的黄金图曾出现 parity `lost=5 / extra-misconnect=0 / extra-geometry=1 / dangling=71`、ERC 裸跑 112 / 降噪后 89 error。A2 交付后，当前 B2 `clean` 基线已达到 **ERC=0、parity PASS**。历史数字只用于说明“为什么需要 parity 与分层”，不能写成当前生成器的性能。

---

*报告初稿完成。三处留白：§3 Prompt 设计思路、§5.5 为什么这么连接、§6.4 反思。*
