# A3 · 改需求重生成使用与接口指南

> 实现日期：2026-12-03。本文所有基线数字来自本次运行当场采集，不沿用历史快照。
> 适用：课程五步走第 5 步「追问改需求并重新生成」。

## 0. 一句话结论与路线图

A3 把改需求实现为一条确定性流水线：

```text
结构化操作 → 白名单校验/歧义消解 → 受控修改 JSON + 同步 BOM
→ A2 现场生成 baseline → 快照 → 全量重生成（或可选属性 patch）
→ G1 C-Lint / G2 H-Lint / BOM 值一致性 / G3 parity / G4 ERC
→ 通过则提交；任一失败则拒绝并回滚
```

核心边界：**A3 不调用 LLM，不自行布线，不修改 M1–M3 资产。** 自然语言到结构化操作的翻译由主线 M2 负责；A3 消费结构化操作并保证可复现、可回归。

本次实测的关键结论：

- 成功场景 `C9: 10uF → 100nF`：退出 0，四道闸门与 BOM 一致性全过。
- 失败场景 `C5: 22pF → 100nF --force`：C-Lint 仍 ALL PASS，H-Lint H3 报错，退出 3 并自动回滚。
- 两条路径的独立 parity 均为 `16 nets, 71 pin-level connections, 0 diffs`。
- C9 全量重生成与 `--patch` 产物 UUID 归一化后完全一致。
- A2 当前已使用确定性 UUID；同输入两次生成可字节一致。A3 仍保留 UUID 归一化能力，避免依赖 A2 内部实现。

## 1. 受控变更模型

只接受以下十种白名单操作，**没有任意 JSON patch 入口**。所有输入均深拷贝，原 JSON 不会被原地修改。

| 操作符 | 示例 | JSON 落点 | 路由 | BOM |
|---|---|---|---|---|
| `set_value` | `set_value:C9=100nF` | `components[].value` | T1 | 同步 |
| `set_footprint` | `set_footprint:C5=0805_2012Metric` | `components[].footprint` | T1 | 同步 |
| `set_note` | `set_note:C5=改值原因` | `components[].notes` | T1 | 同步 notes |
| `set_pin_number` | `set_pin_number:U1.VCC=7` | `components[].pins[].number` | T1 | 同步 pins |
| `set_net_note` | `set_net_note:VCC=说明` | `nets[].notes` | T1 | 不需要 |
| `rename_net` | `rename_net:NET_U1_PD0=SERIAL_RX` | `nets[].name` | T1（网名变） | 不需要 |
| `add_cap` | `add_cap:C13=100nF:between=U1.AREF,GND` | 新元件 + 两端网络连接 | T2 | 新增并同步 |
| `remove_comp` | `remove_comp:C5` | 删元件及其所有连接 | T2 | 删除并同步 |
| `move_conn` | `move_conn:C5.1:NET_U1_XTAL1->GND` | `nets[].connections` | T2 | 不需要 |
| `set_cap_value` | `set_cap_value:100nF --interactive` | 交互消歧后展开为多个 `set_value` | T1 | 同步 |

### 1.1 T1/T2 的确定性判定

分类不靠器件名或猜测，直接比较改前/改后的连接指纹：每个网络的 `(ref, pin)` 集合。

- 指纹不变 → T1；属性操作若改变连接，直接报错。
- 指纹变化 → T2；默认仍调用 A2 全量重生成。
- `--patch` 仅支持**单步** `set_value` / `set_footprint`，用于明确要求保留摆放的场景；网络变化时拒绝 patch。

### 1.2 中间状态校验

`rerun.py` 逐操作调用冻结的 `check_netlist.check_netlist()`；任何中间状态失败，整批放弃，不留下半成品。`add_cap` 会自动向 `design_notes` 补充声明，满足 I3。

## 2. 歧义消解与危险变更拦截

### 2.1 「把电容换成 100nF」为什么不能盲改

黄金网表共有 12 个电容：

```text
已经是 100nF：C1 C2 C3 C4 C11 C12
非 100nF：
  C5  22pF  Y1（16MHz）晶振负载电容  高风险：100nF 会导致不起振
  C6  22pF  Y1（16MHz）晶振负载电容  高风险
  C7  22pF  Y2（12MHz）晶振负载电容  高风险
  C8  22pF  Y2（12MHz）晶振负载电容  高风险
  C9  10uF  AMS1117 输入电容         本次成功演示目标
  C10 10uF  AMS1117 输出电容         可修改
```

