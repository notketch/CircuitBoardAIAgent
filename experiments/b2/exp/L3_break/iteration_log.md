# DRC/ERC 闭环迭代日志

> 本文件由 `scripts/drc_iterlog.py` 从 `iteration_log.csv` **渲染生成**。
> 表中每个数字都来自 CSV，请勿手改本文件 —— 改 CSV 后重新渲染。

## 0. 本次运行概览

| 项 | 值 |
|---|---|
| 被测样例 | C:\Users\15224\Desktop\人工智能基础\AIagent作业\examples\netlist_arduino_minimal.json |
| 运行 ID | L3_break |
| 轮次数 | 1 |
| 终止原因 | 挂起（意图层 · 等支线 A） |
| LLM 调用次数 | 0 |
| 总 token（prompt + completion） | 0 + 0 = 0 |
| 总耗时 | 1.6 s |

## 1. 逐轮明细表

| 轮 | ERC 退出码 | 违规数 | L1/L2/L3 | parity | 差集(lost/多/dangling) | 动作 | token | 耗时(s) |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 5 | 2 {"pin_not_connected": 2} | 1/0/3 | DIFF | 2/0/0 | 挂起（意图层 · 等支线 A） | 0+0 | 1.6 |

## 2. 收敛曲线

```text
轮  1 | ERC   2 条 | ██
```

## 3. 每一轮的改动摘要与「是否奏效」

### 轮 1 · SUSPEND_L3

- **改动摘要**：（无改动）
- **是否奏效**：SUSPEND（LLM 调用 0 次）
- **备注**：L1=1 L3=3

## 4. 终止原因分析

- **终止动作**：`SUSPEND_L3`
- **说明**：挂起（意图层 · 等支线 A）
- **补充**：
  - LLM 调用 0 次，token 0+0
  - 终止动作 SUSPEND_L3

## 5. 附：原始产物路径

- 迭代日志 CSV：`C:\Users\15224\Desktop\人工智能基础\AIagent作业\experiments\b2\exp\L3_break\iteration_log.csv`
- 每轮的 erc.json / netlist.xml / 分类结果 / 提示词均在运行目录下，见 `runs/` 下对应子目录
