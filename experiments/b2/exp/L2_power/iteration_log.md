# DRC/ERC 闭环迭代日志

> 本文件由 `scripts/drc_iterlog.py` 从 `iteration_log.csv` **渲染生成**。
> 表中每个数字都来自 CSV，请勿手改本文件 —— 改 CSV 后重新渲染。

## 0. 本次运行概览

| 项 | 值 |
|---|---|
| 被测样例 | C:\Users\15224\Desktop\人工智能基础\AIagent作业\experiments\b2\injected\L2_power\injected_netlist.json |
| 运行 ID | L2_power |
| 轮次数 | 2 |
| 终止原因 | 通过全部闸门 |
| LLM 调用次数 | 1 |
| 总 token（prompt + completion） | 8956 + 8891 = 17847 |
| 总耗时 | 122.0 s |

## 1. 逐轮明细表

| 轮 | ERC 退出码 | 违规数 | L1/L2/L3 | parity | 差集(lost/多/dangling) | 动作 | token | 耗时(s) |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 5 | 1 {"power_pin_not_driven": 1} | 0/3/0 | PASS | 0/0/0 | 调用 LLM 修正网表 | 8956+8891 | 119.5 |
| 2 | 0 | 0 {} | 0/0/0 | PASS | 0/0/0 | 通过全部闸门 | 0+0 | 2.5 |

## 2. 收敛曲线

```text
轮  1 | ERC   1 条 | █
轮  2 | ERC   0 条 | 
```

## 3. 每一轮的改动摘要与「是否奏效」

### 轮 1 · LLM_FIX

- **改动摘要**：改网 AVCC 的 class：signal → power
- **是否奏效**：CONTINUE（LLM 调用 1 次）

### 轮 2 · PASS

- **改动摘要**：（无改动）
- **是否奏效**：PASS（LLM 调用 0 次）

## 4. 终止原因分析

- **终止动作**：`PASS`
- **说明**：通过全部闸门
- **补充**：
  - LLM 调用 1 次，token 8956+8891
  - 终止动作 PASS

## 5. 附：原始产物路径

- 迭代日志 CSV：`C:\Users\15224\Desktop\人工智能基础\AIagent作业\experiments\b2\exp\L2_power\iteration_log.csv`
- 每轮的 erc.json / netlist.xml / 分类结果 / 提示词均在运行目录下，见 `runs/` 下对应子目录
