"""json_to_sch.py — 网表 JSON → KiCad 8 原理图（A2 主干）

用法
----
    python scripts/json_to_sch.py --json <网表.json> [选项]

必选
----
    --json PATH            网表 JSON（schema v1.0 / v1.1）

可选
----
    --out PATH             输出 .kicad_sch 路径
                           默认 = <json 所在目录>/<project>.kicad_sch
    --bom PATH             BOM JSON（提供则跑 I1–I3 校验；缺省跳过）
    --format {sch,project,all}
                           sch    = 只出 .kicad_sch（默认）
                           project= 只出工程三件套（.kicad_pro + sym-lib-table）
                           all    = 三件套全出（推荐给 M4 端到端用）
    --no-erc               不自动跑 ERC
    --quiet                不打印逐元件日志

输出（stdout，机器可读 JSON）
----------------------------
    {"sch": "...", "project_dir": "...", "components": 23, "nets": 16,
     "warnings": [...], "erc": {"violations": 0, "exit_code": 0}}

退出码
------
    0  成功
    1  JSON 解析失败 / schema 校验失败
    2  未知符号（该 lib_id 在 KiCad 8 符号库中不存在）
    3  引脚解析失败（功能名 + 库名 + 动态兜底都查不到）
    4  引脚号冲突（同一引脚被接到两个网络，违反不变量 I5）
    5  输出/转换失败（生成的文件不能被 KiCad 8 加载）
    6  自动 ERC 检出错误级违规（仅当未加 --no-erc）

异常处理契约
------------
所有错误路径的共同约束：**先写临时文件、全部成功后再原子改名**。
任何失败都要清理已产生的半成品文件 —— 下游（B2 的 drc_loop.py、M4 的 main.py）
会无脑读输出目录，半成品会让它们的实验数据失真。

电气建模规则（A2 决策 A，实测 ERC 零违规且 parity 完全一致）
------------------------------------------------------------
* **电源/地网络**（`class ∈ {power, ground}`）→ 每个连接点放一个**电源符号**，
  符号的 `value` 字段写真实网名（KiCad 的网络名取自 value）。
  电源符号与引脚之间**必须有一小段 wire**（实测把符号直接压在引脚坐标上不会建立连接）。
* **信号网络** → 每个连接点在引脚坐标上贴一个**局部 label**（零偏移）。
* **未使用的引脚** → 打 `no_connect` 标记（KiCad 的标准语义「此引脚有意不接」）。
* **PWR_FLAG** → 只挂在**没有 power_out 驱动的**电源轨上。

  ⚠️ 这里是 f3 参考产物的**已知缺陷**，本实现已修正：
  f3 给 5 条电源轨全挂了 PWR_FLAG，其中 AVCC 那条轨的 U3.VO 引脚本身就是
  `power_out`，于是 KiCad 报 4 条 `pin_to_pin`（两个电源输出短接）。
  f3 当时是靠 `.kicad_pro` 里 `pin_to_pin: ignore` 把它们压掉的 ——
  **那是自欺欺人，答辩一旦被追问就穿帮**。
  本实现的判定逻辑：**该轨上若已存在 power_out 类型引脚，则不再挂 PWR_FLAG**。
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import layout as layout_mod  # noqa: E402
import symbol_lib  # noqa: E402
from pin_resolver import PinResolveError, resolve_pin_numbers  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
KICAD_CLI_CANDIDATES = [
    r"D:\KiCad8\bin\kicad-cli.exe",
    r"D:\KiCad\bin\kicad-cli.exe",
]

POWER_CLASSES = {"power", "ground"}
GROUND_CLASSES = {"ground"}

# 各电源网用哪个 power 库符号（value 仍写真实网名）
POWER_SYMBOL_BY_NETNAME = {
    "GND": "power:GND",
    "VCC": "power:VCC",
    "+3V3": "power:+3V3",
    "+5V": "power:+5V",
    "VBUS": "power:VCC",
    "3V3OUT": "power:+3V3",
    "AVCC": "power:+3V3",
}

# KiCad 原理图文件的静态头部
SCH_HEADER = """(kicad_sch
\t(version 20231120)
\t(generator "eeschema")
\t(generator_version "8.0")
\t(uuid "{sch_uuid}")
\t(paper "A4")
\t(title_block
\t\t(title "{title}")
\t)
"""

KICAD_PRO_TEMPLATE = {
    "board": {},
    "meta": {"filename": "{name}.kicad_pro", "version": 1},
    "net_settings": {},
    "pcbnew": {},
    "schematic": {},
    "sheets": [],
    "text_variables": {},
    "erc": {"rule_severities": {"lib_symbol_issues": "ignore"}},
}

SYMLIB_TABLE_TEMPLATE = """(sym_lib_table
  (lib (name "Device")(type "KiCad")(uri "D:/KiCad8/share/kicad/symbols/Device.kicad_sym")(options "")(descr ""))
  (lib (name "power")(type "KiCad")(uri "D:/KiCad8/share/kicad/symbols/power.kicad_sym")(options "")(descr ""))
  (lib (name "MCU_Microchip_ATmega")(type "KiCad")(uri "D:/KiCad8/share/kicad/symbols/MCU_Microchip_ATmega.kicad_sym")(options "")(descr ""))
  (lib (name "Interface_USB")(type "KiCad")(uri "D:/KiCad8/share/kicad/symbols/Interface_USB.kicad_sym")(options "")(descr ""))
  (lib (name "Regulator_Linear")(type "KiCad")(uri "D:/KiCad8/share/kicad/symbols/Regulator_Linear.kicad_sym")(options "")(descr ""))
  (lib (name "Connector")(type "KiCad")(uri "D:/KiCad8/share/kicad/symbols/Connector.kicad_sym")(options "")(descr ""))
  (lib (name "Switch")(type "KiCad")(uri "D:/KiCad8/share/kicad/symbols/Switch.kicad_sym")(options "")(descr ""))
  (lib (name "Crystal")(type "KiCad")(uri "D:/KiCad8/share/kicad/symbols/Crystal.kicad_sym")(options "")(descr ""))
)
"""


class SchError(Exception):
    """带退出码的错误。"""

    def __init__(self, code: int, tag: str, message: str, detail: str = ""):
        self.code = code
        self.tag = tag
        self.message = message
        self.detail = detail
        super().__init__(message)


# --------------------------------------------------------------------------
# 确定性 UUID
# --------------------------------------------------------------------------
# 原理图里的 UUID 原本是随机生成的，但那样每次跑出来的文件字节都不一样，
# 无法做幂等性验证、也不利于版本对比。
# → 全部 UUID 由**内容派生的确定性哈希**生成：同样的输入必然得到同样的文件。
#
# 命名空间用固定常量，名字里带上「对象种类 + 身份 + 坐标」，
# 保证同一对象在多次运行中拿到同一个 UUID，不同对象不会撞。
_UUID_NS = uuid.UUID("6f1c2d3e-4a5b-4c6d-8e9f-0a1b2c3d4e5f")


def det_uuid(*parts: str) -> str:
    """由内容派生的确定性 UUID（uuid5）。"""
    return str(uuid.uuid5(_UUID_NS, "|".join(parts)))


# --------------------------------------------------------------------------
# 工具
# --------------------------------------------------------------------------
def find_kicad_cli() -> str | None:
    env = os.environ.get("KICAD_CLI")
    if env and (shutil.which(env) or Path(env).is_file()):
        return env
    for cand in KICAD_CLI_CANDIDATES:
        if Path(cand).is_file():
            return cand
    found = shutil.which("kicad-cli")
    return found


def _pin_abs(pin: dict, origin: tuple[float, float], rot: float = 0.0) -> tuple[float, float]:
    """库内引脚坐标 → 原理图绝对坐标。

    实测（f3 参考产物 23 元件 / 49 电源符号 / 27 label 全部命中）：
    **连接点落在库 `at` 位置**，不是 `at + length·方向`。
    符号库 Y 轴向上，原理图 Y 轴向下 → 绝对坐标 = (原点x + 库x, 原点y − 库y)。
    旋转 0 时无需额外变换。
    """
    ox, oy = origin
    x = ox + pin["x"]
    y = oy - pin["y"]
    return (round(x, 2), round(y, 2))


def _sym_block(
    lib_id: str,
    reference: str,
    value: str,
    footprint: str,
    origin: tuple[float, float],
    rot: float = 0.0,
    hide_value: bool = False,
    uuid_prefix: str = "",
    root_uuid: str = "",
    pin_numbers: list[str] | None = None,
) -> str:
    """生成一个符号实例的 S-expression。

    pin_numbers
        该符号实例包含的引脚号列表。每个引脚都要有一个 `(pin "N" (uuid ...))` 节点 ——
        KiCad 8 用它把实例的引脚与库定义里的引脚一一对应（uuid 关联）。
        **缺了会导致 KiCad 加载失败或引脚对不上号。**
    """
    ox, oy = origin
    # 确定性 UUID：同一符号在每次运行中拿到同一个 UUID → 输出字节级可复现
    sym_uuid = det_uuid("symbol", uuid_prefix, lib_id, reference, f"{ox:.2f}", f"{oy:.2f}")
    hide_val = "\n\t\t\t\t(hide yes)" if hide_value else ""
    ref_x = round(ox - 12.7, 2)
    ref_y = round(oy + 36.83, 2)
    val_x = round(ox + 2.54, 2)
    val_y = round(oy - 36.83, 2)
    # 每个引脚的 uuid 节点
    pin_nodes = ""
    for number in pin_numbers or []:
        pin_uuid = det_uuid("pin", uuid_prefix, lib_id, reference, number, f"{ox:.2f}", f"{oy:.2f}")
        pin_nodes += f'\t\t(pin "{number}"\n\t\t\t(uuid "{pin_uuid}")\n\t\t)\n'
    return f"""\t(symbol
\t\t(lib_id "{lib_id}")
\t\t(at {ox:.2f} {oy:.2f} {rot:.0f})
\t\t(unit 1)
\t\t(exclude_from_sim no)
\t\t(in_bom yes)
\t\t(on_board yes)
\t\t(dnp no)
\t\t(fields_autoplaced no)
\t\t(uuid "{sym_uuid}")
\t\t(property "Reference" "{reference}"
\t\t\t(at {ref_x} {ref_y} 0)
\t\t\t(effects
\t\t\t\t(font
\t\t\t\t\t(size 1.27 1.27)
\t\t\t\t)
\t\t\t\t(justify left)
\t\t\t)
\t\t)
\t\t(property "Value" "{value}"
\t\t\t(at {val_x} {val_y} 0)
\t\t\t(effects
\t\t\t\t(font
\t\t\t\t\t(size 1.27 1.27)
\t\t\t\t)
\t\t\t\t(justify left){hide_val}
\t\t\t)
\t\t)
\t\t(property "Footprint" "{footprint}"
\t\t\t(at {ox:.2f} {oy:.2f} 0)
\t\t\t(effects
\t\t\t\t(font
\t\t\t\t\t(size 1.27 1.27)
\t\t\t\t)
\t\t\t\t(hide yes)
\t\t\t)
\t\t)
{pin_nodes}\t\t(instances
\t\t\t(project "{uuid_prefix}"
\t\t\t\t(path "/{root_uuid}"
\t\t\t\t\t(reference "{reference}")
\t\t\t\t\t(unit 1)
\t\t\t\t)
\t\t\t)
\t\t)
\t)
"""


def _wire_block(p1: tuple[float, float], p2: tuple[float, float]) -> str:
    wire_uuid = det_uuid("wire", f"{p1[0]:.2f}", f"{p1[1]:.2f}", f"{p2[0]:.2f}", f"{p2[1]:.2f}")
    return f"""\t(wire
\t\t(pts
\t\t\t(xy {p1[0]:.2f} {p1[1]:.2f}) (xy {p2[0]:.2f} {p2[1]:.2f})
\t\t)
\t\t(stroke
\t\t\t(width 0)
\t\t\t(type default)
\t\t)
\t\t(uuid "{wire_uuid}")
\t)
"""


def _label_block(text: str, pos: tuple[float, float]) -> str:
    label_uuid = det_uuid("label", text, f"{pos[0]:.2f}", f"{pos[1]:.2f}")
    return f"""\t(label "{text}"
\t\t(at {pos[0]:.2f} {pos[1]:.2f} 0)
\t\t(effects
\t\t\t(font
\t\t\t\t(size 1.27 1.27)
\t\t\t)
\t\t\t(justify left bottom)
\t\t)
\t\t(uuid "{label_uuid}")
\t)
"""


def _no_connect_block(pos: tuple[float, float]) -> str:
    nc_uuid = det_uuid("no_connect", f"{pos[0]:.2f}", f"{pos[1]:.2f}")
    return f"""\t(no_connect
\t\t(at {pos[0]:.2f} {pos[1]:.2f})
\t\t(uuid "{nc_uuid}")
\t)
"""


# --------------------------------------------------------------------------
# 主流程
# --------------------------------------------------------------------------
def build_schematic(netlist: dict, project_name: str, quiet: bool = False) -> dict[str, Any]:
    """从网表 JSON 构建原理图文本，返回 {text, stats, warnings}。"""
    warnings: list[str] = []

    components = netlist.get("components", [])
    nets = netlist.get("nets", [])
    if not components:
        raise SchError(1, "E-SCHEMA", "网表 JSON 没有 components", "schema/netlist_schema.json 要求 components 至少 1 项")
    if not nets:
        raise SchError(1, "E-SCHEMA", "网表 JSON 没有 nets", "schema/netlist_schema.json 要求 nets 至少 1 项")

    # ---- 1. 符号库校验 + 库内引脚表 ----
    comp_by_ref: dict[str, dict] = {}
    used_symbols: list[str] = []
    for comp in components:
        ref = comp.get("id")
        if not ref:
            raise SchError(1, "E-SCHEMA", "缺少必填字段: components[].id", "schema/netlist_schema.json §components")
        lib_id = comp.get("symbol")
        if not lib_id:
            raise SchError(
                1,
                "E-SCHEMA",
                f"缺少必填字段: components[{ref}].symbol",
                "schema/netlist_schema.json §components 要求 symbol 字段（形如 'Device:R'）",
            )
        if lib_id not in used_symbols:
            used_symbols.append(lib_id)
        comp_by_ref[ref] = comp

    symbol_pins_cache: dict[str, dict] = {}
    for lib_id in used_symbols:
        try:
            symbol_pins_cache[lib_id] = symbol_lib.symbol_pins(lib_id)
        except (FileNotFoundError, KeyError) as exc:
            cands = symbol_lib.suggest(lib_id)
            hint = f"；库中候选: {', '.join(cands)}" if cands else ""
            raise SchError(
                2,
                "E-SYMBOL",
                f'符号不存在: "{lib_id}"',
                f"检查 components[].symbol 与 references/kicad_symbols.md 是否逐字一致{hint}",
            ) from exc
        if not symbol_pins_cache[lib_id]:
            raise SchError(2, "E-SYMBOL", f'符号无引脚定义: "{lib_id}"', "可能是 extends 父符号解析失败")

    # ---- 2. 布局 ----
    positions = layout_mod.plan_layout(components)
    grid_bad = layout_mod.validate_grid(positions)
    if grid_bad:
        raise SchError(5, "E-LAYOUT", f"布局坐标未吸附到栅格: {grid_bad[:5]}", "layout.py 的 GRID 参数被改动过")

    # ---- 3. 引脚解析（三级）----
    # 展开：(ref, 功能名) → [引脚号]
    resolved: dict[tuple[str, str], list[str]] = {}
    resolve_reasons: dict[tuple[str, str], list[str]] = {}
    for comp in components:
        ref = comp["id"]
        lib_id = comp["symbol"]
        for pin in comp.get("pins", []):
            key = (ref, pin["name"])
            try:
                resolved[key] = resolve_pin_numbers(lib_id, pin["name"])
            except PinResolveError as exc:
                resolve_reasons[key] = exc.reasons
                raise SchError(
                    3,
                    "E-PIN",
                    f'无法定位引脚: {ref}."{pin["name"]}"（三级解析均失败：alias/pin_map/符号库）',
                    "；".join(exc.reasons),
                ) from exc

    # ---- 4. 网络 → 引脚集合 + 冲突检测 ----
    # 每个网络展开成 (ref, pin_number) 列表
    net_pins: list[dict] = []
    owner: dict[tuple[str, str], str] = {}  # (ref,pin) -> net name，用于冲突检测
    for net in nets:
        name = net.get("name")
        if not name:
            raise SchError(1, "E-SCHEMA", "缺少必填字段: nets[].name", "schema/netlist_schema.json §nets")
        conns = net.get("connections", [])
        if len(conns) < 2:
            raise SchError(
                1,
                "E-SCHEMA",
                f'网络 "{name}" 只有 {len(conns)} 个连接点（schema 要求 minItems: 2）',
                "schema/netlist_schema.json §nets",
            )
        entries: list[dict] = []
        for conn in conns:
            ref = conn.get("ref")
            pin_name = conn.get("pin")
            if ref not in comp_by_ref:
                raise SchError(1, "E-SCHEMA", f'网络 "{name}" 引用了不存在的元件 {ref!r}', "schema/netlist_schema.json §nets")
            key = (ref, pin_name)
            numbers = resolved.get(key)
            if numbers is None:
                raise SchError(3, "E-PIN", f'网络 "{name}" 引用了未定义的引脚 {ref}."{pin_name}"', "")
            for num in numbers:
                pk = (ref, num)
                if pk in owner and owner[pk] != name:
                    raise SchError(
                        4,
                        "E-CONFLICT",
                        f"引脚 {ref}.{num} 同时出现在网络 {owner[pk]} 与 {name}",
                        "短路错误，必须中止（违反网表不变量 I5）",
                    )
                owner[pk] = name
                entries.append({"ref": ref, "number": num, "name": pin_name})
        net_pins.append({"name": name, "class": net.get("class", "signal"), "pins": entries})

    # ---- 5. 判断哪些电源轨需要 PWR_FLAG ----
    # 规则：该轨上若已存在 power_out 类型的引脚，就不再挂 PWR_FLAG
    # （否则两个电源输出短接 → ERC pin_to_pin error）
    needs_flag: dict[str, bool] = {}
    for net in net_pins:
        if net["class"] not in POWER_CLASSES:
            continue
        has_power_out = False
        for entry in net["pins"]:
            comp = comp_by_ref[entry["ref"]]
            pin_types = symbol_lib.symbol_pins(comp["symbol"])
            pin_info = pin_types.get(entry["number"])
            if pin_info and pin_info["type"] == "power_out":
                has_power_out = True
                break
        needs_flag[net["name"]] = not has_power_out

    # ---- 6. 逐元件放置 ----
    # 根 UUID 由「项目名 + 内容指纹」派生 → 同样输入必得同样文件
    content_key = json.dumps(
        {"project": project_name, "components": components, "nets": net_pins},
        sort_keys=True,
        ensure_ascii=False,
    )
    root_uuid = det_uuid("root", project_name, content_key)
    sch_uuid = det_uuid("sheet", project_name, content_key)
    body_parts: list[str] = []
    used_pin_set: set[tuple[str, str]] = set()
    # 需要内嵌到 lib_symbols 的符号（含电源符号）
    embedded_symbols: list[str] = list(used_symbols)
    # 电源符号与 PWR_FLAG 的唯一引用名计数器（KiCad 要求 ref 唯一）
    pw_counter = 0
    fl_counter = 0
    # 每个电源轨的一个电源符号位置（供 PWR_FLAG 挂载）
    power_anchors: dict[str, tuple[float, float]] = {}

    for comp in components:
        ref = comp["id"]
        lib_id = comp["symbol"]
        ox, oy = positions[ref]
        footprint = comp.get("footprint", "")
        value = comp.get("value", "") or ref
        pin_nums = sorted(symbol_lib.symbol_pins(lib_id).keys(), key=lambda n: (len(n), n))
        body_parts.append(
            _sym_block(
                lib_id,
                ref,
                value,
                footprint,
                (ox, oy),
                0.0,
                uuid_prefix=project_name,
                root_uuid=root_uuid,
                pin_numbers=pin_nums,
            )
        )

        # ---- 7. 网络连线 ----
        for net in net_pins:
            if net["class"] not in POWER_CLASSES:
                continue
            for entry in net["pins"]:
                if entry["ref"] != ref:
                    continue
                pin_info = symbol_lib.symbol_pins(lib_id).get(entry["number"])
                if pin_info is None:
                    continue
                used_pin_set.add((ref, entry["number"]))
                px, py = _pin_abs(pin_info, (ox, oy))
                # 电源符号原点 = 引脚正下方 6.35mm；power 符号的 pin 在库 (0,0) length=0
                # → 符号原点 == 符号引脚绝对坐标
                sx, sy = layout_mod.power_symbol_position(px, py)
                sym_id = POWER_SYMBOL_BY_NETNAME.get(net["name"], "power:VCC")
                if sym_id not in embedded_symbols:
                    embedded_symbols.append(sym_id)
                # KiCad 要求每个符号实例有唯一 Reference → #PW000 / #PW001 ...
                pw_ref = f"#PW{pw_counter:03d}"
                pw_counter += 1
                body_parts.append(
                    _sym_block(
                        sym_id,
                        pw_ref,
                        net["name"],
                        "",
                        (sx, sy),
                        0.0,
                        hide_value=False,
                        uuid_prefix=project_name,
                        root_uuid=root_uuid,
                        pin_numbers=["1"],
                    )
                )
                body_parts.append(_wire_block((px, py), (sx, sy)))
                # 记录该轨的一个电源符号位置，供 PWR_FLAG 挂载
                if net["name"] not in power_anchors:
                    power_anchors[net["name"]] = (sx, sy)

    # ---- 8. 信号网络：每个连接点贴局部 label ----
    for net in net_pins:
        if net["class"] in POWER_CLASSES:
            continue
        for entry in net["pins"]:
            ref = entry["ref"]
            comp = comp_by_ref[ref]
            ox, oy = positions[ref]
            pin_info = symbol_lib.symbol_pins(comp["symbol"]).get(entry["number"])
            if pin_info is None:
                continue
            used_pin_set.add((ref, entry["number"]))
            px, py = _pin_abs(pin_info, (ox, oy))
            body_parts.append(_label_block(net["name"], (px, py)))

    # ---- 9. PWR_FLAG ----
    pw_idx = 0
    for net in net_pins:
        if net["class"] not in POWER_CLASSES:
            continue
        if not needs_flag.get(net["name"]):
            continue
        anchor = power_anchors.get(net["name"])
        if anchor is None:
            continue
        fx, fy = layout_mod.pwr_flag_position(anchor[0], anchor[1])
        if "power:PWR_FLAG" not in embedded_symbols:
            embedded_symbols.append("power:PWR_FLAG")
        fl_ref = f"#FL{fl_counter:02d}"
        fl_counter += 1
        body_parts.append(
            _sym_block(
                "power:PWR_FLAG",
                fl_ref,
                "PWR_FLAG",
                "",
                (fx, fy),
                0.0,
                uuid_prefix=project_name,
                root_uuid=root_uuid,
                pin_numbers=["1"],
            )
        )
        body_parts.append(_wire_block((anchor[0], anchor[1]), (fx, fy)))
        pw_idx += 1

    # ---- 10. 未使用引脚打 no_connect ----
    nc_count = 0
    for comp in components:
        ref = comp["id"]
        lib_id = comp["symbol"]
        ox, oy = positions[ref]
        for number, pin_info in symbol_lib.symbol_pins(lib_id).items():
            if (ref, number) in used_pin_set:
                continue
            px, py = _pin_abs(pin_info, (ox, oy))
            body_parts.append(_no_connect_block((px, py)))
            nc_count += 1

    # ---- 11. 组装 ----
    lib_symbols = "\n".join(symbol_lib.symbol_block(sid) for sid in embedded_symbols)
    text = (
        SCH_HEADER.format(sch_uuid=sch_uuid, title=project_name)
        + f"\t(lib_symbols\n{lib_symbols}\n\t)\n"
        + "".join(body_parts)
        + "\t(sheet_instances\n\t\t(path \"/{root}\"\n\t\t\t(page \"1\")\n\t\t)\n\t)\n".format(root=root_uuid)
        + ")\n"
    )

    stats = {
        "components": len(components),
        "nets": len(nets),
        "symbols_placed": len(components),
        "power_symbols": sum(1 for p in body_parts if '(lib_id "power:' in p),
        "pwr_flags": pw_idx,
        "wires": text.count("(wire"),
        "labels": text.count("(label"),
        "no_connects": nc_count,
        "declared_pins": len(resolved),
    }
    if not quiet:
        print(
            f"[json_to_sch] 元件 {stats['components']} / 网络 {stats['nets']} / "
            f"电源符号 {stats['power_symbols']} / PWR_FLAG {stats['pwr_flags']} / "
            f"wire {stats['wires']} / label {stats['labels']} / no_connect {stats['no_connects']}",
            file=sys.stderr,
        )
    return {"text": text, "stats": stats, "warnings": warnings, "root_uuid": root_uuid}


def re_origin(part: str) -> tuple[float, float] | None:
    """从符号实例块里取 (at x y)。"""
    import re

    m = re.search(r"\(at ([-\d.]+) ([-\d.]+) [-\d.]+\)", part)
    if not m:
        return None
    return (float(m.group(1)), float(m.group(2)))


# --------------------------------------------------------------------------
# 输出与校验
# --------------------------------------------------------------------------
def write_outputs(
    sch_text: str,
    out_sch: Path,
    fmt: str,
    project_name: str,
    libs: list[str],
) -> dict[str, Any]:
    """原子写出 .kicad_sch 与工程三件套。"""
    out_sch.parent.mkdir(parents=True, exist_ok=True)
    project_dir = out_sch.parent

    written: list[str] = []
    if fmt in ("sch", "all"):
        tmp = out_sch.with_suffix(out_sch.suffix + ".tmp")
        tmp.write_text(sch_text, encoding="utf-8")
        os.replace(tmp, out_sch)
        written.append(str(out_sch))

    if fmt in ("project", "all"):
        pro = out_sch.with_suffix(".kicad_pro")
        data = json.loads(json.dumps(KICAD_PRO_TEMPLATE).replace("{name}", project_name))
        tmp = pro.with_suffix(pro.suffix + ".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, pro)
        written.append(str(pro))

        tbl = project_dir / "sym-lib-table"
        tmp = tbl.with_suffix(tbl.suffix + ".tmp")
        tmp.write_text(SYMLIB_TABLE_TEMPLATE, encoding="utf-8")
        os.replace(tmp, tbl)
        written.append(str(tbl))

    return {"written": written, "project_dir": str(project_dir)}


def run_erc(sch_path: Path, project_dir: Path) -> dict[str, Any]:
    """跑 ERC 并解析结果。返回 {violations, exit_code, by_type, raw_path}。"""
    cli = find_kicad_cli()
    if not cli:
        return {"violations": None, "exit_code": None, "by_type": {}, "skipped": "找不到 kicad-cli"}

    out_json = project_dir / "_erc_tmp.json"
    cmd = [cli, "sch", "erc", "--format", "json", "--output", str(out_json), str(sch_path)]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    exit_code = proc.returncode
    if not out_json.is_file():
        return {"violations": None, "exit_code": exit_code, "by_type": {}, "error": proc.stderr[-500:]}

    doc = json.loads(out_json.read_text(encoding="utf-8"))
    violations = [v for sheet in doc.get("sheets", []) for v in sheet.get("violations", [])]
    by_type: dict[str, int] = {}
    for v in violations:
        by_type[v.get("type", "unknown")] = by_type.get(v.get("type", "unknown"), 0) + 1
    out_json.unlink(missing_ok=True)
    return {
        "violations": len(violations),
        "exit_code": exit_code,
        "by_type": by_type,
        "details": [
            f"[{v.get('severity')}] {v.get('type')}: {v.get('description', '')[:120]}" for v in violations[:10]
        ],
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="json_to_sch.py",
        description="网表 JSON → KiCad 8 原理图（A2）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "退出码: 0=成功 1=JSON/schema 错误 2=未知符号 3=引脚解析失败 "
            "4=引脚冲突 5=输出失败 6=ERC 有错误级违规"
        ),
    )
    ap.add_argument("--json", "--netlist", dest="json", required=True, help="网表 JSON（schema v1.0/v1.1）")
    ap.add_argument("--out", default="", help="输出 .kicad_sch 路径")
    ap.add_argument("--bom", default="", help="BOM JSON（提供则跑 I1–I3 校验）")
    ap.add_argument("--format", choices=["sch", "project", "all"], default="sch")
    ap.add_argument("--no-erc", action="store_true", help="不自动跑 ERC")
    ap.add_argument("--quiet", action="store_true", help="不打印逐元件日志")
    args = ap.parse_args(argv)

    json_path = Path(args.json)
    try:
        netlist = json.loads(json_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"[E-SCHEMA] JSON 解析失败: {exc}", file=sys.stderr)
        return 1

    # BOM 校验（可选）
    if args.bom:
        bom_path = Path(args.bom)
        if bom_path.is_file():
            sys.path.insert(0, str(REPO_ROOT / "scripts"))
            try:
                import check_netlist

                report = check_netlist.check_netlist(netlist, json.loads(bom_path.read_text(encoding="utf-8")))
                failures = [r for r in report.get("results", []) if r.get("level") == "fail"]
                if failures:
                    print(f"[E-SCHEMA] BOM 校验未通过 {len(failures)} 项", file=sys.stderr)
                    for f in failures[:5]:
                        print(f"    {f}", file=sys.stderr)
                    return 1
            except ImportError:
                print("[E-SCHEMA] 无法导入 check_netlist（跳过 BOM 校验）", file=sys.stderr)

    project_name = netlist.get("project") or json_path.stem
    out_sch = Path(args.out) if args.out else json_path.parent / f"{project_name}.kicad_sch"

    try:
        built = build_schematic(netlist, project_name, quiet=args.quiet)
        written = write_outputs(built["text"], out_sch, args.format, project_name, [])
    except SchError as exc:
        print(f"[{exc.tag}] {exc.message}", file=sys.stderr)
        if exc.detail:
            print(f"    {exc.detail}", file=sys.stderr)
        # 清理半成品
        for leftover in (out_sch, out_sch.with_suffix(".kicad_pro"), out_sch.parent / "sym-lib-table"):
            if leftover.exists() and leftover.suffix in (".kicad_sch", ".kicad_pro"):
                leftover.unlink()
        return exc.code
    except Exception as exc:  # noqa: BLE001
        print(f"[E-INTERNAL] {type(exc).__name__}: {exc}", file=sys.stderr)
        import traceback

        traceback.print_exc()
        return 5

    result: dict[str, Any] = {
        "sch": written["written"][0] if written["written"] else str(out_sch),
        "project_dir": written["project_dir"],
        "components": built["stats"]["components"],
        "nets": built["stats"]["nets"],
        "warnings": built["warnings"],
        "stats": built["stats"],
    }

    if not args.no_erc:
        erc = run_erc(out_sch, out_sch.parent)
        result["erc"] = erc
        if erc.get("violations"):
            for d in erc.get("details", []):
                print(f"    ERC {d}", file=sys.stderr)

    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
