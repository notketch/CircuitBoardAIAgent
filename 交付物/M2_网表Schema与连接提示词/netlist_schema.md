# 网表 JSON Schema v1.0 · 公共接口文档

> **本 schema 是全项目公共接口。请严格按本文档解析；字段不够用请提需求给主线统一裁决，不要自行增删字段。**
>
> 机器可判版本：[`netlist_schema.json`](./netlist_schema.json)（draft 2020-12）
> 变更记录：[`CHANGELOG.md`](./CHANGELOG.md) ｜ 版本：v1.0（2026-11-23 定稿）
> 配套文档：[`references/kicad_symbols.md`](../references/kicad_symbols.md)（符号与引脚对照）、[`references/pin_aliases.json`](../references/pin_aliases.json)（引脚号反查）
> 黄金样例：[`examples/netlist_arduino_minimal.json`](../examples/netlist_arduino_minimal.json)（人工手写，已通过全部校验规则）

---

## 1. 一分钟速览

网表 JSON = **元件段（BOM 超集）+ 网络段（引脚级连接）**。连接点用**引脚名**定位，不用引脚号。

```json
{
  "schema_version": "1.0",
  "project": "arduino_minimal",
  "requirement": "帮我设计一块 Arduino 最小系统板",
  "assumptions": ["..."],
  "components": [ { "id": "U1", "type": "MCU", "value": "ATmega328P", "...": "...",
                    "symbol": "MCU_Microchip_ATmega:ATmega328P-P",
                    "pins": [ { "number": "7", "name": "VCC", "role": "power" } ] } ],
  "nets": [
    { "name": "VCC", "class": "power",
      "connections": [
        { "ref": "U1", "pin": "VCC", "pin_number": "7" },
        { "ref": "C1", "pin": "1",   "pin_number": "1" }
      ],
      "notes": "主电源轨" }
  ],
  "design_notes": ["..."]
}
```

完整可运行样例见 `examples/netlist_arduino_minimal.json`（18 元件 / 14 网 / 已冻结），
校验命令：`python scripts/check_netlist.py --json <网表> [--bom <BOM>]`。

**给支线 A（json_to_sch.py）的三条核心语义**：

1. 连接点用**引脚名**定位；引脚号由你从 KiCad 符号库反查（`references/pin_aliases.json` 已备好）。
2. **同名多引脚按名连接 = 全部连上**（如 ATmega328P 的 GND 是 8/22 两脚）。
3. `nets[].class ∈ {power, ground}` 的网络请用**电源符号**（`power:GND` 等）而非普通导线。

---

## 2. 字段字典

### 2.1 顶层字段

| 字段 | 类型 | 必填 | 约束 | 为什么这样设计 |
|---|---|---|---|---|
| `schema_version` | string | ✅ | 必须为 `"1.0"` | 变更机制的技术基础；解析器可拒绝未知版本 |
| `project` | string | ✅ | 非空 | 项目标识，如 `arduino_minimal` |
| `requirement` | string | ✅ | 非空 | 用户原始需求句原样回显，供人工核对 |
| `assumptions` | string[] | ➖ | ≤ 20 条 | LLM 的设计假设，人工核对时对照 |
| `components` | object[] | ✅ | ≥ 1，见 §2.2 | BOM 的**权威超集**：只增不改 |
| `nets` | object[] | ✅ | ≥ 1，见 §2.3 | 引脚级连接关系 |
| `design_notes` | string[] | ➖ | ≤ 20 条 | 记"新增元件"等例外（配不变量 I3） |

### 2.2 `components[]`（沿用 BOM，新增 symbol）

字段与 `bom_schema.json` v1.0 **完全相同**，另新增一个必填字段：

| 字段 | 类型 | 必填 | 约束 | 为什么这样设计 |
|---|---|---|---|---|
| `symbol` | string | ✅ | `^[^:]+:[^:]+$`，如 `Device:C` | **必须有**。支线 A 只有 footprint 画不出原理图——footprint 是 PCB 封装，原理图要的是符号。符号名必须与 `references/kicad_symbols.md` 逐字一致（`ATmega328P-P` 带 `-P`，漂移已实测踩坑） |
| `pins[].name` | string | ✅ | 非空，约定见 §3 | 引脚**功能名**，是连接点主键 |
| `pins[].number` | string\|null | ➖ | 不确定填 `null`，**禁止编造** | 引脚号权威来源是符号库（M2 决策 A：不信任 LLM 的数字，只信任它的名字） |
| `pins[].role` | string | ➖ | `power`/`ground`/`clock_in`/`clock_out`/`reset`/`io`/`usb_dp`/`usb_dm` | C-Lint 电气规则按 role 判定，有源器件建议必填 |

