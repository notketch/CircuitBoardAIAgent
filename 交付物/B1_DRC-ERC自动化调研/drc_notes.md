# DRC / ERC 自动化调研小结

> 支线 B · 任务 B1 · 负责人：其他模型（general-purpose）
> 产出物：本文档（`docs/drc_notes.md`）｜完成周：W2
> 验收标准：**能说明 DRC 自动化闭环的可行路径**
> 证据：本文档全部实测结论均由 `scripts/probe_erc.py` 与 `scripts/parity_probe.py` 复现，
> 原始数据在 `experiments/b1/`（`probe_report.json` / `parity_report.json` / `parity_selftest.json`）。
> 环境：KiCad **8.0.9**，路径 `D:\KiCad8\bin\kicad-cli.exe`。

---

## §0 结论先行

### 0.1 一句话结论

> **本项目的「DRC 检查闭环」= KiCad ERC（原理图电气规则检查）+ 网表保真校验（parity）双闸门闭环。**
> 命令是 `kicad-cli sch erc --format json --exit-code-violations`，**不是** `kicad-cli pcb drc`。

### 0.2 为什么不是 `pcb drc`

任务清单与课程 PPT 写的「DRC」，在 KiCad 里是**两码事**：

| 命令 | 检查对象 | 检查什么 | 本项目 |
|---|---|---|---|
| `kicad-cli pcb drc` | **PCB** | 走线间距、丝印重叠、层叠、孔径… | ❌ **本项目不产 PCB，没有检查对象** |
| `kicad-cli sch erc` | **原理图** | 电气规则：引脚未连、电源未驱动、驱动冲突… | ✅ **闭环建在这一条** |

**答辩标准回答**：
> 「任务书沿用了 EDA 行业的习惯说法，但 KiCad 的 DRC 是 **PCB** 设计规则检查；我们这个项目
> 产出的是**原理图**，对应的电气检查叫 **ERC**。所以我们的 DRC 闭环实际上是
> **ERC + 网表保真校验** 两道闸门——而且我们实测发现，只跑 ERC 是抓不住真正的电路错误的。」

### 0.3 ⭐ 核心判断：只跑 ERC 不够，必须配第二道闸门

M3 已实测（`docs/M3_report.md` §5）：KiCad ERC 对修正前后两份样例**判定几乎一致
（105 vs 112 条），5 处电气错误一条都没报**。

| 检查器 | 治什么 | 不治什么 |
|---|---|---|
| KiCad ERC | 「**连上了没有**」 | 「**接对了没有**」 |
| C-Lint（`check_netlist.py`） | JSON **内部**的结构与电气一致性 | 连接**语义**是否正确 |
| H-Lint（`hlint.py`） | 人工数电知识（datasheet 级） | 生成器有没有忠实翻译 |

所以闭环是**四道闸门串联**，本文档只负责其中最末端的两道：

```
网表 JSON ──生成──> .kicad_sch ──┬─> 【闸门1 ERC】  治「连上了没有」
                                 └─> 【闸门2 parity】治「接对了没有」
                                          ↓
                              违规三层分层（L1 布线 / L2 电气 / L3 意图）
                                          ↓
                              L2 / L3 → LLM 改网表 → 重生成 → 再检查
```

### 0.4 ⚠️ 本文档对 B1 原计划的两处自我修正

B1 执行计划（2026-11-25）里有两处乐观判断，已被 2026-11-27 与本次实测**推翻**，本节先纠正：

| 原计划原文 | 实测结论 | 修正位置 |
|---|---|---|
| §0.2「72 条 `pin_not_connected` **不是网表错误**，而是布线/坐标层产物」 | **对局部成立、对全局不成立**。精确归因：**41 条** = 5 个 `class ∈ {power,ground}` 的网络**整网一条 wire 都没画**（生成器对该分支空实现）；**31 条** = 源 JSON 未声明的闲置引脚**缺 `no_connect`**。合计 72 ✅ 闭合 | §5.1 / §6.4 |
| §1.6「在黄金样例上 parity **应当判定一致**」 | **推翻**。黄金图实测 parity **不通过**：覆盖率仅 **28/68 = 41.2%**（含几何口径 29/68 = 42.6%） | §6.5 / §6.7 |

> **这不是坏消息，是最好的实证素材**：它正好证明了「四道闸门缺一不可」——
> 只跑 ERC 会拿到 89 条看起来很严重的违规，**但其中 0 条是网表语义错**，
> 全部是生成器布线问题。如果不做 parity 分层，LLM 会被派去修一个它根本修不了的东西。

---

## §1 `kicad-cli` 能力清单 + ERC/DRC 适用边界

### 1.1 `sch` 子命令只有两个

```
kicad-cli sch {erc,export}
  erc     Runs the Electrical Rules Check (ERC) on the schematic and creates a report
  export  Export utilities (netlist, bom, svg, pdf, ...)
```

