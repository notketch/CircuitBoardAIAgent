# Schema 变更日志（CHANGELOG）

> 本文件是全项目 schema 的唯一变更记录。**任何字段级变更必须在此登记**，写明：谁、何时、为什么、是否破坏兼容。
> 变更流程：发现字段不够用 → 提需求给主线 → 主线裁决 → 写本文件 → 升版本号。
> 协作者（支线 A/B）**不得自行增删字段**。

格式遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，版本号遵循语义化版本（SemVer）。
本项目内部 schema 版本与 Git tag 对应：`schema-v1.0`。

---

---

## [1.0.1] - 2026-11-25（BOM schema 补丁 · 向后兼容）

> 触发方：M3 电路正确性人工把关（步骤 2/6）。**与 netlist schema v1.1 同源的放宽，两者保持一致的位号口径。**

### 修正（Fixed）

- **BOM schema 位号正则新增 `FB` 前缀**：`^(U|C|R|L|D|Q|Y|J|F|K|SW|BT|TP|LED)[0-9]+$` → `^(U|C|R|L|D|Q|Y|J|FB|F|K|SW|BT|TP|LED)[0-9]+$`。
  - **为什么**：M3 修正黄金 BOM 时按 Arduino Uno R3 做法为 AVCC 增加磁珠 `FB1`，而 KiCad `Device:FerriteBead` 符号的默认位号就是 `FB`，原正则无法表达。与 netlist schema v1.1 的放宽项完全一致（两处正则本就同源）。
  - **兼容**：仅新增一个前缀分支，旧 BOM/网表不受影响；`components` 段字段结构零变化，未解冻。

### 同步更新

- `schema/bom_schema.md` 位号说明同步补充 `FB=磁珠`。
- 黄金 BOM `examples/bom_arduino_minimal.json` 同步修正（Y2 12MHz、FB1/C11/C12、AREF/3V3OUT/TEST 引脚），详见 M3 报告。

---

## [1.1] - 2026-11-25

> 触发方：M3 电路正确性人工把关（任务 M3 步骤 2）。
> **本次变更是「纯放宽」，向后兼容：v1.0 网表继续有效，支线 A/B 的解析逻辑无需改动。**

### 修正（Fixed）

- **电源网保留集新增 `3V3OUT`**：`{VCC, +5V, +3V3, VBUS, VBUSB, AVCC}` → 追加 `3V3OUT`。
  - **为什么**：FT232RL 的 3V3OUT（脚 17）是芯片内部 LDO 的输出，是一条合法的电源轨，
    但原保留集没有它，导致「3V3OUT 经 100nF 去耦」这种正确画法被判 I7 违规。
  - **兼容**：仅新增一个允许值，旧网表不受影响。
- **位号正则新增 `FB` 前缀**：`^(U|C|R|L|D|Q|Y|J|FB|F|K|SW|BT|TP|LED)[0-9]+$`。
  - **为什么**：KiCad `Device:FerriteBead` 符号的默认位号就是 `FB`，
    而原正则只允许 `F`（MOSFET 用），磁珠无法表达。
  - **兼容**：仅新增一个前缀分支，旧网表不受影响。

### 变更（Changed）

- **`schema_version` 由 `const: "1.0"` 改为 `enum: ["1.0", "1.1"]`**。
  - **为什么**：若直接改成 `const: "1.1"`，全部 211 份既有实验网表会同时失效。
  - **兼容**：改为枚举后，v1.0 与 v1.1 网表都能通过校验（**已实测**）。

### 不变量（Unchanged）

- 不变量 I1–I7 语义不变；`components[]` / `nets[]` / `connections[]` 字段结构不变；
  BOM `components` 段仍为 v1.0 冻结状态，未解冻。

### 对支线的影响

| 支线 | 是否需要改代码 | 说明 |
|---|---|---|
| A（`json_to_sch.py`） | **否** | 纯放宽；仅需注意磁珠 `FB1` 的 `type=INDUCTOR` + `symbol=Device:FerriteBead` 映射 |
| B（`drc_loop.py`） | **否** | 纯放宽；`--only-fail` 输出格式不变 |

---

## [1.1-实验记录] - 2026-11-24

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
