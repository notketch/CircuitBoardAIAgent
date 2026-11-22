# 网表生成提示词 v2（结构类约束，只治 N1–N5）

> **设计意图**：v2 相对 v1 **只改格式与引用规范，一个电气知识都不加**（与 M1 v2 同构）。
> 电气约束全部留给 v3，这样才能在报告里把"结构类贡献"与"内容类贡献"分开归因。

---

## 使用方式

- 把本文件中 `{{BOM_JSON}}` 替换为 BOM JSON 文本，`{{REQUIREMENT}}` 替换为需求句

---

## 提示词正文（v2）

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

## v2 的五个改动（相对 v1）

| 改动 | 治 |
|---|---|
| 「只输出 JSON 对象本身，不要输出解释、前言、后缀、Markdown 围栏」硬约束措辞 | N1 |
| 完整输出模板 + 「不要输出 schema 里没有的字段」 | N2 |
| `nets[].class` 的 7 类枚举原样列出 | N2 |
| 引脚命名约定表（无源件 1/2、二极管 A/K、MCU 功能名、禁止自造格式） | N3 |
| 「每个元件都必须出现在至少一个网中」+「一个引脚只能出现在一个网中」+「ref/pin 必须存在」 | N4/N5 |
