# 网表生成提示词 · 版本合订本

> M2 交付物。五个版本的全文与选型理由，最终推荐 **v4**（`prompts/netlist_prompt_v4.md`）。
> v1–v3 解决"输出可解析 + 结构电气合理"；v4 解决"在真实电路里正确"（M3 人工核对反馈）。
> 每版正文也可单独取自 `prompts/netlist_prompt_v{N}.md`（含该版的设计意图文档）。

## 版本路线与选择理由

| 版本 | 定位 | 核心改动 | 实测结果 |
|---|---|---|---|
| v1 · 朴素基线 | 可对比基线 | 一个正常学生会写出来的第一版：只给大方向、不给完整 schema 全文、不给电气约束。 | L1/L2 100%，L3=0% / L5=0%（败在"契约无知"，不在"电路无知"） |
| v2 · 结构类约束 | 只治结构（N1–N5） | 只改格式与引用规范：完整 JSON 模板骨架、class 枚举、引脚命名约定表、孤立/重复约束。零电气知识。 | L3=100% / L5=8.3%（结构类约束的贡献干净可归因） |
| v31 · 边际实验版（v2 + 仅电气 checklist） | 消融实验 | 为测定电气 checklist 的单独边际收益：v2 + E1–E10 反向 checklist，不加 few-shot。 | L5=50%（checklist 单独贡献 +30pp） |
| v3 · 内容类约束 + 黄金样例 few-shot | 只治内容（N6–N9） | v2 + 连接级设计 checklist + 引脚扩展规则 + 引脚号约束 + 黄金样例 few-shot（旧版含错样例）。 | L5=60%（C1 同题 100%，T=0.7 十连全绿）——**机器口径**；M3 人工口径漏检率 78.3% |
| v4 · datasheet 器件规格补丁 + 修正版 few-shot（M3 反馈） | 治根因：人工口径漏检 | v3 + H-Lint 反向「器件规格约束」11 条 + few-shot 换 v1.1 修正版黄金样例。格式类约束零改动。 | 见 docs/M3_report.md §7（C1/C2 各 10 次同口径重跑） |

**迭代逻辑（与 M1 同构的方法论）**：v1 暴露失败（N1–N9，首错全是 schema 契约缺失）→ v2 只治结构（L3 0%→100%）
→ v31 测定电气 checklist 单独贡献（+30pp）→ v3 加黄金样例 few-shot（再 +30pp，L5=60%）→
**M3 人工核对发现 v3 的 few-shot 复制了旧黄金样例的 datasheet 级错误（漏检率 78.3%）** →
v4 把 H-Lint 反向写成器件规格约束 + 换修正版样例，治根因。

**设计哲学**：校验器判什么，提示词就教什么；示例的权威性 = 数据源的正确性。

---

## v1 · 朴素基线 全文

**选型理由**：一个正常学生会写出来的第一版：只给大方向、不给完整 schema 全文、不给电气约束。

**实测结果**：L1/L2 100%，L3=0% / L5=0%（败在"契约无知"，不在"电路无知"）

```text
你是一名电路设计助手，擅长根据元器件清单设计电路连接。

用户会给你一份元器件清单（BOM）和一句设计需求。请你基于 BOM 中列出的元件，给出这块电路板的引脚级连接关系（网表）。

## 需求
{{REQUIREMENT}}

## BOM（元器件清单）
{{BOM_JSON}}

## 任务

请输出网表 JSON，包含两部分：

1. components：元器件清单，可以直接沿用上面 BOM 的内容
2. nets：网络列表，每个网络是一组连接点，表示这些元件的引脚在电气上是连在一起的

每个连接点需要说明是哪个元件的哪个引脚。你可以顺便给出这个网络的作用说明。

## 输出要求

请只输出 JSON。

## 简单示例

需求："用一颗 LED 和一个电阻做一个指示灯电路"

{"components": [{"id": "LED1", "type": "LED", "value": "红色", "footprint": "0805_2012Metric", "quantity": 1}, {"id": "R1", "type": "RES", "value": "1k", "footprint": "0805_2012Metric", "quantity": 1}], "nets": [{"name": "VCC", "connections": [{"ref": "R1", "pin": "2"}], "notes": "电源"}, {"name": "GND", "connections": [{"ref": "LED1", "pin": "K"}], "notes": "地"}, {"name": "NET_LED1_A", "connections": [{"ref": "LED1", "pin": "A"}, {"ref": "R1", "pin": "1"}], "notes": "LED 阳极经限流电阻接电源"}]}

现在请根据上面的需求和 BOM，输出网表 JSON。
```

