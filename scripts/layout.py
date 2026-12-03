"""layout.py — 原理图布局与落点计算（A2 步骤 2）

布局规则（**已实测** f3 参考产物 23/23 命中）
------------------------------------------------
1. 元件严格按网表 JSON `components[]` 的**数组顺序**填入 5 列网格
2. 网格原点 (50, 50)，列间距 45 mm，行间距 45 mm
3. 全部落点吸附到 1.27 mm 栅格
4. 旋转角恒为 0

为什么要「数组顺序」而不是按 ref 排序或按 net 分组
------------------------------------------------
网表 JSON 的 components 数组本身就是人工/M2 生成的**功能分区顺序**
（MCU → USB 桥 → 稳压 → 晶振 → 去耦电容 → 电阻 → LED → 接口 → 按键 → 磁珠）。
按数组顺序排布 = 「按电路功能分区排布」，人工审查原理图时可读性最好。
这也是 f3 参考产物实测采用的方式 —— 保持与已验证产物一致，避免引入新变量。

电源符号落点
------------
`电源符号原点 = 目标引脚绝对坐标 + (0, +6.35)`
（原理图坐标系 Y 向下，所以 +6.35 是「往下 6.35 mm」）

- `power:GND` 的图形在库坐标 Y −2.54..0（向下延伸）→ 放在引脚下方，符号的
  地线图案朝下，符合「地在上、符号在下」的视觉习惯
- `power:VCC` / `power:+3V3` 的图形在库坐标 Y 0..+2.54（向上延伸）→ 同样放在
  引脚下方 6.35 mm，符号图案会朝上指回引脚

**已知缺陷（f3 遗留，本次实现修正）**：f3 没按符号类型区分方向，
导致 6 处电源图形压住元件本体、几乎所有箭头压自己的连线。
本次实现把电源符号放在引脚**正下方 6.35 mm**，并让 wire 从引脚连到符号引脚，
两者坐标严格一致（power 符号的 pin 在库坐标 (0,0)，length=0，
所以符号原点 == 符号引脚绝对坐标）。
"""

from __future__ import annotations

from typing import Any

# 栅格（KiCad 默认）
GRID_MM = 1.27

# 布局参数（实测对齐 f3 参考产物）
GRID_ORIGIN_X = 50.0
GRID_ORIGIN_Y = 50.0
COLUMN_COUNT = 5
COLUMN_PITCH_MM = 45.0
ROW_PITCH_MM = 45.0

# 电源符号相对目标引脚的偏移（原理图坐标系，Y 向下 → 正值 = 下方）
POWER_OFFSET_MM = 6.35

# PWR_FLAG 相对电源符号的偏移（水平方向，原理图坐标系）
PWR_FLAG_OFFSET_MM = 6.35


def snap_to_grid(value: float, grid: float = GRID_MM) -> float:
    """吸附到栅格（四舍五入）。"""
    return round(round(value / grid) * grid, 6)


def plan_layout(components: list[dict]) -> dict[str, tuple[float, float]]:
    """按 components 数组顺序计算每个元件的放置原点。

    返回
    ----
    dict[str, tuple[float, float]]
        ref → (x, y) 原点坐标（已吸附到 1.27 mm 栅格）
    """
    layout: dict[str, tuple[float, float]] = {}
    for idx, comp in enumerate(components):
        col = idx % COLUMN_COUNT
        row = idx // COLUMN_COUNT
        x = GRID_ORIGIN_X + col * COLUMN_PITCH_MM
        y = GRID_ORIGIN_Y + row * ROW_PITCH_MM
        layout[comp["id"]] = (snap_to_grid(x), snap_to_grid(y))
    return layout


def power_symbol_position(pin_x: float, pin_y: float) -> tuple[float, float]:
    """电源符号原点在目标引脚正下方 6.35 mm。"""
    return (snap_to_grid(pin_x), snap_to_grid(pin_y + POWER_OFFSET_MM))


def pwr_flag_position(power_x: float, power_y: float) -> tuple[float, float]:
    """PWR_FLAG 在电源符号左侧 6.35 mm（水平）。"""
    return (snap_to_grid(power_x - PWR_FLAG_OFFSET_MM), snap_to_grid(power_y))


def validate_grid(layout: dict[str, tuple[float, float]], grid: float = GRID_MM) -> list[str]:
    """检查所有落点是否在栅格上，返回违规列表（空 = 通过）。"""
    bad: list[str] = []
    for ref, (x, y) in layout.items():
        for axis, value in (("x", x), ("y", y)):
            if abs(value / grid - round(value / grid)) > 1e-6:
                bad.append(f"{ref}.{axis}={value}")
    return bad


if __name__ == "__main__":
    import json
    import sys
    from pathlib import Path

    path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("examples/netlist_arduino_minimal.json")
    netlist = json.loads(path.read_text(encoding="utf-8"))
    layout = plan_layout(netlist["components"])
    for comp in netlist["components"]:
        x, y = layout[comp["id"]]
        print(f"  {comp['id']:>5}  ({x:7.2f}, {y:7.2f})  {comp['symbol']}")
    bad = validate_grid(layout)
    print(f"\n共 {len(layout)} 个元件；栅格违规 {len(bad)} 项 {'✅' if not bad else '❌ ' + str(bad)}")
