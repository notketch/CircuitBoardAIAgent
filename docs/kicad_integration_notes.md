# KiCad 集成技术调研笔记（A1）

> **任务**：A1 · 吃透 KiCad 脚本接口与课程模板 → 产出本文档
> **状态**：已完成（课程模板代码部分除外，本机尚未拿到）
> **实测环境**：KiCad **8.0.9**（`D:\KiCad8\`）为主，KiCad **10.0.8**（`D:\KiCad\`）作兼容性对照
> **全部结论均由本机实测得出**，命令与输出见 `experiments/a1/` 与 `scripts/test_*.py`

---

## 0. 一页纸结论（先读这里）

### 0.1 必须纠正的前提：KiCad 8 没有原理图 Python API

任务清单与课程 PPT 都写着「用 KiCad 的 **Python 脚本接口**把 JSON 变成真实原理图」。
**按字面在 KiCad 8 上无法实现**，实测核查：

| 接口 | KiCad 8 | KiCad 10（本机） | 说明 |
|---|---|---|---|
| `pcbnew` Python 模块 | ✅ | ✅ | **只管 PCB**，原理图完全不管 |
| `eeschema` Python 模块 | ❌ | ❌ | **原理图编辑器没有任何 Python 脚本接口** |
| IPC API（`kipy`） | ❌ | ❌ | 需 KiCad **9.0+**；且 9/10 的 IPC 仍以 PCB 为主 |
| `kicad-cli api-server` | ❌ **不存在** | ❌ **不存在** | 实测：`Failed to parse 'api-server'` → 无头 IPC 方案彻底出局 |
| `kicad-cli` | ✅ 仅导出/检查 | ✅ | 能导出 netlist/bom/pdf/svg，能跑 erc/drc，**不能创建**原理图 |
| `.kicad_sch` 文件本身 | ✅ **纯文本 S-expression** | ✅ | ⬅️ **唯一可行的入口** |

**结论**：用 Python 直接写 `.kicad_sch` 文本是唯一路径。
本项目采用 **P1（自研直写）+ P2（第三方库借力）** 组合（详见 §4）。

### 0.2 最重要的技术发现：跨版本兼容的双重门槛

第三方库 `kicad-sch-api` 0.5.6 输出 **KiCad 9 格式**（`version 20250114`）。
KiCad 8 加载它会直接报 **「加载原理图文件失败」**（不是告警，是拒绝加载）。

实测二分定位，**必须同时满足两个条件**才能让 KiCad 8 加载：

| 条件 | 内容 | 单独满足够吗 |
|---|---|---|
| **C1** | `(version 20250114)` → `(version 20231120)` | ❌ 不够 |
| **C2** | 删除 `(embedded_fonts no)` 节点 | ❌ 不够 |
| **C1 + C2** | 同时满足 | ✅ **可以加载** |

> `(embedded_fonts)` 是 KiCad 9+ 新增的顶层节点，KiCad 8 的解析器不认，遇到即整体拒绝加载。
> 已实现为 `scripts/kicad8_compat.py::to_kicad8()`，转换后文件在 **KiCad 8 与 KiCad 10 上都能加载**。

### 0.3 三个必须避开的坐标陷阱

| 陷阱 | 真相 | 后果 |
|---|---|---|
| **Y 轴翻转** | 符号库 Y **向上**，原理图 Y **向下** | 不翻转 → 连线全错位 |
| **栅格吸附基准点** | 元件实际写入的原点是 **吸附后**的值（如请求 100 → 写入 **100.33**） | 用请求值当基准 → 0.33mm 错位 → **ERC 报「引脚未连接」** |
| **吸附取整方式** | 是**四舍五入**（`round`），不是向上/向下取整 | 用错 → 同样错位 |

### 0.4 给主线的行动项

1. **M4 接线时不要假设存在 `eeschema` Python API** —— 走文件格式直写。
2. **M2 需要 `references/pin_map.json`** —— 已由本任务产出（12 个符号，见 §5）。
3. **BOM 的 `value` 不等于 KiCad 的 `lib_id`** —— 例：Arduino 主控 `value: "ATmega328P"` 对应 `lib_id: "MCU_Microchip_ATmega:ATmega328P-P"`。映射表见 §5.1。
4. **生成后必须跑一次版本转换** —— 否则助教用 KiCad 8 打不开，这是"看起来对但交不了"的典型失败。

---

## 1. `kicad-cli` 能力清单（实测）

### 1.1 命令树

```
kicad-cli {fp, pcb, sch, sym, version}
```

- `sch` 子命令：`erc`、`export`
- **没有** `sch create`、`sch import`（不能从网表反向生成原理图）
- **没有** `api-server`

### 1.2 `sch erc`（原理图电气规则检查）—— 支线 B 的闭环地基

```bash
kicad-cli sch erc --format json --output erc.json <file>.kicad_sch
```

| 能力 | KiCad 8.0.9 实测 |
|---|---|
| `--format json` | ✅ 支持，输出结构化 JSON（`sheets[].violations[]`） |
| `--severity-all/error/warning/exclusions` | ✅ 支持 |
| `--exit-code-violations` | ✅ 支持（有违规时返回非零退出码，可用于 CI） |
| `--units in/mm/mils` | ✅ 支持 |

> **⚠️ 措辞提醒（给支线 B）**：进阶挑战写的是「**DRC** 闭环」，但本项目只产原理图不产 PCB。
> KiCad 里 `drc` 管 PCB 走线，原理图对应的是 **`erc`**。措辞可保留，但实现必须跑 `sch erc`，
> 否则会写完才发现闭环的对象不存在。

### 1.3 `sch export`

实测可用：`netlist`、`bom`、`pdf`、`svg`、`pdf`、`dxf`、`hpgl`、`ps`、`python-bom` 等。
`netlist` 导出的 `.net` 是 KiCad 传统网表格式，**是验证连通性的最佳工具**（本次实验即用它确认
`R1.1` 与 `C1.1` 落在同一网络）。

### 1.4 `pcb` 相关（本项目不涉及）

`pcb drc`、`pcb export gerbers`、`pcb render` 等均存在，但对本项目无意义（不产 PCB）。

---

## 2. `.kicad_sch` 文件格式解剖

### 2.1 版本号对照

| KiCad 版本 | `(version ...)` | `(generator_version ...)` |
|---|---|---|
| 8.0 | `20231120` | `"8.0"` |
| 9.0 | `20250114` | `"9.0"` |
| 10.0（本机对照） | `20260101` | `"10.0"` |

> KiCad 10 已**移除顶层 `symbol_instances` 段**，改为实例内嵌 `(instances ...)`。
> KiCad 8 与 9 均为实例内嵌，因此 v9 格式在结构上与 v8 高度接近 —— 这也是
> 「只差版本号 + 一个新节点」就能兼容的根本原因。

### 2.2 顶层段结构（v8 格式）

```lisp
(kicad_sch
  (version 20231120)          ; 必填，KiCad 8 只认这个值
  (generator "eeschema")
  (generator_version "8.0")
  (uuid "...")                ; 整个图的根 UUID
  (paper "A4")
  (title_block (title "..."))
  (lib_symbols                ; 必填：本图用到的符号定义（内嵌副本）
    (symbol "Device:R" ... (symbol "R_0_1" ...) (symbol "R_1_1" ...))
  )
  (symbol                     ; 元件实例
    (lib_id "Device:R")
    (at 100.33 100.33 0)      ; x y 角度
    (unit 1)
    (exclude_from_sim no) (in_bom yes) (on_board yes) (dnp no)
    (uuid "...")
    (property "Reference" "R1" (at ...) (effects ...))
    (property "Value" "10k" (at ...) (effects ...))
    (property "Footprint" "..." (at ...) (effects ...))
    (property "Datasheet" "~" (at ...) (effects ...))
    (pin "1" (uuid "..."))    ; 引脚占位（只带 uuid，坐标在 lib_symbols 里）
    (pin "2" (uuid "..."))
    (instances
      (project "projname"
        (path "/<根UUID>" (reference "R1") (unit 1))
      )
    )
  )
  (wire (pts (xy 100.33 96.52) (xy 119.38 115.57)) (stroke ...) (uuid "..."))
  (junction (at ...) (diameter 0) (color ...) (uuid "..."))
  (label "VCC" (at ...) (effects ...) (uuid "..."))
  (no_connect (at ...) (uuid "..."))
  (sheet_instances (path "/" (page "1")))   ; v8 有；v9/v10 保留但 v10 另有变化
)
```

### 2.3 四个必填项（缺一即加载失败）

| # | 段 | 说明 |
|---|---|---|
| 1 | `(version 20231120)` | 版本号，KiCad 8 唯一认的值 |
| 2 | `(uuid ...)` | 根 UUID，`instances/path` 要引用它 |
| 3 | `(lib_symbols ...)` | 符号定义内嵌副本，**不能只写 `lib_id` 引用外部库** |
| 4 | `(symbol ... (instances ...))` | 实例必须带 `instances/path` 才能挂到根图 |

> 实测：只写头部（无 lib_symbols、无 symbol）**也能加载成功**（ERC 跑通、0 违规）。
> 逐项加内容时，先加 `lib_symbols` + `symbol` 仍成功 → 说明结构骨架正确，
> 失败点确实在版本号与 `embedded_fonts`。

### 2.4 实例路径的层级

- 单页图：`(path "/<根UUID>" ...)`
- 多页图：`(path "/<根UUID>/<子图UUID>" ...)`，子图 UUID 需与 `sheet_instances` 对应

---

## 3. 符号库与引脚反查

### 3.1 符号库路径

| KiCad | 符号库 | 封装库 |
|---|---|---|
| 8.0.9 | `D:\KiCad8\share\kicad\symbols`（224 个 `.kicad_sym`） | `D:\KiCad8\share\kicad\footprints`（14484 个 `.pretty`） |
| 10.0.8 | `D:\KiCad\share\kicad\symbols`（223 个） | `D:\KiCad\share\kicad\footprints`（15777 个） |

> ⚠️ **两个版本的符号库不能混用**：KiCad 10 的符号定义含 `in_pos_files`、
> `duplicate_pin_numbers_are_jumpers` 等 KiCad 9+ 字段，写进 v8 格式文件会导致加载失败。
> **生成本项目文件必须用 KiCad 8 的符号库**（`D:\KiCad8\share\kicad\symbols`）。

### 3.2 关键符号名对照（跨版本有差异）

| 用途 | KiCad 8 | KiCad 10 | 说明 |
|---|---|---|---|
| 主控 | `MCU_Microchip_ATmega:ATmega328P-P` | 同 | **不是** `ATmega328P`；带封装后缀 |
| 晶振 | `Device:Crystal` | 同 | 独立 `Crystal.kicad_sym` 库**两版本都不存在** |
| 电阻/电容 | `Device:R` / `Device:C` | 同 | — |
| 稳压 | `Regulator_Linear:AMS1117-3.3` | 同 | — |

> **BOM 与 lib_id 的映射必须显式维护**（见 §5.1）。
> `ATmega328P-P` 在 KiCad 8 库中通过 `(extends "ATmega48PV-10P")` **继承**引脚定义，
> 第三方库能正确展开（实测 28 个引脚全拿到），但**手写解析器必须支持 `extends`**。

### 3.3 同名多引脚（必须返回列表）

实测 `MCU_Microchip_ATmega:ATmega328P-P`：

| 引脚名 | 引脚号 | 库坐标 |
|---|---|---|
| GND | **22** | (0, -38.1) |
| GND | **8** | (0, -38.1) |
| VCC | 7 | (0, 38.1) |

> GND 的两个引脚**坐标完全相同**（符号库本身如此），**只能靠引脚号区分**。
> 这直接印证 M2 决策 A 规则 2「同名多引脚必须返回列表，不能去重」。

---

## 4. 方案选型（P1–P4）

| 方案 | 描述 | 结论 |
|---|---|---|
| **P1 自研直写** | 用 Python 直接生成 `.kicad_sch` S-expression 文本 | ✅ **主选**。完全可控格式版本，能精确写 v8，可控性强 |
| **P2 第三方库借力** | `kicad-sch-api` 0.5.6（MIT，Py3.10+）负责符号库读取、元件放置、引脚坐标、连线 | ✅ **辅选**。符号库解析（尤其 `extends`）比自己写省太多时间 |
| **P3 官方 Python API** | `pcbnew` / `kipy` / IPC | ❌ **出局**。原理图无 API；`api-server` 两版本都不存在 |
| **P4 手工画 + 脚本辅助** | GUI 画图，脚本只做校验 | ❌ **出局**。不可复现，无法进自动化流水线，违背项目目标 |

### 4.1 最终技术路线

```
BOM JSON
   ↓  ① kicad-sch-api 从 KiCad 8 符号库取符号定义与引脚坐标
   ↓  ② 自研逻辑计算元件落点（栅格吸附，基准点=吸附后原点）
   ↓  ③ 生成 .kicad_sch（v9 格式，库默认输出）
   ↓  ④ kicad8_compat.to_kicad8()：改版本号 + 删 embedded_fonts
   ↓
