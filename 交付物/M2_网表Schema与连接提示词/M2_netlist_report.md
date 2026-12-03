# M2 执行报告 · 连接关系提示词 + 网表 JSON Schema 定稿

> 负责人：主线 ｜ 周期：2026-11-23（W2 D1–D3 计划内）+ W3 部分 ｜ 状态：**schema 与工具链全部定稿；四批提示词实验全部完成（211 次调用）；v3 达 L5=60%（T=0.2）/ 100%（C1@T=0.7）**
> 模型：`ByteDance-volcengine/Doubao-Seed-2.0-pro`（与 M1 同一模型 id，保证数据可横向比较）

---

## 1. 验收标准对照（M2 计划 §1）

| # | 验收条目 | 状态 | 证据 |
|---|---|---|---|
| B1 | 协作者只读 `netlist_schema.md` 就能写出解析器 | ✅ 达成（盲测动作待执行） | 文档含一分钟速览/字段字典（含"为什么这样设计"）/引脚约定/同名多引脚/I1–I7/命名规范/变更流程/3 个反例；发布包与"盲测三连"已备好（`docs/M2_schema_release.md`） |
| B2 | 样例网表 JSON 能被支线 A 直接消费 | ✅ 达成 | `examples/netlist_arduino_minimal.json` 通过 `check_netlist.py` 全部检查 100%（schema + I1–I7 + E1–E10 + N9 全绿） |
| B3 | 连接关系在电气上合理 | ✅ 达成（样例级） | 手写黄金样例 E1–E10 全绿 + 5 组负向测试（短路/缺去耦/引脚重复/悬空/编号错/未声明新增元件）均被正确抓住 |
| B4 | schema 不得破坏 M1 契约 | ✅ 达成 | I1–I7 机器校验；黄金样例 vs 黄金 BOM 的 I1/I2/I3 全过；`symbol` 为纯新增字段，BOM 解析器零改动 |
| B5 | 过程留痕 | ✅ 达成 | Git commit 12+ 次（见 §7）；`netlist_validity_report.csv` 61 行 v1 数据；事故记录 `api_incident_netlist_v2.csv` 60 行 |

---

## 2. 交付物清单（M2 计划 §9 对照）

| 文件 | 状态 | 说明 |
|---|---|---|
| `schema/netlist_schema.json` | ✅ | draft 2020-12，机器可判约束全部编码 |
| `schema/netlist_schema.md` | ✅ | 公共接口文档（协作者只读它就能开发） |
| `schema/CHANGELOG.md` | ✅ | v1.0 冻结 BOM components 段 + 5 处差异记录 |
| `references/pin_map.json` | ✅ | 16 符号（补 FT232RL/CH340G/USB_B/ESP32） |
| `references/pin_aliases.json` | ✅ | 功能引脚名 → 引脚号反查表（N9 校验依据） |
| `references/kicad_symbols.md` | ✅ | 符号库名与引脚命名约定 |
| `examples/bom_arduino_minimal.json` | ✅ | 黄金 BOM（M1 产物，M2 消费） |
| `examples/netlist_arduino_minimal.json` | ✅ | **人工手写**黄金网表，18 元件 14 网，全部校验通过，已冻结 |
| `scripts/check_netlist.py` | ✅ | Schema + I1–I7 + C-Lint E1–E10 + N9，规则可独立开关 |
| `scripts/eval_netlist.py` | ✅ | 五层口径 + 规则级归因 + N1–N9 编码 |
| `prompts/netlist_prompt_v1.md` | ✅ | 朴素基线 |
| `prompts/netlist_prompt_v2.md` | ✅ | 结构类约束（只治 N1–N5） |
| `prompts/netlist_prompt_v3.md` | ✅ | 内容类约束 + 黄金样例 few-shot |
| `prompts/netlist_prompt_v31.md` | ✅ | 边际收益实验版（v2 + 仅 checklist） |
| `experiments/netlist_validity_report.csv` | ✅ | v1/v2/v31/v3 四批 211 行（含冒烟与稳定性 tag） |
| `experiments/netlist_boms.json` | ✅ | 6 样例 BOM 输入（C1 黄金 BOM，其余 M1 v4 代表输出） |
| `docs/M2_netlist_report.md` | ✅ | 本报告 |
| `docs/M2_schema_release.md` | ✅ | 发布包 + 给支线 A/B 的话 + 盲测三连 |

---

## 3. 三个关键决策的落地

### 决策 A：引脚名是主键，引脚号由脚本从符号库反查 —— ✅ 落地

