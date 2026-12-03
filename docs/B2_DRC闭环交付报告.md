# B2 交付报告 · DRC/ERC 检查闭环

> 支线 B · 任务 B2「实现 ERC 闭环脚本」　完成日期：2026-12-03
> 产出物：`scripts/drc_loop.py` + 5 个配套模块 + `experiments/b2/` + `docs/drc_iteration_log.md`
> 验收标准：**能自动完成「报错 → 修正 → 通过」的闭环；迭代日志完整，可作为报告实验数据**

---

## 0. 一句话结论

**B2 已交付并实测通过。** 5 个受控缺陷注入实验全部符合预期：

| 用例 | 注入缺陷 | 期望 | 实测退出码 | 实测 LLM 调用 | 判定 |
|---|---|---|---|---|---|
| `clean` | 无（干净基线） | PASS | 0 | 0 | ✅ |
| `L2_power` | 电源网 class 被误标为 signal | 找出来 → LLM 修 → PASS | 0 | 1 | ✅ |
| `L2_uart` | UART TX/RX 对调 | H-Lint 抓到 → LLM 修 → PASS | 0 | 1 | ✅ |
| `L1_stray` | 原理图插入悬空线（布线层） | **挂起，不喂 LLM** | 4 | 0 | ✅ |
| `L3_break` | 原理图删掉连线（意图层） | **挂起，不喂 LLM** | 4 | 0 | ✅ |

回归测试 **34/34 通过**；A2 12/12、M4 7/7、H-Lint 14/14、C-Lint ALL PASS 全绿。

---

## 1. ⚠️ 交付前必须先说清楚的一件事：计划的前提已被推翻

`B2_执行计划.md` 写于 **A2 交付之前**。当时基线是「黄金原理图」——一个**本身就有 89 条 ERC 违规**
的旧产物，计划据此论证「89 条违规全部归支线 A，LLM 无事可修 → 闭环无法在真实数据上验证，
只能在注入实验上证明」。

**A2 交付后这个前提不成立了。** A2 的 `json_to_sch.py` 产出 **ERC 零违规 + parity 完全一致**的原理图，
于是：

| 计划里的假设 | A2 交付后的实测 | 影响 |
|---|---|---|
| 基线有 89 条 ERC 违规 | 基线 **0 条** | 闭环有了真正的 PASS 起点 |
| 缺陷必须靠「注入」才能演示 | 可用 A2 生成器做**真实**的「改网表 → 重生成 → 复查」闭环 | 闭环从「模拟」升级为「真实」 |
| 计划 §0.3 的 `lost=5 / extra=1 / dangling=71` | A2 产物：**lost=0 / extra=0 / dangling=0** | 旧基线数据只能作为历史对照 |

因此 B2 的实现**没有照抄计划**，而是先做了两个前置探针，把「缺陷 → ERC 违规」的映射**重新实测**
（`scripts/probe_defects.py`、`scripts/probe_sch_defects.py`，产物在 `experiments/b2/probe/`）。
实测结果直接决定了分类器的判据（见 §3）。

---

## 2. 交付物清单

### 2.1 新增脚本（6 个）

| 文件 | 行数 | 职责 |
|---|---|---|
| `scripts/drc_loop.py` | ~560 | **闭环主控**：编排 + 六道终止条件 + LLM 修正 + schema 校验回滚 + 幂等性 |
| `scripts/parse_erc.py` | ~230 | **ERC 解析器**：severity 过滤 + ref/pin 抽取（规避 B1 的四个坑） |
| `scripts/check_parity.py` | ~140 | **网表保真闸门**：A2 `parity_check.py` 的薄适配层 |
| `scripts/drc_classify.py` | ~330 | **三层分类 + 处置路由**（B2 的核心） |
| `scripts/drc_feedback.py` | ~230 | **修正提示词组装**（H-Lint/C-Lint 为主料，L2 ERC 为辅料） |
| `scripts/drc_iterlog.py` | ~330 | **迭代日志**：CSV（utf-8-sig）+ Markdown 渲染 |

配套 3 个：