非交互模式给出候选并以退出码 2 拒绝盲改；交互模式列出位号、当前值、用途和风险，要求显式选择。

### 2.2 三个拦截级别

| 情况 | 行为 | 能否 `--force` |
|---|---|---|
| 值已相同 | `[E-NOOP]`，退出 1 | 否 |
| 目标不唯一 | 列出候选，退出 2 | 否 |
| 晶振负载电容改值 | 风险警告；确认后仍须经过 H-Lint | 可进入闸门，不可绕过闸门 |
| I5 引脚冲突 | 硬拒绝，退出 5 | 否 |
| I7 电源/地网名违规 | 硬拒绝，退出 5 | 否 |
| I2 BOM 已列引脚被删 | 硬拒绝，退出 5 | 否 |
| 普通 C-Lint/H-Lint/parity/ERC 失败 | 回滚，退出 3 | 否 |

注意：`--force` 只表示“确认警告级风险”，不是“跳过校验”。

## 3. 交互入口用法

### 3.1 CLI 契约

```text
python scripts/rerun.py --netlist <网表.json> --op <操作> [--op <操作> ...] [选项]

必选：
  --netlist PATH        当前网表 JSON（只读）
  --op OP               受控操作，可重复，按顺序执行

可选：
  --bom PATH            对应 BOM；提供则同步并校验
  --workdir PATH        默认 experiments/a3/runs/<时间戳>/
  --out PATH            成功后额外复制原理图；拒绝覆盖已有文件
  --dry-run             只做 JSON 变更与 G1/G2/BOM 校验
  --force               确认警告级风险，不可绕过红线
  --interactive         set_cap_value 歧义时询问候选
  --patch               单步 value/footprint 属性 patch
  --json                机器可读 JSON 输出
```

退出码：`0` 成功；`1` 变更失败；`2` 歧义未消解；`3` 校验失败且已回滚；`4` baseline 或 A2 生成失败；`5` 红线拒绝。

### 3.2 最快复现

在项目根目录执行：

```bash
.venv/Scripts/python.exe scripts/rerun.py \
  --netlist examples/netlist_arduino_minimal.json \
  --bom examples/bom_arduino_minimal.json \
  --op set_value:C9=100nF \
  --workdir experiments/a3/runs/demo_c9
```

预期摘要：

```text
[success] exit=0
  G1_c_lint: PASS
  G2_h_lint: PASS
  bom_value_sync: PASS
  G3_parity: PASS
  G4_erc: PASS
  uuid_normalized: PASS
```

### 3.3 交互消歧

```bash
.venv/Scripts/python.exe scripts/rerun.py \
  --netlist examples/netlist_arduino_minimal.json \
  --bom examples/bom_arduino_minimal.json \
  --op set_cap_value:100nF --interactive \
  --workdir experiments/a3/runs/demo_interactive
```

输入 `C9` 后展开为 `set_value:C9=100nF`。选择 `C5` 会显示晶振风险；交互确认只允许进入 H-Lint 裁决，不能绕过 H3。

### 3.4 批次与 patch

```bash
# 批次：按顺序执行并逐操作校验
.venv/Scripts/python.exe scripts/rerun.py --netlist examples/netlist_arduino_minimal.json \
  --bom examples/bom_arduino_minimal.json \
  --op set_note:C9=调整输入电容 --op set_value:C9=100nF --dry-run

# 单属性 patch：保留全部 UUID 与坐标
.venv/Scripts/python.exe scripts/rerun.py --netlist examples/netlist_arduino_minimal.json \
  --bom examples/bom_arduino_minimal.json \
  --op set_value:C9=100nF --patch \
  --workdir experiments/a3/runs/demo_c9_patch
```

### 3.5 M4 库接口

```python
from rerun import apply_change, run_cycle

changed = apply_change(netlist, bom, ["set_value:C9=100nF"])
# changed = {"netlist": ..., "bom": ..., "report": ...}

result = run_cycle(netlist_path, ["set_value:C9=100nF"], workdir, bom_path)
# result["exit_code"]: 0 成功；3 已回滚；4 生成失败；5 红线
```

