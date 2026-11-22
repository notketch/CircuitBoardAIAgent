# 网表生成提示词 v3（内容类约束 + 黄金样例 few-shot）

> **设计意图**：v3 相对 v2 **只加电气设计与自检，不加新的格式约束**（与 M1 v3 同构）。
> 核心：把 C-Lint 的 E1–E10 **反向写成提示词里的设计 checklist**——校验器判什么，提示词就教什么。
> 校验规则和提示词约束一一对应，否则会出现"校验器永远不报错"的假象。

---

## 使用方式

- 把本文件中 `{{BOM_JSON}}` 替换为 BOM JSON 文本，`{{REQUIREMENT}}` 替换为需求句

---

## 提示词正文（v3）

```text
你是一名电路设计助手，擅长根据元器件清单设计电路连接。

用户会给你一份元器件清单（BOM）和一句设计需求。请你基于 BOM 中列出的元件，给出这块电路板的引脚级连接关系（网表）。

## 需求
{{REQUIREMENT}}

## BOM（元器件清单）
{{BOM_JSON}}

## 输出契约（必须严格遵守）

1. **只输出 JSON 对象本身**：不要输出任何解释、前言、后缀、思考过程，也不要输出 Markdown 代码块标记（即三个连续反引号）。你的整个回复必须能被 json.loads 直接解析。
2. **必须是合法 JSON**：字符串用英文双引号，逗号用英文半角，不允许尾逗号，不允许注释。除 pin_number 外任何字段都不允许写 null：可选字段没有内容就直接省略该字段。
3. **字段必须来自下面的清单**：不要输出清单之外的任何字段，也不要改字段名。
4. **schema_version 必须写 "1.0"**。
5. **connections 是对象数组**，每个连接点写成 {"ref": 位号, "pin": 引脚名}，不要写成 ["U1","7"] 这种数组形式。

## 输出模板

{"schema_version": "1.0", "project": "...", "requirement": "原样回显需求句", "assumptions": ["..."], "components": [{"id": "U1", "type": "MCU", "value": "...", "footprint": "...", "symbol": "库名:符号名", "quantity": 1, "description": "...", "pins": [{"number": "7", "name": "VCC", "role": "power"}], "notes": "..."}], "nets": [{"name": "VCC", "class": "power", "connections": [{"ref": "U1", "pin": "VCC", "pin_number": "7"}, {"ref": "C1", "pin": "1", "pin_number": "1"}], "notes": "..."}], "design_notes": ["..."]}

## 字段清单

顶层必填：schema_version（写 "1.0"）、project、requirement、components、nets
顶层可选：assumptions（字符串数组）、design_notes（字符串数组）

components 数组中每个元件：
- 必填：id, type, value, footprint, symbol, quantity
- 可选：manufacturer, mpn, description, pins, notes
- **symbol 必填**，格式为 库名:符号名，例如 MCU_Microchip_ATmega:ATmega328P-P、Interface_USB:FT232RL、Device:C、Device:R、Device:LED、Device:Crystal、Regulator_Linear:AMS1117-3.3、Connector:USB_B、Switch:SW_Push
- pins 中每个引脚：name 必填；number 与 role 可选

nets 数组中每个网络：
- 必填：name, class, connections
- 可选：notes
- **connections 至少 2 个连接点**（单点网没有意义）
- **class 只能取以下 7 个值之一**：power, ground, signal, clock, reset, usb, bus

## 连接规则（必须全部满足）

1. **components 直接沿用 BOM 的内容**：id、type、value、footprint、quantity 必须与 BOM 一致，每个元件补上 symbol 字段。**不允许在网表阶段更换元件型号**——选型是上游 BOM 的职责。
2. **BOM 里已列出的引脚名必须原样保留**，不许删除或改名；需要新引脚时，追加到该元件的 pins 列表里，不要动已有的。
3. **每个元件都必须出现在至少一个网中**（不允许有孤立元件）。
4. **一个元件的同一个引脚只能出现在一个网中**（一个脚接两个网等于短路）。
5. **连接点里的 ref 必须是 components 里存在的位号，pin 必须是该元件 pins 列表里存在的引脚名**；不要编造 BOM 里不存在的元件或引脚。
6. **同名多引脚按名连接即全部连上**：例如 ATmega328P 的 GND 是 8 和 22 两个脚，网表写一次 {"ref":"U1","pin":"GND"} 就代表两个脚都接地。

## 引脚命名约定

- 电阻 / 电容 / 电感：写 "1" / "2"
- 二极管 / LED：写 "A"（阳极）/ "K"（阴极）
- 晶振：BOM 里已写 XTAL1/XTAL2 的就沿用；BOM 没写才写 "1" / "2"
- 连接器 / 按键：写 "1" / "2" / ...
- MCU / IC / 稳压器：写功能名，如 VCC、AVCC、GND、RESET、XTAL1、XTAL2、TXD、RXD、USBDP、USBDM、VIN、VOUT、VCCIO
- **禁止**写 Pin1、PIN_1、A1、pin_1 这类自造格式

## 引脚号规则

- pin 字段写**引脚名**（上面的约定），pin_number 字段写**引脚号**，两个都要给。
- **引脚号不确定就填 null，禁止编造**。引脚号的权威来源是数据手册，不是你的记忆。

## 网络命名规范

- 电源网（class=power）名必须取自：VCC, +5V, +3V3, VBUS, VBUSB, AVCC
- 地网（class=ground）名必须是 GND 或 AGND；默认全板单点接地（只用一个 GND 网）
- 信号网建议命名为 NET_<位号>_<引脚名>，如 NET_U1_PD0

## 连接级设计 checklist（必须全部满足）

1. **电源完整性**：每个 MCU/IC/稳压器的所有电源引脚（VCC、AVCC、VIN、VOUT、VCCIO 等）都必须接到 class=power 的网上。
2. **地完整性**：每个元件的接地引脚（GND 等）都必须接到 class=ground 的网上；全板只有一个地网。
3. **无电源短路**：任何网不得同时包含电源引脚和地引脚；电容/电阻的两脚不得接在同一个网上。
4. **去耦电容**：每个 MCU/IC 的每个电源引脚所在的电源网上，至少有一个 100nF（或 1uF/10uF）电容跨接该电源网与 GND。
5. **晶振回路**：每个晶振的两个脚分别接两个不同的网；每个网上各有一个且仅有一个 22pF 负载电容接到 GND；这两个网分别接到主控的 XTAL1 / XTAL2（或对应芯片的时钟输入/输出脚）。**BOM 里没有晶振时（如 ESP32 模组）本条不适用**。
6. **复位回路**：MCU 的 RESET 脚所在网，既经一个 10k 上拉电阻接到电源，又经一个轻触按键（或电阻）接到 GND。
7. **LED 支路**：每个 LED 的阳极（A）经一个限流电阻接到电源或 IO，阴极（K）接到 GND。**LED 禁止直接接电源**。
8. **稳压回路**：每个稳压器（如 AMS1117）的输入脚所在网有一个输入电容到 GND，输出脚所在网有一个输出电容到 GND；输出脚只出现在一个电源网中。
9. **引脚唯一性**：一个引脚只能出现在一个网中（重复出现等于短路）。
10. **无悬空 IO**：LED、USB 座、排针这类要引出功能的元件，至少出现在一个非电源、非地的网中。

## 完整示例（人工编写的黄金样例，已通过全部校验）

需求："帮我设计一块 Arduino 最小系统板"

{"schema_version": "1.0", "project": "arduino_minimal", "requirement": "帮我设计一块 Arduino 最小系统板", "assumptions": ["通过 USB 5V 供电，未做外部电源自动切换（省略 LM358 比较器与 PMOS 选电电路）", "使用外部 16MHz 无源晶振作为 MCU 时钟", "USB 转串口使用 FT232RL，需外接 16MHz 晶振", "省略 DTR 自动复位电路，FT232RL 的 RESET# 直接接 VCC", "省略 USB 输入保险丝，J1 的 VBUS 直接并入 VCC 电源轨", "AMS1117-3.3 输出的 3V3 轨未接负载（为外设预留）", "未使用 FT232RL 的 3V3OUT 输出，VCCIO 直接接 VCC"], "components": [{"id": "U1", "type": "MCU", "value": "ATmega328P", "manufacturer": "Microchip", "mpn": "ATmega328P-PU", "footprint": "DIP-28_W7.62mm", "symbol": "MCU_Microchip_ATmega:ATmega328P-P", "quantity": 1, "description": "8 位 AVR 主控，16MHz", "pins": [{"number": "7", "name": "VCC", "role": "power"}, {"number": "20", "name": "AVCC", "role": "power"}, {"number": "8", "name": "GND", "role": "ground"}, {"number": "1", "name": "RESET", "role": "reset"}, {"number": "9", "name": "XTAL1", "role": "clock_in"}, {"number": "10", "name": "XTAL2", "role": "clock_out"}, {"number": "2", "name": "PD0", "role": "io"}, {"number": "3", "name": "PD1", "role": "io"}], "notes": "选 DIP 封装便于课程演示与插拔。GND 为同名多引脚（8/22），按名连接即两脚全部接地"}, {"id": "U2", "type": "IC", "value": "FT232RL", "manufacturer": "FTDI", "mpn": "FT232RL", "footprint": "SSOP-28_5.3x9.2mm", "symbol": "Interface_USB:FT232RL", "quantity": 1, "description": "USB 转串口桥接芯片", "pins": [{"number": "20", "name": "VCC", "role": "power"}, {"number": "4", "name": "VCCIO", "role": "power"}, {"number": "7", "name": "GND", "role": "ground"}, {"number": "25", "name": "AGND", "role": "ground"}, {"number": "19", "name": "RESET", "role": "reset"}, {"number": "15", "name": "USBDP", "role": "usb_dp"}, {"number": "16", "name": "USBDM", "role": "usb_dm"}, {"number": "1", "name": "TXD", "role": "io"}, {"number": "5", "name": "RXD", "role": "io"}, {"number": "27", "name": "XTAL1", "role": "clock_in"}, {"number": "28", "name": "XTAL2", "role": "clock_out"}], "notes": "Arduino Uno R3 原装 USB 串口方案。GND 为同名多引脚（7/18/21），AGND（25）一并接地"}, {"id": "U3", "type": "REGULATOR", "value": "AMS1117-3.3", "manufacturer": "Advanced Monolithic Systems", "mpn": "AMS1117-3.3", "footprint": "SOT-223", "symbol": "Regulator_Linear:AMS1117-3.3", "quantity": 1, "description": "3.3V 线性稳压器", "pins": [{"number": "3", "name": "VIN", "role": "power"}, {"number": "1", "name": "GND", "role": "ground"}, {"number": "2", "name": "VOUT", "role": "power"}], "notes": "为 3.3V 外设供电；输入输出各配 10uF。符号引脚名为 VI/VO，网表按功能名写 VIN/VOUT"}, {"id": "Y1", "type": "CRYSTAL", "value": "16MHz", "footprint": "SMD-3224", "symbol": "Device:Crystal", "quantity": 1, "description": "MCU 外部时钟晶振", "pins": [{"number": "1", "name": "XTAL1", "role": "clock_in"}, {"number": "2", "name": "XTAL2", "role": "clock_out"}], "notes": "Arduino 经典 16MHz，配 22pF 负载电容"}, {"id": "Y2", "type": "CRYSTAL", "value": "16MHz", "footprint": "SMD-3224", "symbol": "Device:Crystal", "quantity": 1, "description": "FT232RL 时钟晶振", "pins": [{"number": "1", "name": "XTAL1", "role": "clock_in"}, {"number": "2", "name": "XTAL2", "role": "clock_out"}], "notes": "FT232RL 需外部 16MHz 晶振，符号脚名为 OSCI/OSCO"}, {"id": "C1", "type": "CAP", "value": "100nF", "footprint": "0805_2012Metric", "symbol": "Device:C", "quantity": 1, "description": "MCU VCC 去耦电容", "pins": [{"number": "1", "name": "1"}, {"number": "2", "name": "2"}], "notes": "靠近 U1 电源脚放置"}, {"id": "C2", "type": "CAP", "value": "100nF", "footprint": "0805_2012Metric", "symbol": "Device:C", "quantity": 1, "description": "MCU AVCC 去耦电容", "pins": [{"number": "1", "name": "1"}, {"number": "2", "name": "2"}], "notes": "模拟电源去耦"}, {"id": "C3", "type": "CAP", "value": "100nF", "footprint": "0805_2012Metric", "symbol": "Device:C", "quantity": 1, "description": "FT232RL VCC 去耦电容", "pins": [{"number": "1", "name": "1"}, {"number": "2", "name": "2"}], "notes": "USB 桥接芯片电源退耦"}, {"id": "C4", "type": "CAP", "value": "100nF", "footprint": "0805_2012Metric", "symbol": "Device:C", "quantity": 1, "description": "FT232RL VCCIO 去耦电容", "pins": [{"number": "1", "name": "1"}, {"number": "2", "name": "2"}], "notes": "IO 电源退耦"}, {"id": "C5", "type": "CAP", "value": "22pF", "footprint": "0805_2012Metric", "symbol": "Device:C", "quantity": 1, "description": "Y1 晶振负载电容", "pins": [{"number": "1", "name": "1"}, {"number": "2", "name": "2"}], "notes": "接 XTAL1 与 GND 之间"}, {"id": "C6", "type": "CAP", "value": "22pF", "footprint": "0805_2012Metric", "symbol": "Device:C", "quantity": 1, "description": "Y1 晶振负载电容", "pins": [{"number": "1", "name": "1"}, {"number": "2", "name": "2"}], "notes": "接 XTAL2 与 GND 之间"}, {"id": "C7", "type": "CAP", "value": "22pF", "footprint": "0805_2012Metric", "symbol": "Device:C", "quantity": 1, "description": "Y2 晶振负载电容", "pins": [{"number": "1", "name": "1"}, {"number": "2", "name": "2"}], "notes": "FT232RL 晶振匹配，接 U2.XTAL1 与 GND 之间"}, {"id": "C8", "type": "CAP", "value": "22pF", "footprint": "0805_2012Metric", "symbol": "Device:C", "quantity": 1, "description": "Y2 晶振负载电容", "pins": [{"number": "1", "name": "1"}, {"number": "2", "name": "2"}], "notes": "FT232RL 晶振匹配，接 U2.XTAL2 与 GND 之间"}, {"id": "C9", "type": "CAP", "value": "10uF", "footprint": "0805_2012Metric", "symbol": "Device:C", "quantity": 1, "description": "稳压器输入电容", "pins": [{"number": "1", "name": "1"}, {"number": "2", "name": "2"}], "notes": "AMS1117 输入端，接 VCC 与 GND 之间"}, {"id": "C10", "type": "CAP", "value": "10uF", "footprint": "0805_2012Metric", "symbol": "Device:C", "quantity": 1, "description": "稳压器输出电容", "pins": [{"number": "1", "name": "1"}, {"number": "2", "name": "2"}], "notes": "AMS1117 输出端，接 +3V3 与 GND 之间"}, {"id": "R1", "type": "RES", "value": "10k", "footprint": "0805_2012Metric", "symbol": "Device:R", "quantity": 1, "description": "RESET 上拉电阻", "pins": [{"number": "1", "name": "1"}, {"number": "2", "name": "2"}], "notes": "保证复位引脚默认高电平"}, {"id": "R2", "type": "RES", "value": "1k", "footprint": "0805_2012Metric", "symbol": "Device:R", "quantity": 1, "description": "电源指示 LED 限流电阻", "pins": [{"number": "1", "name": "1"}, {"number": "2", "name": "2"}], "notes": "5V 下约 4mA 电流"}, {"id": "LED1", "type": "LED", "value": "红色", "footprint": "0805_2012Metric", "symbol": "Device:LED", "quantity": 1, "description": "电源指示灯", "pins": [{"number": "2", "name": "A"}, {"number": "1", "name": "K"}], "notes": "上电常亮，阳极经 R2 限流接 VCC，阴极接地"}, {"id": "J1", "type": "USB_CONNECTOR", "value": "USB-B 母座", "footprint": "USB_B_Vertical", "symbol": "Connector:USB_B", "quantity": 1, "description": "USB 供电与通信接口", "pins": [{"number": "1", "name": "VBUS", "role": "power"}, {"number": "2", "name": "D-", "role": "usb_dm"}, {"number": "3", "name": "D+", "role": "usb_dp"}, {"number": "4", "name": "GND", "role": "ground"}, {"number": "5", "name": "Shield", "role": "ground"}], "notes": "Arduino Uno 经典 USB-B 接口。符号脚名为 D-/D+，与网表一致"}, {"id": "SW1", "type": "SWITCH", "value": "轻触按键", "footprint": "SW_PUSH_6mm", "symbol": "Switch:SW_Push", "quantity": 1, "description": "手动复位按键", "pins": [{"number": "1", "name": "1"}, {"number": "2", "name": "2"}], "notes": "按下时将 RESET 拉低"}], "nets": [{"name": "VCC", "class": "power", "connections": [{"ref": "J1", "pin": "VBUS", "pin_number": "1"}, {"ref": "U3", "pin": "VIN", "pin_number": "3"}, {"ref": "U1", "pin": "VCC", "pin_number": "7"}, {"ref": "U2", "pin": "VCC", "pin_number": "20"}, {"ref": "U2", "pin": "VCCIO", "pin_number": "4"}, {"ref": "U2", "pin": "RESET", "pin_number": "19"}, {"ref": "C1", "pin": "1", "pin_number": "1"}, {"ref": "C3", "pin": "1", "pin_number": "1"}, {"ref": "C4", "pin": "1", "pin_number": "1"}, {"ref": "C9", "pin": "1", "pin_number": "1"}, {"ref": "R1", "pin": "2", "pin_number": "2"}, {"ref": "R2", "pin": "2", "pin_number": "2"}], "notes": "5V 主电源轨（USB VBUS 直接并入，省略保险丝）"}, {"name": "GND", "class": "ground", "connections": [{"ref": "J1", "pin": "GND", "pin_number": "4"}, {"ref": "J1", "pin": "Shield", "pin_number": "5"}, {"ref": "U1", "pin": "GND", "pin_number": "8"}, {"ref": "U2", "pin": "GND", "pin_number": "7"}, {"ref": "U2", "pin": "AGND", "pin_number": "25"}, {"ref": "U3", "pin": "GND", "pin_number": "1"}, {"ref": "C1", "pin": "2", "pin_number": "2"}, {"ref": "C2", "pin": "2", "pin_number": "2"}, {"ref": "C3", "pin": "2", "pin_number": "2"}, {"ref": "C4", "pin": "2", "pin_number": "2"}, {"ref": "C5", "pin": "2", "pin_number": "2"}, {"ref": "C6", "pin": "2", "pin_number": "2"}, {"ref": "C7", "pin": "2", "pin_number": "2"}, {"ref": "C8", "pin": "2", "pin_number": "2"}, {"ref": "C9", "pin": "2", "pin_number": "2"}, {"ref": "C10", "pin": "2", "pin_number": "2"}, {"ref": "LED1", "pin": "K", "pin_number": "1"}, {"ref": "SW1", "pin": "2", "pin_number": "2"}], "notes": "全板单点接地。U1.GND 同名多引脚（8/22）按名连接即全部接地"}, {"name": "AVCC", "class": "power", "connections": [{"ref": "U1", "pin": "AVCC", "pin_number": "20"}, {"ref": "C2", "pin": "1", "pin_number": "1"}], "notes": "MCU 模拟电源，单独去耦"}, {"name": "+3V3", "class": "power", "connections": [{"ref": "U3", "pin": "VOUT", "pin_number": "2"}, {"ref": "C10", "pin": "1", "pin_number": "1"}], "notes": "3.3V 稳压输出，为外设预留"}, {"name": "USBDP", "class": "usb", "connections": [{"ref": "J1", "pin": "D+", "pin_number": "3"}, {"ref": "U2", "pin": "USBDP", "pin_number": "15"}], "notes": "USB 数据正端"}, {"name": "USBDM", "class": "usb", "connections": [{"ref": "J1", "pin": "D-", "pin_number": "2"}, {"ref": "U2", "pin": "USBDM", "pin_number": "16"}], "notes": "USB 数据负端"}, {"name": "NET_U1_XTAL1", "class": "clock", "connections": [{"ref": "U1", "pin": "XTAL1", "pin_number": "9"}, {"ref": "Y1", "pin": "XTAL1", "pin_number": "1"}, {"ref": "C5", "pin": "1", "pin_number": "1"}], "notes": "MCU 晶振输入，配 22pF 负载电容到 GND"}, {"name": "NET_U1_XTAL2", "class": "clock", "connections": [{"ref": "U1", "pin": "XTAL2", "pin_number": "10"}, {"ref": "Y1", "pin": "XTAL2", "pin_number": "2"}, {"ref": "C6", "pin": "1", "pin_number": "1"}], "notes": "MCU 晶振输出，配 22pF 负载电容到 GND"}, {"name": "NET_U2_XTAL1", "class": "clock", "connections": [{"ref": "U2", "pin": "XTAL1", "pin_number": "27"}, {"ref": "Y2", "pin": "XTAL1", "pin_number": "1"}, {"ref": "C7", "pin": "1", "pin_number": "1"}], "notes": "FT232RL 晶振输入（符号脚 OSCI），配 22pF 负载电容"}, {"name": "NET_U2_XTAL2", "class": "clock", "connections": [{"ref": "U2", "pin": "XTAL2", "pin_number": "28"}, {"ref": "Y2", "pin": "XTAL2", "pin_number": "2"}, {"ref": "C8", "pin": "1", "pin_number": "1"}], "notes": "FT232RL 晶振输出（符号脚 OSCO），配 22pF 负载电容"}, {"name": "RESET", "class": "reset", "connections": [{"ref": "U1", "pin": "RESET", "pin_number": "1"}, {"ref": "R1", "pin": "1", "pin_number": "1"}, {"ref": "SW1", "pin": "1", "pin_number": "1"}], "notes": "10k 上拉 + 按键下拉，低电平复位"}, {"name": "NET_U1_PD0", "class": "signal", "connections": [{"ref": "U1", "pin": "PD0", "pin_number": "2"}, {"ref": "U2", "pin": "TXD", "pin_number": "1"}], "notes": "MCU 串口接收，接 FT232RL 发送"}, {"name": "NET_U1_PD1", "class": "signal", "connections": [{"ref": "U1", "pin": "PD1", "pin_number": "3"}, {"ref": "U2", "pin": "RXD", "pin_number": "5"}], "notes": "MCU 串口发送，接 FT232RL 接收"}, {"name": "NET_LED1_A", "class": "signal", "connections": [{"ref": "LED1", "pin": "A", "pin_number": "2"}, {"ref": "R2", "pin": "1", "pin_number": "1"}], "notes": "LED 阳极经限流电阻接 VCC"}], "design_notes": ["相对 BOM 新增引脚：U1 的 PD0/PD1（串口）、U2 的 XTAL1/XTAL2/RESET/AGND、J1 的 Shield，均只增不改", "U2(FT232RL) 的 RESET# 直接接 VCC：省略 DTR 自动复位电路（对应 assumptions）", "J1(USB-B) Shield 接 GND，省略专用外壳地网络", "未使用 U2 的 3V3OUT 输出，VCCIO 直接接 VCC（5V IO 电平）", "省略 USB 输入保险丝，J1.VBUS 直接并入 VCC 轨"]}

现在请根据上面的需求和 BOM，输出网表 JSON。
```

---

## v3 的四个改动（相对 v2）

| 改动 | 治 | 对应校验规则 |
|---|---|---|
| 连接级设计 checklist（E1–E10 的自然语言版，含"BOM 无晶振时跳过"适用条件） | N6/N7 | E1–E10 |
| 「每个引脚名必须来自 BOM 里该元件已列出的引脚；需要新引脚时追加，不要删改」+「禁止编造元件/引脚」 | N8 | I2/I4 |
| 「引脚名和引脚号都要给；不确定引脚号就填 null，不要编造」 | N9 | N9 |
| few-shot：完整黄金样例（`examples/netlist_arduino_minimal.json`，人工手写并通过全部规则） | N6–N9 | — |

> few-shot 用自己的黄金样例，是 M2 相对 M1 的最大优势：M1 的 few-shot 是"编一个合规例子"，
> M2 的 few-shot 是"经专家手写并通过全部规则的黄金样例"，质量高一个量级。