| 文件 | 职责 |
|---|---|
| `scripts/inject_defect.py` | 受控缺陷注入器（网表层 + 原理图层） |
| `scripts/run_b2_experiments.py` | 实验执行器（一���命令跑完 5 个验收用例） |
| `scripts/test_drc_loop.py` | 回归测试（34 个用例） |

### 2.2 实验数据

```
experiments/b2/
├── probe/          两个前置探针的实测映射表（defect_map.json / sch_defect_map.json）
├── injected/       各用例的注入产物（注入后的网表 + 原理图 + manifest）
├── exp/            5 个用例的迭代日志（iteration_log.csv / .md）+ prompts/ + summary.json
└── summary.json    汇总（供 B3 直接消费）
```

---

## 3. 分层判据：实测出来的，不是照抄计划

### 3.1 实测的缺陷 → 违规映射

**网表 JSON 层**（`experiments/b2/probe/defect_map.json`）：

| 注入方式 | 实测结果 |
|---|---|
| 电源网 class power→signal | ✅ 生成成功，ERC **1 条 `power_pin_not_driven`** → **L2** |
| UART TX/RX 对调 | ✅ 生成成功，ERC **0 条**，只有 H-Lint H2 抓到 → **L2** |
| 重复位号（C12→C1） | ⛔ **生成器直接拒绝**（退出码 4），走不到 ERC |
| 断开去耦（C11.1） | ⛔ 同上，被生成器的网表不变量 I5 拦住 |

**原理图层**（`experiments/b2/probe/sch_defect_map.json`）：

| 注入方式 | 实测 ERC | 实测 parity | 归层 |
|---|---|---|---|
| 插入悬空线段 | `wire_dangling`(error) | PASS | **L1** |
| 线端点偏栅格 0.01mm | `pin_not_connected`(error) + `endpoint_off_grid`(warning) | DIFF | **L3** |
| 删掉一根连线 | `pin_not_connected`×2(error) | DIFF | **L3** |
| 挪走一个 label | `pin_not_connected` + `label_dangling`(error) | DIFF | **L3** |

### 3.2 三个由此得出的、计划里没有的结论

**①「网表 JSON 层的 disconnect / 重复位号缺陷无法注入」—— 不是 ERC 抓不到，是更早的闸门抓到了。**

A2 的生成器在渲染前就检查网表不变量 I5（同一引脚不得出现在两个网络），
重复位号与引脚冲突会被**直接拒绝**（退出码 4，短路错误）。
这说明 B2 的闭环实际上**站在 A2 的身后**——A2 已经是第一道闸门，B2 是第二、第三道。
报告里这一点必须写清楚，否则会被误读成「ERC 抓不到重复位号」。

**②「线端点偏栅格」实测落到 L3 而非 L1 —— parity 先行判据自动纠正了直觉。**

偏移 0.01mm 后 KiCad 认不出这条线连接了谁，导出网表里该引脚成了孤立点，
parity 随之 DIFF → 按「parity 先行」判据归 L3，**不需要额外的启发式规则**。

**③ UART 回环缺陷 ERC 报 0 条 —— 这是「ERC ≠ DRC」最有说服力的一次实证。**

`U2.TXD ↔ U1.PD1`、`U2.RXD ↔ U1.PD0` 构成 TX↔TX / RX↔RX 回环，
信号连接本身合法，**ERC 一条都不报**；只有 H-Lint H2 抓到 4 条。
→ 直接印证了 M3 的结论「ERC 治不了接对了没有」，
也直接证明了 **B2 必须把 H-Lint/C-Lint 作为提示词主料**，而不是只用 ERC。

### 3.3 分类器实现

判据（`drc_classify.classify`）：

```
对每条 ERC 违规 v：
  第 0 步  parity ≠ PASS 且 v 涉及「丢失/误连的引脚」 → L3 意图层（按网络 class 分 lost-power / lost-signal / misconnect）
  第 1 步  布线类（wire_dangling / pin_not_connected / endpoint_off_grid / label_dangling）→ L1 布线层
  第 2 步  电气类（power_pin_not_driven / pin_not_driven / driver_conflict / duplicate_reference …）→ L2 电气层
  第 3 步  工程噪声族（lib_symbol_issues / bus_* / netclass_* …）→ L0
另：H-Lint / C-Lint 的失败项 → L2（**但 parity ≠ PASS 时不参与路由**）

路由：L3 或 L1 存在 → SUSPEND（不喂 LLM）；只有 L2 → LLM；全无 → PASS
```