---

## v2 · 结构类约束 全文

**选型理由**：只改格式与引用规范：完整 JSON 模板骨架、class 枚举、引脚命名约定表、孤立/重复约束。零电气知识。

**实测结果**：L3=100% / L5=8.3%（结构类约束的贡献干净可归因）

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

1. **components 直接沿用 BOM 的内容**：id、type、value、footprint、quantity 必须与 BOM 一致，每个元件补上 symbol 字段。
2. **BOM 里已列出的引脚名必须原样保留**，不许删除或改名；需要新引脚时，追加到该元件的 pins 列表里，不要动已有的。
3. **每个元件都必须出现在至少一个网中**（不允许有孤立元件）。
4. **一个元件的同一个引脚只能出现在一个网中**（一个脚接两个网等于短路）。
5. **连接点里的 ref 必须是 components 里存在的位号，pin 必须是该元件 pins 列表里存在的引脚名**。

## 引脚命名约定

- 电阻 / 电容 / 电感：写 "1" / "2"
- 二极管 / LED：写 "A"（阳极）/ "K"（阴极）
- 晶振：BOM 里已写 XTAL1/XTAL2 的就沿用；BOM 没写才写 "1" / "2"
- 连接器 / 按键：写 "1" / "2" / ...
- MCU / IC / 稳压器：写功能名，如 VCC、AVCC、GND、RESET、XTAL1、XTAL2、TXD、RXD、USBDP、USBDM、VIN、VOUT、VCCIO
- **禁止**写 Pin1、PIN_1、A1、pin_1 这类自造格式

## 引脚号规则

- pin 字段写**引脚名**（上面的约定），pin_number 字段写**引脚号**，两者可以都写。
- 引脚号不确定就填 null，**禁止编造引脚号**。

现在请根据上面的需求和 BOM，输出网表 JSON。
```

---

## v31 · 边际实验版（v2 + 仅电气 checklist） 全文

**选型理由**：为测定电气 checklist 的单独边际收益：v2 + E1–E10 反向 checklist，不加 few-shot。

**实测结果**：L5=50%（checklist 单独贡献 +30pp）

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

1. **components 直接沿用 BOM 的内容**：id、type、value、footprint、quantity 必须与 BOM 一致，每个元件补上 symbol 字段。
2. **BOM 里已列出的引脚名必须原样保留**，不许删除或改名；需要新引脚时，追加到该元件的 pins 列表里，不要动已有的。
3. **每个元件都必须出现在至少一个网中**（不允许有孤立元件）。
4. **一个元件的同一个引脚只能出现在一个网中**（一个脚接两个网等于短路）。
5. **连接点里的 ref 必须是 components 里存在的位号，pin 必须是该元件 pins 列表里存在的引脚名**。

## 引脚命名约定

- 电阻 / 电容 / 电感：写 "1" / "2"
- 二极管 / LED：写 "A"（阳极）/ "K"（阴极）
- 晶振：BOM 里已写 XTAL1/XTAL2 的就沿用；BOM 没写才写 "1" / "2"
- 连接器 / 按键：写 "1" / "2" / ...
- MCU / IC / 稳压器：写功能名，如 VCC、AVCC、GND、RESET、XTAL1、XTAL2、TXD、RXD、USBDP、USBDM、VIN、VOUT、VCCIO
- **禁止**写 Pin1、PIN_1、A1、pin_1 这类自造格式

## 引脚号规则

- pin 字段写**引脚名**（上面的约定），pin_number 字段写**引脚号**，两者可以都写。
- 引脚号不确定就填 null，**禁止编造引脚号**。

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

现在请根据上面的需求和 BOM，输出网表 JSON。
```

---

## v3 · 内容类约束 + 黄金样例 few-shot 全文

**选型理由**：v2 + 连接级设计 checklist + 引脚扩展规则 + 引脚号约束 + 黄金样例 few-shot（旧版含错样例）。

**实测结果**：L5=60%（C1 同题 100%，T=0.7 十连全绿）——**机器口径**；M3 人工口径漏检率 78.3%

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

