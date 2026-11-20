# BOM 生成提示词 v1（朴素基线版）

> **设计意图**：这是一版"一个正常学生会写出来的第一版"——朴素、只给大方向、不加格式硬约束、不加电路知识。
> 它故意保留了大量会失败的自由度，用来建立**可对比的基线**。v2/v3 的改动全部相对于本版增量进行。
> **不要在本版上偷偷加料**，否则版本对比失去意义。

---

## 使用方式

- 把本文件中 `{{REQUIREMENT}}` 整段替换为用户的需求句
- 通过 `{{PROMPT_VERSION}}` 标记版本号，便于评测脚本记录

---

## 提示词正文（v1）

```text
你是一名电路设计工程师，擅长元器件选型。

用户会给你一句电路设计需求。请你根据需求，输出一份元器件清单（BOM）。

## 需求
{{REQUIREMENT}}

## 你需要输出什么

输出一份 JSON，包含设计这个电路需要的全部元器件。每个元器件需要包含这些信息：

- id：元件位号，例如 U1、C1、R1、J1
- type：元件类型，例如 MCU、CAP、RES、CRYSTAL、REGULATOR、USB_CONNECTOR
- value：型号或参数，例如 ATmega328P、100nF、16MHz
- footprint：封装，例如 DIP-28_W7.62mm、0805_2012Metric
- quantity：数量
- description：这个元件在电路里干什么
- pins：关键引脚，格式为 [{"number": "引脚号", "name": "引脚名"}]，只列重要的引脚
- notes：选型理由（可选）

## 输出格式

输出 JSON，结构大致是这样：

{
  "project": "项目名",
  "requirement": "用户的原始需求",
  "assumptions": ["你做的设计假设"],
  "components": [
    {
      "id": "U1",
      "type": "MCU",
      "value": "...",
      "footprint": "...",
      "quantity": 1,
      "description": "...",
      "pins": [{"number": "...", "name": "..."}],
      "notes": "..."
    }
  ]
}

## 举例

需求："帮我设计一块 Arduino 最小系统板"

{
  "project": "arduino_minimal",
  "requirement": "帮我设计一块 Arduino 最小系统板",
  "assumptions": ["通过 USB 供电"],
  "components": [
    {
      "id": "U1",
      "type": "MCU",
      "value": "ATmega328P",
      "footprint": "DIP-28_W7.62mm",
      "quantity": 1,
      "description": "主控芯片",
      "pins": [{"number": "7", "name": "VCC"}, {"number": "8", "name": "GND"}],
      "notes": "经典的 Arduino 主控"
    },
    {
      "id": "C1",
      "type": "CAP",
      "value": "100nF",
      "footprint": "0805_2012Metric",
      "quantity": 1,
      "description": "去耦电容",
      "pins": [{"number": "1", "name": "1"}, {"number": "2", "name": "2"}]
    }
  ]
}

请开始。
```

---

## v1 已知会出问题的地方（跑完后对照确认）

| 预期失败 | 编码 | 现象 |
|---|---|---|
| 输出带 ` ```json ` 围栏 | F1 | L1 严格 JSON 率低 |
| 带"好的，以下是..."之类前言 | F2 | 同上 |
| `type` 写成"microcontroller"/"电容" | F4 | 枚举越界 |
| 引脚号瞎编 | — | M1 阶段允许（`number` 允许 null，评测不计此项） |
| 漏掉晶振/稳压/USB | F5 | L4 内容合格率低 |
| 封装与型号不匹配 | F6 | 如 ATmega328P-PU 配 QFN |

> v1 没有写的东西（故意的）：受控枚举清单、JSON 模板骨架、"只输出 JSON"的硬约束、设计 checklist、常见设计约束、完整 few-shot。

---

**版本记录**

| 版本 | 日期 | 说明 |
|---|---|---|
| v1 | ____ | 朴素基线，作为所有对比的起点 |