**parity 先行是防死循环的第 0 道防线**：只要 parity 不一致就永远不喂 LLM，
LLM 调用数天然为 0，不可能死循环。`test_anti_deadlock_l1_never_routes_to_llm` 与
`test_anti_deadlock_l3_never_routes_to_llm` 两个回归测试专门守护这条不变式。

---

## 4. 闭环是怎么跑通的（真实数据）

### 4.1 L2 电气层：`L2_power`

```
轮 1 | ERC 退出码 5 | 违规 {"power_pin_not_driven": 1} | parity PASS | L1/L2/L3 = 0/3/0 | 路由 LLM
     | 动作 LLM_FIX | token 8956+8891 | 耗时 119.5 s
     | 改动摘要：改网 AVCC 的 class：signal → power
轮 2 | ERC 退出码 0 | 违规 {} | parity PASS | L1/L2/L3 = 0/0/0 | 路由 PASS | 动作 PASS
终止原因 = PASS，退出码 0，LLM 调用 1 次
```

LLM 拿到提示词后做的是**最小语义修正**：把 AVCC 网的 `class` 从 `signal` 改回 `power`。
重新渲染后 U1.AVCC 重新获得 power_out 驱动 → ERC 归零 → 闭环收敛。

### 4.2 L2 语义层：`L2_uart`（ERC 完全看不见的缺陷）

```
轮 1 | ERC 退出码 0 | 违规 {} | parity PASS | L1/L2/L3 = 0/4/0 | 路由 LLM
     | 动作 LLM_FIX | token 9225+9781 | 耗时 123.4 s
轮 2 | ERC 退出码 0 | 违规 {} | parity PASS | L1/L2/L3 = 0/0/0 | 路由 PASS
终止原因 = PASS，退出码 0，LLM 调用 1 次
```

**这一轮 ERC 报 0 条违规**，4 条 L2 全部来自 H-Lint H2（「U1.PD0(RX) 与 U2.RXD(RX) 直连，未交叉」）。
若分层器只看 ERC，这个缺陷会永远 routing=PASS → **漏检**。
回归测试 `test_uart_loopback_is_invisible_to_erc` 专门把这条钉死。

### 4.3 L1 / L3：必须挂起，且 LLM 调用数为 0

```
L1_stray | ERC 1 条 wire_dangling | parity PASS | L1=1 | 路由 SUSPEND | 退出码 4 | LLM 调用 0
L3_break | ERC 2 条 pin_not_connected | parity DIFF | L1=1 L3=3 | 路由 SUSPEND | 退出码 4 | LLM 调用 0
```

这两个用例是**反例对照**：证明分层器**不是**把所有违规都当 L2 喂给 LLM。
若 D1 类缺陷也被喂给 LLM，说明 parity 前置没生效 → 实验失败。

---

## 5. 终止条件与退出码

### 5.1 退出码

| 码 | 含义 | 什么情况 |
|---|---|---|
| 0 | **PASS** | ERC 0 error + parity PASS + C-Lint/H-Lint 全绿 |
| 1 | 未通过 | 轮次上限 / 连续两轮无改善 / 修正被拒 / 幂等命中 |
| 2 | 环境或参数错误 | 文件不存在、kicad-cli 缺失、网表 JSON 非法 |
| 3 | **原理图加载失败** | KiCad 退出码 3 透传 → **生成器坏了**，不是设计有错 |
| 4 | **挂起** | 存在 L1/L3 生成器侧问题 → 等支线 A |
| 5 | LLM 失败 | API 报错 / 输出截断 / JSON 解析失败（重试 1 次后仍失败） |

⚠️ **3 与 4 的区分很重要**：3 = 我方生成器坏了（要改代码），
4 = 设计侧存在 A 支线要修的问题（不是闭环失败）。混淆二者会让报告把「别人的锅」算成闭环失败。