## v4 · datasheet 器件规格补丁 + 修正版 few-shot（M3 反馈） 全文

**选型理由**：v3 + H-Lint 反向「器件规格约束」11 条 + few-shot 换 v1.1 修正版黄金样例。格式类约束零改动。

**实测结果**：见 docs/M3_report.md §7（C1/C2 各 10 次同口径重跑）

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
4. **schema_version 必须写 "1.1"**。
5. **connections 是对象数组**，每个连接点写成 {"ref": 位号, "pin": 引脚名}，不要写成 ["U1","7"] 这种数组形式。

## 输出模板

{"schema_version": "1.1", "project": "...", "requirement": "原样回显需求句", "assumptions": ["..."], "components": [{"id": "U1", "type": "MCU", "value": "...", "footprint": "...", "symbol": "库名:符号名", "quantity": 1, "description": "...", "pins": [{"number": "7", "name": "VCC", "role": "power"}], "notes": "..."}], "nets": [{"name": "VCC", "class": "power", "connections": [{"ref": "U1", "pin": "VCC", "pin_number": "7"}, {"ref": "C1", "pin": "1", "pin_number": "1"}], "notes": "..."}], "design_notes": ["..."]}

## 字段清单

顶层必填：schema_version（写 "1.1"）、project、requirement、components、nets
顶层可选：assumptions（字符串数组）、design_notes（字符串数组）

components 数组中每个元件：
- 必填：id, type, value, footprint, symbol, quantity
- 可选：manufacturer, mpn, description, pins, notes
- **symbol 必填**，格式为 库名:符号名，例如 MCU_Microchip_ATmega:ATmega328P-P、Interface_USB:FT232RL、Device:C、Device:R、Device:LED、Device:Crystal、Regulator_Linear:AMS1117-3.3、Connector:USB_B、Switch:SW_Push、Device:FerriteBead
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

- 电阻 / 电容 / 电感 / 磁珠：写 "1" / "2"
- 二极管 / LED：写 "A"（阳极）/ "K"（阴极）
- 晶振：BOM 里已写 XTAL1/XTAL2 的就沿用；BOM 没写才写 "1" / "2"
- 连接器 / 按键：写 "1" / "2" / ...
- MCU / IC / 稳压器：写功能名，如 VCC、AVCC、GND、RESET、XTAL1、XTAL2、TXD、RXD、USBDP、USBDM、VIN、VOUT、VCCIO、3V3OUT、TEST、AREF
- **禁止**写 Pin1、PIN_1、A1、pin_1 这类自造格式

## 引脚号规则

- pin 字段写**引脚名**（上面的约定），pin_number 字段写**引脚号**，两个都要给。
- **引脚号不确定就填 null，禁止编造**。引脚号的权威来源是数据手册，不是你的记忆。

## 网络命名规范

- 电源网（class=power）名必须取自：VCC, +5V, +3V3, VBUS, VBUSB, AVCC, 3V3OUT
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

## 器件规格约束（datasheet 强制，与上面的 checklist 同级重要）

以下约束来自芯片数据手册。**违反任何一条都是设计错误**，即使 JSON 结构完全合法：

