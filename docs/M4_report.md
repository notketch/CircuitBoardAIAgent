# M4 整合报告 · 统一入口、双闸门与后段检查

> 实施日期：2026-12-01  
> 代码范围：仅新增 M4 集成层与验收产物；未修改 M1–M3 的 `prompts/`、`schema/`、`examples/`、`scripts/check_netlist.py`、`scripts/hlint.py`。  
> 仓库当时仍有支线 B/C 的未提交在制品，本报告不将其计入 M4 交付。

## 0. 验收结论

M4 的**集成骨架、双闸门、确定性改需求、ERC/parity 兜底、闸门实证和 README 离线验收**已落实；但**不能宣称 M4 全部完成**，因为 A2/B2/C1 仍未交付。

| 验收项 | 状态 | 证据/阻塞 |
|---|---|---|
| M4-1 接入支线 A | ⛔ 阻塞 | 全仓库仍无 `scripts/json_to_sch.py`；已实现契约调用与清晰报错 |
| M4-2 接入支线 B | 🟡 部分 | 已实现 B2 契约调用；B2 缺席时使用单轮 ERC + parity 等价兜底 |
| M4-3 一句话端到端 | ⛔ 阻塞 | LLM 编排已实现，但 A2 缺席，不能生成新原理图 |
| M4-4 改需求重生成 | 🟡 部分 | C9 成功、C5 被 H3 拦截并回滚已在网表阶段实跑；完整原理图重生成等 A2 |
| M4-5 README 5 分钟 | 🟡 离线路径通过 | 干净 venv 安装成功；Tier 0、正对照、回归全绿；真正端到端仍阻塞 |
| M4-6 README §5/§6 | ✅ | 根 README 已补项目结构、职责、系统架构与数据流 |
| M4-7 闸门有效性 | ✅ 离线部分 | 6 负例 + C5 变体 + 黄金图 + clean 固定件；ERC 105/112 已复现 |

**本次没有调用 LLM API**：自然语言路径已实现，但 A2 缺失使端到端验收无法成立；为避免无结论的 token 消耗，只核查了 `.env` 的变量名，未读取或输出密钥值。

---

## 1. 接口契约

### C1 · 原理图生成器

```text
python scripts/json_to_sch.py --netlist <json> --out <sch>
```

- 输出：`.kicad_sch`
- 退出码：`0` 成功；`2` JSON 非法；`3` 未知符号；`4` 引脚歧义
- `main.py` 使用子进程调用，不强制交互；日志写入 `sch_generator.log`

### C2 · 检查闭环

```text
python scripts/drc_loop.py --sch <kicad_sch> --netlist <json> --max-iters N
```

- 输出：ERC JSON、迭代日志 CSV、parity 报告
- 退出码：`0` 通过；`5` 仍有违规；`3` 加载失败
- B2 缺席时，M4 使用 `run_fallback_check()`：单轮 `kicad-cli sch erc` + XML 网表导出 + 连通分量 parity + SVG 导出。该路径**不是自动修复闭环**。

### C3 · 闸门失败项

统一为：

```json
{"stage": "H-Lint", "rule_id": "H3", "ref": "C5", "pin": "", "severity": "error", "message": "..."}
```

C-Lint 与 H-Lint 各有一个适配器，失败项直接进入 LLM 反馈提示词。

### C4 · 产物目录

```text
runs/<run_id>/
├── bom.json
├── netlist.json
├── check.json
├── hlint.json
├── hlint.csv
├── attempts/
├── sch/
│   └── preview.svg
├── erc.json
├── parity.json
├── iter_log.csv
└── summary.json
```

输出目录已存在且非空时拒绝覆盖，保证历史可复现。

---

## 2. 架构与数据流

```text
自然语言需求
  → BOM v5 → bom.json
  → 网表 v4 → netlist.json
  → G1 C-Lint（Schema/I1–I7/E1–E10/N9）
  → G2 H-Lint（H1–H10）
  → 失败：结构化反馈 → LLM 重生成，最多 3 轮
  → S3 json_to_sch.py → .kicad_sch
  → S4 drc_loop.py → ERC + parity + iter_log.csv
  → KiCad 8 可打开的原理图
```

实现拆分：

- `scripts/main.py`：CLI、阶段状态机、LLM 编排、确定性修改、回滚。
- `scripts/pipeline/gates.py`：冻结校验器适配、失败项规范化、ERC/parity 兜底、KiCad 导出。
- `scripts/run_gate_matrix.py`：离线复现闸门矩阵。
- `scripts/test_m4_pipeline.py`：6 项回归测试。

关键决策：

