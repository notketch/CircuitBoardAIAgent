"""pin_resolver.py — 三级引脚解析器（A2 决策 B）

背景
----
M2 决策 A 规定「网表里写的是**功能引脚名**（如 VCC / XTAL1 / USBDP），
不是 KiCad 符号引脚号」。要画线就必须把功能名反查成引脚号。

三级解析链（A2 决策 B，实测覆盖 68/68）：

  ① references/pin_aliases.json  symbols[lib_id].pins[功能名] → ["8","22"]
       命中 65 个。curated 表，含同名多引脚的完整展开。
  ② references/pin_map.json      symbols[lib_id].name_to_numbers[库引脚名] → [...]
       命中 1 个（U2.TEST → 26）。库引脚名是 "~{RESET}/PC6" / "XTAL1/PB6" 这种。
  ③ 动态符号库（KiCad 8 .kicad_sym 直读）按引脚号/名直查
       命中 2 个（FB1.1 / FB1.2 —— Device:FerriteBead 整个符号都不在静态表里）。

三级全失败 → raise PinResolveError，由 json_to_sch.py 转成退出码 3。

为什么必须有 ③
--------------
静态表 `references/pin_map.json` 由 `scripts/build_pin_map.py` 生成，
其 TARGETS 列表里没有 `Device:FerriteBead` —— 那是 M1–M3 资产的缺陷。
改那张表属于「改他人资产」，违反团队纪律第 1 条（接口先行）。
**动态兜底是 A2 自己的责任，不动别人的文件。**

同名多引脚
----------
返回**列表**，不做去重。ATmega328P-P 的 GND = 8/22、FT232RL 的 GND = 7/18/21。
按 M2 决策 A 规则 2：同名即全部连上 —— 调用方负责把每个引脚号都画进网络。
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
PIN_ALIASES_PATH = REPO_ROOT / "references" / "pin_aliases.json"
PIN_MAP_PATH = REPO_ROOT / "references" / "pin_map.json"

KICAD_SYMBOL_DIR = Path("D:/KiCad8/share/kicad/symbols")


class PinResolveError(LookupError):
    """三级解析均失败。携带每一级的失败原因，便于诊断。"""

    def __init__(self, lib_id: str, pin_name: str, reasons: list[str]):
        self.lib_id = lib_id
        self.pin_name = pin_name
        self.reasons = reasons
        super().__init__(f"无法定位引脚: {lib_id}.\"{pin_name}\"")


# --------------------------------------------------------------------------
# 静态表加载
# --------------------------------------------------------------------------
@lru_cache(maxsize=1)
def _load_aliases() -> dict[str, Any]:
    return json.loads(PIN_ALIASES_PATH.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def _load_pin_map() -> dict[str, Any]:
    return json.loads(PIN_MAP_PATH.read_text(encoding="utf-8"))


# --------------------------------------------------------------------------
# ③ 动态符号库兜底
# --------------------------------------------------------------------------
def _extract_block(text: str, start: int) -> str:
    """从 start 处的 '(' 开始做括号配平，取出一个完整 S-expression 块。"""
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


# 库引脚定义： (pin <type> <style> (at X Y ANGLE) (length L) (name "N") (number "M")
# ⚠️ `(length 2.54) hide` —— 部分引脚带 hide 后缀（ATmega328P-P 的 GND pin 22 就是），
#    正则必须允许 length 与 ) 之间出现裸 token，否则会漏掉这些引脚。
_PIN_DEF_RE = re.compile(
    r"\(pin\s+(\w+)\s+\w+\s*"
    r"\(at\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\)\s*"
    r"\(length\s+([-\d.]+)\)(?:\s+hide)?\s*"
    r'\(name\s+"([^"]*)"'
    r"(?:.|\n)*?"
    r'\(number\s+"([^"]*)"'
)


@lru_cache(maxsize=64)
def _load_symbol_pins(lib_id: str) -> tuple[dict[str, str], dict[str, tuple[float, float, float]]]:
    """直读 KiCad 8 符号库，返回 (引脚号→引脚名, 引脚号→(库x, 库y, 库角度))。

    处理 KiCad 的 `extends` 继承：子符号（如 ATmega328P-P extends ATmega48PV-10P）
    自身不含引脚定义，引脚在父符号里。取父符号的引脚，属性仍用子符号的。
    """
    if ":" not in lib_id:
        return {}, {}
    lib_name, sym_name = lib_id.split(":", 1)
    lib_file = KICAD_SYMBOL_DIR / f"{lib_name}.kicad_sym"
    if not lib_file.is_file():
        return {}, {}

    text = lib_file.read_text(encoding="utf-8")
    idx = text.find(f'(symbol "{sym_name}"')
    if idx < 0:
        return {}, {}
    block = _extract_block(text, idx)

    # extends 继承 → 追到父符号取引脚
    m = re.search(r'\(extends\s+"([^"]+)"\)', block)
    if m:
        parent_name = m.group(1)
        pidx = text.find(f'(symbol "{parent_name}"')
        if pidx >= 0:
            block = _extract_block(text, pidx)

    names: dict[str, str] = {}
    coords: dict[str, tuple[float, float, float]] = {}
    for pm in _PIN_DEF_RE.finditer(block):
        pin_type = pm.group(1)
        x, y, angle = float(pm.group(2)), float(pm.group(3)), float(pm.group(4))
        length = float(pm.group(5))
        pin_name = pm.group(6)
        number = pm.group(7)
        names[number] = pin_name
        coords[number] = (x, y, angle)
    return names, coords


def symbol_pin_types(lib_id: str) -> dict[str, str]:
    """返回 引脚号 → 引脚电气类型（power_in / power_out / passive / bidirectional / input / output）。"""
    names, coords = _load_symbol_pins(lib_id)
    lib_file = KICAD_SYMBOL_DIR / f"{lib_id.split(':')[0]}.kicad_sym"
    types: dict[str, str] = {}
    if lib_file.is_file():
        text = lib_file.read_text(encoding="utf-8")
        idx = text.find(f'(symbol "{lib_id.split(":")[1]}"')
        if idx >= 0:
            block = _extract_block(text, idx)
            m = re.search(r'\(extends\s+"([^"]+)"\)', block)
            if m:
                pidx = text.find(f'(symbol "{m.group(1)}"')
                if pidx >= 0:
                    block = _extract_block(text, pidx)
            for pm in _PIN_DEF_RE.finditer(block):
                types[pm.group(7)] = pm.group(1)
    return types


# --------------------------------------------------------------------------
# 三级解析主入口
# --------------------------------------------------------------------------
def resolve_pin_numbers(lib_id: str, pin_name: str) -> list[str]:
    """把功能引脚名解析成 KiCad 引脚号列表。

    返回
    ----
    list[str]
        全部匹配的引脚号（同名多引脚全返回）。顺序按引脚号数值升序，
        保证输出确定性（幂等性要求：同一输入必须产出同一文件）。

    异常
    ----
    PinResolveError
        三级解析均失败。
    """
    reasons: list[str] = []

    # ① pin_aliases.json —— 功能名 → 引脚号
    alias_syms = _load_aliases().get("symbols", {})
    entry = alias_syms.get(lib_id)
    if entry is not None:
        pins = entry.get("pins", {})
        if pin_name in pins:
            return sorted(set(str(n) for n in pins[pin_name]), key=_num_key)

    # ② pin_map.json —— 库引脚名 → 引脚号
    map_syms = _load_pin_map().get("symbols", {})
    mentry = map_syms.get(lib_id)
    if mentry is not None:
        name_to_numbers = mentry.get("name_to_numbers", {})
        if pin_name in name_to_numbers:
            return sorted(set(str(n) for n in name_to_numbers[pin_name]), key=_num_key)

    # ③ 动态符号库 —— 按引脚名或引脚号直查
    names, _coords = _load_symbol_pins(lib_id)
    if names:
        hit = sorted(
            {num for num, nm in names.items() if nm == pin_name or num == pin_name},
            key=_num_key,
        )
        if hit:
            return hit

    # 全败 —— 记录每一级为什么没命中
    if entry is None:
        reasons.append(f"① pin_aliases.json: 无符号条目 {lib_id}")
    else:
        reasons.append(f"① pin_aliases.json: 功能名 {pin_name!r} 不在表中")
    if mentry is None:
        reasons.append(f"② pin_map.json: 无符号条目 {lib_id}")
    else:
        reasons.append(f"② pin_map.json: 库引脚名 {pin_name!r} 不在表中")
    if not names:
        reasons.append(f"③ 符号库: {lib_id} 在 {KICAD_SYMBOL_DIR} 中不存在或无引脚")
    else:
        reasons.append(f"③ 符号库: 引脚名/号 {pin_name!r} 不在 {lib_id} 的 {len(names)} 个引脚中")

    raise PinResolveError(lib_id, pin_name, reasons)


def _num_key(n: str) -> tuple[int, float, str]:
    """引脚号排序键：纯数字按数值排，混合的排在后面但保持稳定。"""
    try:
        return (0, float(n), "")
    except ValueError:
        return (1, 0.0, str(n))


def resolve_all(netlist: dict) -> dict[str, list[str]]:
    """把整个网表的功能引脚名展开成 (ref, 功能名) → [引脚号] 映射。

    同一符号的同名引脚在不同网络里都指向同一批引脚号，所以按 (ref, pin_name) 缓存。
    """
    cache: dict[tuple[str, str], list[str]] = {}
    out: dict[str, list[str]] = {}
    for comp in netlist.get("components", []):
        ref = comp["id"]
        symbol = comp["symbol"]
        for pin in comp.get("pins", []):
            key = f"{ref}.{pin['name']}"
            if key in out:
                continue
            ck = (symbol, pin["name"])
            if ck not in cache:
                cache[ck] = resolve_pin_numbers(symbol, pin["name"])
            out[key] = list(cache[ck])
    return out


if __name__ == "__main__":
    # 冒烟自测（A2 计划 §4 步骤 1 的验收用例）
    cases = [
        ("MCU_Microchip_ATmega:ATmega328P-P", "GND", ["8", "22"]),
        ("Interface_USB:FT232RL", "GND", ["7", "18", "21"]),
        ("Interface_USB:FT232RL", "TEST", ["26"]),
        ("Device:FerriteBead", "1", ["1"]),
        ("Device:FerriteBead", "2", ["2"]),
        ("Device:R", "1", ["1"]),
    ]
    for lib_id, name, want in cases:
        got = resolve_pin_numbers(lib_id, name)
        assert sorted(got, key=_num_key) == sorted(want, key=_num_key), f"FAIL {lib_id}.{name}"
        print(f"  ✅ {lib_id}.{name} → {got}")
    print("pin_resolver 冒烟自测通过")