**KiCad 8 的 `kicad-cli` 没有任何建图能力**（`eeschema` 无 Python API），
原理图只能靠写 `.kicad_sch` 文件生成——那是支线 A 的事，B 只消费。

### 1.2 全命令适用性速查

| 命令 | 作用 | 本项目适用性 |
|---|---|---|
| `kicad-cli sch erc` | 原理图**电气规则检查**，可出 JSON 报告 | ✅ **闭环的地基** |
| `kicad-cli sch export netlist` | 导出网表（kicadsexpr / kicadxml / cadstar / orcadpcb2 / spice / spicemodel） | ✅ **parity 的原料**（用 `kicadxml`） |
| `kicad-cli sch export bom` | 导出物料表 | ✅ 备查 |
| `kicad-cli sch export svg` / `pdf` | 导出图 / PDF | ✅ 报告插图用 |
| `kicad-cli pcb drc` | **PCB** 设计规则检查 | ❌ **本项目不产 PCB** |
| `kicad-cli pcb export gerbers` / `render` / `drill` | PCB 相关导出 | ❌ 同上 |
| `kicad-cli api-server` | IPC 接口 | ❌ **KiCad 8/10 均不存在**（A1 已实测） |
| `kicad-cli sch export spice` | SPICE 网表 | ⬜ 本项目不用 |

### 1.3 与 A 支线结论的对齐

A1（`docs/kicad_integration_notes.md` §1.2）已给出同向提醒，本文档实测复核**完全一致**：
**ERC ≠ DRC，闭环对象必须分清**。B2 的计划标题已据此写成「ERC 闭环 + 网表保真闸门」。

---

## §2 CLI 选项矩阵

```
kicad-cli sch erc [OPTIONS] INPUT_FILE

  -o, --output FILE           输出文件（默认空 = 不写文件）
      --format {json|report}  报告格式，默认 report
      --units {in,mm,mils}    报告单位，默认 mm
      --severity-all          报告全部违规
      --severity-error        报告 error 级
      --severity-warning      报告 warning 级
      --severity-exclusions   报告被排除的违规
      --exit-code-violations  有违规时返回非零退出码
  -D, --define-var KEY=VALUE 覆盖/新增项目变量
```

| 选项 | 闭环中的作用 | 坑 |
|---|---|---|
| `--format json` | ⭐ **必须** | 无 |
| `--exit-code-violations` | ⭐ **必须** | 不加则**退出码恒为 0**，闸门完全失效（§4.1） |
| `--severity-*` | ⚠️ **不可靠** | **只影响控制台计数，不影响 JSON 内容**（§3.3 坑 ③）。过滤必须自己做 |
| `--units` | 可选 | 只改单位标签，**不修正 JSON 的 100 倍缩放**（§3.3 坑 ④） |
| `--define-var` | 可选 | 注入项目变量，配合 `.kicad_pro` 的 `${VAR}` 使用 |
| `--severity-exclusions` | 可选 | 报告被手动标记为「排除」的违规，适合看「曾经忽略过什么」 |
| `-o` | **建议给** | 不给则只打印到 stdout；**注意：无违规时 KiCad 可能根本不写文件**（§3.2 容错） |

---

## §3 ERC JSON 报告结构 + 解析契约 ✅ 已实测

### 3.1 报告结构

```jsonc
{
  "$schema": "https://schemas.kicad.org/erc.v1.json",
  "coordinate_units": "mm",
  "date": "2026-11-25T23:44:46+0800",
  "kicad_version": "8.0.9",
  "sheets": [
    {
      "path": "/",
      "uuid_path": "/840bad38-7477-4a13-8d5b-500b0a1b2291",
      "violations": [
        {
          "type": "pin_not_connected",      // 违规类型，§5 有全表
          "severity": "error",               // error | warning
          "description": "引脚未连接",
          "items": [
            {
              "description": "Symbol U1 引脚 7 [VCC, 电源输入, 图线]",
              "pos": { "x": 2.3368, "y": 0.254 },
              "uuid": "c4bd1d3e-d1d7-4394-975d-9c3bdf05c42f"
            }
          ]
        }
      ]
    }
  ],
  "source": "golden_v11.kicad_sch"
}
```

> 注：官方 schema（`schemas.kicad.org/erc.v1.json`）还定义了 `included_severities`、
> `ignored_checks`、`Violation.excluded` 三个字段，但 **KiCad 8.0.9 实际不输出**，parser 不可依赖。
> schema 也**没有**给出 `type` 的枚举，权威枚举来自源码 `eeschema/erc_settings.h`（§5）。

### 3.2 解析契约（给 B2）

