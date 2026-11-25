# BOM JSON Schema · 公共接口文档

> **致协作者（M2 / 支线 A / 支线 B）**：
> 本 schema 的 `components` 段为全项目公共接口。`json_to_sch.py` 请严格按此解析，字段一律以本文档为准。
> 若发现字段不够用，请提出需求交由主线统一裁决，**不要自行增删字段**。
> M2 的网表 schema 只允许在顶层**新增** `nets` 段，`components` 段原样复用、不得修改。

- 机器可校验版本：[`bom_schema.json`](./bom_schema.json)（JSON Schema draft 2020-12）
- 提示词输出契约与评测校验器共用同一份 schema 文件，不会出现"提示词说的和校验的不是一个东西"。
- 定稿时间：M1 W1 ｜ 维护人：主线

---

## 1. 顶层结构

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `project` | string | ✅ | 项目标识，短横线/下划线命名，如 `arduino_minimal` |
| `requirement` | string | ✅ | 用户原始需求句，**原样回显**，供人工核对 |
| `assumptions` | string[] | ➖ | LLM 做出的设计假设（≤20 条），M3 人工核对的抓手 |
| `components` | object[] | ✅ | 元器件清单（≥1 项），**公共接口段，M2 原样复用** |

顶层 `additionalProperties: false`——不允许出现 `nets` 之外的额外顶层字段（`nets` 由 M2 的网表 schema 引入）。

## 2. `components[]` 字段定义（公共接口，变更需主线通知）

| 字段 | 类型 | 必填 | 约束 / 说明 |
|---|---|---|---|
| `id` | string | ✅ | KiCad 风格位号，正则 `^(U\|C\|R\|L\|D\|Q\|Y\|J\|FB\|F\|K\|SW\|BT\|TP\|LED)[0-9]+$`。U=IC/MCU, C=电容, R=电阻, L=电感, D=二极管, Q=三极管, Y=晶振, J=连接器, F=保险丝, FB=磁珠, SW=开关, BT=电池, TP=测试点, LED=发光二极管 |
| `type` | string | ✅ | **受控枚举，只能取下表 18 个值之一**（见 §3） |
| `value` | string | ✅ | 型号或参数值。IC/稳压器写具体型号（`ATmega328P`）；电容写容值（`100nF`）；电阻写阻值（`10k`）；晶振写频率（`16MHz`） |
| `footprint` | string | ✅ | KiCad 官方命名风格封装，如 `DIP-28_W7.62mm` / `0805_2012Metric` / `SMD-3224` / `SOT-223` / `USB_B_Mini-B` |
| `quantity` | integer | ✅ | 用量，≥1 |
| `manufacturer` | string | ➖ | 厂商，如 `Microchip` |
| `mpn` | string \| null | ➖ | 厂商料号。**不确定填 `null`，禁止编造** |
| `description` | string | ➖ | 该元件在电路中的作用，≤30 字 |
| `pins` | object[] | ➖ | 关键引脚列表（见 §4），只列强相关引脚，不要求全引脚表 |
| `notes` | string | ➖ | 选型理由，服务于答辩"为什么这么选" |

`components[]` 层级 `additionalProperties: false`——字段名以本文档为准，自创字段名将被 schema 校验判负（F3）。

## 3. `type` 受控枚举（18 类）

`MCU` / `IC` / `REGULATOR` / `CAP` / `RES` / `INDUCTOR` / `CRYSTAL` / `DIODE` / `LED` / `USB_CONNECTOR` / `HEADER` / `SWITCH` / `FUSE` / `TRANSISTOR` / `MOSFET` / `OSCILLATOR` / `BATTERY` / `OTHER`

> 枚举越界（如 `"microcontroller"`、`"电容"`）是 M1 实验中的高频失败模式 F4，v2 提示词已把该清单原样交给 LLM。

## 4. `pins[]` 引脚条目（M1 职责边界：引脚编号不要求精度）

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `number` | string \| null | ➖ | 引脚号。**不确定必须填 `null`，禁止猜测**——M1 阶段 LLM 无 datasheet 上下文，猜错的编号会污染 M2 网表 |
| `name` | string | ✅ | 引脚名，如 `VCC` / `GND` / `XTAL1` / `RESET` |
| `role` | string | ➖ | 引脚功能，如 `power` / `ground` / `clock_in` / `clock_out` / `reset` / `io` |

**边界约定（决策 C）**：M1 只对引脚**名**负责，不对引脚**编号准确性**负责；引脚级连接关系由 M2 的 `nets` 段负责。每条引脚只列与该元件强相关的（MCU 电源/时钟/复位脚等）。

## 5. 完整示例

```json
{
  "project": "arduino_minimal",
  "requirement": "帮我设计一块 Arduino 最小系统板",
  "assumptions": ["通过 USB 5V 供电", "使用外部 16MHz 无源晶振"],
  "components": [
    {
      "id": "U1",
      "type": "MCU",
      "value": "ATmega328P",
      "manufacturer": "Microchip",
      "mpn": "ATmega328P-PU",
      "footprint": "DIP-28_W7.62mm",
      "quantity": 1,
      "description": "8 位 AVR 主控，16MHz",
      "pins": [
        {"number": null, "name": "VCC", "role": "power"},
        {"number": null, "name": "GND", "role": "ground"},
        {"number": null, "name": "RESET", "role": "reset"},
        {"number": null, "name": "XTAL1", "role": "clock_in"}
      ],
      "notes": "选 DIP 封装便于课程演示与插拔"
    },
    {
      "id": "Y1",
      "type": "CRYSTAL",
      "value": "16MHz",
      "footprint": "SMD-3224",
      "quantity": 1,
      "description": "外部时钟晶振",
      "pins": [
        {"number": null, "name": "XTAL1", "role": "clock_in"},
        {"number": null, "name": "XTAL2", "role": "clock_out"}
      ],
      "notes": "Arduino Uno 经典 16MHz 方案"
    }
  ]
}
```

可直接运行的样例文件：[`examples/bom_arduino_minimal.json`](../examples/bom_arduino_minimal.json)（支线 A 的输入契约）。

## 6. 校验方式

```python
import json, jsonschema
schema = json.load(open("schema/bom_schema.json", encoding="utf-8"))
jsonschema.Draft202012Validator(schema).validate(instance)  # 通过即 L3 合格
```

M1 评测脚本 `scripts/eval_bom.py` 已内置该校验，每次 LLM 调用的 `schema_valid` 列即校验结果。

## 7. 变更控制

| 事项 | 规则 |
|---|---|
| 字段新增/改名/删除 | 必须由主线统一裁决并通知 M2、支线 A、支线 B |
| M2 网表 schema | 顶层新增 `nets` 段；`components` 段原样复用 |
| 紧急发现字段不够用 | 提 issue 给主线，附使用场景，**不要自行在输出里加字段** |

---

**版本记录**

| 版本 | 日期 | 说明 |
|---|---|---|
| v1 | 2026-11-20 | M1 定稿，`components` 段冻结为公共接口 |