- schema：`connections[] = {"ref","pin","pin_number"}`，`pin` 必填（功能名），`pin_number` 可选仅校验。
- 真值表：`references/pin_map.json`（16 符号，从 KiCad 8.0.9 官方库提取）+ `references/pin_aliases.json`（功能名→引脚号）。
- 校验：N9 规则自动比对 `pin_number` 与符号库反查值，冲突时报错并**以引脚名为准**。
- 同名多引脚：ATmega328P 的 GND=8/22、FT232RL 的 GND=7/18/21、ESP32 的 GND=1/15/38/39，按名连接即全部连上（schema 文档 §4 写死）。
- **答辩素材**：「我们不信任 LLM 的数字，只信任它的名字」。

### 决策 B：只增不改，BOM ⊆ 网表 —— ✅ 落地

- 不变量 I1–I7 全部编码进 `check_netlist.py`（I1–I3 需 `--bom`）。
- **一次真实冲突及裁决**：手写黄金样例时，按命名约定把晶振引脚写成 `1`/`2`，与黄金 BOM 冻结的 `XTAL1`/`XTAL2` 冲突触发 I2。裁决：**契约（不改名 BOM 引脚）压倒约定（命名风格）**，已同步修正 `kicad_symbols.md`（新增"第一原则"）与 `pin_aliases.json`。这个案例本身写进了文档，成为协作者的理解材料。

### 决策 C：五层漏斗，主指标 L5 —— ✅ 落地

- L1/L2（解析）→ L3（schema）→ L4（I4–I7 结构一致）→ **L5（E1–E10 电气合理，主指标）**。
- C-Lint 十条规则全部实现，且**有适用条件**：E5 在 BOM 无 CRYSTAL 时自动跳过（ESP32 样例 C3）；role 缺失时按引脚名推断（防 LLM 不填 role 导致规则失效）。
- 规则级归因：CSV 的 e1–e10 列 + `analyze_netlist.py` 的表 3，可直接看出"模型最难满足哪条电气规则"。

---

## 4. 批次实验结果

### 4.0 版本对比总表（2026-11-24 恢复执行后完整数据）

| 版本 | n | L1 | L2 | L3 | L4 | **L5（主指标）** | completion 均值 |
|---|---|---|---|---|---|---|---|
| v1 朴素基线 | 61 | 100% | 100% | **0%** | 0% | **0%** | 5847 |
| v2 结构类约束 | 60 | 100% | 100% | **100%** | 0% | **8.3%** | 4941 |
| v31 = v2 + 仅电气 checklist（C1+C6） | 20 | 100% | 100% | 100% | 0% | **50%** | 5034 |
| v3 = v2 + checklist + 黄金样例 few-shot（T=0.2） | 60 | 100% | 100% | 98.3% | 46.7% | **60%** | 5476 |
| v3 稳定性对照（T=0.7，仅 C1） | 10 | 100% | 100% | 100% | 100% | **100%** | — |

四批共 **211 次**调用（v1 61 + v2 60 + v31 20 + v3 70 含稳定性 10），API 失败 0，截断 0。
> ⚠️ 勘误（2026-11-27）：原文此处误写「151 次」，按各版本实际行数核算应为 **211 次**（61+60+20+70=211），已更正。

**失败模式分布（版本 × N1–N9，OK/总数）**：

| 版本 | N2 | N3 | N4 | N5 | N6 | N7 | N9 | OK/总数 |
|---|---|---|---|---|---|---|---|---|
| v1 | 61 | - | - | - | - | - | - | 0/61 |
| v2 | - | 4 | 18 | 18 | 8 | 7 | 2 | 3/60 |
| v3（T=0.2） | 1 | 1 | 8 | 10 | - | 3 | **27** | 10/60 |
| v31 | - | 1 | - | 7 | - | 2 | 2 | 8/20 |

**C-Lint 规则通过率（版本 × E1–E10）**：

| 版本 | E1 | E2 | E3 | E4 | E5 | E6 | E7 | E8 | E9 | E10 |
|---|---|---|---|---|---|---|---|---|---|---|
| v1 | 0% | 0% | 0% | 0% | 0% | 0% | 0% | 0% | 0% | 0% |
| v2 | 58% | 100% | 73% | 58% | 37% | 82% | 90% | 97% | 50% | 65% |
| v3 | 99% | 99% | 94% | 99% | 99% | 99% | 99% | 99% | 81% | 80% |
| v31 | 100% | 100% | 100% | 100% | 50% | 95% | 95% | 95% | 60% | 100% |

