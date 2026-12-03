"""drc_feedback.py — 修正提示词组装（B2 闸门 3 的输入侧）

为什么是这个素材排序
--------------------
M4 交接 §4 的明确结论：「**H-Lint 失败项比 DRC 原始报错更语义化，优先作为 LLM 修正提示词的素材源**」。
B2 采纳并进一步排序：

| 优先级 | 素材 | 来源 | 为什么 |
|---|---|---|---|
| 主料 1 | **H-Lint 失败项**（H1–H10） | `hlint.NetlistIndex(nl).check_h()` 直接吃网表 dict | 「老师傅语义」，带 datasheet 依据；M3 实测漏检率最低 |
| 主料 2 | **C-Lint 失败项**（E1–E10 + I1–I7 + N9） | `check_netlist.py --only-fail` | 结构/电气一致性，消息已语义化 |
| 辅料 | **ERC 违规（仅 L2 层）** | `parse_erc` | 「引脚未连接/无驱动」是位置型事实，配合主料定位；单独用会让 LLM 瞎猜 |
| 上下文 | 当前网表 JSON 全文 + 上一轮 diff | — | 让 LLM 知道自己在改什么 |

硬约束
------
**不把 L1/L3 的条目喂 LLM**（否则 LLM 会尝试「修布线」，而布线是坐标问题，
改网表改不动 → 死循环）。ERC 只在 parity 一致时才出现在提示词里。

约束段的四条硬规则（写进模板，防止 LLM 乱改）：
1. 只输出 JSON
2. 不许改位号与型号
3. 不许删除已有网络；只能新增或修改 connections
4. 一次只修列出的问题
5. 认为是误报的，写进 design_notes，不要硬改
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

# 提示词模板（正文）。落库到 prompts/drc_fix_prompt.md 作为契约。
PROMPT_TEMPLATE = """# 角色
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
"""


def _fmt_hlint(h_result: dict | None) -> str:
    """把 H-Lint 结果格式化成提示词段落。"""
    if not h_result:
        return "（无失败项）"
    fails = []
    for rule, (ok, msgs) in sorted((h_result.get("rules") or h_result).items()):
        if isinstance(ok, tuple):
            ok, msgs = ok
        if ok:
            continue
        for m in msgs:
            fails.append(f"- [{rule}] {m}")
    return "\n".join(fails) if fails else "（无失败项）"


def _fmt_clint(c_result: dict | None) -> str:
    """把 C-Lint 结果格式化成提示词段落。"""
    if not c_result:
        return "（无失败项）"
    fails = c_result.get("failures") or []
    if not fails:
        return "（无失败项）"
    lines = []
    for f in fails:
        rule = f.get("rule", "?")
        msgs = f.get("messages") or f.get("message") or ""
        if isinstance(msgs, list):
            msgs = "; ".join(str(m) for m in msgs)
        lines.append(f"- [FAIL] {rule}\n       - {msgs}")
    return "\n".join(lines)


def _fmt_erc(l2_items: list) -> str:
    """把 L2 层的 ERC 违规格式化成提示词段落。

    ★ **防御性过滤**：即使调用方误传了 L1/L3 的条目，也一律剔除。
    理由：把 L1（布线层）喂给 LLM 会让 LLM 去「修布线」，而布线是坐标问题，
    改网表改不动 → 死循环。这是 B2 最不能出错的一条硬约束，
    所以过滤放在**渲染层**而不是只靠调用方自觉。
    """
    if not l2_items:
        return "（无失败项）"
    lines = []
    for c in l2_items:
        layer = getattr(c, "layer", "L2")
        if layer != "L2":
            continue
        ref = getattr(c, "ref", "")
        pin = getattr(c, "pin", "")
        name = getattr(c, "pin_name", "")
        where = f" {ref}.{pin}" if ref else ""
        name_part = f" [{name}]" if name else ""
        lines.append(f"- {c.type}: Symbol {ref} 引脚 {pin}{name_part} :: {c.description}")
    return "\n".join(lines) if lines else "（无失败项）"


def build_prompt(netlist: dict, h_result: dict | None = None,
                 c_result: dict | None = None,
                 l2_items: list | None = None,
                 prev_summary: str = "（首轮，无上一轮修改）") -> str:
    """组装修正提示词。

    参数:
        netlist:     当前网表 JSON（要改的对象）
        h_result:    H-Lint 的 check_h() 返回
        c_result:    C-Lint 的校验结果（含 failures）
        l2_items:    L2 层的 Classified 列表（**只传 L2**）
        prev_summary: 上一轮修改摘要
    """
    return PROMPT_TEMPLATE.format(
        netlist_json=json.dumps(netlist, ensure_ascii=False, indent=2),
        h_lint_section=_fmt_hlint(h_result),
        c_lint_section=_fmt_clint(c_result),
        erc_section=_fmt_erc(l2_items or []),
        prev_summary=prev_summary or "（首轮，无上一轮修改）",
    )


def write_template(path: Path) -> None:
    """把模板落库到 prompts/drc_fix_prompt.md（契约文件）。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "# DRC 闭环 · 网表修正提示词模板（B2 契约）\n\n"
        "> 本文件是 `scripts/drc_feedback.py` 的模板契约。\n"
        "> 占位符：`{netlist_json}` `{h_lint_section}` `{c_lint_section}` "
        "`{erc_section}` `{prev_summary}`\n\n"
        "```text\n" + PROMPT_TEMPLATE + "```\n",
        encoding="utf-8",
    )


def extract_json(text: str) -> dict | None:
    """从 LLM 输出里抽出 JSON 对象。复用 eval_netlist.try_parse 的口径。"""
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        import eval_netlist
        parsed, _level = eval_netlist.try_parse(text)
        return parsed
    except Exception:  # noqa: BLE001
        pass
    # 兜底：直接找最外层花括号
    if not text:
        return None
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        try:
            return json.loads(text[start:end + 1])
        except json.JSONDecodeError:
            return None
    return None


def main(argv: list[str] | None = None) -> int:
    import argparse

    ap = argparse.ArgumentParser(prog="drc_feedback.py", description="修正提示词组装（B2）")
    ap.add_argument("--netlist", required=True, help="当前网表 JSON")
    ap.add_argument("--write-template", default="", help="把模板写到指定路径")
    ap.add_argument("--out", default="", help="提示词输出路径")
    args = ap.parse_args(argv)

    if args.write_template:
        write_template(Path(args.write_template))
        print(f"模板已写入: {args.write_template}")

    netlist = json.loads(Path(args.netlist).read_text(encoding="utf-8"))
    prompt = build_prompt(netlist)
    if args.out:
        Path(args.out).write_text(prompt, encoding="utf-8")
    print(prompt)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
