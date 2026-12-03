# M4 交接说明 · 从 M3 到整合流水线

> 交出方：M3（电路正确性人工把关）｜接收方：M4（整合流水线）｜日期：2026-11-25
> **2026-11-27 更新**：漏检率口径由 23.7%（211 份子集）刷新为 **24.1%（56/232 全集）**，见下方 §2 口径说明。
> 前置阅读：`docs/M3_report.md`（全貌）、`docs/circuit_review.md`（核对结论）

---

## 1. M4 可以直接用的资产

| 资产 | 位置 | 状态 |
|---|---|---|
| 电路正确的黄金网表 | `examples/netlist_arduino_minimal.json`（v1.1） | C-Lint + H-Lint 双全绿；KiCad 8.0.9 实测可打开（23 元件 / 16 网络） |
| 电路正确的黄金 BOM | `examples/bom_arduino_minimal.json`（v2） | Y2=12MHz、FB1/C11/C12 齐备，通过 bom_schema 校验 |
| 结构+电气校验器 | `scripts/check_netlist.py` | Schema + I1–I7 + C-Lint E1–E10 + N9，规则可独立开关 |
| 人工规则校验器 | `scripts/hlint.py` | H1–H10，回归测试 `scripts/test_hlint.py` 14/14 通过 |
| 提示词（投产版） | `prompts/bom_prompt_v5.md` + `prompts/netlist_prompt_v4.md`（合订本 `bom_prompt.md` / `netlist_prompt.md`） | 均含修正版 few-shot |
| 负例集 | `experiments/m3_negative_cases/`（6 个） | 供回归与演示"校验器能抓错" |

## 2. 建议的流水线架构：双闸门

```
自然语言需求
  → [BOM 提示词 v5]        → BOM JSON   ─┐
  → [网表提示词 v4]        → 网表 JSON   ─┤
                                            ▼
                              [闸门 1] check_netlist.py   结构 + 电气（E1–E10）
                                            ▼
                              [闸门 2] hlint.py           人工知识（H1–H10）
                                            ▼
                              [支线 A] json_to_sch.py → .kicad_sch
                                            ▼
                              [支线 B] drc_loop.py（ERC/DRC 闭环，治"连线层面"的错）
                                            ▼
                              KiCad 8 打开的原理图
```

**为什么是双闸门**：M3 实测 C-Lint 全绿的输出仍有 **24.1%（56/232）** 在人工标准下是错（quadrant③），
而 KiCad ERC 对 5 处电气错误一条都不报——**DRC 治"连上了没有"，H-Lint 治"接对了没有"**，两道串联互补。
闸门 2 的失败项可直接转成给 LLM 的语义化修正提示词（如「U2.3V3OUT 需要 100nF 对地去耦」）。

> **口径说明（引用时必须注明哪一个，两者不可混用）**：全集 **232 份 / 漏检 24.1%（56/232）** 为现行口径；
> M2 提示词迭代期子集（v1/v2/v31/v3，不含 v4 重跑批次）为 **211 份 / 漏检 23.7%（50/211）**。

## 3. 给支线 A（json_to_sch.py）

- 以修正版 `examples/netlist_arduino_minimal.json` 重跑契约测试；schema v1.1 为**纯放宽**，解析逻辑无需改动。
- 新元件：FB1（`type=INDUCTOR` + `symbol=Device:FerriteBead`，位号前缀 FB）、C11、C12；
  新引脚：U1.AREF(21)、U2.3V3OUT(17)、U2.TEST(26)；Y2 值已改 12MHz。
- 磁珠的 `type=INDUCTOR` 映射已在 `schema/netlist_schema.md` 注明。

## 4. 给支线 B（drc_loop.py）

- H-Lint 失败项比 DRC 原始报错更语义化，优先作为 LLM 修正提示词的素材源；
- 对照实验结论（M3 已实测）：KiCad ERC 抓不到 H4/H5/H9/H10——**两套机制互补，不要指望 DRC 替代人工规则**。

## 5. 给支线 C（报告）

- 「电路正确性为什么必须人工把关」→ `docs/circuit_review.md` §0 四象限表（漏检率 **24.1% / 56/232**；引用子集口径时写 23.7% / 50/211）；
- 「失败案例分析」→ §3 五类错误剖析 + §4.3 典型样例（v3_C1_1.raw.txt：四层校验全绿仍错）；
- 「你教会 AI 做了什么」递进叙事：**格式（M1）→ 结构（M2）→ 电气（M2/M3）→ 真值（M3）**；
- 答辩一页纸：机器校验回答「格式对不对」，人工核对回答「板子能不能用」。

## 6. 遗留事项（M4 排期时参考）

1. **v5 改进项（已识别未做）**：① `netlist_prompt_v4.md` 约束 10 补「冲突申报」机制（对齐约束 1 的写法）；
   ② `bom_prompt_v5.md` 补稳压器压差约束（C2 的 BOM 自带 AMS1117-5.0 5V→5V 错误即此类）。
2. **C2 样例的 BOM 未经人工核对**（M1 v4 代表输出）——v4 在其上的 6/6 H8 漏检全部源于此；
   若要扩展实验，先把 C2 BOM 修对（换 AMS1117-3.3 或按 Nano 实际方案直供 5V）。
3. **C5 验收项**：12 条关键连接的口头解释须本人完成（`docs/M3_report.md` §8 题单，录音自查）。
4. API 预算：v4 单次调用 prompt ≈ 87k tokens（few-shot 较大），批量前先冒烟 2 次估算。
