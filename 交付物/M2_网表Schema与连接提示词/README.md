# M2 · 网表 Schema 与连接提示词 — 交付说明

> **状态**：✅ 完成（schema v1.1 + 提示词 v4）
> **完整索引**：见上级目录 `../README.md`

## 一句话总结

定义了 BOM→网表的 JSON schema（v1.0 冻结 → v1.1 纯放宽）并迭代连接提示词 v1→v4；
四批 **151 次**真实调用把 L5（电气合理率，机器口径）从 0% 提到 60%；
M3 人工核对后发现机器口径漏检严重（C1 同题 100% 实为 34/34 全错），由 v4 提示词 + 修正版样例治之。

## 关键数字

| 指标 | 结果 |
|---|---|
| 调用规模 | 4 批共 **151 次**真实调用（v1/v2/v31/v3）+ v4 批次 20 次（M3 补跑） |
| L5（机器口径） | v1 0% → v2 8.3% → v31 50%（checklist 消融 +30pp）→ v3 60% → v4 80% |
| 漏检率（人工口径） | v3 78.3% → v4 37.5%（C1 样例 100% → **0%**） |
| schema 兼容性 | v1.1 纯放宽（FB 位号 + 3V3OUT），**支线 A/B 解析器零改动** |

## 文件导读

- **`netlist_prompt.md`** — 合订本：v1/v2/v31/v3/v4 全文 + 选型理由（先读这个）
- **`netlist_prompt_v4.md`** — 定稿：v3 + H-Lint 反向「器件规格约束」11 条 + 修正版 few-shot
- **`netlist_arduino_minimal.json`** — 黄金网表 v1.1 修正版（23 元件 / 16 网，双闸门全绿，KiCad 8.0.9 实测可开）
- **`check_netlist.py`** — C-Lint 校验器（I1–I7 / E1–E10 / N9），M4 双闸门第一道
- **`M2_netlist_report.md`** — 完整报告；§9 为 M3 人工复核注记（机器口径与人工口径并列，**不改写历史数据**）
- **`M2_schema_release.md`** — 发给支线 A/B 的发布说明（v1.1 更新：样例已换修正版，请重跑契约测试）

## 复现

```bash
python scripts/check_netlist.py --json examples/netlist_arduino_minimal.json --bom examples/bom_arduino_minimal.json
python scripts/eval_netlist.py --version 4 --reps 10 --cases C1,C2 --temperature 0.2   # 需 API key
```