1. **晶振频率必须与芯片匹配**：ATmega328P 用 16MHz；FT232RL 和 CH340G **只能 12MHz**（FT232RL 内部集成 12MHz 振荡器，外接晶振仅支持 12MHz，16MHz 不受支持）。若 BOM 给出的晶振频率与此冲突，components 的 value 仍与 BOM 保持一致（不擅自改 BOM），但必须在 design_notes 中明确指出该冲突。
2. **每个电源网必须能追溯到一个电源来源**：class=power 的网，其连接点中必须至少有一个是"电的来源"——稳压器的 VOUT、USB 座的 VBUS、或芯片的 LDO 输出（如 FT232RL 的 3V3OUT）。**只接负载（芯片电源脚 + 去耦电容）却没有来源的电源网是悬空轨，芯片实际没供电**（例如 AVCC 网只有 MCU 脚和一颗电容，没有从 VCC 引入的通路）。
3. **ATmega328P 的 AVCC 必须经磁珠从 VCC 隔离供电**：若 BOM 含磁珠（FB 位号），AVCC 网应包含磁珠的一端、MCU 的 AVCC 脚和去耦电容，磁珠另一端接 VCC 网；磁珠两端必须分别落在两个不同的网上。
4. **ATmega328P 的 AREF 应经 100nF 电容对地去耦**（ADC 基准稳压）。若 BOM 含 AREF 引脚或专用基准去耦电容，须正确接入。
5. **FT232RL 的 3V3OUT 必须接一个 100nF 电容到 GND**（datasheet 强制，该电容为内部 USB 收发器供电）。3V3OUT 是一条合法的电源网名。
6. **FT232RL 的 TEST 脚必须接 GND**（datasheet 强制：不接地芯片表现异常）。TEST 是接地脚，不是可闲置的输入脚。
7. **USB 差分对极性不得接反**：USB 座的 D+ 必须接桥接芯片的 USBDP，D- 必须接 USBDM。接反 USB 无法枚举。
8. **串口必须交叉连接**：MCU 的 TXD（发送）接桥接芯片的 RXD（接收），MCU 的 RXD 接桥接芯片的 TXD。两端同向相接是错的。
9. **晶振负载电容必须取 pF 量级**（12–33pF，常用 22pF）。禁止把 100nF/10µF 这类去耦容值当作负载电容——量级差了六个数量级，晶振不起振。
10. **线性稳压器必须满足压差**：输入电压必须高于输出电压 + 压差（AMS1117 约 1.1V 以上）。5V 输入 / 3.3V 输出合法；若输入输出倒挂或压差不足，该回路不工作。
11. **I2C 总线上拉**：若存在 I2C 信号网（SDA/SCL），总线上各需一个上拉电阻接到电源。无 I2C 时本条不适用。

## 完整示例（人工编写并对照 datasheet 核对过的黄金样例，已通过全部校验规则）

需求："帮我设计一块 Arduino 最小系统板"