`run_cycle()` 返回结果，不直接 `sys.exit()`，便于主线捕获。自然语言翻译仍由主线提示词完成。

## 4. 快照、回滚与幂等

### 4.1 baseline 来源

baseline **每次由 A2 `json_to_sch.py` 当场生成**，保存为：

```text
00-before/arduino_minimal.kicad_sch
00-before/arduino_minimal.kicad_pro
00-before/sym-lib-table
```

同时先对 baseline 跑回归，baseline 不绿则本轮直接终止。**不使用** `experiments/m3_artifacts/golden_v11.kicad_sch` 作为回归基线。计划文档中“黄金图 parity 11/5/1/71、ERC 89 error”等数字属于 **2026-11-27 快照（修复前）**，不代表当前 baseline；当前值以本次 `06-checks.json` 为准。

### 4.2 运行目录

```text
experiments/a3/runs/<run>/
  00-before/                   基线三件套 + 改前 JSON/BOM
  01-request.json              结构化请求
  02-netlist_after.json        改后网表
  03-bom_after.json            改后 BOM
  02-schematic_before.kicad_sch 改前原理图便捷副本
  04-schematic_after.kicad_sch 成功场景的提交候选
  05-report.md                 人类可读报告
  06-checks.json               机器可读闸门结果
  G1-c-lint.json               C-Lint 详细结果
  G2-h-lint.csv                H-Lint 结果
  G4-erc.json                  KiCad ERC 原始结果
  baseline-generation.json     baseline 生成证据
  generation-after.json        改后生成证据
```

失败场景按设计**删除** `04-schematic_after.kicad_sch` 及其工程候选，保留改后 JSON、失败证据、报告和原始快照，再从 `00-before/` 显式恢复一次。

### 4.3 UUID 归一化

```python
from snapshot import normalize_sch
```

正则覆盖全部 UUID，包括 `(path "/...")` 中的根 UUID，不采用“只删除 uuid 行”的粗略做法。

- 回归/回滚：比较归一化文本；允许的差异仅为请求中的目标属性。
- patch：验证改前/改后 UUID 数量不变，且归一化后只差预期的 Value/Footprint 两行。
- 幂等：A2 当前为确定性 UUID，同输入产物字节一致；若不依赖该实现，则仍可用归一化结果做语义幂等判定。

## 5. 回归校验（四道闸门 + BOM 一致性）

| 闸门 | 执行方式 | 通过标准 |
|---|---|---|
| G1 C-Lint | `check_netlist.py --json ... --bom ... --json-out ...` | 退出 0，Schema/I1–I7/E1–E10/N9 全过 |
| G2 H-Lint | 复制为临时 `case.raw.txt`，调用 `hlint.py --dir` | 扫描 1/1 通过，无 error |
| BOM 值一致性 | 逐元件比较两侧 `value` | 不一致列表为空 |
| G3 parity | `parity_check.py <sch> <json>` | 退出 0 |
| G4 ERC | `kicad-cli sch erc --format json --exit-code-violations` | 退出 0，`pin_not_connected=0` 且 `endpoint_off_grid=0` |

G1/G2/BOM 先执行，fail-fast；随后 G3，最后 G4。H-Lint 本体没有单文件入口且空目录会除零，A3 用临时目录封装，不修改 H-Lint。

**为什么不能只跑 parity：** parity 比较连接关系，不比较元件值。C5 改为 100nF 后 parity 仍会通过，但晶振无法起振；只有 H-Lint H3 能抓住。BOM 值也必须单独核对，因为 C-Lint I2 不比较 `value`。

## 6. 验收演示

### 场景 A：C9 安全修改

```bash
.venv/Scripts/python.exe scripts/rerun.py \
  --netlist examples/netlist_arduino_minimal.json \
  --bom examples/bom_arduino_minimal.json \
  --op set_value:C9=100nF \
  --workdir experiments/a3/runs/demo_c9

.venv/Scripts/python.exe scripts/parity_check.py \
  experiments/a3/runs/demo_c9/04-schematic_after.kicad_sch \
  experiments/a3/runs/demo_c9/02-netlist_after.json
```