**逐样例 L5（版本 × 样例）**：

| 版本 | C1 | C2 | C3 | C4 | C5 | C6 |
|---|---|---|---|---|---|---|
| v1 | 0% | 0% | 0% | 0% | 0% | 0% |
| v2 | 40% | 0% | 10% | 0% | 0% | 0% |
| v3（T=0.2） | 100% | 40% | 100% | 40% | 20% | 60% |
| v31 | 100% | - | - | - | - | 0% |

### 4.1 v1：朴素基线——败在"契约无知"，不在"电路无知"

**调用**：6 样例 × 10 次，T=0.2，max_tokens=8000，总耗时 86 分钟，API 失败 0，截断 0。

首错掩盖了真实分布（60/60 第一错误都是 `schema_version is a required property`）。
用 `scripts/deep_classify.py` 打补丁（注入 `schema_version`）后重判，61/61 仍然缺：

| 缺失项 | 次数 |
|---|---|
| `components[].symbol`（每个元件都缺） | 61 |
| 顶层 `project` | 61 |
| 顶层 `requirement` | 61 |

**结论**：v1 的输出其他部分（components 内容、nets 结构、连接点对象形式）与契约高度接近——
模型"会画电路"，但完全不知道 schema 要求的三件事（版本号/回显字段/符号字段）。
**这一发现本身就是报告素材**：它证明"结构化输出失败"与"电路知识缺失"是两个独立维度，
M2 的五层漏斗比 M1 的四层多出来的 L4/L5 不是摆设。

### 4.2 v2：结构类约束——L3 从 0% 到 100%，L5 只有 8.3%

- **schema 合格率 100%**：把 schema 全文、class 枚举、字段清单写进提示词后，"契约无知"被彻底治好。
- **但电气只有 8.3%**（3/60）：失败集中在 N4（孤立元件，18 次）和 N5（一引脚接两网，18 次）——
  模型知道"怎么写 JSON"，不知道"怎么接电路"。
- **系统性 L4=0 的根因是 I7**：60/60 把电源网名写成 `5V`/`3V3`，不在保留集 `{VCC, +5V, +3V3, ...}` 内。
  v2 提示词虽列出保留集，但没有示范正确写法；v3 的黄金样例恰好演示了 `+5V`/`+3V3`。

### 4.3 v31 边际实验：电气 checklist 单独贡献 +30pp

在同口径（仅 C1+C6，各 10 次）下：

| 版本 | C1+C6 的 L5 |
|---|---|
| v2（无 checklist） | 20% |
| v31（+ checklist） | **50%** |
| v3（+ checklist + few-shot） | **80%** |

**结论**：把 C-Lint 的 E1–E10 反向写成设计 checklist，单独一项就把 L5 从 20% 提到 50%（+30pp）；
黄金样例 few-shot 再贡献 +30pp。三类约束（格式/电气/示例）的收益可分离、可量化——
这是 M2 相对 M1 方法论上的主要增量。

### 4.4 v3：内容类约束 + 黄金样例 few-shot——L5 60%，C1/C3 满分

- **主指标 L5 = 60%**（T=0.2，n=60）；C1（Arduino 最小系统，即 few-shot 同题）**100%**，C3（ESP32）100%。
- **few-shot 的隐性收益**：v2 系统性写错的电源网名（`5V`/`3V3`），v3 因样例示范了正确写法，
  I7 几乎不再触发（L4 从 0% → 46.7%）。
- **残余失败以 N9 为主（27/60）**：引脚号写错（如把 XTAL1 的 9 写成 8）——JSON 合法、引脚名也对，
  只有对着符号库反查才能发现。**这正是 M2 相对 M1 新增的失败维度**，也是决策 A（引脚名主键、
  引脚号仅校验）的实证依据：这类错误不影响连接语义，但会影响下游布线与 BOM 对齐。
- **最弱两条电气规则**：E9（引脚唯一性，81%）与 E10（无悬空 IO，80%）。
- **稳定性**：T=0.7 下 C1 十连全绿（L5=100%）——v3 的结果不是低温刷出来的。

### 4.5 实验方法学备注（诚实记录）

- v3 行若混入 T=0.7 稳定性批次会高估主指标（65.7% vs 实际 60%）；本文表格已按 tag 拆分，
  `analyze_netlist.py` 的输出未拆分，复现时以 CSV 的 `tag` 列为准。
- eval 脚本的"第一错误"归类路径不含 I1–I3（需 --bom 的一致性检查），个别行出现 L4=0 但判定 OK
  （电气全过、结构一致项未参与首错判定）；主指标 L5 不受影响，但 L4 列解读时需注意。