```
输入：ERC JSON 文件路径
输出：[{ type, severity, ref, pin, pin_name, description }]

主键：ref.pin
    从 items[].description 解析 "Symbol <REF> 引脚 <N> [ ... ]"
    例： "Symbol U1 引脚 7 [VCC, 电源输入, 图线]"  →  ref="U1", pin="7", pin_name="VCC"

容错：
  - 报告文件不存在（无违规时 KiCad 可能不写文件）→ 返回 []，不抛异常
  - items 为空 → 该条违规只记 type / description
  - 同一 ref+pin 出现在多条违规里 → 去重保留最严重的一条
```

**现成实现**：`scripts/probe_erc.py::parse_json_report()`（第 87 行）——B2 可直接继承，
只需再加「按 severity 过滤」+「抽 ref.pin」两步。

### 3.3 四个坑 ✅ 全部实测复现

| # | 坑 | 现象 | 正确做法 |
|---|---|---|---|
| ① | **缺工程文件 → 假告警** | 裸 `.kicad_sch` 跑 ERC 报 `lib_symbol_issues`（"当前配置不包含库 'Device'"）；补齐后**大部分消除，但不一定归零** | 同目录放 **`.kicad_pro`** + **`sym-lib-table`** |
| ①-b | ⚠️ **口径细化（主线 2026-11-27 复核）** | 在 `golden_v11.kicad_sch` 上实测三段：**裸跑 112**（89 error + 23 warning 全是 `lib_symbol_issues`）→ **补齐工程文件 90**（89 error + **1** warning「符号 `ATmega328P-P` 已被更改」，**不归零**）→ **再 ignore `lib_symbol_issues` 才 89 全 error**。且 `erc.rule_severities` 必须写在 `.kicad_pro` **顶层** `"erc"` 下，写进 `"schematic":{"erc":...}` **不生效** | 报告统一写「89 条 error」，勿写「补齐工程文件后归零」 |
| ② | **库表占位符不解析** | 模板 `sym-lib-table` 写的是 `${KICAD8_SYMBOL_DIR}`，**CLI 环境下不展开** → 符号库同样找不到 | 替换成绝对路径 `D:/KiCad8/share/kicad/symbols` |
| ③ | **`--severity-*` 对 JSON 无效** | `--severity-error` 时控制台报「发现 89 条违规项」，**JSON 里仍是 90 条**（那条 warning 也在） | **自己在 parser 里按 `severity` 过滤**；别用 CLI 计数做判断 |
| ④ | **JSON 坐标小 100 倍** | 同一引脚 SW1.2：`.rpt` 写 `@(233.6800 mm, 25.4000 mm)`，JSON 写 `x: 2.3368`（= 233.68 ÷ 100）；`--units in/mils` 下比例**不变**（0.092 in / 92.0 mils，同样 ÷100） | **JSON 的 `pos` 不可信**；用 `items[].description` 定位；`.rpt` 坐标与 `.kicad_sch` 实际坐标**一致** |

**最小可用工程文件**（缺了它就会有坑 ①）：

```jsonc
{
  "board": {}, "meta": {"filename": "probe.kicad_pro", "version": 1},
  "net_settings": {}, "pcbnew": {}, "schematic": {},
  "sheets": [], "text_variables": {}
}
```

**符号库表**（坑 ② 的修法，226 行）：

```
# 从 D:\KiCad8\share\kicad\template\sym-lib-table 复制，然后：
sed -i 's|\${KICAD8_SYMBOL_DIR}|D:/KiCad8/share/kicad/symbols|g' sym-lib-table
```

> 两份文件的构造逻辑已封装为 `scripts/probe_erc.py::make_workspace()`（第 63 行），B2 直接调用。

### 3.4 ⭐ `.kicad_pro` 的 ERC 规则键名（实测）

`rule_severities` 的键名 **== ERC JSON 报告的 `type` 字段值**（实测 4/4 命中）：

| 键名 | 实测结果 |
|---|---|
| `pin_not_connected` | ✅ 生效（72 条 → 0） |
| `power_pin_not_driven` | ✅ 生效（11 条 → 0） |
| `pin_not_driven` | ✅ 生效（6 条 → 0） |
| `lib_symbol_issues` | ✅ 生效（1 条 → 0） |
| `symbol_library_issues`（猜测名） | ❌ **无效**，被静默忽略 |

> ⚠️ **未知键名被静默忽略、不报错**——写错键名不会有任何提示，只会「没效果」。

### 3.5 ⚠️ `rule_severities` 必须写在顶层 `"erc"` 节点

```jsonc
{
  "erc": {                                    ✅ 生效
    "rule_severities": { "lib_symbol_issues": "ignore" }
  }
}
```
```jsonc
{
  "schematic": {
    "erc": { "rule_severities": { ... } }     ❌ 不生效（实测仍为 90 条）
  }
}
```

---

## §4 退出码语义 + 闸门控制流 ✅ 已实测

### 4.1 退出码三态

