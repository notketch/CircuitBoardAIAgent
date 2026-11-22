# 网表提示词 v31（边际收益实验：v2 + 仅电气 checklist）

> **设计意图**：v3 的改动有四项（checklist / 引脚扩展规则 / 引脚号约束 / 黄金样例 few-shot）。
> 为测定**电气 checklist 单独的边际收益**，本版本 = v2 + checklist，**不加** few-shot、不加新格式约束。
> 与 v2、v3 的对比可以回答："电气知识到底贡献了多少"。

---

## 使用方式

- 把本文件中 `{{BOM_JSON}}` 替换为 BOM JSON 文本，`{{REQUIREMENT}}` 替换为需求句

---

## 提示词正文（v31）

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

## v31 的唯一改动（相对 v2）

| 改动 | 治 | 对应校验规则 |
|---|---|---|
| 连接级设计 checklist（E1-E10 的自然语言版） | N6/N7 | E1-E10 |

> 跑法：`python scripts/eval_netlist.py --version 31 --reps 10 --cases C1,C6 --tag marginal`
> 预期：L4 与 v2 持平（没加结构约束），L5 显著高于 v2（电气约束起效）。
