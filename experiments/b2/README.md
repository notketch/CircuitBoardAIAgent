# B2 · DRC/ERC 闭环实验数据

> 由 `scripts/run_b2_experiments.py` 与 `scripts/probe_defects.py` 生成，可完全复现。
> 完整说明见 `docs/B2_DRC闭环交付报告.md`。

## 目录结构

| 路径 | 内容 | 复现命令 |
|---|---|---|
| `probe/defect_map.json` | **网表 JSON 层**缺陷 → ERC 违规类型的实测映射 | `python scripts/probe_defects.py` |
| `probe/sch_defect_map.json` | **原理图层**缺陷 → ERC 违规类型的实测映射 | `python scripts/probe_sch_defects.py` |
| `probe/base.kicad_sch` | 探针基线原理图（A2 产物，ERC 0 违规） | `python scripts/json_to_sch.py --json examples/netlist_arduino_minimal.json --out experiments/b2/probe/base.kicad_sch --format sch --quiet` |
| `probe/base_parity.json` | 基线的 parity 明细（lost=0 / extra=0 / dangling=0） | `python scripts/parity_check.py experiments/b2/probe/base.kicad_sch examples/netlist_arduino_minimal.json --json-out experiments/b2/probe/base_parity.json` |
| `injected/<case>/` | 各用例注入后的网表 + 原理图 + `injection_manifest.json` | `python scripts/inject_defect.py ...` |
| `exp/<case>/iteration_log.csv` | **各用例的机读迭代日志**（B3 的输入契约） | `python scripts/run_b2_experiments.py` |
| `exp/<case>/iteration_log.md` | 各用例的人读日志（由 CSV 渲染） | 同上 |
| `exp/<case>/prompts/` | 每轮实际发出的提示词 + LLM 原始输出 | 同上 |
| `exp/<case>/netlist_round_N.json` | LLM 修正后的网表 | 同上 |
| `exp/summary.json` | **5 个用例的汇总**（B3 直接消费） | 同上 |

## 五个验收用例

| 用例 | 注入缺陷 | 期望 | 实测 |
|---|---|---|---|
| `clean` | 无 | PASS，LLM 调用 0 | 退出码 0，LLM 0 |
| `L2_power` | 电源网 class 被误标为 signal | LLM 修好 → PASS | 退出码 0，LLM 1，2 轮收敛 |
| `L2_uart` | UART TX/RX 对调（ERC 报 0 条） | H-Lint 抓到 → LLM 修好 → PASS | 退出码 0，LLM 1，2 轮收敛 |
| `L1_stray` | 原理图插入悬空线 | 挂起，LLM 调用 0 | 退出码 4，LLM 0 |
| `L3_break` | 原理图删掉连线 | 挂起，LLM 调用 0 | 退出码 4，LLM 0 |

## 汇总文档

`docs/drc_iteration_log.md` 由 `scripts/render_b2_logs.py` 从本目录的 CSV **渲染生成**，
每个数字都来自 CSV，不手写。