| 退出码 | 含义 | 闭环里的动作 |
|---|---|---|
| **0** | 成功，且无违规 | ✅ **PASS**，闭环结束 |
| **3** | **加载失败**（文件缺失 / 不可解析） | ❌ **中止并报警**：这是生成器坏了，不是有错要修 |
| **5** | 有违规（**仅当传了 `--exit-code-violations`**） | 进入「解析 → 分层 → 修正 → 重生成」 |

> ⚠️ 不传 `--exit-code-violations` 时退出码**恒为 0**。
> ⚠️ **坑**：早期若把 3 当成「还有错」，会陷入无意义重试；反之若不检查退出码、
> 只看 JSON 有没有内容，无违规时 KiCad 根本不写文件 → parser 拿到「文件不存在」→ 同样误判。

### 4.2 闭环控制流

```
生成 .kicad_sch
   ↓
kicad-cli sch erc --format json --exit-code-violations --output erc.json <sch>
   ↓
退出码 == 3 ? ──是──> 中止（生成器坏了，报警，不进修正循环）
   │ 否
退出码 == 0 ? ──是──> PASS ✅（并跑一次 parity 确认真的一致）
   │ 否
解析 erc.json（自己按 severity 过滤）──> 按 §5 三层归属分流
   ↓
L1（布线层）──> 不可自动修 ──> 记录 + 标记「需人工/改生成器」，不喂 LLM
L2 / L3 ─────> 转成修正提示词 → 改网表 JSON → 重生成 → 回到开头
```

### 4.3 推荐 `.kicad_pro` 配置

```jsonc
{
  "erc": {
    "rule_severities": {
      "lib_symbol_issues": "ignore",   // 纯噪声（符号库版本差异），实测生效
      "endpoint_off_grid": "ignore"    // 栅格告警对本项目无意义（坐标由 coord_transform 保证）
    }
  }
}
```

> ⚠️ **不要**把 `pin_not_connected` / `power_pin_not_driven` / `pin_not_driven` 设成 ignore——
> 它们正是本项目要抓的信号（B2 的闭环靠它们驱动修正）。

### 4.4 ⚠️ ERC 条数口径（**全队统一，不要混用**）

| 场景 | 配置 | 条数 | 构成 |
|---|---|---|---|
| ① 裸跑 | 无 `.kicad_pro`、无 `sym-lib-table` | **112** | 89 error + 23 warning，**23 条 warning 全是 `lib_symbol_issues` 假告警** |
| ② 补齐工程文件 | 加 `.kicad_pro` + `sym-lib-table` | **90** | 89 error + 1 warning（符号 `ATmega328P-P` 在库 `MCU_Microchip_ATmega` 中已被更改 → **不归零**） |
| ③ 再降噪 | 顶层 `"erc"` → `rule_severities` 里 ignore `lib_symbol_issues` | **89** | 全 error |

> **报告统一写「89 条 error（裸跑 112 含 23 条假告警；补工程文件后 90；再 ignore 后 89 全 error）」。**

---

## §5 ERC 违规类型分类表（35 类）

> 权威枚举取自 KiCad 8 源码 `eeschema/erc_settings.h`；
> 默认严重级别取自 `eeschema/erc_settings.cpp`（`m_ERCSeverities` 初始化）。
> **`type` 值 == `.kicad_pro` 的 `rule_severities` 键名**（§3.4 实测 4/4）。
> 「修法归属」三档：
> **生成器** = 要改 `json_to_sch.py`（A 支线），LLM 修不了；
> **网表语义** = LLM 改网表 JSON 能修；
> **工程配置** = 改 `.kicad_pro` / 符号库即可。

