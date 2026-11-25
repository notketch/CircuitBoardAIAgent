# BOM 生成提示词 · 版本合订本

> M1 交付物。五个版本的全文与选型理由，格式与结构类迭代推荐 **v4**（`prompts/bom_prompt_v4.md`，L3/L4=100% n=60）；
> **2026-11-25 增补 v5**（`prompts/bom_prompt_v5.md`）：M3 人工核对发现 datasheet 级选型错误（FT232RL 配 16MHz 晶振等），v5 补「器件规格约束」，是当前**投产版本**。
> 每版正文也可单独取自 `prompts/bom_prompt_v{N}.md`（含该版的设计意图文档）。

## 版本路线与选择理由

| 版本 | 定位 | 核心改动 | 实测结果（T=0.2, n=60） |
|---|---|---|---|
| v1 · 朴素基线 | 一个正常学生会写出来的第一版 | 只给大方向、字段自然语言描述、1 个不完整示例。故意不加任何花活，建立可对比基线。 | L1/L2 100%，L3/L4 1.7% |
| v2 · 结构类约束 | 只改输出契约 | 18 类枚举清单、位号正则、必填/可选字段清单、裸 JSON 硬约束、JSON 模板骨架。零设计知识。 | L3 96.7%（+95pp）/ L4 76.7% |
| v3 · 内容类约束 | 只加设计知识 | checklist（主力，单独 +60pp）、常见设计约束、选型白名单、完整 few-shot。 | L3/L4 95.0% |
| v4 · 定稿（v3 + null 补丁） | 一行补丁 | 除 mpn 外任何字段不允许写 null。修复 v3 剩余 3 例 F3。 | L1/L2/L3/L4 全部 100%（n=60） |
| v5 · datasheet 器件规格补丁（M3 反馈） | 只加器件规格知识 | FT232RL/CH340G 晶振必须 12MHz；AVCC 磁珠隔离 + 100nF；AREF 去耦；3V3OUT 100nF；TEST 接 GND；few-shot 换 M3 修正版黄金 BOM。 | 治 F8（v1–v4 盲区：器件规格与 datasheet 冲突），详见 M3 报告 |

**迭代逻辑**：v1 暴露失败（F4 枚举越界 40 + F3 位号非法 19，全为结构类）→ v2 只治结构（+95pp）→ v3 只治内容（checklist 单独 +60pp）→ v4 一行收尾。
**设计哲学**：约束的颗粒度 = 输出格式的严格程度；领域知识的颗粒度 = 设计检查清单的条目数。

---

## v1 · 朴素基线 全文

**选择理由**：一个正常学生会写出来的第一版：只给大方向、字段自然语言描述、1 个不完整示例。故意不加任何花活，建立可对比基线。

**实测结果**：L1/L2 100%，L3/L4 1.7%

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

## v2 · 结构类约束 全文

**选择理由**：只改输出契约：18 类枚举清单、位号正则、必填/可选字段清单、裸 JSON 硬约束、JSON 模板骨架。零设计知识。

**实测结果**：L3 96.7%（+95pp）/ L4 76.7%

```text
你是一名电路设计工程师，擅长元器件选型。

用户会给你一句电路设计需求。请你根据需求，输出一份元器件清单（BOM）。

## 需求
{{REQUIREMENT}}

## 输出契约（必须严格遵守）

1. **只输出 JSON 对象本身**：不要输出任何解释、前言、后缀、思考过程，也不要输出 Markdown 代码块标记（即三个连续反引号）。你的整个回复必须能被 json.loads 直接解析。
2. **必须是合法 JSON**：字符串用英文双引号，逗号用英文半角，不允许尾逗号，不允许注释。
3. **字段必须来自下面的清单**：不要输出清单之外的任何字段，也不要改字段名。
4. **type 只能取下面 18 个值之一**，一个字符都不能差，禁止自创类型名：
   MCU, IC, REGULATOR, CAP, RES, INDUCTOR, CRYSTAL, DIODE, LED, USB_CONNECTOR, HEADER, SWITCH, FUSE, TRANSISTOR, MOSFET, OSCILLATOR, BATTERY, OTHER
5. **id 是 KiCad 风格位号**：格式为「前缀字母 + 数字」，如 U1、C1、R1、Y1、J1。前缀与类型的对应关系：U=IC/MCU, C=电容, R=电阻, L=电感, D=二极管, Q=三极管, Y=晶振, J=连接器, F=保险丝, SW=开关, BT=电池, TP=测试点, LED=发光二极管。**每个元件一个独立位号**，禁止把多个元件写成一个位号（如禁止 "C1/C2"）。
6. 引脚编号不确定时填 null，禁止猜测。

## 字段清单

顶层必填：project（字符串）、requirement（原样回显需求句）、components（数组）
顶层可选：assumptions（字符串数组，写你的设计假设）

components 数组中每个元件：
- 必填：id, type, value, footprint, quantity
- 可选：manufacturer, mpn, description, pins, notes
- description 不超过 30 字

## 输出模板（形状必须一致，把 ... 替换为真实内容）

{
  "project": "...",
  "requirement": "...",
  "assumptions": ["..."],
  "components": [
    {
      "id": "U1",
      "type": "MCU",
      "value": "...",
      "footprint": "...",
      "quantity": 1,
      "description": "...",
      "pins": [{"number": null, "name": "..."}],
      "notes": "..."
    }
  ]
}

请直接输出 JSON。
```

