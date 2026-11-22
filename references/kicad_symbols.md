# KiCad 8 符号对照表与引脚命名约定

> 用途：M2 决策 A 的配套文档。网表提示词里的**引脚命名约定**以本表为准；
> `scripts/check_netlist.py` 的 N9 校验、支线 A 的引脚号反查以 `references/pin_aliases.json` 为准。
> 数据来源：`D:/KiCad8/share/kicad/symbols`（KiCad 8.0.9 官方符号库），经 `scripts/build_pin_map.py` 提取。

---

## 1. 网表用符号一览（样例集 C1–C6 覆盖）

| 网表元件 | KiCad 符号（`components[].symbol` 填这个） | 封装 | 说明 |
|---|---|---|---|
| U1 主控 | `MCU_Microchip_ATmega:ATmega328P-P` | DIP-28_W7.62mm | 注意符号名是 `ATmega328P-P`（带 `-P`），不是 `ATmega328P` 也不是 `-PU` |
| U2 USB 转串口 | `Interface_USB:FT232RL` | SSOP-28_5.3x9.2mm | Arduino Uno R3 原装方案 |
| U2' USB 转串口（C4） | `Interface_USB:CH340G` | SOP-16_3.9x9.9mm | CH340G 代替 FT232RL 时使用 |
| U3 稳压器 | `Regulator_Linear:AMS1117-3.3` | SOT-223 | 3.3V 输出 |
| Y1/Y2 晶振 | `Device:Crystal` | SMD-3224 | 16MHz 无源晶振 |
| C* 电容 | `Device:C` | 0805_2012Metric | 引脚名在库中为 `~`，网表按号写 `1`/`2` |
| R* 电阻 | `Device:R` | 0805_2012Metric | 同上 |
| LED* | `Device:LED` | 0805_2012Metric | 引脚 `A`（阳极，2 号）/ `K`（阴极，1 号） |
| J1 USB 座 | `Connector:USB_B` | USB_B_Vertical | 引脚 `VBUS`/`D-`/`D+`/`GND`/`Shield` |
| SW1 按键 | `Switch:SW_Push` | SW_PUSH_6mm | 引脚 `1`/`2` |
| ESP32 模组（C3） | `RF_Module:ESP32-WROOM-32` | — | 模组自带晶振，BOM 里通常没有 CRYSTAL |

> ⚠️ **符号名漂移是本项目已实测的风险**（见 `docs/kicad_integration_notes.md` R3）：
> `ATmega328P` ≠ `ATmega328P-P`。网表 `symbol` 字段必须与本表逐字一致。

---

## 2. 引脚命名约定（写进网表提示词的那张表）

**总规则：引脚名用功能名，不用库里的原始名，不用 `Pin1`/`PIN_1`/`A1` 这类自造格式。**

| 元件类型 | 引脚名写法 | 示例 |
|---|---|---|
| 电阻 / 电容 / 电感 | `1` / `2`（纯数字字符串） | `{"ref":"R2","pin":"1"}` |
| 二极管 / LED | `A`（阳极）/ `K`（阴极） | `{"ref":"LED1","pin":"K"}` |
| 晶振 | **沿用 BOM 已列引脚名**（黄金 BOM 为 `XTAL1`/`XTAL2`）；BOM 未列时才写 `1`/`2` | `{"ref":"Y1","pin":"XTAL1"}` |
| 连接器 / 按键 | `1` / `2` / … | `{"ref":"SW1","pin":"1"}` |
| MCU / IC / 稳压器 | 功能名：`VCC` `AVCC` `GND` `RESET` `XTAL1` `XTAL2` `TXD` `RXD` `USBDP` `USBDM` `VIN` `VOUT` `VCCIO` | `{"ref":"U1","pin":"XTAL1"}` |

> ⚠️ **第一原则：BOM 已列出的引脚名原样沿用（不变量 I2 优先于本表）。**
> 实测教训：黄金样例曾按上表把晶振写成 `1`/`2`，与 BOM 冻结的 `XTAL1`/`XTAL2` 冲突触发 I2——
> 契约（不改名）压倒约定（命名风格）。新增引脚才按本表命名。

**与 KiCad 原始引脚名的对应**（反查表已压缩为 功能名→引脚号，见 `pin_aliases.json`）：

| 符号 | 功能名 → 库内原始名 |
|---|---|
| ATmega328P-P | `RESET`→`~{RESET}/PC6`，`XTAL1`→`XTAL1/PB6`，`XTAL2`→`XTAL2/PB7` |
| FT232RL | `USBDP`→`USBD+`，`USBDM`→`USBD-`，`XTAL1`→`OSCI`，`XTAL2`→`OSCO`，`RESET`→`~{RESET}` |
| CH340G | `USBDP`→`UD+`，`USBDM`→`UD-`，`XTAL1`→`XI`，`XTAL2`→`XO` |
| AMS1117-3.3 | `VIN`→`VI`，`VOUT`→`VO` |
| R/C | `1`/`2` → 库内名为 `~`，**只能按引脚号区分** |

---

## 3. 同名多引脚（决策 A 规则 2）

同一符号内引脚名重复时，**按名连接 = 该名的全部引脚都连上**：

| 符号 | 同名引脚 | 引脚号 |
|---|---|---|
| ATmega328P-P | `GND` | 8、22 |
| FT232RL | `GND` | 7、18、21（另有 `AGND` 25） |
| ESP32-WROOM-32 | `GND` | 1、15、38、39 |

例：网表写 `{"ref":"U1","pin":"GND"}`，支线 A 画线时要把 8 和 22 **两个**脚都接到地网。

---

## 4. 已知坑（人工核对时重点看）

1. **ATmega328P 的 `VCC` 只有 1 个（7 号），`AVCC` 是 20 号**——两者都要接电源，别合并成一个网。
2. **`GND` 与 `AGND`**：Arduino 实际有模拟地/数字地之分；课程作业单点接地够用，但网表给 `AGND` 留了名字（I7）。
3. **FT232RL 的 3V3OUT 是输出**：内部 LDO 的 3.3V 输出，可给 VCCIO 供电；本黄金样例未使用（VCCIO 直接接 VCC）。
4. **USB_B 有 5 个脚**，`Shield`（5 号）是外壳地；最小系统板可只接 4 个，但 `symbol` 照常填 `Connector:USB_B`。
5. **CH340G 的晶振脚叫 `XI`/`XO`**，网表里仍写 `XTAL1`/`XTAL2`（功能名）。