| # | type | 语义 | 默认级别 | 修法归属 | 本项目是否出现 |
|---|---|---|---|---|---|
| 1 | `duplicate_sheet_names` | 同名图纸 | error | 网表语义 | 否 |
| 2 | `endpoint_off_grid` | 引脚/线端不落栅格 | warning | 生成器 | 建议 ignore |
| 3 | `pin_not_connected` | 引脚未连接 | error | **生成器** | ✅ **72 条** |
| 4 | `pin_not_driven` | 有连接但无驱动 | error | **生成器** | ✅ **6 条** |
| 5 | `power_pin_not_driven` | 电源输入脚无驱动 | error | **生成器** | ✅ **11 条** |
| 6 | `hierarchical_label` | 层次标签与图纸引脚不匹配 | error | 网表语义 | 否 |
| 7 | `no_connect_connected` | NC 标记接了多于 1 个脚 | warning | 网表语义 | 否 |
| 8 | `no_connect_not_connected` | NC 标记没接任何东西 | warning | 网表语义 | 否 |
| 9 | `label_not_connected` | 标签悬空 | error | 网表语义 | 否 |
| 10 | `similar_labels` | 标签形近（大小写不敏感撞名） | warning | 网表语义 | 否 |
| 11 | `different_unit_fp` | 同一符号不同单元封装不同 | error | 生成器 | 否 |
| 12 | `missing_power_input_pin` | 符号有电源输入脚但未放置 | error | 生成器 | 否 |
| 13 | `missing_input_pin` | 符号有输入脚但未放置 | warning | 生成器 | 否 |
| 14 | `missing_bidi_pin` | 符号有双向脚但未放置 | warning | 生成器 | 否 |
| 15 | `missing_unit` | 符号单元未放置 | warning | 生成器 | 否 |
| 16 | `different_unit_net` | 多单元符号共享脚接了多个网络 | error | 网表语义 | 否 |
| 17 | `bus_alias_conflict` | 总线别名冲突 | error | 网表语义 | 否 |
| 18 | `driver_conflict` | 驱动冲突 | warning | 网表语义 | 否 |
| 19 | `bus_entry_conflict` | 总线入口不匹配 | warning | 网表语义 | 否 |
| 20 | `bus_label_error` | 总线标签格式错 | error | 网表语义 | 否 |
| 21 | `bus_to_bus_conflict` | 总线间连接不共享网络 | error | 网表语义 | 否 |
| 22 | `bus_to_net_conflict` | 总线与网络端口冲突 | error | 网表语义 | 否 |
| 23 | `netclass_conflict` | 同网络被赋了不同网络类 | error | 工程配置 | 否 |
| 24 | `global_label` | 全局标签唯一性 | warning | 网表语义 | 否 |
| 25 | `unresolved_variable` | 文本变量未解析 | error | 工程配置 | 否 |
| 26 | `undefined_netclass` | 引用了未定义的网络类 | error | 工程配置 | 否 |
| 27 | `simulation_model` | 仿真模型错误 | **ignore** | 工程配置 | 否 |
| 28 | `wire_dangling` | 悬空线 | error | 生成器 | 否 |
| 29 | `lib_symbol_issues` | 符号与库不一致 | warning | **工程配置** | ✅ **1 条** |
| 30 | `unannotated` | 符号未标注位号 | error | 网表语义 | 否 |
| 31 | `extra_units` | 符号单元多于定义 | error | 生成器 | 否 |
| 32 | `different_unit_value` | 同符号不同单元值不同 | error | 生成器 | 否 |
| 33 | `duplicate_reference` | 位号重复 | error | 网表语义 | 否 |
| 34 | `bus_entry_needed` | 导入器未能自动放总线入口 | error | 生成器 | 否 |
| 35 | `pin_to_pin_error` / `pin_to_pin_warning` | 引脚对引脚冲突 | error / warning | 网表语义 | 否（严重级别由 `pin_to_pin_warning` 键统一控制） |

### 5.1 ⭐ 本项目的实际归因结论

> **黄金样例上出现的 4 类违规（89 条 error + 1 warning），100% 归支线 A（生成器），0 条是网表语义错。**

| ERC 违规 | 条数 | 归因 | LLM 能修吗 |
|---|---|---|---|
| `pin_not_connected` | 72 | **41 条**「该连没连」——全部落在 5 个 `class ∈ {power,ground}` 网络里（VCC 13 / GND 21 / +3V3 2 / 3V3OUT 2 / AVCC 3，**没有一个非电源地网络的引脚**）；**31 条**「闲置引脚缺 `no_connect`」 | ❌ 生成器 |
| `power_pin_not_driven` | 11 | U1.7 VCC / U1.20 AVCC / U1.8 GND 等**电源输入脚**无驱动 —— 因为生成器**不放 `power:VCC` / `power:GND` 符号**（power symbol 才是 POWER_OUT） | ❌ 生成器 |
| `pin_not_driven` | 6 | U2.26 TEST / U2.10 DCD / U2.11 CTS 等——这些脚**在源网表 JSON 里根本没声明**（JSON 只声明了 68 个脚），生成器也没给它们打 `no_connect` | ❌ 生成器 |
| `lib_symbol_issues` | 1 | 「符号 `ATmega328P-P` 在库 `MCU_Microchip_ATmega` 中已被更改」 | ❌ 工程配置（ignore） |

**两条独立方法互证**：
- 方法一 = 读 `.kicad_sch` 的 16 条 wire 端点 → **32/32 命中引脚、零偏移**（坐标与栅格没问题，A1 `coord_transform.py` 的结论依然成立）；
- 方法二 = 把 ERC 的 72 条 `pin_not_connected` 逐引脚归到源 JSON 的网络里 → **41 条 100% 落在 power/ground 网络**。

两条路径指向同一结论：**生成器跳过了 `class ∈ {power, ground}` 的网络**，而同为 3 脚的
`NET_U1_XTAL1` 用了 2 条 wire **连对了**——唯一能解释两者差异的变量就是 `net.class`。

---

## §6 网表保真校验（parity）方案 ✅ 已实测

### 6.1 为什么必须有这一道闸门

