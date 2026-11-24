# Schema 变更日志（CHANGELOG）

> 本文件是全项目 schema 的唯一变更记录。**任何字段级变更必须在此登记**，写明：谁、何时、为什么、是否破坏兼容。
> 变更流程：发现字段不够用 → 提需求给主线 → 主线裁决 → 写本文件 → 升版本号。
> 协作者（支线 A/B）**不得自行增删字段**。

格式遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，版本号遵循语义化版本（SemVer）。
本项目内部 schema 版本与 Git tag 对应：`schema-v1.0`。

---

---

## [1.1] - 2026-11-24

### 实验验证（Validated）

- **网表 schema v1.0 完成四批提示词实验验证（151 次调用，0 API 失败）**：
  v1 基线 L3=0%/L5=0% → v2 结构类约束 L3=100%/L5=8.3% → v31（+电气 checklist）L5=50%
  → v3（+黄金样例 few-shot）L5=60%（T=0.2，C1 同题 100%）；T=0.7 下 C1 十连全绿。
  详见 `docs/M2_netlist_report.md` §4。
- 验证未发现 schema 字段级缺陷，**接口无变更**：v1–v3 三版提示词共用同一 schema，
  收益全部来自提示词内容（格式约束/电气 checklist/示例），证明接口设计稳定。
- v2 系统性触发的 I7（电源网名 `5V`/`3V3` 不在保留集）经 v3 few-shot 示范后消除，
  保留集约束本身无需修改。

## [1.0] - 2026-11-23

### 冻结（Frozen）

- **`schema/bom_schema.json` 的 `components` 段自本版本起冻结为公共接口 v1.0。**
  - 冻结范围：`components[]` 的全部字段（`id`/`type`/`value`/`manufacturer`/`mpn`/`footprint`/`quantity`/`description`/`pins[]`/`notes`）及其约束。
  - 变更机制：此后任何变更需主线统一通知支线 A/B，并在此文件登记新版本号。
  - M1 已完成该段的全部实验验证（v1–v4，L4 达 100%，n=60），可以冻结。

### 新增（Added）

- **`schema/netlist_schema.json` / `schema/netlist_schema.md`（网表 schema v1.0）**，M2 产物。
  - 顶层新增：`schema_version`、`design_notes`。
  - `components[]` 新增必填字段 **`symbol`**（`库名:符号名`）。
  - 新增 **`nets[]`** 段：`name` / `class` / `connections[]` / `notes`。
  - `connections[]` 为对象 `{"ref":..., "pin":..., "pin_number":...}`（引脚名主键，见决策 A）。
- **`references/pin_aliases.json`**：网表功能引脚名 → KiCad 符号引脚号反查表（决策 A 的落地）。

### 与任务清单初稿（第 257–278 行）的 5 处差异（已向支线解释）

| # | 差异 | 理由 |
|---|---|---|
| 1 | `connections` 从 `[["U1","7"],["C1","1"]]` 改为 `[{"ref":...,"pin":...}]` 对象形式 | 自解释、可扩展（能加 `pin_number`/`role`）、消除"第二元素是引脚号还是引脚名"的歧义。支线 A 的 A2 尚未开工，现在改零成本 |
| 2 | `components[]` 新增 **`symbol`**（如 `MCU_Microchip_ATmega:ATmega328P-P`） | 支线 A 只有 footprint 画不出原理图——footprint 是 PCB 封装，原理图要的是符号 |
| 3 | `nets[]` 新增 **`class`**（枚举 `power`/`ground`/`signal`/`clock`/`reset`/`usb`/`bus`） | 支线 A 据此决定电源地用电源符号还是普通导线；支线 B 据此给 DRC 报错分类；人工校验按类分组 |
| 4 | 顶层新增 `schema_version` + `design_notes` | 版本号是变更机制的技术基础；`design_notes` 用来记"新增元件"等例外（配不变量 I3） |
| 5 | `components[].pins[].number` 沿用 BOM 可空规则；`connections[]` 新增可选 `pin_number` | 决策 A 的 A-2/A-3 折中落地 |

> ⚠️ **对支线的通知**：`symbol` 是新增必填字段，BOM JSON → 网表 JSON 的转换性质从"追加一段 nets"变为"在保留原字段的前提下补齐 symbol 与引脚表"。
> **BOM JSON 仍按 `bom_schema.json` 原样解析，转换由主线/脚本完成，支线不需要改 BOM 解析器。**

### 兼容性承诺

- 本版本对 M1 的 `bom_schema.json` **零破坏**：只新增字段，不改写、不删除任何既有字段语义。
- 不变量 I1–I7（见 `netlist_schema.md` §5）由 `scripts/check_netlist.py` 机器校验，作为每次发布的门槛。