---

## v3 · 内容类约束 全文

**选择理由**：只加设计知识：checklist（主力，单独 +60pp）、常见设计约束、选型白名单、完整 few-shot。

**实测结果**：L3/L4 95.0%

```text
你是一名电路设计工程师，擅长元器件选型。

用户会给你一句电路设计需求。请你根据需求，输出一份元器件清单（BOM）。

## 需求
{{REQUIREMENT}}

## 输出契约（必须严格遵守）

1. **只输出 JSON 对象本身**：不要输出任何解释、前言、后缀、思考过程，也不要输出 Markdown 代码块标记（即三个连续反引号）。你的整个回复必须能被 json.loads 直接解析。
2. **必须是合法 JSON**：字符串用英文双引号，逗号用英文半角，不允许尾逗号，不允许注释。数组字段（assumptions / pins / components）不允许写 null，没有内容就写空数组或省略该字段。
3. **字段必须来自下面的清单**：不要输出清单之外的任何字段，也不要改字段名。
4. **type 只能取下面 18 个值之一**，一个字符都不能差，禁止自创类型名：
   MCU, IC, REGULATOR, CAP, RES, INDUCTOR, CRYSTAL, DIODE, LED, USB_CONNECTOR, HEADER, SWITCH, FUSE, TRANSISTOR, MOSFET, OSCILLATOR, BATTERY, OTHER
5. **id 是 KiCad 风格位号**：格式为「前缀字母 + 数字」，如 U1、C1、R1、Y1、J1。前缀与类型的对应关系：U=IC/MCU, C=电容, R=电阻, L=电感, D=二极管, Q=三极管, Y=晶振, J=连接器, F=保险丝, SW=开关, BT=电池, TP=测试点, LED=发光二极管。**每个元件一个独立位号**，禁止把多个元件写成一个位号（如禁止 "C1/C2"）。
6. 引脚编号不确定时填 null，禁止猜测。

## 字段清单

顶层必填：project（字符串）、requirement（原样回显需求句）、components（数组）
顶层可选：assumptions（字符串数组，写你的设计假设）

components 数组中每个元件：
- 必填：id, type, value, footprint, quantity
- 可选：manufacturer, mpn, description, pins, notes
- description 不超过 30 字

## 设计 checklist（必须全部满足）

一块最小系统板**必须**包含以下基础项，即使需求句没有逐项提到：

1. 主控芯片（MCU）
2. 时钟电路：晶振（CRYSTAL）+ 两个负载电容
3. 去耦电容：每个电源脚附近一个 100nF
4. 稳压电路（REGULATOR）：输入输出各配滤波电容
5. 复位电路：RESET 上拉电阻（10k）+ 复位按键
6. USB 接口与 USB 转串口电路（USB_CONNECTOR + IC）
7. 电源指示 LED + 限流电阻

**例外**：如果需求指定的板型本身天然不含某项（例如 Pro Mini 没有板载 USB 接口，用外部 FTDI 下载），可以省略该项，但必须在 assumptions 里说明。

## 常见设计约束（参数必须合理）

- 去耦电容：100nF，靠近芯片电源引脚放置
- 晶振负载电容：18–22pF，分别接在晶振两端与地之间
- 线性稳压器（如 AMS1117）：输入端 10µF、输出端 10µF
- LED 限流电阻：1kΩ 左右（5V 下约 4mA）
- RESET 上拉电阻：10kΩ
- **封装必须与所选型号的实际封装一致**：例如 ATmega328P-PU 是 DIP-28，AMS1117-3.3 是 SOT-223，0805 电容写 0805_2012Metric
- 晶振频率必须与需求一致（如需求写 8MHz 就不能写 16MHz）

## 选型白名单（优先使用这些 Arduino 生态实际在用的型号）

- 主控：ATmega328P-PU（DIP-28）／ATmega328P-AU（TQFP-32）／ESP32-WROOM-32 模组
- USB 转串口：FT232RL、CH340G
- 晶振：16MHz（配 22pF 负载电容）／8MHz
- 稳压：AMS1117-3.3（SOT-223）／NCP1117-5.0
- 阻容：100nF/0805、10µF/0805、22pF/0805、10k/0805、1k/0805

**禁止编造厂商料号**：mpn 不确定就填 null，但 value 必须写清关键参数（如 "100nF"、"16MHz"、"ATmega328P"）。

## 完整示例

需求："帮我设计一块 Arduino 最小系统板"

{"project": "arduino_minimal", "requirement": "帮我设计一块 Arduino 最小系统板", "assumptions": ["通过 USB 5V 供电", "使用外部 16MHz 无源晶振", "USB 转串口使用 FT232RL"], "components": [{"id": "U1", "type": "MCU", "value": "ATmega328P", "manufacturer": "Microchip", "mpn": "ATmega328P-PU", "footprint": "DIP-28_W7.62mm", "quantity": 1, "description": "8 位 AVR 主控", "pins": [{"number": null, "name": "VCC", "role": "power"}, {"number": null, "name": "GND", "role": "ground"}, {"number": null, "name": "RESET", "role": "reset"}, {"number": null, "name": "XTAL1", "role": "clock_in"}, {"number": null, "name": "XTAL2", "role": "clock_out"}], "notes": "DIP 封装便于课程演示"}, {"id": "U2", "type": "IC", "value": "FT232RL", "mpn": "FT232RL", "footprint": "SSOP-28_5.3x9.2mm", "quantity": 1, "description": "USB 转串口芯片", "pins": [{"number": null, "name": "TXD", "role": "io"}, {"number": null, "name": "RXD", "role": "io"}, {"number": null, "name": "USBDP", "role": "usb_dp"}, {"number": null, "name": "USBDM", "role": "usb_dm"}], "notes": "Arduino Uno 原装方案"}, {"id": "U3", "type": "REGULATOR", "value": "AMS1117-3.3", "mpn": "AMS1117-3.3", "footprint": "SOT-223", "quantity": 1, "description": "3.3V 线性稳压器", "pins": [{"number": null, "name": "VIN", "role": "power"}, {"number": null, "name": "GND", "role": "ground"}, {"number": null, "name": "VOUT", "role": "power"}], "notes": "输入输出各配 10µF"}, {"id": "Y1", "type": "CRYSTAL", "value": "16MHz", "footprint": "SMD-3224", "quantity": 1, "description": "MCU 外部时钟晶振", "pins": [{"number": null, "name": "XTAL1", "role": "clock_in"}, {"number": null, "name": "XTAL2", "role": "clock_out"}], "notes": "配 22pF 负载电容"}, {"id": "C1", "type": "CAP", "value": "100nF", "footprint": "0805_2012Metric", "quantity": 1, "description": "MCU VCC 去耦电容", "notes": "靠近 U1 电源脚"}, {"id": "C2", "type": "CAP", "value": "100nF", "footprint": "0805_2012Metric", "quantity": 1, "description": "FT232RL 去耦电容", "notes": "靠近 U2 电源脚"}, {"id": "C3", "type": "CAP", "value": "22pF", "footprint": "0805_2012Metric", "quantity": 1, "description": "Y1 负载电容", "notes": "接 XTAL1 与 GND"}, {"id": "C4", "type": "CAP", "value": "22pF", "footprint": "0805_2012Metric", "quantity": 1, "description": "Y1 负载电容", "notes": "接 XTAL2 与 GND"}, {"id": "C5", "type": "CAP", "value": "10µF", "footprint": "0805_2012Metric", "quantity": 1, "description": "稳压器输入电容", "notes": "AMS1117 输入端"}, {"id": "C6", "type": "CAP", "value": "10µF", "footprint": "0805_2012Metric", "quantity": 1, "description": "稳压器输出电容", "notes": "AMS1117 输出端"}, {"id": "R1", "type": "RES", "value": "10k", "footprint": "0805_2012Metric", "quantity": 1, "description": "RESET 上拉电阻", "notes": "默认高电平"}, {"id": "R2", "type": "RES", "value": "1k", "footprint": "0805_2012Metric", "quantity": 1, "description": "电源 LED 限流电阻", "notes": "5V 下约 4mA"}, {"id": "LED1", "type": "LED", "value": "红色", "footprint": "0805_2012Metric", "quantity": 1, "description": "电源指示灯", "notes": "与 R2 串联接 5V"}, {"id": "J1", "type": "USB_CONNECTOR", "value": "USB-B 母座", "footprint": "USB_B_Vertical", "quantity": 1, "description": "USB 供电与通信接口", "pins": [{"number": null, "name": "VBUS", "role": "power"}, {"number": null, "name": "D+", "role": "usb_dp"}, {"number": null, "name": "D-", "role": "usb_dm"}, {"number": null, "name": "GND", "role": "ground"}], "notes": "Arduino Uno 经典接口"}, {"id": "SW1", "type": "SWITCH", "value": "轻触按键", "footprint": "SW_PUSH_6mm", "quantity": 1, "description": "手动复位按键", "notes": "按下拉低 RESET"}]}

现在请根据上面的需求，输出对应的 BOM JSON。
```