ERC 治「连上了没有」，H-Lint / C-Lint 治「接对了没有」，但**没有任何一道检查
「生成器有没有忠实翻译 JSON」**。parity 补的就是这一段：
**把生成的 `.kicad_sch` 反向导出网表，与源网表 JSON 比对。**

### 6.2 比对原理：连通分量等价类

⚠️ **不能按网络名匹配**——生成器不产生 label，KiCad 会把网络命名为 `Net-(U1-AREF)`
这类自动名；源侧叫 `NET_U1_AREF`。名字对不上是正常的。

两侧都转成「**引脚集合的连通分量**」再比：

| 侧 | 来源 | 映射 |
|---|---|---|
| 源侧 | 源网表 JSON 的 `nets[].connections[]` | 自带 `pin_number`，**直接用**；缺失时回退 `references/pin_map.json` 的 `name_to_numbers` |
| 产物侧 | `kicad-cli sch export netlist --format kicadxml` | `net/node[@ref, @pin]` 直接给出**引脚号** |

> **验证**：匹配上的 11 个网络里包含 `Net-(U1-~{RESET}{slash}PC6)`、
> `Net-(U1-XTAL1{slash}PB6)` 这类名字极复杂的网络 —— **证明映射规则是正确的**，
> 不是「映射错了所以判定不一致」。

### 6.3 五类产出

| 类别 | 含义 | 层级 | 谁能修 |
|---|---|---|---|
| `matched` | 两侧连接点集合完全一致 | — | — |
| `lost` | 源侧有、产物侧没有（生成器丢了连接） | L3 意图层 | ✅ LLM |
| `extra-misconnect` | 产物侧有、源侧没有，且**全部引脚都在源 JSON 声明过** → **真的误连** | L3 意图层 | ✅ LLM |
| `extra-geometry` | 产物侧多出的节点**在源 JSON 里没声明**，且与某个已声明节点同 ref → **符号几何副作用**，不是误连 | — | ❌ 别误判支线 A |
| `dangling` | 产物侧单点网络（源 JSON 未声明的闲置引脚，缺 `no_connect`） | L1 布线层 | ❌ 生成器 |

### 6.4 实测基线：黄金原理图（`experiments/m3_artifacts/golden_v11.kicad_sch`）

可复现：`python scripts/parity_probe.py` → `experiments/b1/parity_report.json`

| 口径 | 数字 |
|---|---|
| 源侧网络（全部 ≥2 连接点） | **16** 个，**68 个连接点** |
| 产物侧**多点**网络 | **12** 个 |
| 产物侧**单点**网络（KiCad 命名 `unconnected-(REF-PadN)`） | **71** 个 |
| `matched` | **11** 个（USBDP / USBDM / NET_U1_XTAL1 / NET_U1_XTAL2 / NET_U2_XTAL1 / NET_U2_XTAL2 / RESET / NET_U1_PD0 / NET_U1_PD1 / NET_LED1_A / NET_U1_AREF） |
| `lost` | **5** 个：VCC(13) / GND(21) / AVCC(3) / +3V3(2) / 3V3OUT(2) —— **全部是 `net.class ∈ {power, ground}`** |
| `extra-misconnect` | **0** 个 ← **生成器没有误连** |
| `extra-geometry` | **1** 个：`Net-(U1-GND-Pad22)` = {U1.22, U1.8} |

**`extra-geometry` 的成因（必须单独归类，否则会误判支线 A）**：
ATmega328P-P 符号里 **U1.22 与 U1.8 坐标完全相同（25.40, 63.50）**，两者都叫 GND，
KiCad 的网表导出器把同位置的脚合并成一个网。源 JSON 里 **U1.22 根本没被声明**，
所以 parity 报「产物侧有、源侧无」——**但生成器没有把 U1.22 接到任何地方**，
是**符号库几何副作用 + KiCad 导出器的同址合并**共同造成的。

**72 条的精确闭合**（两条独立路径互证）：

```
T = 100 个引脚（23 个符号实例）
 ├─ A 已接线          27 个 → 11 个 class ∉ {power,ground} 的网络，16 条 wire
 ├─ B 已声明但未接线   41 个 → 5 个 class ∈ {power,ground} 的网络，一条 wire 都没有
 │     VCC(power) 13 / GND(ground) 21 / AVCC(power) 3 / +3V3(power) 2 / 3V3OUT(power) 2
 └─ C 源 JSON 未声明的闲置引脚 32 个 → 没有 no_connect 标记
 27 + 41 + 32 = 100 ✓

导出网表 83 网络 = 71 单点 + 12 多点，节点 100
 71 单点 = 41 + 32 − 2（U1.8 与 U1.22 坐标完全重叠，被 KiCad 合并成一个 2 节点网）
 12 多点 = 11 个匹配网络（27 节点）+ 1 个 Net-(U1-GND-Pad22)（2 节点）✓
```

