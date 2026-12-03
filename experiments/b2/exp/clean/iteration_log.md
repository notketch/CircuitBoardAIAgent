# DRC/ERC 闭环迭代日志

> 本文件由 `scripts/drc_iterlog.py` 从 `iteration_log.csv` **渲染生成**。
> 表中每个数字都来自 CSV，请勿手改本文件 —— 改 CSV 后重新渲染。

## 0. 本次运行概览

| 项 | 值 |
|---|---|
| 被测样例 | C:\Users\15224\Desktop\人工智能基础\AIagent作业\examples\netlist_arduino_minimal.json |
| 运行 ID | clean |
| 轮次数 | 1 |
| 终止原因 | 通过全部闸门 |
| LLM 调用次数 | 0 |
| 总 token（prompt + completion） | 0 + 0 = 0 |
| 总耗时 | 1.4 s |

## 1. 逐轮明细表

| 轮 | ERC 退出码 | 违规数 | L1/L2/L3 | parity | 差集(lost/多/dangling) | 动作 | token | 耗时(s) |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 0 | 0 {} | 0/0/0 | PASS | 0/0/0 | 通过全部闸门 | 0+0 | 1.4 |

## 2. 收敛曲线

```text
轮  1 | ERC   0 条 | 
```

## 3. 每一轮的改动摘要与「是否奏效」

### 轮 1 · PASS

- **改动摘要**：（无改动）
- **是否奏效**：PASS（LLM 调用 0 次）

## 4. 终止原因分析

- **终止动作**：`PASS`
- **说明**：通过全部闸门
- **补充**：
  - LLM 调用 0 次，token 0+0
  - 终止动作 PASS

## 5. 附：原始产物路径

- 迭代日志 CSV：`C:\Users\15224\Desktop\人工智能基础\AIagent作业\experiments\b2\exp\clean\iteration_log.csv`
- 每轮的 erc.json / netlist.xml / 分类结果 / 提示词均在运行目录下，见 `runs/` 下对应子目录