> 网表阶段可以相对 BOM **新增**引脚（如给 MCU 补 `PD0`/`PD1`），但**不可删除或改名** BOM 已有的引脚（不变量 I2）。


> **补充说明（schema v1.1）**：元件 `type` 枚举里没有独立的 `FERRITE` 类型，
> 因此**磁珠用 `type: "INDUCTOR"` + `symbol: "Device:FerriteBead"` 表达**。
> 位号用 `FB` 前缀（KiCad `Device:FerriteBead` 符号的默认位号）。
> 判定一个元件是不是磁珠，看 `symbol` 而不是 `type`。

### 2.3 `nets[]`

| 字段 | 类型 | 必填 | 约束 | 为什么这样设计 |
|---|---|---|---|---|
| `name` | string | ✅ | `^[A-Za-z0-9_+\-]+$`；电源/地名受保留集约束（§6） | 电源网名必须全局统一，支线 A 才能认出"这是电源轨" |
| `class` | string | ✅ | 枚举 `power`/`ground`/`signal`/`clock`/`reset`/`usb`/`bus` | 支线 A 据此决定电源符号 vs 导线；支线 B 据此给 DRC 报错分类；人工校验按类分组 |
| `connections` | object[] | ✅ | ≥ 2（单点网没有意义） | — |
| `notes` | string | ➖ | — | 网络说明，如"主电源轨" |

### 2.4 `connections[]`（连接点）

| 字段 | 类型 | 必填 | 约束 | 为什么这样设计 |
|---|---|---|---|---|
| `ref` | string | ✅ | 位号正则，必须存在于 `components[]` | 引用完整性（不变量 I4） |
| `pin` | string | ✅ | 非空，必须存在于该元件 `pins[]` | **引脚名是主键**（决策 A）。LLM 对功能名可靠、对编号不可靠；编号交给符号库反查 |
| `pin_number` | string\|null | ➖ | 仅作交叉校验 | 与 `pin_aliases.json` 冲突时记 N9 错误，**以引脚名为准** |

---

## 3. 引脚命名约定（网表提示词与人工核对共用）

**第一原则：BOM 已列出的引脚名，原样沿用（不变量 I2 优先）；BOM 未列出的新引脚，按本表命名。**

| 元件类型 | 引脚名写法 | 示例 |
|---|---|---|
| 电阻 / 电容 / 电感 | `1` / `2`（纯数字字符串） | `{"ref":"R2","pin":"1"}` |
| 二极管 / LED | `A`（阳极）/ `K`（阴极） | `{"ref":"LED1","pin":"K"}` |
| 晶振 | 沿用 BOM：黄金 BOM 里是 `XTAL1`/`XTAL2`；BOM 未列则 `1`/`2` | `{"ref":"Y1","pin":"XTAL1"}` |
| 连接器 / 按键 | `1` / `2` / … | `{"ref":"SW1","pin":"1"}` |
| MCU / IC / 稳压器 | 功能名：`VCC` `AVCC` `GND` `RESET` `XTAL1` `XTAL2` `TXD` `RXD` `USBDP` `USBDM` `VIN` `VOUT` `VCCIO` | `{"ref":"U1","pin":"XTAL1"}` |

**禁止**：`Pin1` / `PIN_1` / `A1` / `pin_1` 等自造格式（LLM 常见漂移，记 N3）。
KiCad 原始引脚名与功能名的对应（如 `USBDP`→`USBD+`）见 `references/kicad_symbols.md` §2，**网表里一律写功能名**。

---

## 4. 同名多引脚的处理

同一符号内引脚名重复时，**按名连接 = 该名的全部引脚都连上**：

| 符号 | 同名引脚 | 引脚号 |
|---|---|---|
| `MCU_Microchip_ATmega:ATmega328P-P` | `GND` | 8、22 |
| `Interface_USB:FT232RL` | `GND` | 7、18、21（另有 `AGND` 25） |
| `RF_Module:ESP32-WROOM-32` | `GND` | 1、15、38、39 |

例：网表写 `{"ref":"U1","pin":"GND"}`，画线时要把 8 和 22 **两个**脚都接到地网。
反向操作（同一个符号的两个不同名引脚要分开接）不受影响，按名各接各的。

---

## 5. 不变量 I1–I7（M2 与 M1 的兼容性保证）

由 `scripts/check_netlist.py` 机器校验（I1–I3 需同时传 `--bom`）：