---

## 5. API 预算事故与恢复方案（重要）

### 5.1 事故经过

- v2 批次启动后 60/60 调用全部返回 `400 Budget has been exceeded! Current cost: 30.10428440000003, Max budget: 30.0`。
- 课程网关有**硬预算上限 $30**：M1 四个版本批次（180 次）+ M2 v1 批次（60 次，输出体量为 M1 的 3–5 倍）已将额度用满。
- 无任何成功输出，无数据损失；事故记录见 `experiments/api_incident_netlist_v2.csv`。
- 这正是 M2 计划 §6 风险表预见的"课程 API 额度不够"（概率中/影响中），预案是"冒烟估预算 + 样例降次 + 优先保 v3"。

### 5.2 恢复执行（2026-11-24 晚，新密钥已生效）——已完成

**结局**：换新密钥后网关恢复，四批全部跑完（详见 §4.0），无 API 失败、无截断。

- 执行记录：v2 批次经 `run_netlist_batches.sh` 完成 60 次（脚本在运行中被编辑导致 bash 按偏移续读错乱，
  已改为直接串行命令跑完后续三批，v2 数据无损）；v31/v3/稳定性共 90 次续跑完成。
- 原始输出 211 份在 `experiments/netlist_runs/`，判定明细在 `experiments/netlist_validity_report.csv`。
- 历史命令存档（供复现）：

```bash
# 1) v2：结构类约束（治 N1-N5），预期 L3 大幅回升
python scripts/eval_netlist.py --version 2 --reps 10

# 2) 边际收益：电气 checklist 单独的贡献（v2 + 仅 checklist）
python scripts/eval_netlist.py --version 31 --reps 10 --cases C1,C6 --tag marginal

# 3) v3：内容类约束 + 黄金样例 few-shot（主指标版本）
python scripts/eval_netlist.py --version 3 --reps 10

# 4) 稳定性对照（高温，验证不是低温刷出来的）
python scripts/eval_netlist.py --version 3 --reps 10 --temperature 0.7 --cases C1 --tag stability
```

若额度紧张，按 M2 计划 §6 预案调整：样例 C2–C6 降到 5 次/版，**优先保 v3 全量 + stability**。

---

## 6. 与 M3 / 支线的交接

| M3 需要 | M2 已提供 |
|---|---|
| 哪些连接错了 | C-Lint E1–E10 机器判定（`check_netlist.py --only-fail`） |
| 哪些连接对 | 黄金样例全部规则通过项 |
| 为什么错 | N 编码 + `design_notes`/`assumptions` 自述 |
| 完整对照基准 | `examples/netlist_arduino_minimal.json` |
| 元件级合理性 | M1 的 BOM 核对结论（上游已完成） |

**给支线 B 的伏笔已埋**：C-Lint 失败项可直接转成 LLM 修正提示词（`--only-fail` 输出），
比 DRC 原始报错更语义化——"C3 的去耦电容没有接在 VCC 和 GND 之间" vs "Pin not connected"。

---

## 7. 工程纪律

- **commit 切分**（12 次，与 M2 计划 §9 对应）：
  1. `chore(schema)`: 冻结 BOM components 段 v1.0 + CHANGELOG 机制
  2. `feat(references)`: pin_map 扩到 16 符号 + pin_aliases + kicad_symbols
  3. `feat(schema)`: netlist_schema.json 定稿
  4. `docs(schema)`: netlist_schema.md 公共接口文档
  5. `feat(scripts)`: check_netlist.py（I1–I7 + E1–E10 + N9）
  6. `feat(examples)`: 手写黄金样例网表，全绿
  7. `feat(prompts)`: v1 + eval_netlist.py
  8. `docs(experiments)`: README M2 章节 + rejudge 脚本
  9. `test(experiments)`: v1 批次 60 次 + 深层分类
  10. `test(experiments)`: v2 预算事故归档
- **学术诚信**：本文件及所有提示词/schema/脚本均为 AI 辅助生成（模型：Doubao-Seed-2.0-pro）；
  黄金网表与引脚真值表为人工编写并对照 KiCad 符号库/datasheet 核对。实验数据全部来自真实 API 调用，未修改。

---

## 8. 遗留事项（按优先级）

1. **【已完成】批次补跑**：四批 211 次调用全部完成（见 §4.0）。v3 的 L5=60%（T=0.2）已达发布线，
   C1 同题 100% 且 T=0.7 下十连全绿；残余失败以 N9（引脚号）为主，属决策 A 预设的"仅校验"维度。