KiCad 8 / KiCad 10 均可加载的原理图
   ↓  ⑤ kicad-cli sch erc --format json（自动检查）
   ↓  ⑥ kicad-cli sch export netlist（连通性复核）
```

### 4.2 为什么不选 P3（一句话答辩版）

> 「我们先验证了 KiCad 8 的原理图编辑器**没有任何 Python 脚本接口**，`pcbnew` 只管 PCB，
> IPC 方案要 KiCad 9+ 且 `kicad-cli api-server` 子命令实测不存在，
> 所以最终选择用 Python 直接写 `.kicad_sch` 这个纯文本 S-expression 格式，
> 并自己解决了跨版本兼容和坐标换算两个坑。」

---

## 5. 引脚反查产物：`references/pin_map.json`

### 5.1 覆盖范围（12 个符号，全部命中）

| lib_id | 引脚数 | 备注 |
|---|---|---|
| `Device:R` | 2 | |
| `Device:C` | 2 | |
| `Device:Crystal` | 2 | 晶振 |
| `Device:LED` | 2 | |
| `Device:D` | 2 | |
| `Device:R_Small` | 2 | |
| `MCU_Microchip_ATmega:ATmega328P-P` | 28 | ⚠️ **GND 同名 2 个** |
| `Regulator_Linear:AMS1117-3.3` | 3 | |
| `Switch:SW_Push` | 2 | |
| `Connector_Generic:Conn_01x02` | 2 | |
| `Connector_Generic:Conn_01x08` | 8 | |
| `Transistor_FET:2N7000` | 3 | |

### 5.2 结构

```jsonc
{
  "_meta": { "kicad_symbol_dir": "...", "kicad_version": "8.0.9", "notes": [...] },
  "symbols": {
    "Device:R": {
      "description": "电阻",
      "pin_count": 2,
      "pins": [
        { "number": "1", "name": "~", "x": 0.0, "y": 3.81, "rotation": 270.0,
          "length": 1.27, "pin_type": "passive" }
      ],
      "name_to_numbers": { "~": ["1", "2"] },
      "multi_pin_names": { "~": ["1", "2"] }     // 同名多引脚，保留列表
    }
  }
}
```

### 5.3 生成与维护

```bash
.venv/Scripts/python.exe scripts/build_pin_map.py     # 重新生成
```

> 依赖 `KICAD8_SYMBOL_DIR` 环境变量或默认路径 `D:\KiCad8\share\kicad\symbols`。
> 符号库升级后需重跑。**这是 M2 决策 A「引脚名主键、引脚号从符号库反查」的落地实现。**

---

## 6. 坐标换算：`scripts/coord_transform.py`

### 6.1 核心公式

```
schematic_x = placed_origin_x + rotated_lib_x
schematic_y = placed_origin_y - rotated_lib_y      # ← Y 翻转
其中 placed_origin = round(请求原点 / 1.27) * 1.27   # 栅格吸附（四舍五入）
```

### 6.2 实测基准值（与 kicad-sch-api 实际写入值逐一对齐）

| 请求原点 | 实际写入 | 备注 |
|---|---|---|
| (100, 100) | **(100.33, 100.33)** | |
| (120, 120) | **(119.38, 119.38)** | 向下 |
| (150, 150) | **(149.86, 149.86)** | 向下 |
| (125.4, 125.4) | **(125.73, 125.73)** | 向上 |

### 6.3 验证方式（可复现）

```bash
.venv/Scripts/python.exe scripts/test_coord_transform.py    # 纯函数单测
.venv/Scripts/python.exe scripts/test_kicad8_pipeline.py     # 端到端（真跑 KiCad 8）
```

端到端测试会：
1. 用 KiCad 8 符号库生成原理图 → 确认库输出 v9 格式
2. 确认未转换时 KiCad 8 **加载失败**（证明问题真实存在）
3. 转换后 KiCad 8 加载成功、KiCad 10 也加载成功
4. 用本模块算出的坐标画线 → **ERC 报「引脚未连接」0 条**
5. 校验吸附基准值与库实际写入值一致

> 全部通过。这是 A1 最硬的一条证据：**坐标换算逻辑经 KiCad 8 真实 ERC 验证**。

---

## 7. 风险清单（R1–R9）

| ID | 风险 | 等级 | 实测结论 / 应对 |
|---|---|---|---|
| **R1** | 版本不兼容（目标 KiCad 8，库输出 v9） | 🔴 高 | **已实测化解**：`kicad8_compat.to_kicad8()` 改版本号 + 删 `embedded_fonts`。**必须内置在生成流程最后一步** |
| **R2** | 符号库版本混用（用 KiCad 10 库生成 v8 文件） | 🔴 高 | **已实测**：含 `in_pos_files` 等字段会导致加载失败。**强制用 `D:\KiCad8\share\kicad\symbols`** |
| **R3** | 符号名漂移（`ATmega328P` ≠ `ATmega328P-P`） | 🟡 中 | 已建 `pin_map.json` + §5.2 映射表；新符号入库前必须先查表 |
| **R4** | 坐标错位（Y 翻转 / 栅格基准点） | 🔴 高 | **已实测化解**：`coord_transform` + 端到端 ERC 验证（未连接告警 0 条） |
| **R5** | 同名多引脚被去重 | 🟡 中 | `pin_map` 的 `name_to_numbers` 保留列表；`resolve_pin()` 返回全部候选 |
| **R6** | ERC ≠ DRC，闭环对象搞错 | 🟡 中 | 本项目只产原理图 → 用 `sch erc`；`pcb drc` 无关 |
| **R7** | 符号库升级导致 pin_map 失效 | 🟢 低 | `build_pin_map.py` 可一键重生成；纳入版本控制 |
| **R8** | 第三方库停止维护 / 与 KiCad 8 不适配 | 🟢 低 | 已锁定版本 `0.5.6`；核心逻辑（格式写出）在自己手里，可随时替换 |
| **R9** | 课程模板代码未到手，接口假设无法对齐 | 🟡 中 | **待解**：需向课程群/助教索取。拿到后补 Phase 1 对照表 |

---

## 8. §7 给 M2 的接口请求（需主线确认）

> 本节是 A1 唯一有权"提需求"的地方。A1 **不自行修改 schema**。

### 8.1 已完成、无需主线动作

- ✅ `references/pin_map.json` 已产出（12 符号、含同名多引脚列表）→ M2 可直接消费

### 8.2 建议 M2 在 BOM 中补充的字段

| 字段 | 用途 | 优先级 |
|---|---|---|
| `kicad_symbol` | 显式的 `lib_id`，如 `MCU_Microchip_ATmega:ATmega328P-P` | 🔴 高 |
| `kicad_footprint` | 封装 ID，如 `Package_DIP:DIP-28_W7.62mm` | 🟡 中 |
| `pins` | 引脚**名**列表（不是号），如 `["VCC","GND","RESET"]` | 🔴 高 |
| `pin_role` | 引脚语义标注（`power` / `io` / `nc` / `reset`） | 🟢 低 |

### 8.3 需要主线拍板的规则

1. **引脚名 vs 引脚号**：建议 **以引脚名为主键**（跨封装稳定），引脚号由脚本从符号库反查。
   同名多引脚（如 ATmega 的 GND）→ 由 A2 按"就近/按角色"策略选择，并在报告中标注。
2. **BOM 里的 `value` 字段**：建议约定为**器件型号**（如 `ATmega328P`），
   与 `kicad_symbol`（lib_id）分开，映射由 `pin_map.json` 承担。
3. **无法映射的符号**：A2 应跳过并记入 `unmapped` 列表，而不是报错中断。

---

## 附录 A · 复现命令速查

```bash
# 环境
"D:/KiCad8/bin/kicad-cli.exe" version          # 8.0.9
"D:/KiCad/bin/kicad-cli.exe" version            # 10.0.8

