"""symbol_lib.py — KiCad 8 符号库读取（供 A2 生成原理图用）

背景
----
KiCad 的 `.kicad_sch` 文件里，`(lib_symbols ...)` 块必须**内嵌**每个用到的符号的
完整定义 —— 原理图文件是自包含的，不依赖外部库文件。

两个必须处理的 KiCad 细节：

1. **`extends` 继承**
   `ATmega328P-P` extends `ATmega48PV-10P`，`AMS1117-3.3` extends `AP1117-15`。
   子符号自己**不含引脚定义**，引脚在父符号里。
   → 本模块做**展平**：取父符号的引脚与图形，子符号的属性（Reference/Value/Footprint）覆盖之。

2. **符号名要带库前缀**
   内嵌时符号名必须写成 `"MCU_Microchip_ATmega:ATmega328P-P"` 这种 `库:符号` 形式，
   否则 KiCad 打开时找不到符号。

实测
----
f3 参考产物内嵌 14 个符号，其中 12 个与 `D:/KiCad8/share/kicad/symbols/*.kicad_sym`
的 token 流完全一致；仅上述 2 个 extends 符号需要展平。
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

KICAD_SYMBOL_DIR = Path("D:/KiCad8/share/kicad/symbols")

# 库引脚定义（用于取引脚坐标与类型）
# ⚠️ `(length 2.54) hide` —— 部分引脚带 hide 后缀（ATmega328P-P 的 GND pin 22 就是），
#    正则必须允许 length 与 ) 之间出现裸 token，否则会漏掉这些引脚。
PIN_DEF_RE = re.compile(
    r"\(pin\s+(\w+)\s+\w+\s*"
    r"\(at\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\)\s*"
    r"\(length\s+([-\d.]+)\)(?:\s+hide)?\s*"
    r'\(name\s+"([^"]*)"'
    r"(?:.|\n)*?"
    r'\(number\s+"([^"]*)"'
)


def _extract_block(text: str, start: int) -> str:
    depth = 0
    i = start
    while i < len(text):
        ch = text[i]
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return text[start : i + 1]
        i += 1
    return ""


@lru_cache(maxsize=32)
def read_library(library: str) -> str:
    path = KICAD_SYMBOL_DIR / f"{library}.kicad_sym"
    if not path.is_file():
        raise FileNotFoundError(f"符号库不存在: {path}")
    return path.read_text(encoding="utf-8")


@lru_cache(maxsize=64)
def symbol_block(lib_id: str) -> str:
    """取出符号的**展平后**定义块（名字已改写为 `库:符号`）。

    展平规则（实测 KiCad 8 库行为）：
      - 有 extends → 用父符号的图形 + 引脚，但保留子符号的 (property ...) 块
      - 块内首行 `(symbol "NAME"` → 改写为 `(symbol "LIB:NAME"`
    """
    if ":" not in lib_id:
        raise ValueError(f"lib_id 必须形如 '库:符号'，收到 {lib_id!r}")
    library, sym_name = lib_id.split(":", 1)
    text = read_library(library)

    idx = text.find(f'(symbol "{sym_name}"')
    if idx < 0:
        raise KeyError(f"符号不存在: {lib_id}")
    block = _extract_block(text, idx)

    # extends 展平：父符号提供图形与引脚，子符号提供属性
    m = re.search(r'\(extends\s+"([^"]+)"\)', block)
    if m:
        parent_name = m.group(1)
        pidx = text.find(f'(symbol "{parent_name}"')
        if pidx < 0:
            raise KeyError(f"extends 父符号不存在: {parent_name}（被 {lib_id} 引用）")
        parent_block = _extract_block(text, pidx)

        # 子符号的属性块（Reference/Value/Footprint/Datasheet/Description...）
        child_props = re.findall(r"\(property\b(?:.|\n)*?\n\t\t\)", block)

        # 父符号的**内层**：剥掉父符号自己的外壳 (symbol "PARENT" ... )，
        # 只保留它内部的 (exclude_from_sim/in_bom/on_board) 与单位子符号 (symbol "PARENT_0_1" ...)
        # —— 不能保留父符号的 (symbol "PARENT" ...) 这一层，否则内嵌出两层同名壳，KiCad 加载失败。
        parent_inner = parent_block[parent_block.index("\n") + 1 : parent_block.rindex(")")]

        # 图形部分 = 父符号内层（去掉父符号的属性块与 extends 残留）
        parent_graphics = re.sub(r"\(property\b(?:.|\n)*?\n\t\t\)", "", parent_inner)
        parent_graphics = re.sub(r'\(extends\s+"[^"]*"\)\s*', "", parent_graphics)

        # ⚠️ 子符号名必须改写成**子符号自己的名字**
        # 父符号里的单位子符号叫 "ATmega48PV-10P_0_1" / "ATmega48PV-10P_1_1"，
        # 而原理图内嵌时必须叫 "ATmega328P-P_0_1" / "ATmega328P-P_1_1" ——
        # KiCad 用「符号名_单位号_单元号」定位符号内的子块，名字对不上会加载失败。
        parent_graphics = parent_graphics.replace(f'(symbol "{parent_name}_', f'(symbol "{sym_name}_')

        # 重新按层级拼装：属性（子）+ 图形（父），统一缩进
        block = _reindent(f'(symbol "{lib_id}"\n' + "\n".join(child_props) + "\n" + parent_graphics + "\n)")

    else:
        # 无 extends：改写首行名字 + 重排缩进
        block = _reindent(block.replace(f'(symbol "{sym_name}"', f'(symbol "{lib_id}"', 1))

    return block


def _reindent(block: str, base_tab: int = 2) -> str:
    """把符号块重排缩进到原理图 lib_symbols 内部要求的层级。

    KiCad 8 的 `.kicad_sch` 里，`(lib_symbols` 下的 `(symbol ...)` 用 **2 个 Tab** 缩进，
    其内部节点用 3 个 Tab，再下一层 4 个…… 而符号库文件里是 1 / 2 / 3 个 Tab。
    → 库块整体**降一级**再作为 lib_symbols 的子节点。

    实现方式：按括号深度重新计算每行的缩进，而不是靠字符串替换 ——
    这样无论源文件缩进是 Tab 还是空格、几级，都得到正确结果。

    ⚠️ 同时修复一个 KiCad 8 的解析要求：`hide` 是**独立 token**，其后必须跟一个空格再接 `)`。
    库文件里写的是 `(pin_names\n\t(offset 1.016)\n\thide\n)`（hide 独占一行），
    而 KiCad 8 原理图文件要求 `(offset 1.016) hide)` —— 差一个空格会导致**加载失败**。
    """
    lines = block.split("\n")
    out: list[str] = []
    depth = 0
    for raw in lines:
        stripped = raw.strip()
        if not stripped:
            continue
        # 以 ')' 开头的行，其闭合括号属于上一层 → 打印时先退一级
        lead_close = 1 if stripped.startswith(")") else 0
        print_depth = depth - lead_close
        out.append("\t" * max(base_tab + print_depth, 0) + stripped)
        opens = stripped.count("(")
        closes = stripped.count(")")
        depth = depth + opens - closes
    text = "\n".join(out)
    # `hide` 后必须跟空格：`hide)` → `hide )`
    text = re.sub(r"\bhide\)", "hide )", text)
    return text


@lru_cache(maxsize=64)
def symbol_pins(lib_id: str) -> dict[str, dict]:
    """返回 引脚号 → {number, name, x, y, angle, length, type}（库内坐标，Y 向上）。"""
    block = symbol_block(lib_id)
    out: dict[str, dict] = {}
    for pm in PIN_DEF_RE.finditer(block):
        out[pm.group(7)] = {
            "number": pm.group(7),
            "name": pm.group(6),
            "x": float(pm.group(2)),
            "y": float(pm.group(3)),
            "angle": float(pm.group(4)),
            "length": float(pm.group(5)),
            "type": pm.group(1),
        }
    return out


def symbol_names() -> list[str]:
    """列出 KiCad 8 库里全部 `库:符号`（用于 [E-SYMBOL] 错误时给候选提示）。"""
    out: list[str] = []
    for path in sorted(KICAD_SYMBOL_DIR.glob("*.kicad_sym")):
        lib = path.stem
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            continue
        for m in re.finditer(r'^\t\(symbol "([^"]+)"', text, re.M):
            out.append(f"{lib}:{m.group(1)}")
    return out


def suggest(lib_id: str, limit: int = 8) -> list[str]:
    """给未知 lib_id 推荐同名前缀的候选符号（供 [E-SYMBOL] 错误提示）。"""
    if ":" not in lib_id:
        return []
    library, sym = lib_id.split(":", 1)
    sym_l = sym.lower()
    scored: list[tuple[int, str]] = []
    for cand in symbol_names():
        cl, cs = cand.split(":", 1)
        cs_l = cs.lower()
        score = 0
        if cl == library:
            score += 100
        if cs_l == sym_l:
            score += 200
        elif cs_l.startswith(sym_l):
            score += 60
        elif sym_l in cs_l:
            score += 30
        else:
            continue
        scored.append((score, cand))
    scored.sort(key=lambda t: (-t[0], t[1]))
    return [c for _, c in scored[:limit]]


if __name__ == "__main__":
    for lid in ["MCU_Microchip_ATmega:ATmega328P-P", "Regulator_Linear:AMS1117-3.3", "power:GND"]:
        pins = symbol_pins(lid)
        print(f"{lid}: {len(pins)} 引脚")
        for num, p in list(pins.items())[:4]:
            print(f"   pin {num:>3} [{p['name']:>14}] {p['type']:>12} at=({p['x']},{p['y']})")
    print()
    print("候选示例:", suggest("MCU_Microchip_ATmega:ATmega328P"))