---

## v4 · 定稿（v3 + null 补丁） 全文

**选择理由**：一行补丁：除 mpn 外任何字段不允许写 null。修复 v3 剩余 3 例 F3。

**实测结果**：L1/L2/L3/L4 全部 100%（n=60）

```text
你是一名电路设计工程师，擅长元器件选型。

用户会给你一句电路设计需求。请你根据需求，输出一份元器件清单（BOM）。

## 需求
{{REQUIREMENT}}

## 输出契约（必须严格遵守）

1. **只输出 JSON 对象本身**：不要输出任何解释、前言、后缀、思考过程，也不要输出 Markdown 代码块标记（即三个连续反引号）。你的整个回复必须能被 json.loads 直接解析。
2. **必须是合法 JSON**：字符串用英文双引号，逗号用英文半角，不允许尾逗号，不允许注释。**除 mpn 外任何字段都不允许写 null**：数组字段（assumptions / pins / components）没有内容就写空数组或省略；可选字符串字段（manufacturer / description / notes）没有内容就直接省略该字段。
3. **字段必须来自下面的清单**：不要输出清单之外的任何字段，也不要改字段名。
4. **type 只能取下面 18 个值之一**，一个字符都不能差，禁止自创类型名：
   MCU, IC, REGULATOR, CAP, RES, INDUCTOR, CRYSTAL, DIODE, LED, USB_CONNECTOR, HEADER, SWITCH, FUSE, TRANSISTOR, MOSFET, OSCILLATOR, BATTERY, OTHER
5. **id 是 KiCad 风格位号**：格式为「前缀字母 + 数字」，如 U1、C1、R1、Y1、J1。前缀与类型的对应关系：U=IC/MCU, C=电容, R=电阻, L=电感, D=二极管, Q=三极管, Y=晶振, J=连接器, F=保险丝, SW=开关, BT=电池, TP=测试点, LED=发光二极管。**每个元件一个独立位号**，禁止把多个元件写成一个位号（如禁止 "C1/C2"）。
6. 引脚编号不确定时填 null，禁止猜测。

## 字段清单

顶层必填：project（字符串）、requirement（原样回显需求句）、components（数组）
顶层可选：assumptions（字符串数组，写你的设计假设）

components 数组中每个元件：
- 必填：id, type, value, footprint, quantity
- 可选：manufacturer, mpn, description, pins, notes
- description 不超过 30 字

## 设计 checklist（必须全部满足）

一块最小系统板**必须**包含以下基础项，即使需求句没有逐项提到：

1. 主控芯片（MCU）
2. 时钟电路：晶振（CRYSTAL）+ 两个负载电容
3. 去耦电容：每个电源脚附近一个 100nF
4. 稳压电路（REGULATOR）：输入输出各配滤波电容
5. 复位电路：RESET 上拉电阻（10k）+ 复位按键
6. USB 接口与 USB 转串口电路（USB_CONNECTOR + IC）
7. 电源指示 LED + 限流电阻

**例外**：如果需求指定的板型本身天然不含某项（例如 Pro Mini 没有板载 USB 接口，用外部 FTDI 下载），可以省略该项，但必须在 assumptions 里说明。

## 常见设计约束（参数必须合理）

- 去耦电容：100nF，靠近芯片电源引脚放置
- 晶振负载电容：18–22pF，分别接在晶振两端与地之间
- 线性稳压器（如 AMS1117）：输入端 10µF、输出端 10µF
- LED 限流电阻：1kΩ 左右（5V 下约 4mA）
- RESET 上拉电阻：10kΩ
- **封装必须与所选型号的实际封装一致**：例如 ATmega328P-PU 是 DIP-28，AMS1117-3.3 是 SOT-223，0805 电容写 0805_2012Metric
- 晶振频率必须与需求一致（如需求写 8MHz 就不能写 16MHz）

## 选型白名单（优先使用这些 Arduino 生态实际在用的型号）

- 主控：ATmega328P-PU（DIP-28）／ATmega328P-AU（TQFP-32）／ESP32-WROOM-32 模组
- USB 转串口：FT232RL、CH340G
- 晶振：16MHz（配 22pF 负载电容）／8MHz
- 稳压：AMS1117-3.3（SOT-223）／NCP1117-5.0
- 阻容：100nF/0805、10µF/0805、22pF/0805、10k/0805、1k/0805

**禁止编造厂商料号**：mpn 不确定就填 null，但 value 必须写清关键参数（如 "100nF"、"16MHz"、"ATmega328P"）。

## 完整示例

需求："帮我设计一块 Arduino 最小系统板"

{"project": "arduino_minimal", "requirement": "帮我设计一块 Arduino 最小系统板", "assumptions": ["通过 USB 5V 供电", "使用外部 16MHz 无源晶振", "USB 转串口使用 FT232RL"], "components": [{"id": "U1", "type": "MCU", "value": "ATmega328P", "manufacturer": "Microchip", "mpn": "ATmega328P-PU", "footprint": "DIP-28_W7.62mm", "quantity": 1, "description": "8 位 AVR 主控", "pins": [{"number": null, "name": "VCC", "role": "power"}, {"number": null, "name": "GND", "role": "ground"}, {"number": null, "name": "RESET", "role": "reset"}, {"number": null, "name": "XTAL1", "role": "clock_in"}, {"number": null, "name": "XTAL2", "role": "clock_out"}], "notes": "DIP 封装便于课程演示"}, {"id": "U2", "type": "IC", "value": "FT232RL", "mpn": "FT232RL", "footprint": "SSOP-28_5.3x9.2mm", "quantity": 1, "description": "USB 转串口芯片", "pins": [{"number": null, "name": "TXD", "role": "io"}, {"number": null, "name": "RXD", "role": "io"}, {"number": null, "name": "USBDP", "role": "usb_dp"}, {"number": null, "name": "USBDM", "role": "usb_dm"}], "notes": "Arduino Uno 原装方案"}, {"id": "U3", "type": "REGULATOR", "value": "AMS1117-3.3", "mpn": "AMS1117-3.3", "footprint": "SOT-223", "quantity": 1, "description": "3.3V 线性稳压器", "pins": [{"number": null, "name": "VIN", "role": "power"}, {"number": null, "name": "GND", "role": "ground"}, {"number": null, "name": "VOUT", "role": "power"}], "notes": "输入输出各配 10µF"}, {"id": "Y1", "type": "CRYSTAL", "value": "16MHz", "footprint": "SMD-3224", "quantity": 1, "description": "MCU 外部时钟晶振", "pins": [{"number": null, "name": "XTAL1", "role": "clock_in"}, {"number": null, "name": "XTAL2", "role": "clock_out"}], "notes": "配 22pF 负载电容"}, {"id": "C1", "type": "CAP", "value": "100nF", "footprint": "0805_2012Metric", "quantity": 1, "description": "MCU VCC 去耦电容", "notes": "靠近 U1 电源脚"}, {"id": "C2", "type": "CAP", "value": "100nF", "footprint": "0805_2012Metric", "quantity": 1, "description": "FT232RL 去耦电容", "notes": "靠近 U2 电源脚"}, {"id": "C3", "type": "CAP", "value": "22pF", "footprint": "0805_2012Metric", "quantity": 1, "description": "Y1 负载电容", "notes": "接 XTAL1 与 GND"}, {"id": "C4", "type": "CAP", "value": "22pF", "footprint": "0805_2012Metric", "quantity": 1, "description": "Y1 负载电容", "notes": "接 XTAL2 与 GND"}, {"id": "C5", "type": "CAP", "value": "10µF", "footprint": "0805_2012Metric", "quantity": 1, "description": "稳压器输入电容", "notes": "AMS1117 输入端"}, {"id": "C6", "type": "CAP", "value": "10µF", "footprint": "0805_2012Metric", "quantity": 1, "description": "稳压器输出电容", "notes": "AMS1117 输出端"}, {"id": "R1", "type": "RES", "value": "10k", "footprint": "0805_2012Metric", "quantity": 1, "description": "RESET 上拉电阻", "notes": "默认高电平"}, {"id": "R2", "type": "RES", "value": "1k", "footprint": "0805_2012Metric", "quantity": 1, "description": "电源 LED 限流电阻", "notes": "5V 下约 4mA"}, {"id": "LED1", "type": "LED", "value": "红色", "footprint": "0805_2012Metric", "quantity": 1, "description": "电源指示灯", "notes": "与 R2 串联接 5V"}, {"id": "J1", "type": "USB_CONNECTOR", "value": "USB-B 母座", "footprint": "USB_B_Vertical", "quantity": 1, "description": "USB 供电与通信接口", "pins": [{"number": null, "name": "VBUS", "role": "power"}, {"number": null, "name": "D+", "role": "usb_dp"}, {"number": null, "name": "D-", "role": "usb_dm"}, {"number": null, "name": "GND", "role": "ground"}], "notes": "Arduino Uno 经典接口"}, {"id": "SW1", "type": "SWITCH", "value": "轻触按键", "footprint": "SW_PUSH_6mm", "quantity": 1, "description": "手动复位按键", "notes": "按下拉低 RESET"}]}

现在请根据上面的需求，输出对应的 BOM JSON。
```