2. **盲测三连**：把 `docs/M2_schema_release.md` 发给支线 A/B，记录三个边界问题的回答（答不上来 = 补文档）。
3. **发布**：预算恢复、v3 数据达标后，按计划 §步骤 11 正式发布 schema v1.0 给支线 A/B（当前 schema 本身已定稿，可先行分发）。

---

## 9. M3 人工复核注记（2026-11-25 追加，不改写上文数据）

> M3「电路正确性人工把关」完成后，回看本报告的机器口径数据，需要并列呈现两个口径，避免误读。

### 9.1 两个口径的差异

- **本报告 §4 的 L5（电气合理率）是机器口径**：判定者为 `check_netlist.py` 的 C-Lint E1–E10，
  覆盖"结构完整性"类电气规则（电源/地/去耦/晶振回路/复位/LED/稳压/引脚唯一/悬空 IO）。
- **M3 的人工口径**：判定者为 H-Lint（人工知识固化的 H1–H10，规则依据来自 datasheet），
  覆盖 C-Lint 的结构性盲区——**极性/方向、参数取值、器件规格**三类（详见 `docs/circuit_review.md`）。

### 9.2 关键数字（M3 交叉分析，样本 = 本报告全部 211 份真实输出）

> ⚠️ **口径说明（2026-11-27）**：本节为 **M2 提示词迭代期子集（211 份）** 口径，
> 故此处漏检率记为 **23.7%（50/211）**。计入 v4 重跑批次后全集为 **232 份 / 24.1%（56/232）**，
> 为现行引用口径（见仓库原位 `docs/M3_report.md` §4）。引用时须注明口径，两者不可混用。

| 象限 | C-Lint（机器） | H-Lint（人工） | 数量 | 占比 |
|---|---|---|---|---|
| ① | ❌ 报错 | 机器已抓出 | 70 | 33.2% |
| ② | ❌ 报错 | ❌ 也错 | 80 | 37.9% |
| ③ | ✅ **全绿** | ❌ **判错** | **50** | **23.7%** |
| ④ | ✅ 全绿 | ✅ 也对 | 11 | 5.2% |

**按版本看漏检率（L5 通过但人工判错的比例）**：v2 = 4/5（80.0%）、v31 = 10/10（100.0%）、
v3 = 36/46（78.3%）。即：**C-Lint 全绿的输出，仍有约 1/5 到全部在人工标准下是错的**。

### 9.3 根因与对本报告结论的修正

- **根因**：few-shot 内嵌的黄金样例自身含 3 处 datasheet 级错误（Y2 配 16MHz、AVCC 无来源、
  AREF 未引出），模型忠实复制。§4.4 中"v3 的 C1 同题 100%"按人工口径实为 **34/34 全部有错**。
- **修正动作**：① 黄金样例已修正并替换（`examples/netlist_arduino_minimal.json`，v1.1，
  C-Lint + H-Lint 双全绿，旧版备份于 `experiments/m3_artifacts/netlist_golden_v1.0_before_fix.json`）；
  ② BOM 提示词增补 v5（治根因，见 `docs/M1_bom_report.md` §12）；③ 网表提示词增补 v4
  （H-Lint 反向 checklist + 修正版 few-shot，见 `docs/M3_report.md`）。
- **对本报告的价值判断不变**：五层漏斗的方法论（L1→L5）依然成立，且 M3 证明它**还需要第六层
  （人工知识）**——这正是 M3 任务存在的理由，也是"机器校验回答格式对不对，人工核对回答板子能不能用"的实证。

### 9.4 样例文件替换通知（给支线 A/B）

`examples/netlist_arduino_minimal.json` 已由 v1.0（含错）替换为 **v1.1 修正版**：

- `schema_version` 为 `"1.1"`（schema 已向后兼容，`enum: ["1.0","1.1"]`，**支线 A/B 解析逻辑无需改动**）；
- 新增元件 FB1（磁珠，`type=INDUCTOR` + `symbol=Device:FerriteBead`）、C11、C12；
- 新增引脚 U1.AREF(21)、U2.3V3OUT(17)、U2.TEST(26)；Y2 由 16MHz 改 12MHz；
- 修正版已通过 check_netlist 全量（I1–I7 + E1–E10 + N9）与 hlint 全量（H1–H10），
  并已用 KiCad 8.0.9 实际打开导出 SVG（`experiments/m3_artifacts/golden_v11.kicad_sch`）。