实测：退出 0；独立 parity 输出 `PARITY PASS: 16 nets, 71 pin-level connections, 0 diffs`；ERC 0 违规；BOM C9 已同步为 100nF。

### 场景 B：C5 危险修改被 H3 拦下

```bash
.venv/Scripts/python.exe scripts/rerun.py \
  --netlist examples/netlist_arduino_minimal.json \
  --bom examples/bom_arduino_minimal.json \
  --op set_value:C5=100nF --force \
  --workdir experiments/a3/runs/demo_c5_fail

.venv/Scripts/python.exe scripts/parity_check.py \
  experiments/a3/runs/demo_c5_fail/00-before/arduino_minimal.kicad_sch \
  examples/netlist_arduino_minimal.json
```

实测：退出 3；G1 ALL PASS；G2 H3 输出：

```text
Y1 的负载电容 C5=100nF 是去耦值，应取十几~三十几 pF（晶振负载电容）
```

候选原理图被移除，baseline 恢复；独立 parity 仍为 16 nets / 71 pins / 0 diffs。

### 6.1 留痕索引

- `experiments/a3/demo-commands.log`：成功、失败、独立复验、交互消歧实录。
- `experiments/a3/runs/demo_c9/`：成功场景完整证据。
- `experiments/a3/runs/demo_c5_fail/`：失败与回滚完整证据。
- `experiments/a3/runs/demo_interactive/`：歧义消解证据。
- `experiments/a3/runs/demo_c9_patch/`：patch 证据。
- `experiments/a3/runs/idempotence.json`：重生成与 patch 的归一化一致性及哈希。
- `experiments/a3/test-results.log`：自动化测试结果。
- `experiments/a3/input-hashes-{before,after}.txt`：黄金样例未修改的哈希证据。

### 6.2 自动化测试

```bash
.venv/Scripts/python.exe scripts/test_rerun.py
```

本次结果：**9/9 通过**，覆盖十种操作、批次原子性、歧义/NOOP、I5/I7 红线、CLI 退出码 0/1/2/5、快照回滚、UUID 归一化、C9 成功、C5 回滚、生成失败退出 4、patch 保 UUID、同输入幂等。

也可单独运行变更模型与守卫测试：

```bash
.venv/Scripts/python.exe scripts/test_change_ops.py
.venv/Scripts/python.exe scripts/test_change_guard.py
```

## 7. 与课程五步走的对应关系

| 步骤 | 环节 | A3 职责 |
|---|---|---|
| 1 | 环境搭建 | 不重复实现 |
| 2 | 自然语言 → BOM | 不涉及，主线 M1 |
| 3 | 连接关系 → JSON | 只消费 JSON，主线 M2 |
| 4 | JSON → 原理图 | 调用 A2，不复制布线逻辑 |
| 5 | 追问改需求 → 重生成 | **A3 本职** |

对应 Q5/Q6/Q7 的默认落地：Q5 采用“C9 成功 + C5 失败”双场景；Q6 同时提供 CLI 与 `apply_change()` / `run_cycle()`；Q7 不在 A3 内调用 LLM。**这些是工程默认决策，尚待主线正式确认；本次未代主线修改 `scripts/main.py`。**

## 8. 已知限制

1. 自然语言到结构化操作尚未端到端自动化，依赖主线 M2 提示词。
2. `--patch` 只支持单步 value/footprint；不支持改网络、增删元件或保留用户后续手工布局的全量替换。
3. 默认全量重生成使用 A2 固定布局；不会保留用户在 KiCad 中后续手工调整的位置。需要保摆放时使用 `--patch`。
4. H-Lint 是规则集，不是电路仿真；通过闸门不等于已完成硬件验证。C9 的 100nF 选择仅满足当前自动校验，实际稳压器特性仍应结合 datasheet 与硬件测试复核。
5. `--out` 只复制原理图及工程配套，不提交到 KiCad 工程管理器，也不执行 git commit。
6. 未实现 Git 自动提交；实验目录重跑时会把旧产物移入 `history-<时间戳>/`，不会静默删除。
7. 本次交付未修改 M1–M3、A2、M4 或黄金样例；Q5/Q6/Q7 的跨支线同步仍需主线完成。
