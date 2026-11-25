# BOM 生成提示词 v4（v3 + null 字符串修复补丁）

> **设计意图**：v3 相对 v2 **只加「电路设计知识与自检」，不加新的格式约束**。
> 累积四个改动：① 设计 checklist（治 F5）② 常见设计约束（治 F6）③ 选型白名单/禁止编造 MPN（治 F7）④ 完整 few-shot。
> 每条改动的边际收益由 v3a/v3b/v3c 小批量实验单独测定（见报告第 6 节）。

---

## 使用方式

- 把本文件中 `{{REQUIREMENT}}` 整段替换为用户的需求句

---

## 提示词正文（v3）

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

## v3 的四个改动（相对 v2）

| # | 改动 | 针对 | 边际收益 |
|---|---|---|---|
| 1 | 设计 checklist（最小系统板必含项 + 板型例外条款） | F5 | 见报告第 6 节（v3a 实验） |
| 2 | 常见设计约束（100nF/22pF/10µF/1k/10k + 封装一致 + 频率跟随需求） | F6 | 见报告第 6 节（v3b 实验） |
| 3 | 选型白名单 + 禁止编造 MPN | F7 | 见报告第 6 节（v3c 实验） |
| 4 | 完整 few-shot 示例（14 元件合规 BOM） | F5/F6/F7 | 见报告第 6 节（v3 全量实验） |

---

**版本记录**

| 版本 | 日期 | 说明 |
|---|---|---|
| v1 | 2026-11-20 | 朴素基线：L3/L4 1.7% |
| v2 | 2026-11-20 | 结构类约束：L3 96.7% / L4 76.7% |
| v3 | 2026-11-20 | 内容类约束 + few-shot：L3/L4 95.0%，剩余 3 例 F3（可选字符串写 null） |
| v4 | 2026-11-20 | v3 + 「除 mpn 外禁止 null」一行补丁，目标 100% |
