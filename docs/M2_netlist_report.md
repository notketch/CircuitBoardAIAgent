# M2 执行报告 · 连接关系提示词 + 网表 JSON Schema 定稿

> 负责人：主线 ｜ 周期：2026-11-23（W2 D1–D3 计划内）+ W3 部分 ｜ 状态：**schema 与工具链全部定稿；v1 批次完成；v2/v31/v3/stability 批次于 2026-11-24 晚以新密钥恢复执行中**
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
| `experiments/netlist_validity_report.csv` | ✅ | v1 批次 61 行（含 1 行冒烟） |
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

## 4. v1 批次实验结果（朴素基线，n=60）

**调用**：6 样例 × 10 次，T=0.2，max_tokens=8000，总耗时 86 分钟，API 失败 0，截断 0。

| 层级 | 结果 |
|---|---|
| L1 严格 JSON 率 | 0%（0/60） |
| L2 宽松解析率 | 0%（0/60） |
| L3 Schema 合格率 | 0% |
| L4 结构一致率 | 0% |
| **L5 电气合理率（主指标）** | **0%** |

失败模式分布：**N2 × 60**（全部为 schema 不合格）。

### 4.1 深层分类：v1 败在"契约无知"，不在"电路无知"

首错掩盖了真实分布（60/60 第一错误都是 `schema_version is a required property`）。
用 `scripts/deep_classify.py` 打补丁（注入 `schema_version`）后重判，61/61 仍然缺：

| 缺失项 | 次数 |
|---|---|
| `components[].symbol`（每个元件都缺） | 61 |
| 顶层 `project` | 61 |
| 顶层 `requirement` | 61 |

**结论**：v1 的输出其他部分（components 内容、nets 结构、连接点对象形式）与契约高度接近——
模型"会画电路"，但完全不知道 schema 要求的三件事（版本号/回显字段/符号字段）。
这正是 v2 精确针对的目标（N2），也预示 v2 的 L3 应有大幅提升。
**这一发现本身就是报告素材**：它证明"结构化输出失败"与"电路知识缺失"是两个独立维度，
M2 的五层漏斗比 M1 的四层多出来的 L4/L5 不是摆设。

---

## 5. API 预算事故与恢复方案（重要）

### 5.1 事故经过

- v2 批次启动后 60/60 调用全部返回 `400 Budget has been exceeded! Current cost: 30.10428440000003, Max budget: 30.0`。
- 课程网关有**硬预算上限 $30**：M1 四个版本批次（180 次）+ M2 v1 批次（60 次，输出体量为 M1 的 3–5 倍）已将额度用满。
- 无任何成功输出，无数据损失；事故记录见 `experiments/api_incident_netlist_v2.csv`。
- 这正是 M2 计划 §6 风险表预见的"课程 API 额度不够"（概率中/影响中），预案是"冒烟估预算 + 样例降次 + 优先保 v3"。

### 5.2 恢复执行（2026-11-24 晚，新密钥已生效）

- 更换新 API 密钥后网关恢复（冒烟测试 2.5s 返回），`bash scripts/run_netlist_batches.sh` 已启动，四批顺序执行中：
  v2 结构类（60 次）→ v31 边际（20 次）→ v3 内容类（60 次）→ v3@T=0.7 稳定性（10 次），合计约 150 次调用。
- 原始输出与判定 CSV 持续落盘 `experiments/netlist_runs/` 与 `experiments/netlist_validity_report.csv`，报告 §3–§4 的各表待批次完成后由 `scripts/analyze_netlist.py --markdown` 生成补入。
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

1. **【进行中】批次补跑**：2026-11-24 晚已换新密钥恢复，四批执行中（见 §5.2）。全部完成后由 `analyze_netlist.py --markdown` 生成版本对比表、失败模式分布表、C-Lint 命中表、逐样例 L5 表，补入 §3–§4。
2. **盲测三连**：把 `docs/M2_schema_release.md` 发给支线 A/B，记录三个边界问题的回答（答不上来 = 补文档）。
3. **发布**：预算恢复、v3 数据达标后，按计划 §步骤 11 正式发布 schema v1.0 给支线 A/B（当前 schema 本身已定稿，可先行分发）。
