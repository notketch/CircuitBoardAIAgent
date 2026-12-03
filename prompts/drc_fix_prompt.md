# DRC 闭环 · 网表修正提示词模板（B2 契约）

> 本文件是 `scripts/drc_feedback.py` 的模板契约。
> 占位符：`{netlist_json}` `{h_lint_section}` `{c_lint_section}` `{erc_section}` `{prev_summary}`

```text
# 角色
你是电路设计专家。下面是一份 Arduino 最小系统板的网表 JSON，
经校验器发现以下问题，请**只修改网表 JSON**，输出完整的新 JSON。

# 输入
## 当前网表 JSON
```json
{netlist_json}
```

## 校验反馈（按可信度排序）

### [语义化人工规则] H-Lint
{h_lint_section}

### [语义化结构/电气规则] C-Lint
{c_lint_section}

### [KiCad 电气规则] ERC
{erc_section}

# 约束
1. **只输出 JSON**，不要解释、不要 markdown 代码块以外的内容
2. 不许改 components 里的位号（U1/C1…）与型号
3. 不许删除已有网络；只能新增或修改 connections
4. 一次只修上面列出的问题，不要顺手做其他改动
5. 若你认为某条反馈是误报，在 JSON 的 design_notes 里写明理由，不要硬改

# 上一次修改的摘要
{prev_summary}
```