### 6.5 ⚠️ 覆盖率有两个口径，报告必须写清楚

| 口径 | 计算 | 值 | 说明 |
|---|---|---|---|
| **严格** | 源 JSON 声明的 68 个连接点中，落在产物多点网络里的 | **28 / 68 = 41.2%** | 只数源侧声明过的连接点 |
| **含几何** | 严格口径 + 把几何同址的未声明脚（U1.22）计为已连 | **29 / 68 = 42.6%** | 与 B2 计划 / 任务清单口径一致 |

> 27（matched 网络的点）+ 1（U1.8，经 `Net-(U1-GND-Pad22)` 覆盖）= **28**（严格）；
> 再 + 1（U1.22，电气上确实接到了 GND）= **29**（含几何）。
> **任务清单与 B2 计划用的是 29/68 = 42.6%**，报告引用时须注明是「含几何口径」。

### 6.6 ✅ 负控自测（证明探针不会误报失败）

用 ERC-clean 固定件（`experiments/b1/clean/pipeline_wired_k8.kicad_sch`）自身的导出网表
反推一份源网表，再拿它跟同一个原理图比对：

| 指标 | 结果 |
|---|---|
| `matched` / `lost` / `extra-misconnect` / `extra-geometry` | 2 / **0** / **0** / **0** |
| 覆盖率 | **4/4 = 100.0%** |
| 判定 | ✅ **通过**（探针不会把正确的图判成失败） |

记录：`experiments/b1/parity_selftest.json`

### 6.7 ✅ 验收标准（**修正后**）

> **原标准「黄金样例 parity 应判定一致」已推翻**（见 §0.4）。正确标准是**三段式**：

| 段 | 用什么 | 验什么 | 状态 |
|---|---|---|---|
| ① | ERC-clean 固定件（`experiments/b1/clean/`） | 闭环的 **PASS 路径**（退出码 0 → 收敛退出） | ✅ 已具备（ERC 0 违规） |
| ② | 人工构造的可修错例 | 闭环的**修复路径**（退出码 5 → 分层 → 修正 → 回到 ①） | 需 B2 构造 |
| ③ | A2 交付后的真实原理图 | 端到端**终验**（parity 一致 + ERC 干净） | 等 A2 |

> **为什么不能在黄金样例上验**：89 条 ERC 违规 **100% 是生成器问题、0 条 LLM 能修**，
> 在它上面跑闭环会 **0 轮结束、迭代日志一片空白**，
> 「自动完成报错→修正→通过的闭环」这条验收标准**根本无法在黄金样例上证明**。

---

## §7 风险清单 + 未解决项

### 7.1 风险

| # | 风险 | 影响 | 对策 |
|---|---|---|---|
| R1 | **误把退出码 3 当成「还有错」** | 闭环无意义重试、烧 API 预算 | §4.1 的三态分支，3 → 中止 |
| R2 | **误信 `--severity-*` 的过滤** | 拿到含 warning 的 JSON，统计口径错 | parser 内自己按 `severity` 过滤（§3.3 坑 ③） |
| R3 | **用 JSON 的 `pos` 定位违规** | 坐标差 100 倍 → 定位到错误的引脚 | 一律用 `items[].description`（§3.3 坑 ④） |
| R4 | **忘放 `.kicad_pro` / `sym-lib-table`** | 凭空多出 22–23 条假告警，实验数据不可信 | 统一走 `make_workspace()`（§3.3 坑 ①②） |
| R5 | **把 `extra-geometry` 当成生成器误连** | 误判支线 A、B2 迭代日志失真 | §6.3 单独归类 |
| R6 | **ERC 条数口径混用 89/90/112** | 报告里前后对不上 | §4.4 统一口径 |
| R7 | **在黄金样例上跑闭环** | 0 轮结束、无实验数据 | §6.7 三段式 |
| R8 | **`rule_severities` 写错位置或写错键名** | 静默不生效，闸门形同虚设 | §3.4 / §3.5 |

### 7.2 未解决项 / 需主线裁决

| # | 事项 | 状态 |
|---|---|---|
| U1 | **任务书「DRC」措辞是否统一改为「ERC」** | ✅ **建议改**，并附 §0.2 的标准答辩回答 |
| U2 | **黄金样例 72 条未连接是否先让 A 支线修布线** | 🔴 **建议先修**（`json_to_sch.py` 对 `class ∈ {power,ground}` 分支空实现 + 闲置脚缺 `no_connect`），否则 B2 实验数据全是布线噪声 |
| U3 | **是否要做 PCB DRC** | ✅ **不做**（本项目只到原理图；用 §0.2 说明「DRC 闭环 ≡ ERC+parity 闭环」） |
| U4 | **覆盖率用 28 还是 29** | ✅ **统一用 29/68 = 42.6%（含几何口径）**，并在报告里注明口径 |
| U5 | **电源/地网络在原理图里怎么表示** | ✅ **已裁决**（M4 Q9）：`power:` 电源符号 + 局部 label 混合；**`global_label` 不选**——A2 实测 `add_global_label()` 静默失效 |