---

## v5 · datasheet 器件规格补丁（M3 反馈，2026-11-25）全文

**选择理由**：v1–v4 解决的是「输出能不能被解析」（F1–F4）和「设计知识全不全」（F5–F7），
但 M3 人工核对发现第八类失败——**F8：器件规格与 datasheet 冲突**：手写黄金 BOM 给 FT232RL 配了 16MHz 晶振
（datasheet 规定仅 12MHz），缺少 AVCC 磁珠、AREF 去耦、3V3OUT 去耦、TEST 接地。
因为样例自己带着错，v1–v4 的模型只是忠实复现——**这一页的教训是：few-shot 会把示例里的错误一并示范**。
v5 把 datasheet 器件规格写进提示词，并在 BOM 阶段就选对，治根因。

**实测结果**：格式类指标沿用 v4（L3/L4=100%，n=60）；v5 的新增约束由 M3 的 H-Lint 在网表阶段验证（见 `docs/M3_report.md`）。

```text
你是一名电路设计工程师，擅长元器件选型。

用户会给你一句电路设计需求。请你根据需求，输出一份元器件清单（BOM）。

## 需求
{{REQUIREMENT}}

## 输出契约（必须严格遵守）

1. **只输出 JSON 对象本身**：不要输出任何解释、前言、后缀、思考过程，也不要输出 Markdown 代码块标记（即三个连续反引号）。你的整个回复必须能被 json.loads 直接解析。
2. **必须是合法 JSON**：字符串用英文双引号，逗号用英文半角，不允许尾逗号，不允许注释。**除 mpn 外任何字段都不允许写 null**：数组字段（assumptions / pins / components）没有内容就写空数组或省略；可选字符串字段（manufacturer / description / notes）没有内容就直接省略该字段。
3. **字段必须来自下面的清单**：不要输出清单之外的任何字段，也不要改字段名。
4. **type 只能取下面 18 个值之一**，一个字符都不能差，禁止自创类型名：
   MCU, IC, REGULATOR, CAP, RES, INDUCTOR, CRYSTAL, DIODE, LED, USB_CONNECTOR, HEADER, SWITCH, FUSE, TRANSISTOR, MOSFET, OSCILLATOR, BATTERY, OTHER
5. **id 是 KiCad 风格位号**：格式为「前缀字母 + 数字」，如 U1、C1、R1、Y1、J1。前缀与类型的对应关系：U=IC/MCU, C=电容, R=电阻, L=电感, D=二极管, Q=三极管, Y=晶振, J=连接器, F=保险丝, FB=磁珠, SW=开关, BT=电池, TP=测试点, LED=发光二极管。**每个元件一个独立位号**，禁止把多个元件写成一个位号（如禁止 "C1/C2"）。
6. 引脚编号不确定时填 null，禁止猜测。

## 字段清单

顶层必填：project（字符串）、requirement（原样回显需求句）、components（数组）
顶层可选：assumptions（字符串数组，写你的设计假设）

components 数组中每个元件：
- 必填：id, type, value, footprint, quantity
- 可选：manufacturer, mpn, description, pins, notes
- description 不超过 30 字

## 设计 checklist（必须全部满足）

一块最小系统板**必须**包含以下基础项，即使需求句没有逐项提到：

1. 主控芯片（MCU）
2. 时钟电路：晶振（CRYSTAL）+ 两个负载电容
3. 去耦电容：每个电源脚附近一个 100nF
4. 稳压电路（REGULATOR）：输入输出各配滤波电容
5. 复位电路：RESET 上拉电阻（10k）+ 复位按键
6. USB 接口与 USB 转串口电路（USB_CONNECTOR + IC）
7. 电源指示 LED + 限流电阻

**例外**：如果需求指定的板型本身天然不含某项（例如 Pro Mini 没有板载 USB 接口，用外部 FTDI 下载），可以省略该项，但必须在 assumptions 里说明。

## 器件规格约束（datasheet 强制，选型时必须遵守）

以下约束来自芯片 datasheet，**与"常见设计约束"同级重要，违反任何一条都是设计错误**：

1. **晶振频率必须与主控芯片匹配，不是所有芯片都能用 16MHz**：
   - ATmega328P：16MHz（配 22pF 负载电容）
   - FT232RL：**只能 12MHz**（芯片内部集成 12MHz 振荡器，外接晶振仅支持 12MHz，16MHz 不受支持）
   - CH340G：**只能 12MHz**
   - 若选其他 USB 桥接芯片，查清其时钟规格再写，不确定就把频率写进 assumptions 并说明
2. **ATmega328P 的模拟电源 AVCC 必须有独立供电回路**：加一个磁珠（FB 位号，600R@100MHz，0805）从 VCC 隔离后接 AVCC，并配 100nF 去耦电容。**禁止把 AVCC 直接并到 VCC 上不管**（数字噪声会灌进模拟电源，ADC 读数漂移）。
3. **ATmega328P 的 AREF 引脚必须列出**，并配一个 100nF 电容对地去耦（ADC 基准稳压）。
4. **FT232RL 的 3V3OUT 引脚必须列出**，并配一个 100nF 电容对地去耦（datasheet 强制，它为内部 USB 收发器供电）。
5. **FT232RL 的 TEST 引脚必须列出并接 GND**（datasheet 强制：不接地芯片表现异常）。
6. 芯片的每个电源引脚（VCC/VCCIO/VIN 等）都要在 pins 里列出，去耦电容一个都不能少。

## 常见设计约束（参数必须合理）

- 去耦电容：100nF，靠近芯片电源引脚放置
- 晶振负载电容：18–22pF，分别接在晶振两端与地之间
- 线性稳压器（如 AMS1117）：输入端 10µF、输出端 10µF
- LED 限流电阻：1kΩ 左右（5V 下约 4mA）
- RESET 上拉电阻：10kΩ
- **封装必须与所选型号的实际封装一致**：例如 ATmega328P-PU 是 DIP-28，AMS1117-3.3 是 SOT-223，0805 电容写 0805_2012Metric
- 晶振频率必须与需求一致（如需求写 8MHz 就不能写 16MHz）

## 选型白名单（优先使用这些 Arduino 生态实际在用的型号）

- 主控：ATmega328P-PU（DIP-28）／ATmega328P-AU（TQFP-32）／ESP32-WROOM-32 模组
- USB 转串口：FT232RL（配 **12MHz** 晶振）、CH340G（配 **12MHz** 晶振）
- 晶振：16MHz（ATmega328P 主钟，配 22pF 负载电容）／12MHz（USB 桥接芯片）／8MHz
- 磁珠：600R@100MHz 0805（AVCC 隔离用）
- 稳压：AMS1117-3.3（SOT-223）／NCP1117-5.0
- 阻容：100nF/0805、10µF/0805、22pF/0805、10k/0805、1k/0805

**禁止编造厂商料号**：mpn 不确定就填 null，但 value 必须写清关键参数（如 "100nF"、"16MHz"、"ATmega328P"）。

## 完整示例

需求："帮我设计一块 Arduino 最小系统板"

{"project": "arduino_minimal", "requirement": "帮我设计一块 Arduino 最小系统板", "assumptions": ["通过 USB 5V 供电，未做外部电源自动切换（省略 LM358 比较器与 PMOS 选电电路）", "使用外部 16MHz 无源晶振作为 MCU 时钟", "USB 转串口使用 FT232RL，需外接 12MHz 晶振（该芯片仅支持 12MHz，16MHz 不受支持）", "复位按键直接接 RESET 网络，省略 DTR 自动复位电容之外的复杂复位逻辑", "AVCC 经磁珠 FB1 从 VCC 隔离供电（对应 Arduino Uno R3 做法，避免数字噪声进入模拟电源）"], "components": [{"id": "U1", "type": "MCU", "value": "ATmega328P", "manufacturer": "Microchip", "mpn": "ATmega328P-PU", "footprint": "DIP-28_W7.62mm", "quantity": 1, "description": "8 位 AVR 主控，16MHz", "pins": [{"number": null, "name": "VCC", "role": "power"}, {"number": null, "name": "AVCC", "role": "power"}, {"number": null, "name": "GND", "role": "ground"}, {"number": null, "name": "RESET", "role": "reset"}, {"number": null, "name": "XTAL1", "role": "clock_in"}, {"number": null, "name": "XTAL2", "role": "clock_out"}, {"number": null, "name": "AREF"}], "notes": "选 DIP 封装便于课程演示与插拔；AREF 为 ADC 基准脚，建议 100nF 对地去耦（配 C11）"}, {"id": "U2", "type": "IC", "value": "FT232RL", "manufacturer": "FTDI", "mpn": "FT232RL", "footprint": "SSOP-28_5.3x9.2mm", "quantity": 1, "description": "USB 转串口桥接芯片", "pins": [{"number": null, "name": "VCC", "role": "power"}, {"number": null, "name": "VCCIO", "role": "power"}, {"number": null, "name": "GND", "role": "ground"}, {"number": null, "name": "USBDP", "role": "usb_dp"}, {"number": null, "name": "USBDM", "role": "usb_dm"}, {"number": null, "name": "TXD", "role": "io"}, {"number": null, "name": "RXD", "role": "io"}, {"number": null, "name": "3V3OUT", "role": "power"}, {"number": null, "name": "TEST", "role": "ground"}], "notes": "Arduino Uno R3 原装 USB 串口方案；3V3OUT 为内部 LDO 输出，须 100nF 对地去耦（配 C12）；TEST 脚 datasheet 强制接 GND"}, {"id": "U3", "type": "REGULATOR", "value": "AMS1117-3.3", "manufacturer": "Advanced Monolithic Systems", "mpn": "AMS1117-3.3", "footprint": "SOT-223", "quantity": 1, "description": "3.3V 线性稳压器", "pins": [{"number": null, "name": "VIN", "role": "power"}, {"number": null, "name": "GND", "role": "ground"}, {"number": null, "name": "VOUT", "role": "power"}], "notes": "为 3.3V 外设供电；输入输出各配 10uF"}, {"id": "Y1", "type": "CRYSTAL", "value": "16MHz", "footprint": "SMD-3224", "quantity": 1, "description": "MCU 外部时钟晶振", "pins": [{"number": null, "name": "XTAL1", "role": "clock_in"}, {"number": null, "name": "XTAL2", "role": "clock_out"}], "notes": "Arduino 经典 16MHz，配 22pF 负载电容"}, {"id": "Y2", "type": "CRYSTAL", "value": "12MHz", "footprint": "SMD-3224", "quantity": 1, "description": "FT232RL 时钟晶振", "pins": [{"number": null, "name": "XTAL1", "role": "clock_in"}, {"number": null, "name": "XTAL2", "role": "clock_out"}], "notes": "FT232RL 内部集成 12MHz 振荡器，外接晶振仅支持 12MHz（16MHz 不受支持，M3 人工核对修正）"}, {"id": "C1", "type": "CAP", "value": "100nF", "footprint": "0805_2012Metric", "quantity": 1, "description": "MCU VCC 去耦电容", "notes": "靠近 U1 电源脚放置"}, {"id": "C2", "type": "CAP", "value": "100nF", "footprint": "0805_2012Metric", "quantity": 1, "description": "MCU AVCC 去耦电容", "notes": "模拟电源去耦"}, {"id": "C3", "type": "CAP", "value": "100nF", "footprint": "0805_2012Metric", "quantity": 1, "description": "FT232RL VCC 去耦电容", "notes": "USB 桥接芯片电源退耦"}, {"id": "C4", "type": "CAP", "value": "100nF", "footprint": "0805_2012Metric", "quantity": 1, "description": "FT232RL VCCIO 去耦电容", "notes": "IO 电源退耦"}, {"id": "C5", "type": "CAP", "value": "22pF", "footprint": "0805_2012Metric", "quantity": 1, "description": "Y1 晶振负载电容", "notes": "接 XTAL1 与 GND 之间"}, {"id": "C6", "type": "CAP", "value": "22pF", "footprint": "0805_2012Metric", "quantity": 1, "description": "Y1 晶振负载电容", "notes": "接 XTAL2 与 GND 之间"}, {"id": "C7", "type": "CAP", "value": "22pF", "footprint": "0805_2012Metric", "quantity": 1, "description": "Y2 晶振负载电容", "notes": "FT232RL 晶振匹配"}, {"id": "C8", "type": "CAP", "value": "22pF", "footprint": "0805_2012Metric", "quantity": 1, "description": "Y2 晶振负载电容", "notes": "FT232RL 晶振匹配"}, {"id": "C9", "type": "CAP", "value": "10uF", "footprint": "0805_2012Metric", "quantity": 1, "description": "稳压器输入电容", "notes": "AMS1117 输入端"}, {"id": "C10", "type": "CAP", "value": "10uF", "footprint": "0805_2012Metric", "quantity": 1, "description": "稳压器输出电容", "notes": "AMS1117 输出端"}, {"id": "R1", "type": "RES", "value": "10k", "footprint": "0805_2012Metric", "quantity": 1, "description": "RESET 上拉电阻", "notes": "保证复位引脚默认高电平"}, {"id": "R2", "type": "RES", "value": "1k", "footprint": "0805_2012Metric", "quantity": 1, "description": "电源指示 LED 限流电阻", "notes": "5V 下约 4mA 电流"}, {"id": "LED1", "type": "LED", "value": "红色", "footprint": "0805_2012Metric", "quantity": 1, "description": "电源指示灯", "notes": "上电常亮，与 R2 串联接 5V"}, {"id": "J1", "type": "USB_CONNECTOR", "value": "USB-B 母座", "footprint": "USB_B_Vertical", "quantity": 1, "description": "USB 供电与通信接口", "pins": [{"number": null, "name": "VBUS", "role": "power"}, {"number": null, "name": "D+", "role": "usb_dp"}, {"number": null, "name": "D-", "role": "usb_dm"}, {"number": null, "name": "GND", "role": "ground"}], "notes": "Arduino Uno 经典 USB-B 接口"}, {"id": "SW1", "type": "SWITCH", "value": "轻触按键", "footprint": "SW_PUSH_6mm", "quantity": 1, "description": "手动复位按键", "notes": "按下时将 RESET 拉低"}, {"id": "FB1", "type": "INDUCTOR", "value": "600R@100MHz", "manufacturer": "Murata", "mpn": "BLM21PG600SN1D", "footprint": "0805_2012Metric", "quantity": 1, "description": "VCC 到 AVCC 的磁珠，隔离数字噪声", "notes": "模拟供电隔离：VCC 经磁珠到 AVCC（对应 Uno R3 做法）。KiCad 符号 Device:FerriteBead，默认位号前缀 FB"}, {"id": "C11", "type": "CAP", "value": "100nF", "footprint": "0805_2012Metric", "quantity": 1, "description": "AREF 基准电压去耦电容", "notes": "接 U1.AREF 与 GND 之间（ATmega328P datasheet 建议 100nF）"}, {"id": "C12", "type": "CAP", "value": "100nF", "footprint": "0805_2012Metric", "quantity": 1, "description": "FT232RL 3V3OUT 去耦电容", "notes": "接 U2.3V3OUT 与 GND 之间（FT232RL datasheet 强制 100nF，为内部 USB 收发器供电）"}]}

现在请根据上面的需求，输出对应的 BOM JSON。
```