1. **目录统一 `scripts/`**，与 M1–M3 报告路径一致。
2. **单入口 + `--stage`**，每一阶段可单独运行定位。
3. **C/H 失败才反馈 LLM**；L1 布线/连接错误不喂 LLM，避免死循环。
4. **改需求使用确定性 JSON 修改**，不直接让 LLM 改网表。
5. **A2/B2 缺席显式降级**：`summary.json` 标记 `golden-fallback` 与 `true_end_to_end=false`，不冒充端到端。

---

## 3. 闸门有效性矩阵

完整机器证据：`runs/gate_matrix/gate_matrix.json`；人类可读版本：`runs/gate_matrix/gate_matrix.md`。

| 案例 | C-Lint | H-Lint | ERC | parity |
|---|---|---|---|---|
| USB D+/D− 接反 | **PASS** | FAIL H1 | N/A（缺 A2） | N/A（缺 A2） |
| UART 未交叉 | **PASS** | FAIL H2 | N/A（缺 A2） | N/A（缺 A2） |
| 晶振负载电容 100nF | **PASS** | FAIL H3 | N/A（缺 A2） | N/A（缺 A2） |
| RESET 无按钮/下拉 | FAIL E6 | FAIL（旧样例多规则命中） | N/A（缺 A2） | N/A（缺 A2） |
| AVCC 悬空 | FAIL SCHEMA | FAIL H5 | N/A（缺 A2） | N/A（缺 A2） |
| VOUT 悬空 | FAIL E8/SCHEMA | FAIL H5 | N/A（缺 A2） | N/A（缺 A2） |
| 黄金网表 C5 22pF→100nF | **PASS** | **FAIL H3** | N/A（缺 A2） | N/A（缺 A2） |
| 黄金图 `golden_v11` | PASS | PASS | **FAIL 89 error，全 L1** | **DIFF lost=5 / extra=1 / dangling=71** |
| ERC-clean R1/C1 固定件 | PASS | PASS | **PASS 0** | **PASS lost=0 / extra=0** |

### 3.1 本次实测纠正了计划中的两处预期

- USB 极性接反：C-Lint **没有**报 E1，只有 H-Lint H1 拦住。
- 晶振负载电容取 100nF：C-Lint **没有**报 E5，只有 H-Lint H3 拦住。

这比原计划“双闸门冗余”更强地证明了双闸门必要性：**有些错误只有 H-Lint 能抓**。

### 3.2 ERC 修正前后对照（已复现）

| 版本 | ① 裸跑 | error/warning | ② 补工程文件 | error/warning | ③ 再 ignore `lib_symbol_issues` |
|---|---:|---:|---:|---:|---:|
| `golden_before_fix` | **105** | 85/20 | 85 | 85/0 | 85 |
| `golden_v11` | **112** | 89/23 | **90** | **89/1** | **89** |

> ⚠️ **② 不归零**：补齐 `.kicad_pro` + `sym-lib-table` 后，23 条 `lib_symbol_issues` 里消除了 22 条，
> **仍剩 1 条**「符号 `ATmega328P-P` 在库 `MCU_Microchip_ATmega` 中已被更改」——这是符号版本变更提示，
> 不是工程文件缺失造成的。**必须再执行 ③** 才能到 89 条全 error。
> ⚠️ **`erc.rule_severities` 的位置**：必须写在 `.kicad_pro` 的**顶层** `"erc"` 节点下；
> 写进 `"schematic": {"erc": {...}}` **不生效**（实测仍 90 条）。
> 本仓库 `scripts/pipeline/gates.py:ensure_project_file()` 写的就是顶层形式，故 ③ 一步到位。

裸跑 105 vs 112 复现了 M3 的历史口径；补 `.kicad_pro` 并忽略 `lib_symbol_issues` 后，黄金图为 **89 条全 error**，其中 `pin_not_connected=72`、`power_pin_not_driven=11`、`pin_not_driven=6`，全部是 L1 布线/连接层问题。

### 3.3 parity 正负对照

- 黄金图：`expected_multi_nets=16`、`actual_multi_nets=12`、`lost=5`、`dangling=71`。
  **`extra` 必须分两档**：`extra-misconnect=0` / `extra-geometry=1`。
  那 1 条 `Net-(U1-GND-Pad22)` 是 `U1.22[GND]` 与 `U1.8[GND]` 在 ATmega328P-P **符号定义里坐标完全相同**
  （绝对坐标同为 (25.40, 63.50)）被 KiCad 导出器同址合并所致，**不是生成器误连**；
  `U1.22` 在源 JSON 里根本没有声明，16 条 wire 的 32 个端点无一落在它附近。
  **不区分两档，就会把一个 A 支线修不了、也不该修的问题记成「生成器缺陷」。**
  ⚠️ **本仓库当前不一致**：`scripts/pipeline/gates.py` 的 parity 实现只输出单一 `extra`，
  而支线 B 的 `scripts/parity_probe.py` 已实现两档分档 —— **这是 M4 收尾必须修的第一项**（见 §6.4）。