### 5.2 六道终止条件（任一触发即停）

1. **PASS**：ERC 0 + parity 一致 + lint 全绿 → 退出码 0
2. **轮次上限** `--max-rounds`（默认 5）→ 退出码 1
3. **连续两轮无改善** → 退出码 1
4. **L1 / L3 存在** → 挂起，退出码 4
5. **KiCad 退出码 3**（加载失败）→ 中止报警，退出码 3
6. **LLM 调用失败** → 重试 1 次后仍失败则中止，退出码 5

另加两条**幂等性护栏**：
- 修正结果与上一轮 sha1 相同 → `IDEMPOTENT_HIT`，不消耗下一轮预算
- 修正后网表违反 schema 或 C-Lint 失败 → `REJECT_INVALID`，**回滚到上一轮**，坏网表绝不喂给生成器

---

## 6. 踩过的坑（实测记录）

### 坑 1 · LLM 输出被 `max_tokens` 截断 → JSON 解析失败

首次跑闭环时报 `ABORT_LLM`。原因：完整网表 JSON 的输出需要 **≈8.6k tokens**，
而初始设置 `max_tokens=8000` → 输出被砍成半截 JSON。

- 修复：`--max-tokens` 默认提到 20000，并**显式检测 `finish_reason == "length"`**，
  直接判「截断」而不是浪费一轮去解析半截 JSON。
- 实测 token 消耗：prompt 8.9k + completion 8.9k（prompt 侧主要是完整网表 JSON 的回显）。

### 坑 2 · 分类器只看 ERC 会漏掉一类缺陷

初版分类器只处理 ERC 违规，导致 `L2_uart` 这种「ERC 0 条」的缺陷永远 routing=PASS。
修复：把 H-Lint / C-Lint 的失败项也纳入分层（归 L2），
但**只在 parity 一致时才允许路由到 LLM**。

### 坑 3 · 提示词的 ERC 段过滤不能靠调用方自觉

初版 `_fmt_erc` 直接渲染传入的所有条目。回归测试 `test_l2_only_in_erc_section` 发现：
若误传 L1 条目，它会出现在提示词里 → LLM 会去「修布线」→ 死循环。
修复：**过滤下沉到渲染层**（`_fmt_erc` 内部按 `layer != "L2"` 剔除），
而不是只靠调用 `drc_loop` 时传对。这是硬约束，不能靠自觉。

### 坑 4 · `endpoint_off_grid` 是 warning 不是 error

B2 计划把 `endpoint_off_grid` 归到 L2 集合，实测它是 **warning**，
默认只算 error 的口径下根本不会进 violations。
`parse_erc` 的 `include_warnings` 参数默认关闭（warning 单独统计，不进闭环判定）。

### 坑 5 · ERC 报告必须在带工程文件的工作区里跑

B1 的坑 ①：裸 `.kicad_sch` 会产生假的 `lib_symbol_issues` 告警（68 条）。
`parse_erc.make_workspace` 每次都补齐 `.kicad_pro` + 绝对路径 `sym-lib-table`，
实测基线 ERC = **0 条**（不是 68 条假告警）。

### 坑 6 · 不要把 KiCad 的 `bin` 目录加进 `PATH`（会「吃掉」Python 依赖）

**实测于独立 fresh-clone 复现时**：`python scripts/test_drc_loop.py` 报 3 个 error，
报错是 `缺少依赖: pip install jsonschema` —— 但 `jsonschema` **明明装了**
（`python -c "import jsonschema"` 直接成功）。

根因：KiCad 8 **自带一套 Python 3.11**（`D:\KiCad8\bin\python.exe` + `Lib\site-packages`）。
一旦把 `D:\KiCad8\bin` 加进 `PATH`，Python 的 `sys.path` 会变成：

```
['', 'D:\\KiCad8\\bin\\DLLs', 'D:\\KiCad8\\bin\\Lib', 'D:\\KiCad8\\bin\\Lib\\site-packages', ...]
```

→ 解析到你**用户级** site-packages 的路径被挤掉 → `yaml` / `jsonschema` 双双「消失」。