| 编号 | 不变量 | 校验方式 |
|---|---|---|
| I1 | `netlist.components` 的 id 集合 ⊇ `bom.components` 的 id 集合 | 集合比较 |
| I2 | 对每个 id：`netlist.pins` ⊇ `bom.pins`；且当双方 `number` 都非 null 时必须完全相同 | 逐引脚比较 |
| I3 | `netlist` 不得引入 BOM 里没有的新元件（除非在 `design_notes` 中显式声明理由） | id 差集 + 文本检查 |
| I4 | `nets.connections` 中每个 `(ref, pin)` 必须能在 `components[].pins` 中找到 | 引用完整性 |
| I5 | 每个 `(ref, pin)` 最多出现在一个网中 | 引脚唯一性 |
| I6 | 每个元件至少出现在一个网中（无孤立元件） | 覆盖性 |
| I7 | 电源网名必须取自保留集 `{VCC, +5V, +3V3, VBUS, VBUSB, AVCC, 3V3OUT}`；地网名必须为 `GND`/`AGND` | 命名规范 |

---

## 6. 网络命名规范

- **电源网**（`class=power`）：名字必须取自保留集 `{VCC, +5V, +3V3, VBUS, VBUSB, AVCC, 3V3OUT}`。
- **地网**（`class=ground`）：名字必须为 `GND` 或 `AGND`。全板默认单点接地（一个 `GND`）；确需 `GND`+`AGND` 双地时，必须在 `design_notes` 说明。
- **信号网**（其余 class）：建议 `NET_<REF>_<PINNAME>`，如 `NET_U1_PD0`；有功能含义的也可用 `RESET`、`USBDP`、`USBDM` 等全局约定名。

---

## 7. 与 BOM schema 的关系

| 维度 | BOM schema v1.0 | 网表 schema v1.0 |
|---|---|---|
| `components[]` | 基准 | **原样复用 + 新增必填 `symbol`** |
| 引脚表 | 只列关键引脚，`number` 可空 | 可**新增**引脚（可带号），不可删改既有引脚 |
| 连接关系 | 无 | 新增 `nets[]` |
| 顶层 | `project`/`requirement`/`assumptions`/`components` | 新增 `schema_version`/`nets`/`design_notes` |

**转换规则（BOM JSON → 网表 JSON）**：保留 BOM 全部字段 → 每个元件补 `symbol` → 按需扩充 `pins` → 新增 `nets`。
**BOM JSON 仍按 `bom_schema.json` 原样解析，转换由主线/脚本完成，支线不需要改 BOM 解析器。**

---

## 8. 变更流程

```
发现字段不够用 → 提 issue 给主线 → 主线裁决 → 写 schema/CHANGELOG.md → 升版本号
```

- 任何字段级变更必须登记 CHANGELOG：谁、何时、为什么、是否破坏兼容。
- **不要自行增删字段**——你的解析器按本文档写，主线改 schema 时会通知你。
- 版本历史：v1.0（2026-11-23，初版，含与任务清单初稿的 5 处差异，见 CHANGELOG）。

---

## 9. 常见错误清单（附反例）

**反例 1：连接点用引脚号当引脚名 + 引用了不存在的引脚（违反 I4）**

```json
{ "nets": [ { "name": "VCC", "class": "power",
    "connections": [ { "ref": "U1", "pin": "7" }, { "ref": "C1", "pin": "1" } ] } ] }
```
`U1` 的 `pins[]` 里没有叫 `"7"` 的引脚——引脚名是 `VCC`。正确写法：`{"ref":"U1","pin":"VCC"}`。

**反例 2：一个引脚接进两个网（违反 I5/E9，等于短路）**

```json
{ "nets": [
  { "name": "VCC",  "class": "power",  "connections": [ {"ref":"U1","pin":"VCC"} ] },
  { "name": "AVCC", "class": "power",  "connections": [ {"ref":"U1","pin":"VCC"} ] }
] }
```
`U1.VCC` 同时出现在 `VCC` 和 `AVCC` 两个网。要接 AVCC 必须写 `{"ref":"U1","pin":"AVCC"}`。

**反例 3：电源网名自造 + 单点网（违反 I7 与 `minItems:2`）**

```json
{ "nets": [
  { "name": "5V_Power", "class": "power", "connections": [ {"ref":"J1","pin":"VBUS"} ] },
  { "name": "GND_1",    "class": "ground","connections": [ {"ref":"U1","pin":"GND"}, {"ref":"C1","pin":"2"} ] }
] }
```
电源网名必须取自保留集（`VCC`）；地网名必须为 `GND`；单点网没有意义，至少两个连接点。

---

## 10. 自检命令（协作者开发时随手用）

```bash
# 全量校验（含 I1-I7 与 E1-E10）
python scripts/check_netlist.py --json <你的网表.json> --bom <对应BOM.json>
# 只看出什么问题（可贴给 LLM 修）
python scripts/check_netlist.py --json <网表.json> --only-fail
# 黄金样例做契约测试
python scripts/check_netlist.py --json examples/netlist_arduino_minimal.json \
    --bom examples/bom_arduino_minimal.json
```