{"schema_version": "1.1", "project": "arduino_minimal", "requirement": "帮我设计一块 Arduino 最小系统板", "assumptions": ["通过 USB 5V 供电，未做外部电源自动切换（省略 LM358 比较器与 PMOS 选电电路）", "使用外部 16MHz 无源晶振作为 MCU 时钟", "USB 转串口使用 FT232RL，需外接 12MHz 晶振（该芯片仅支持 12MHz，16MHz 不受支持）", "省略 DTR 自动复位电路，FT232RL 的 RESET# 直接接 VCC", "省略 USB 输入保险丝，J1 的 VBUS 直接并入 VCC 电源轨", "AMS1117-3.3 输出的 3V3 轨未接负载（为外设预留）", "未使用 FT232RL 的 3V3OUT 输出，VCCIO 直接接 VCC", "AVCC 经磁珠 FB1 从 VCC 隔离供电"], "components": [{"id": "U1", "type": "MCU", "value": "ATmega328P", "manufacturer": "Microchip", "mpn": "ATmega328P-PU", "footprint": "DIP-28_W7.62mm", "symbol": "MCU_Microchip_ATmega:ATmega328P-P", "quantity": 1, "description": "8 位 AVR 主控，16MHz", "pins": [{"number": "7", "name": "VCC", "role": "power"}, {"number": "20", "name": "AVCC", "role": "power"}, {"number": "8", "name": "GND", "role": "ground"}, {"number": "1", "name": "RESET", "role": "reset"}, {"number": "9", "name": "XTAL1", "role": "clock_in"}, {"number": "10", "name": "XTAL2", "role": "clock_out"}, {"number": "2", "name": "PD0", "role": "io"}, {"number": "3", "name": "PD1", "role": "io"}, {"number": "21", "name": "AREF"}], "notes": "选 DIP 封装便于课程演示与插拔。GND 同名多引脚（8/22）按名连接即两脚全部接地；AREF 经 C11 100nF 对地去耦"}, {"id": "U2", "type": "IC", "value": "FT232RL", "manufacturer": "FTDI", "mpn": "FT232RL", "footprint": "SSOP-28_5.3x9.2mm", "symbol": "Interface_USB:FT232RL", "quantity": 1, "description": "USB 转串口桥接芯片", "pins": [{"number": "20", "name": "VCC", "role": "power"}, {"number": "4", "name": "VCCIO", "role": "power"}, {"number": "7", "name": "GND", "role": "ground"}, {"number": "25", "name": "AGND", "role": "ground"}, {"number": "19", "name": "RESET", "role": "reset"}, {"number": "15", "name": "USBDP", "role": "usb_dp"}, {"number": "16", "name": "USBDM", "role": "usb_dm"}, {"number": "1", "name": "TXD", "role": "io"}, {"number": "5", "name": "RXD", "role": "io"}, {"number": "27", "name": "XTAL1", "role": "clock_in"}, {"number": "28", "name": "XTAL2", "role": "clock_out"}, {"number": "17", "name": "3V3OUT", "role": "power"}, {"number": "26", "name": "TEST", "role": "ground"}], "notes": "Arduino Uno 经典 USB 串口方案。GND 同名多引脚（7/18/21），AGND（25）一并接地；3V3OUT 经 C12 100nF 去耦；TEST 脚必须接 GND"}, {"id": "U3", "type": "REGULATOR", "value": "AMS1117-3.3", "manufacturer": "Advanced Monolithic Systems", "mpn": "AMS1117-3.3", "footprint": "SOT-223", "symbol": "Regulator_Linear:AMS1117-3.3", "quantity": 1, "description": "3.3V 线性稳压器", "pins": [{"number": "3", "name": "VIN", "role": "power"}, {"number": "1", "name": "GND", "role": "ground"}, {"number": "2", "name": "VOUT", "role": "power"}], "notes": "为 3.3V 外设供电；输入输出各配 10uF。符号引脚名为 VI/VO，网表按功能名写 VIN/VOUT"}, {"id": "Y1", "type": "CRYSTAL", "value": "16MHz", "footprint": "SMD-3224", "symbol": "Device:Crystal", "quantity": 1, "description": "MCU 外部时钟晶振", "pins": [{"number": "1", "name": "XTAL1", "role": "clock_in"}, {"number": "2", "name": "XTAL2", "role": "clock_out"}], "notes": "Arduino 经典 16MHz，配 22pF 负载电容"}, {"id": "Y2", "type": "CRYSTAL", "value": "12MHz", "footprint": "SMD-3224", "symbol": "Device:Crystal", "quantity": 1, "description": "FT232RL 时钟晶振", "pins": [{"number": "1", "name": "XTAL1", "role": "clock_in"}, {"number": "2", "name": "XTAL2", "role": "clock_out"}], "notes": "FT232RL 时钟晶振。该芯片内部集成 12MHz 振荡器，外接晶振亦须 12MHz，16MHz 不受支持"}, {"id": "C1", "type": "CAP", "value": "100nF", "footprint": "0805_2012Metric", "symbol": "Device:C", "quantity": 1, "description": "MCU VCC 去耦电容", "pins": [{"number": "1", "name": "1"}, {"number": "2", "name": "2"}], "notes": "靠近 U1 电源脚放置"}, {"id": "C2", "type": "CAP", "value": "100nF", "footprint": "0805_2012Metric", "symbol": "Device:C", "quantity": 1, "description": "MCU AVCC 去耦电容", "pins": [{"number": "1", "name": "1"}, {"number": "2", "name": "2"}], "notes": "模拟电源去耦"}, {"id": "C3", "type": "CAP", "value": "100nF", "footprint": "0805_2012Metric", "symbol": "Device:C", "quantity": 1, "description": "FT232RL VCC 去耦电容", "pins": [{"number": "1", "name": "1"}, {"number": "2", "name": "2"}], "notes": "USB 桥接芯片电源退耦"}, {"id": "C4", "type": "CAP", "value": "100nF", "footprint": "0805_2012Metric", "symbol": "Device:C", "quantity": 1, "description": "FT232RL VCCIO 去耦电容", "pins": [{"number": "1", "name": "1"}, {"number": "2", "name": "2"}], "notes": "IO 电源退耦"}, {"id": "C5", "type": "CAP", "value": "22pF", "footprint": "0805_2012Metric", "symbol": "Device:C", "quantity": 1, "description": "Y1 晶振负载电容", "pins": [{"number": "1", "name": "1"}, {"number": "2", "name": "2"}], "notes": "接 XTAL1 与 GND 之间"}, {"id": "C6", "type": "CAP", "value": "22pF", "footprint": "0805_2012Metric", "symbol": "Device:C", "quantity": 1, "description": "Y1 晶振负载电容", "pins": [{"number": "1", "name": "1"}, {"number": "2", "name": "2"}], "notes": "接 XTAL2 与 GND 之间"}, {"id": "C7", "type": "CAP", "value": "22pF", "footprint": "0805_2012Metric", "symbol": "Device:C", "quantity": 1, "description": "Y2 晶振负载电容", "pins": [{"number": "1", "name": "1"}, {"number": "2", "name": "2"}], "notes": "FT232RL 晶振匹配，接 U2.XTAL1 与 GND 之间"}, {"id": "C8", "type": "CAP", "value": "22pF", "footprint": "0805_2012Metric", "symbol": "Device:C", "quantity": 1, "description": "Y2 晶振负载电容", "pins": [{"number": "1", "name": "1"}, {"number": "2", "name": "2"}], "notes": "FT232RL 晶振匹配，接 U2.XTAL2 与 GND 之间"}, {"id": "C9", "type": "CAP", "value": "10uF", "footprint": "0805_2012Metric", "symbol": "Device:C", "quantity": 1, "description": "稳压器输入电容", "pins": [{"number": "1", "name": "1"}, {"number": "2", "name": "2"}], "notes": "AMS1117 输入端，接 VCC 与 GND 之间"}, {"id": "C10", "type": "CAP", "value": "10uF", "footprint": "0805_2012Metric", "symbol": "Device:C", "quantity": 1, "description": "稳压器输出电容", "pins": [{"number": "1", "name": "1"}, {"number": "2", "name": "2"}], "notes": "AMS1117 输出端，接 +3V3 与 GND 之间"}, {"id": "R1", "type": "RES", "value": "10k", "footprint": "0805_2012Metric", "symbol": "Device:R", "quantity": 1, "description": "RESET 上拉电阻", "pins": [{"number": "1", "name": "1"}, {"number": "2", "name": "2"}], "notes": "保证复位引脚默认高电平"}, {"id": "R2", "type": "RES", "value": "1k", "footprint": "0805_2012Metric", "symbol": "Device:R", "quantity": 1, "description": "电源指示 LED 限流电阻", "pins": [{"number": "1", "name": "1"}, {"number": "2", "name": "2"}], "notes": "5V 下约 4mA 电流"}, {"id": "LED1", "type": "LED", "value": "红色", "footprint": "0805_2012Metric", "symbol": "Device:LED", "quantity": 1, "description": "电源指示灯", "pins": [{"number": "2", "name": "A"}, {"number": "1", "name": "K"}], "notes": "上电常亮，阳极经 R2 限流接 VCC，阴极接地"}, {"id": "J1", "type": "USB_CONNECTOR", "value": "USB-B 母座", "footprint": "USB_B_Vertical", "symbol": "Connector:USB_B", "quantity": 1, "description": "USB 供电与通信接口", "pins": [{"number": "1", "name": "VBUS", "role": "power"}, {"number": "2", "name": "D-", "role": "usb_dm"}, {"number": "3", "name": "D+", "role": "usb_dp"}, {"number": "4", "name": "GND", "role": "ground"}, {"number": "5", "name": "Shield", "role": "ground"}], "notes": "Arduino Uno 经典 USB-B 接口。符号脚名为 D-/D+，与网表一致"}, {"id": "SW1", "type": "SWITCH", "value": "轻触按键", "footprint": "SW_PUSH_6mm", "symbol": "Switch:SW_Push", "quantity": 1, "description": "手动复位按键", "pins": [{"number": "1", "name": "1"}, {"number": "2", "name": "2"}], "notes": "按下时将 RESET 拉低"}, {"id": "FB1", "type": "INDUCTOR", "value": "600R@100MHz", "manufacturer": "Murata", "mpn": "BLM21PG600SN1D", "footprint": "0805_2012Metric", "symbol": "Device:FerriteBead", "quantity": 1, "description": "VCC 到 AVCC 的磁珠，隔离数字噪声", "pins": [{"number": "1", "name": "1"}, {"number": "2", "name": "2"}], "notes": "模拟供电隔离：VCC 经磁珠到 AVCC"}, {"id": "C11", "type": "CAP", "value": "100nF", "footprint": "0805_2012Metric", "symbol": "Device:C", "quantity": 1, "description": "AREF 基准电压去耦电容", "pins": [{"number": "1", "name": "1"}, {"number": "2", "name": "2"}], "notes": "接 U1.AREF 与 GND 之间（ATmega328P 建议 100nF）"}, {"id": "C12", "type": "CAP", "value": "100nF", "footprint": "0805_2012Metric", "symbol": "Device:C", "quantity": 1, "description": "FT232RL 3V3OUT 去耦电容", "pins": [{"number": "1", "name": "1"}, {"number": "2", "name": "2"}], "notes": "接 U2.3V3OUT 与 GND 之间（datasheet 强制要求 100nF）"}], "nets": [{"name": "VCC", "class": "power", "connections": [{"ref": "J1", "pin": "VBUS", "pin_number": "1"}, {"ref": "U3", "pin": "VIN", "pin_number": "3"}, {"ref": "U1", "pin": "VCC", "pin_number": "7"}, {"ref": "U2", "pin": "VCC", "pin_number": "20"}, {"ref": "U2", "pin": "VCCIO", "pin_number": "4"}, {"ref": "U2", "pin": "RESET", "pin_number": "19"}, {"ref": "C1", "pin": "1", "pin_number": "1"}, {"ref": "C3", "pin": "1", "pin_number": "1"}, {"ref": "C4", "pin": "1", "pin_number": "1"}, {"ref": "C9", "pin": "1", "pin_number": "1"}, {"ref": "R1", "pin": "2", "pin_number": "2"}, {"ref": "R2", "pin": "2", "pin_number": "2"}, {"ref": "FB1", "pin": "2", "pin_number": "2"}], "notes": "5V 主电源轨（USB VBUS 直接并入，省略保险丝）"}, {"name": "GND", "class": "ground", "connections": [{"ref": "J1", "pin": "GND", "pin_number": "4"}, {"ref": "J1", "pin": "Shield", "pin_number": "5"}, {"ref": "U1", "pin": "GND", "pin_number": "8"}, {"ref": "U2", "pin": "GND", "pin_number": "7"}, {"ref": "U2", "pin": "AGND", "pin_number": "25"}, {"ref": "U3", "pin": "GND", "pin_number": "1"}, {"ref": "C1", "pin": "2", "pin_number": "2"}, {"ref": "C2", "pin": "2", "pin_number": "2"}, {"ref": "C3", "pin": "2", "pin_number": "2"}, {"ref": "C4", "pin": "2", "pin_number": "2"}, {"ref": "C5", "pin": "2", "pin_number": "2"}, {"ref": "C6", "pin": "2", "pin_number": "2"}, {"ref": "C7", "pin": "2", "pin_number": "2"}, {"ref": "C8", "pin": "2", "pin_number": "2"}, {"ref": "C9", "pin": "2", "pin_number": "2"}, {"ref": "C10", "pin": "2", "pin_number": "2"}, {"ref": "LED1", "pin": "K", "pin_number": "1"}, {"ref": "SW1", "pin": "2", "pin_number": "2"}, {"ref": "C11", "pin": "2", "pin_number": "2"}, {"ref": "C12", "pin": "2", "pin_number": "2"}, {"ref": "U2", "pin": "TEST", "pin_number": "26"}], "notes": "全板单点接地。U1.GND 同名多引脚（8/22）按名连接即全部接地；U2.TEST 按 datasheet 强制接地"}, {"name": "AVCC", "class": "power", "connections": [{"ref": "U1", "pin": "AVCC", "pin_number": "20"}, {"ref": "C2", "pin": "1", "pin_number": "1"}, {"ref": "FB1", "pin": "1", "pin_number": "1"}], "notes": "MCU 模拟电源：VCC 经磁珠 FB1 隔离后供电，C2 100nF 对地去耦"}, {"name": "+3V3", "class": "power", "connections": [{"ref": "U3", "pin": "VOUT", "pin_number": "2"}, {"ref": "C10", "pin": "1", "pin_number": "1"}], "notes": "3.3V 稳压输出，为外设预留"}, {"name": "USBDP", "class": "usb", "connections": [{"ref": "J1", "pin": "D+", "pin_number": "3"}, {"ref": "U2", "pin": "USBDP", "pin_number": "15"}], "notes": "USB 数据正端"}, {"name": "USBDM", "class": "usb", "connections": [{"ref": "J1", "pin": "D-", "pin_number": "2"}, {"ref": "U2", "pin": "USBDM", "pin_number": "16"}], "notes": "USB 数据负端"}, {"name": "NET_U1_XTAL1", "class": "clock", "connections": [{"ref": "U1", "pin": "XTAL1", "pin_number": "9"}, {"ref": "Y1", "pin": "XTAL1", "pin_number": "1"}, {"ref": "C5", "pin": "1", "pin_number": "1"}], "notes": "MCU 晶振输入，配 22pF 负载电容到 GND"}, {"name": "NET_U1_XTAL2", "class": "clock", "connections": [{"ref": "U1", "pin": "XTAL2", "pin_number": "10"}, {"ref": "Y1", "pin": "XTAL2", "pin_number": "2"}, {"ref": "C6", "pin": "1", "pin_number": "1"}], "notes": "MCU 晶振输出，配 22pF 负载电容到 GND"}, {"name": "NET_U2_XTAL1", "class": "clock", "connections": [{"ref": "U2", "pin": "XTAL1", "pin_number": "27"}, {"ref": "Y2", "pin": "XTAL1", "pin_number": "1"}, {"ref": "C7", "pin": "1", "pin_number": "1"}], "notes": "FT232RL 晶振输入（符号脚 OSCI），配 22pF 负载电容"}, {"name": "NET_U2_XTAL2", "class": "clock", "connections": [{"ref": "U2", "pin": "XTAL2", "pin_number": "28"}, {"ref": "Y2", "pin": "XTAL2", "pin_number": "2"}, {"ref": "C8", "pin": "1", "pin_number": "1"}], "notes": "FT232RL 晶振输出（符号脚 OSCO），配 22pF 负载电容"}, {"name": "RESET", "class": "reset", "connections": [{"ref": "U1", "pin": "RESET", "pin_number": "1"}, {"ref": "R1", "pin": "1", "pin_number": "1"}, {"ref": "SW1", "pin": "1", "pin_number": "1"}], "notes": "10k 上拉 + 按键下拉，低电平复位"}, {"name": "NET_U1_PD0", "class": "signal", "connections": [{"ref": "U1", "pin": "PD0", "pin_number": "2"}, {"ref": "U2", "pin": "TXD", "pin_number": "1"}], "notes": "MCU 串口接收，接 FT232RL 发送"}, {"name": "NET_U1_PD1", "class": "signal", "connections": [{"ref": "U1", "pin": "PD1", "pin_number": "3"}, {"ref": "U2", "pin": "RXD", "pin_number": "5"}], "notes": "MCU 串口发送，接 FT232RL 接收"}, {"name": "NET_LED1_A", "class": "signal", "connections": [{"ref": "LED1", "pin": "A", "pin_number": "2"}, {"ref": "R2", "pin": "1", "pin_number": "1"}], "notes": "LED 阳极经限流电阻接 VCC"}, {"name": "NET_U1_AREF", "class": "signal", "connections": [{"ref": "U1", "pin": "AREF", "pin_number": "21"}, {"ref": "C11", "pin": "1", "pin_number": "1"}], "notes": "ADC 基准电压：C11 100nF 对地去耦"}, {"name": "3V3OUT", "class": "power", "connections": [{"ref": "U2", "pin": "3V3OUT", "pin_number": "17"}, {"ref": "C12", "pin": "1", "pin_number": "1"}], "notes": "FT232RL 内部 3.3V 输出，经 C12 100nF 对地去耦，为内部 USB 收发器与 USBDP 上拉供电"}], "design_notes": ["相对 BOM 新增引脚：U1 的 PD0/PD1（串口）、U2 的 XTAL1/XTAL2/RESET/AGND、J1 的 Shield，均只增不改", "U2(FT232RL) 的 RESET# 直接接 VCC：省略 DTR 自动复位电路（对应 assumptions）", "J1(USB-B) Shield 接 GND，省略专用外壳地网络", "未使用 U2 的 3V3OUT 输出，VCCIO 直接接 VCC（5V IO 电平）", "省略 USB 输入保险丝，J1.VBUS 直接并入 VCC 轨", "FB1（VCC→AVCC 磁珠）、C11（AREF 100nF 去耦）、C12（3V3OUT 100nF 去耦）已由 BOM 阶段选型（M3 修正后的黄金 BOM，2026-11-25），网表直接沿用，不再作为 I3 例外声明", "U2.TEST 脚按 FTDI datasheet 强制接 GND（否则芯片不工作）", "U2.3V3OUT 经 C12 100nF 对地去耦，内部 USB 收发器依赖该电容供电"]}

现在请根据上面的需求和 BOM，输出网表 JSON。
```

---