---

## §8 给 B2 的接口建议

### 8.1 直接继承的现成资产

| 资产 | 位置 | B2 怎么用 |
|---|---|---|
| `parse_json_report()` | `scripts/probe_erc.py:87` | **直接继承**，只加「按 severity 过滤 + 抽 ref.pin」 |
| `make_workspace()` | `scripts/probe_erc.py:63` | **直接继承**，保证每次跑 ERC 都有 `.kicad_pro` + `sym-lib-table` |
| parity 原型 | `scripts/parity_probe.py` | **直接继承**，只加「三层归属」与「迭代日志」集成 |
| ERC-clean 固定件 | `experiments/b1/clean/` | 验 PASS 路径 |
| 实测报告 | `experiments/b1/probe_report.json` / `parity_report.json` / `parity_selftest.json` | 报告数据源 |

### 8.2 建议的模块签名

```python
# scripts/parse_erc.py（建议从 probe_erc.py 提炼）
def parse_erc(erc_json_path: str, severity: str = "error") -> list[dict]:
    """返回 [{type, severity, ref, pin, pin_name, description}]
    - 文件不存在 → 返回 []（不抛异常）
    - 按 severity 过滤（不信任 CLI 的 --severity-*）
    - 主键 ref.pin，不用 pos
    """

# scripts/check_parity.py（从 parity_probe.py 生产化）
def check_parity(sch_path: str, netlist_path: str) -> dict:
    """返回 {matched, lost, extra_misconnect, extra_geometry, dangling, coverage}
    - 判定用连通分量等价类，不按网络名
    - extra_geometry 与 extra_misconnect 必须分开
    """

# scripts/drc_classify.py
def classify(violations: list[dict], parity: dict) -> dict:
    """按 L1 布线 / L2 电气 / L3 意图 三层分流
    - L1 不可自动修 → 不进 LLM 修正提示词，只记录
    - L2 / L3 → 进修正提示词
    """
```

### 8.3 闭环脚本的退出码约定

| 退出码 | 含义 |
|---|---|
| 0 | 闭环收敛（ERC 干净 **且** parity 一致） |
| 1 | 达到最大轮数仍未收敛（迭代日志里能看到每轮进展） |
| 2 | **加载失败**（原理图/netlist 读不了，或 ERC 退出码 3） |
| 3 | 内部错误（异常） |

> ⚠️ **不要**把 KiCad 的退出码 3（加载失败）直接透传给外层——外层分不清「加载失败」和「有错要修」。

### 8.4 迭代日志必须记的字段（B3 要用）

每轮一行，至少含：`轮次 / ERC 退出码 / ERC 违规总数 / L1,L2,L3 计数 / parity lost 数 /
extra-misconnect 数 / 本轮动作 / token 消耗 / 耗时 / 是否奏效`。

> **理由**：这是**设计报告 20 分的核心素材**。字段缺一列，B3 就统计不出一个数，
> 报告里就只能写空话。B2 的 §决策 F 已把格式定为 CSV（机读）+ Markdown（人读），本文档认可。

---

## 附录 · 实测证据索引

| 证据 | 位置 | 复现命令 |
|---|---|---|
| ERC 行为探针（CLI / JSON / 退出码 / 四坑 / 降噪） | `scripts/probe_erc.py` → `experiments/b1/probe_report.json` | `python scripts/probe_erc.py` |
| parity 探针（五类产出 / 双覆盖率口径） | `scripts/parity_probe.py` → `experiments/b1/parity_report.json` | `python scripts/parity_probe.py` |
| parity 负控自测（100% 覆盖，不误报） | `experiments/b1/parity_selftest.json` | 见 §6.6 |
| ERC-clean 固定件（验 PASS 路径） | `experiments/b1/clean/` | — |
| ERC 35 类违规权威枚举 | KiCad 8 源码 `eeschema/erc_settings.h` | — |
| 默认严重级别 | KiCad 8 源码 `eeschema/erc_settings.cpp` | — |
| ERC 对照实验（ERC 治不了「接对了没有」） | `docs/M3_report.md` §5 | — |
| CLI 能力与 ERC≠DRC 提醒（A1） | `docs/kicad_integration_notes.md` §1.2 | — |
| 环境核查（KiCad 8.0.9 路径、符号库 224 个） | `docs/A1_环境核查报告.md` | — |
| 引脚名→引脚号映射（16 个符号） | `references/pin_map.json` | — |
| B1 执行计划（含被推翻结论的修正记录） | `B1_执行计划.md` | — |
| B2 下游计划（依赖本文档 §3/§4/§5/§6/§8） | `B2_执行计划.md` | — |
