# M2 发布说明 · 网表 schema v1.0（发给支线 A / 支线 B）

> ## ⚠️ 2026-11-25 更新：schema 已升 v1.1，黄金样例已换修正版
>
> - **schema v1.1（纯放宽、向后兼容）**：位号正则新增 `FB` 前缀；电源网保留集新增 `3V3OUT`；
>   `schema_version` 改为 `enum: ["1.0","1.1"]`——**你们已基于 v1.0 写的解析器无需任何改动**。
>   详见 `schema/CHANGELOG.md` v1.1 条目。
> - **`examples/netlist_arduino_minimal.json` 已替换为 v1.1 修正版**：M3 人工核对发现旧版含 5 处
>   datasheet 级电气错误（FT232RL 配 16MHz 晶振、AVCC 无来源、AREF/3V3OUT/TEST 未处理）。
>   **请以修正版为准重跑契约测试**（旧版备份在 `experiments/m3_artifacts/netlist_golden_v1.0_before_fix.json`）。
>   新元件 FB1（`type=INDUCTOR` + `symbol=Device:FerriteBead`）、C11、C12；新引脚 AREF/3V3OUT/TEST。
> - **BOM schema 同步升 v1.0.1**（位号正则新增 `FB`，同为放宽）。

> 发布日期：2026-11-23 ｜ 发布人：主线 ｜ 状态：**v1.0 已定稿，请按本文档开发**

## 1. 发布包

| 文件 | 作用 | 你必须读吗 |
|---|---|---|
| `schema/netlist_schema.md` | **主文档**。人类可读的公共接口 | ✅ 必读 |
| `schema/netlist_schema.json` | 机器可判版本（draft 2020-12），写测试用 | ✅ 必读 |
| `schema/CHANGELOG.md` | 变更记录（含与任务清单初稿的 5 处差异） | ✅ 必读 |
| `examples/netlist_arduino_minimal.json` | **人工手写的黄金样例**，已通过全部校验规则 | ✅ 支线 A 做契约测试用 |
| `examples/bom_arduino_minimal.json` | 黄金 BOM（M1 产物） | 支线 A 输入 |
| `references/kicad_symbols.md` | 符号库名与引脚命名约定 | ✅ 支线 A 必读 |
| `references/pin_aliases.json` | 功能引脚名 → KiCad 引脚号反查表 | ✅ 支线 A 用 |
| `scripts/check_netlist.py` | 校验器（Schema + I1-I7 + E1-E10 + N9） | 支线 B 用 |

## 2. 给支线 A 的一句话（json_to_sch.py）

> 网表 schema v1.0 已定稿。`schema/netlist_schema.md` 是主文档，`schema/netlist_schema.json` 是机器可判版本，`examples/netlist_arduino_minimal.json` 是手写的黄金样例（已通过全部校验规则）。你的 `json_to_sch.py` 请严格按 schema 解析；连接点用**引脚名**定位（引脚号由你从 KiCad 符号库反查，同名引脚全部连上）；`nets[].class = power/ground` 的网络请用电源符号而非普通导线。发现字段不够用，请告诉我，我来统一改 schema，**不要自行增删字段**。

## 3. 给支线 B 的一句话（drc_loop.py）

> C-Lint 的 E1-E10 失败项可以直接转成给 LLM 的修正提示词，比 DRC 原始报错更语义化（"C3 的去耦电容没有接在 VCC 和 GND 之间" vs "Pin not connected"）。用法：`python scripts/check_netlist.py --json <网表> --bom <BOM> --only-fail`，把失败项原文贴进修正提示词即可。DRC 报错结构（你的 B1 结论）出来后，若需要额外字段，走 CHANGELOG 补 v1.1。

## 4. 盲测三连（收到请直接回答，答不上来 = 文档有洞，我当场补）

1. **同名多引脚怎么算？**（提示：ATmega328P 的 GND）
2. **无源元件引脚名叫什么？**（提示：电阻、LED）
3. **电源网要不要用 power symbol？**（提示：看哪个字段）

> 规矩：同一个问题第二次问就要回头补文档，而不是口头回答。

## 5. 接口纪律（与 M1 同一句式）

**本 schema 是全项目公共接口。请严格按文档解析；字段不够用请提需求给主线统一裁决，不要自行增删字段。**

## 6. 已知边界（v1.0 明确不做的）

- 不做 PCB 层叠/布线信息（那是 M4 之后的事）
- 不区分 `GND`/`AGND` 的实际单点接地位置（网表级只到"接到同一个地网"）
- `pin_number` 只是交叉校验字段，**权威来源永远是引脚名 + 符号库反查**
- ESP32 等模组的 BOM 里通常没有 `CRYSTAL`，此时 C-Lint 的 E5 自动跳过（规则有适用条件）