- 修复：**只用 `KICAD_CLI` 环境变量**指向 `kicad-cli.exe`；脚本已内置
  `D:\KiCad8\bin\kicad-cli.exe` 的自动探测，通常连这个都不用设。
- 已在 `README.md` §1 加了警告与排查方法（`python -c "import sys; print(sys.path[:6])"`）。
- **这条值得写进报告**：它会伪装成「依赖没装」的假象，排查方向完全相反。

---

## 7. 遗留与建议

| # | 事项 | 影响 | 建议 |
|---|---|---|---|
| 1 | **闭环只验证了「单次缺陷 → 修好」**，未验证「多缺陷并存 → 一次性全修」 | 低 | 报告如实说明；多缺陷可由 `--max-rounds` 逐轮收敛 |
| 2 | LLM 修正的**可靠性**依赖提示词与模型版本 | 中 | 提示词模板已入库为契约（`prompts/drc_fix_prompt.md`），改动需同步测试 |
| 3 | `L1_offgrid_wire`（线端点偏栅格）实测归 **L3** 而非 L1 | 低 | 由 parity 先行判据自动处理，已在 §3.2 记录；若后续要细分 L1/L3，可再引入启发式 |
| 4 | 闭环目前**只改网表 JSON**，不改原理图 | — | 这是刻意的：布线是坐标问题，LLM 改不动。原理图层问题一律挂起 |
| 5 | **B3 的 CSV 契约需与支线 B 对齐一次** | 中 | `drc_iterlog.CSV_HEADER` 已定死，B3 直接消费 `experiments/b2/exp/summary.json` 与各 `iteration_log.csv` |

---

## 8. 复现命令

```bash
# 1. 前置探针（缺陷 → ERC 违规映射，重新实测）
python scripts/probe_defects.py
python scripts/probe_sch_defects.py

# 2. 回归测试（34 个用例，不依赖网络）
python scripts/test_drc_loop.py

# 3. 全部 5 个验收实验（会真实调用 LLM，约 4 分钟）
python scripts/run_b2_experiments.py

# 4. 只干跑不调 LLM（约 15 秒）
python scripts/run_b2_experiments.py --no-llm

# 5. 渲染汇总日志
python scripts/drc_iterlog.py --csv experiments/b2/exp/L2_power/iteration_log.csv \
                              --md  /tmp/one_case.md --terminate PASS
```

---

## 9. 与计划的偏差（诚实记录）

| 计划的说法 | 实际实现 | 原因 |
|---|---|---|
| 6 个平铺模块（`parse_erc` / `check_parity` / `drc_classify` / `drc_feedback` / `drc_iterlog` / `drc_loop`） | ✅ 完全一致 | — |
| `check_parity.py` 重新实现 parity 引擎 | 改为 **A2 `parity_check.py` 的薄适配层** | A2 已实现完整引擎（连通分量等价类 + 三级引脚解析 + 同名多引脚展开 + 四档差集），重写会产生第二套口径 |
| D1 断开去耦 → 期望 ERC `pin_not_connected` | 改为 **原理图层注入**（插入悬空线） | 净表层注入被 A2 的 I5 不变量提前拦下，走不到 ERC |
| D3 重复位号 → 期望 ERC `duplicate_reference` | 同上，**由生成器退出码 4 提前拦截** | 同上；这是「更早的闸门」而非缺陷 |
| D4 电源无驱动 | 实测改为**电源网 class 被误标为 signal** → `power_pin_not_driven` | 这才是 A2 架构下真实可达的「电源无驱动」形态 |
| 未列入的 UART 回环缺陷 | **新增为独立用例 `L2_uart`** | 实测 ERC 报 0 条，是「ERC ≠ DRC」的最强实证 |
| 「黄金样例跑出 SUSPEND」作为验收 ③ | 改为 **`L3_break` 用例**（parity DIFF → SUSPEND） | 黄金样例已被 A2 取代（A2 产物 PASS）；改用等价的原理图层缺陷 |
| L3 分档只用「2pin / Npin」 | 改为 **lost-power / lost-signal / misconnect**（按网络 class） | 实测证明引脚数不是判据（B2 计划 §3 决策 C 已指出这点，此处落地） |
