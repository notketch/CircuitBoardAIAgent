# M3 · 电路正确性人工把关 — 交付说明

> **状态**：✅ 主体完成（C5 答辩自测待本人录音）
> **完整索引**：见上级目录 `../README.md`

## 一句话总结

把「人工核对电路」固化为 **H-Lint 十条规则**（每条有 datasheet 依据），对 M2 全部 211 份真实输出做
C-Lint × H-Lint 交叉分析：**23.7% 的输出机器全绿但人工判错**；顺着漏检样例溯源，
发现根因是**自己手写的黄金样例带了 5 处 datasheet 级错误**，被 few-shot 复制给模型——
修正样例 + 提示词迭代（v4/v5）后，C1 样例漏检率 **100% → 0%**。

## 关键数字

| 指标 | 结果 |
|---|---|
| 交叉分析样本 | M2 全部 **211 份**真实输出 |
| 四象限 | 机器抓出 70（33.2%）／机器+人工同判错 80（37.9%）／**机器漏检 50（23.7%）**／双通过 11（5.2%） |
| 黄金样例自我修正 | **5 处** datasheet 级错误（Y2 16MHz→12MHz、AVCC 无来源、AREF/3V3OUT/TEST 未处理） |
| v4 重跑（20 次调用） | C1 漏检率 100%→**0%**；整体 100%→37.5%（残余 6/6 溯源为上游 BOM 选型错误） |
| KiCad ERC 对照 | 修正前后 ERC 判定几乎一致——**DRC 抓不到「接错了」** |
| 回归测试 | `test_hlint.py` **14/14** 通过 |

## 文件导读（建议按此顺序读）

1. **`M3_report.md`** — 执行报告：验收对照、三个关键决策、交叉分析、v4 重跑、答辩自测 5 题单（§8）
2. **`circuit_review.md`** — 核心交付物：五类错误逐条剖析（现象→为什么错→怎么改→提示词怎么改）、
   12 条关键连接的「为什么」（§6，须本人复核内化）
3. **`hlint.py`** + **`test_hlint.py`** — H-Lint 规则实现与回归测试
4. **`m3_cross_analysis.csv`** — 四象限原始数据；**`m3_hlint_report.csv`** — 逐份判定明细
5. **`m3_artifacts/`** — 黄金样例修正前后对照：JSON、KiCad ERC 报告（erc_*.rpt）、导出 SVG
6. **`m3_negative_cases/`** — 6 个负例（AVCC 悬空、UART 未交叉、USB 极性反、稳压输出悬空、复位无按键、负载容值错）

## 复现

```bash
python scripts/hlint.py examples/netlist_arduino_minimal.json   # 黄金样例应零 error 命中
python scripts/test_hlint.py                                    # 14/14
python scripts/m3_cross_analysis.py                             # 重建四象限数据
```

## ⚠️ 本人必须完成

**C5 答辩自测**（不可外包）：按 `M3_report.md` §8 五道题录音；逐条复核 `circuit_review.md` §6 十二问。
详见上级目录 README「五、接下来需要做什么」第 1 项。