# 生成引脚表
.venv/Scripts/python.exe scripts/build_pin_map.py

# 测试
.venv/Scripts/python.exe scripts/test_coord_transform.py
.venv/Scripts/python.exe scripts/test_kicad8_pipeline.py

# 校验原理图
"D:/KiCad8/bin/kicad-cli.exe" sch erc --format json --output erc.json out.kicad_sch
"D:/KiCad8/bin/kicad-cli.exe" sch export netlist -o out.net out.kicad_sch
```

## 附录 B · 关键实验产物

| 文件 | 内容 |
|---|---|
| `experiments/a1/specimen_k8lib.kicad_sch` | 最小标本（KiCad 8 符号库生成） |
| `experiments/a1/specimen_k8_fixed.kicad_sch` | 经转换后可被 KiCad 8 加载 |
| `experiments/a1/pipeline_k8.kicad_sch` | 管线测试产物 |
| `experiments/a1/pipeline_wired_k8.kicad_sch` | 带手工连线，ERC 未连接 0 条 |
| `scripts/kicad8_compat.py` | 版本转换器 |
| `scripts/coord_transform.py` | 坐标换算 |
| `scripts/build_pin_map.py` | 引脚表生成器 |
| `references/pin_map.json` | 引脚反查表 |

## 附录 C · 参考资料

- 第三方库：`kicad-sch-api` 0.5.6（MIT）—— <https://pypi.org/project/kicad-sch-api/>
- KiCad 官方下载镜像：`https://kicad-downloads.s3.cern.ch/windows/stable/`
- 清华 TUNA 镜像（实测快 8 倍）：`https://mirrors.tuna.tsinghua.edu.cn/kicad/windows/stable/`