- 几何覆盖率复现计划口径：`29/68 = 42.6%`。
- 更严格的“源 JSON 已声明引脚覆盖率”为 `28/68 = 41.2%`；差的 1 个点是黄金图多连的未声明引脚 `U1.22`。
- ERC-clean 固定件：`lost=0`、`extra=0`、`dangling=0`，parity PASS，证明引擎本身没有坏。

---

## 4. 端到端与离线验收记录

### 4.1 已执行

| 命令/路径 | 结果 |
|---|---|
| `python scripts/main.py --help` | PASS |
| 黄金网表 C-Lint | `ALL PASS` |
| `python scripts/test_hlint.py` | 14/14 PASS |
| `python scripts/test_m4_pipeline.py` | 6/6 PASS |
| `runs/m4_smoke` | 黄金 BOM/网表/双闸门 PASS |
| `runs/m4_clean_pass` | ERC 0 + parity PASS + SVG 导出 PASS |
| `runs/m4_fallback_golden` | ERC 89 + parity DIFF，退出 5（正确拦截） |
| `runs/gate_matrix` | 9 行矩阵 + ERC 105/112 对照，全部实跑 |
| 干净 venv | `pip install -r requirements.txt` 成功；Tier 0 与 6 项 M4 回归全绿 |

干净环境复现了 README 的离线路径，未出现“未设置 LLM_API_KEY”影响免密钥命令。

### 4.2 未执行/阻塞

- **自然语言 LLM 路径未实跑**：未消耗 API 预算；且即使 LLM 生成网表，A2 缺失仍无法产生新原理图。
- **真正端到端未验收**：`scripts/json_to_sch.py` 不存在。
- **B2 自动修复闭环未验收**：`scripts/drc_loop.py` 不存在，当前只有单轮 ERC+parity。
- **语义负例的 ERC/parity 格为 N/A**：没有 A2，无法把负例网表忠实渲染为原理图；报告没有用推理冒充实跑。

---

## 5. 改需求重生成演示

### 5.1 成功场景：C9 10uF → 100nF

```bash
python scripts/main.py --rerun runs/m4_smoke \
  --modify "把 C9 换成 100nF" --stage netlist --out runs/m4_change_ok
```

实测：退出 `0`；`C9.value=100nF`；C-Lint/H-Lint 全绿；旧 run 未修改。

### 5.2 失败场景：C5 22pF → 100nF

```bash
python scripts/main.py --rerun runs/m4_smoke \
  --modify "把 C5 换成 100nF" --stage netlist --out runs/m4_change_bad
```

实测：

- C-Lint **PASS**；
- H-Lint **FAIL H3**：`Y1 的负载电容 C5=100nF 是去耦值，应取十几~三十几 pF`；
- 流水线打印 `[ROLLED_BACK]`，退出 `5`；
- 新目录保留 `netlist.rejected.json`、`candidate.check.json`、`candidate.hlint.json`、`rollback.json`；
- 新目录的权威 `netlist.json` 回滚为旧值，旧 run 字节级未变。

完整原理图重生成必须等 A2；代码明确禁止把黄金图兜底用于已修改网表，避免“值改了但图没变”的假成功。

---

## 6. 遗留问题与 M5 交接

### 6.1 阻塞项

| 优先级 | 问题 | 关闭条件 |
|---|---|---|
| P0 | A2 未交付 | `scripts/json_to_sch.py` 按 C1 契约生成 23 元件原理图，ERC L1 归零，parity PASS |
| P0 | B2 未交付 | `scripts/drc_loop.py` 按 C2 契约输出 ERC JSON、CSV、parity，并演示可修错例闭环 |
| P1 | 真正自然语言端到端未跑 | A2 到位后，先冒烟 2 次估算 token，再跑 `--requirement` |
| P1 | C1 正式 README 未交付 | 合并本 README 时保留 §5/§6 与“ A2/B2 缺席”状态说明 |
| P2 | 仓库无 git remote | M5 打包 zip 或配置远端，确保助教可取得代码 |

### 6.2 交给 M5 的素材

- 统一入口：`scripts/main.py`
- 架构与闸门报告：本文件 §2/§3
- 闸门实跑证据：`runs/gate_matrix/`
- 正对照：`runs/m4_clean_pass/`
- 黄金图负对照：`runs/m4_fallback_golden/`
- 改需求双场景：`runs/m4_change_ok/`、`runs/m4_change_bad/`
- README 5 分钟路径：根 `README.md`

### 6.3 提交纪律

本次未执行 git commit。新增 M4 文件应与支线 B/C 在制品分开提交；尤其不要提交 `scripts/probe_erc.py`、`scripts/parity_probe.py`、`docs/drc_notes.md`、`experiments/b1/` 等非 M4 文件。提交前继续执行：

```bash
git status --short
git diff --cached | grep -iE "sk-|api_key"
```
