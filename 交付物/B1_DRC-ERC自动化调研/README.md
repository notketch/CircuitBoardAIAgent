# B1 · DRC/ERC 自动化调研 交付物索引

> 支线 B · 任务 B1 · 负责人：其他模型（general-purpose）· 完成周：W2
> 验收标准：**能说明 DRC 自动化闭环的可行路径**
> 状态：✅ **已完成（2026-12-01）**

---

## 一句话结论

> **本项目的「DRC 检查闭环」= KiCad ERC（原理图电气规则检查）+ 网表保真校验（parity）双闸门闭环。**
> 命令是 `kicad-cli sch erc --format json --exit-code-violations`，**不是** `kicad-cli pcb drc`
> —— KiCad 的 `drc` 是 **PCB** 检查，本项目只产原理图，没有检查对象。

---

## 文件清单

| 文件 | 说明 |
|---|---|
| `drc_notes.md` | **核心交付物**：技术调研小结八章。<br>§0 结论先行 + 两处自我修正｜§1 CLI 能力清单与 ERC/DRC 边界｜§2 CLI 选项矩阵｜<br>§3 ERC JSON 结构 + 解析契约 + **四个坑** + `rule_severities` 键名｜<br>§4 退出码三态 + 闸门控制流 + 推荐 `.kicad_pro` + **ERC 条数统一口径**｜<br>§5 **35 类违规分类表**（默认级别 / 可否自动修 / 三层归属）｜<br>§6 **parity 方案**（五类产出 + 黄金图基线 + 双覆盖率口径 + 负控 + 修正后验收标准）｜<br>§7 风险 R1–R8 + 未解决项 U1–U5｜§8 给 B2 的接口建议 |
| `probe_erc.py` | ERC 行为探针（可复现）：CLI 能力 / JSON 结构 / 退出码三态 / 四个坑 / 降噪开关 / 网表导出 |
| `parity_probe.py` | **parity 原型**（可复现）：五类产出（matched / lost / extra-misconnect / extra-geometry / dangling）+ 双覆盖率口径 |
| `probe_report.json` | 探针实测原始数据（ERC 全量） |
| `parity_report.json` | 黄金原理图 parity 基线实测数据 |
| `parity_selftest.json` | **负控自测**：证明探针不会误报失败（100% 覆盖、0 误报） |

仓库内对应位置：`docs/drc_notes.md`、`scripts/probe_erc.py`、`scripts/parity_probe.py`、`experiments/b1/`。

---

## 复现方式

```bash
# 前置：KiCad 8.0.9 装在 D:\KiCad8\（可用环境变量 KICAD_CLI / KICAD_SYMBOL_DIR 覆盖）
python scripts/probe_erc.py       # → experiments/b1/probe_report.json
python scripts/parity_probe.py    # → experiments/b1/parity_report.json
```

两个脚本都**只读**原理图，临时工作区建在系统临时目录，不污染仓库。

---

## 关键实测结论（供 B2 / B3 / 报告直接引用）

### 1. 闭环命令与退出码

| 退出码 | 含义 | 闭环动作 |
|---|---|---|
| **0** | 成功，无违规 | ✅ PASS，闭环结束 |
| **3** | **加载失败**（文件缺失 / 不可解析） | ❌ 中止并报警——**不是「有错要修」** |
| **5** | 有违规（**必须传 `--exit-code-violations`**，否则恒 0） | 解析 → 分层 → 修正 → 重生成 |

### 2. 四个坑（B2 会踩）

| # | 坑 | 正确做法 |
|---|---|---|
| ① | 裸 `.kicad_sch` → 22–23 条假 `lib_symbol_issues` | 同目录补 `.kicad_pro` + `sym-lib-table` |
| ② | 库表占位符 `${KICAD8_SYMBOL_DIR}` 在 CLI 下不展开 | 替换为绝对路径 |
| ③ | `--severity-*` **只影响控制台计数，不影响 JSON** | parser 内自己按 `severity` 过滤 |
| ④ | JSON 坐标比 `.rpt` **小 100 倍** | 用 `items[].description` 定位，**不要用 `pos`** |

### 3. ERC 条数统一口径（不要混用 89 / 90 / 112）

| 场景 | 条数 | 构成 |
|---|---|---|
| 裸跑 | **112** | 89 error + 23 warning（全假告警） |
| 补齐工程文件 | **90** | 89 error + 1 warning（符号已被库更改，**不归零**） |
| 再 ignore `lib_symbol_issues` | **89** | 全 error |

> `erc.rule_severities` 必须写在 `.kicad_pro` **顶层 `"erc"` 节点**；键名 == ERC JSON 的 `type`；**写错键名静默无效**。

### 4. parity 基线（黄金原理图）

| 指标 | 值 |
|---|---|
| 源侧网络 / 连接点 | 16 / 68 |
| 产物侧多点网络 / 单点网络 | 12 / 71 |
| `matched` / `lost` / `extra-misconnect` / `extra-geometry` / `dangling` | **11 / 5 / 0 / 1 / 71** |
| 覆盖率（严格） | **28 / 68 = 41.2%** |
| 覆盖率（含几何口径，与任务清单一致） | **29 / 68 = 42.6%** |

**72 条 `pin_not_connected` 的精确闭合**：
**41**（5 条 `class ∈ {power,ground}` 的网络**整网一条 wire 都没画**——生成器对该分支空实现）
**+ 31**（源 JSON 未声明的闲置引脚**缺 `no_connect`**）= **72** ✅

---

## ⭐ 本次调研最有价值的一条发现

> **黄金原理图的 89 条 ERC 违规，100% 归支线 A（生成器），0 条是网表语义错。**
>
> 两条独立路径互证：
> - 读 `.kicad_sch` 的 16 条 wire 端点 → **32/32 命中引脚、零偏移**（坐标没问题）；
> - 把 72 条 `pin_not_connected` 逐引脚归到源 JSON 的网络 → **41 条 100% 落在 power/ground 网络**。
>
> **推论**：在黄金样例上跑闭环会 **0 轮结束、迭代日志一片空白**，
> 「自动完成报错→修正→通过」这条验收标准**根本无法在黄金样例上证明**。
> → 必须用**三段式**：① ERC-clean 固定件验 PASS 路径 ② 人工构造可修错例验修复路径 ③ A2 交付后终验。

**这条发现是报告「四道闸门缺一不可」的最佳实证，不要藏。**

---

## 两处自我修正（留痕，供报告「失败案例分析」用）

| 原判断（2026-11-25） | 被什么纠正 | 修正后 |
|---|---|---|
| 「72 条是布线/坐标层产物，坐标/栅格没对上」 | 16 条 wire 的 32 个端点**零偏移命中** | 生成器对 `class ∈ {power,ground}` **空实现** + 闲置脚缺 `no_connect` |
| 「黄金样例 parity 应判定一致」 | 实测 parity 不通过（41.2%） | 黄金图是**生成器有 bug 的产物**；网表对 ≠ 原理图对 → 改**三段式** |

---

## 待主线裁决 / 跨支线阻塞

| # | 事项 | 状态 |
|---|---|---|
| U1 | 任务书「DRC」措辞是否统一改为「ERC」 | ✅ 建议改（答辩标准回答见 `drc_notes.md` §0.2） |
| U2 | 黄金样例 72 条未连接是否先让 A 支线修 | 🔴 **跨支线阻塞 #1**，等 A 支线按上面的精确根因修 |
| U3 | 是否要做 PCB DRC | ✅ **不做**（任务清单 Q3） |
| U4 | 覆盖率用 28 还是 29 | ✅ 统一 **29/68 = 42.6%（含几何口径）** |
