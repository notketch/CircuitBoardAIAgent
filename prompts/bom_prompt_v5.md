# BOM 生成提示词 v5（v4 + 器件规格约束补丁）

> **设计意图**：v4 已达 L3/L4 = 100%（n=60），但 M3 人工核对发现**手写黄金 BOM 自身有错**——
> `Y2` 给 FT232RL 配了 16MHz 晶振（datasheet 规定 FT232RL 仅支持 12MHz），
> 且缺少 AVCC 磁珠、AREF 去耦、3V3OUT 去耦、TEST 接地四类 datasheet 强制项。
> v1–v4 的失败模式编码（F1–F7）里**没有一类覆盖"器件规格与 datasheet 冲突"**——
> 因为样例 BOM 自己就带着这个错，模型只是忠实复现。
> v5 是 M3 反馈回 M1 的补丁：**把 datasheet 器件规格写进提示词，让 BOM 阶段就选对。**

---

## 使用方式

- 把本文件中 `{{REQUIREMENT}}` 整段替换为用户的需求句

---

## 提示词正文（v5）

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

---

## v5 的唯一改动（相对 v4）

| # | 改动 | 治 | 依据 |
|---|---|---|---|
| 1 | 新增「器件规格约束」一节：FT232RL/CH340G 晶振必须 12MHz | **治根因**：M3 发现黄金 BOM 的 Y2=16MHz 是 datasheet 级错误，被 few-shot 复制给模型（v3 漏检输出 50% 命中 H4） | FT232RL datasheet |
| 2 | AVCC 磁珠隔离（FB1 600R@100MHz + 100nF 去耦）、AREF 列出并去耦 | 治 H5/H6（M2/M3 实测 77/211、179/211 命中） | ATmega328P datasheet + Uno R3 参考设计 |
| 3 | FT232RL 3V3OUT 100nF 去耦、TEST 接 GND | 治 H9/H10（各 51/211 命中） | FT232RL datasheet |
| 4 | 位号前缀表补 FB=磁珠；选型白名单按芯片分化晶振频率 | 支撑 1–3 的表达 | schema v1.0.1（CHANGELOG） |
| 5 | few-shot 换成 M3 修正后的黄金 BOM（23 元件，datasheet 核对过） | 错误示例不再被示范 | `examples/bom_arduino_minimal.json` |

> **为什么 v5 不加新的格式约束**：v4 的 L3/L4 已 100%，格式类失败（F1–F4）为零；
> v5 只补"器件规格"这一类 v1–v4 从未覆盖的失败维度（可记为 F8：器件规格与 datasheet 冲突）。
> 保持"一次只改一类变量"的归因纪律。

---

**版本记录**

| 版本 | 日期 | 说明 |
|---|---|---|
| v1 | 2026-11-20 | 朴素基线：L3/L4 1.7% |
| v2 | 2026-11-20 | 结构类约束：L3 96.7% / L4 76.7% |
| v3 | 2026-11-20 | 内容类约束 + few-shot：L3/L4 95.0%，剩余 3 例 F3（可选字符串写 null） |
| v4 | 2026-11-20 | v3 + 「除 mpn 外禁止 null」一行补丁，L3/L4 100%（n=60） |
| v5 | 2026-11-25 | M3 反馈补丁：+ 器件规格约束（FT232RL 12MHz / AVCC 磁珠 / AREF / 3V3OUT / TEST），few-shot 换修正版黄金 BOM。治 F8（datasheet 级选型错误，v1–v4 盲区） |
