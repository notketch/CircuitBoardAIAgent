# M1 · BOM 生成提示词 — 交付说明

> **状态**：✅ 完成（v1–v4 原计划验收 + v5 datasheet 补丁）
> **完整索引**：见上级目录 `../README.md`

## 一句话总结

用「五层漏斗」（L1 JSON 可解析 → L4 结构一致）做提示词迭代，格式类指标做到 **100%**（n=60）；
M3 人工核对回馈后补 v5——把 datasheet 器件规格写进提示词，治 v1–v4 的盲区 **F8：器件规格与 datasheet 冲突**。

## 关键数字

| 指标 | 结果 |
|---|---|
| v1→v4 四层漏斗 | L1/L2/L3/L4 全部 **100%**（n=60，6 个样例） |
| v5 补丁治什么 | FT232RL/CH340G 晶振必须 12MHz（v1–v4 的 few-shot 复制了黄金 BOM 的 16MHz 错误） |
| 失败模式编码 | F1–F7（v1–v4）+ **F8**（v5 新增，datasheet 级选型错误） |

## 文件导读

- **`bom_prompt.md`** — 合订本：v1–v5 全文 + 版本路线与选型理由（先读这个）
- **`bom_prompt_v4.md`** — 格式定稿；**`bom_prompt_v5.md`** — 当前投产版
- **`bom_arduino_minimal.json`** — 黄金 BOM（23 元件，已修正：Y2=12MHz、补 FB1/C11/C12 与 AREF/3V3OUT/TEST 引脚）
- **`M1_bom_report.md`** — 完整报告；§12 是 M3 补丁记录（方法论增量：示例的权威性 = 数据源的正确性）

## 复现

```bash
python scripts/eval_bom.py --version 4 --reps 10        # 需 API key（见 .env.example）
python scripts/eval_bom.py --version 5 --reps 10        # v5 投产版
```

> schema 变更日志（含 BOM schema v1.0.1 的 FB 放宽）见 `../M2_网表Schema与连接提示词/schema_CHANGELOG.md`。
