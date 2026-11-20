"""
A1 · 符号库坐标 → 原理图坐标 的换算（Y 翻转 + 栅格对齐）

背景（实测确认的两个陷阱）：
  1. **Y 轴翻转**：符号库(.kicad_sym) 内 Y 轴向上，原理图(.kicad_sch) 内 Y 轴向下。
     库中引脚坐标 (lx, ly) 放置到原理图原点 (px, py) 后：
         schematic_x = px + lx
         schematic_y = py - ly
     符号还可能带旋转角度(angle)与镜像(mirror)，此时需要先对库坐标做旋转/镜像，
     再做平移与翻转。
  2. **栅格对齐 + 基准点**：KiCad 默认栅格 1.27mm (50mil)。元件位置必须落在栅格上，
     否则 KiCad GUI 打开时会"吸附"到最近栅格点，导致连线端点错位、
     生成的连线看起来没接上。
     ⚠️ **关键**：换算的基准点必须是**吸附后的符号原点**，而不是调用方请求的原点。
     例：请求放在 (100, 100)，实际写入原理图的是 (100.33, 100.33)，
        此时引脚落点应按 (100.33, 100.33) 算；若按 (100, 100) 算，
        误差 0.33mm 会导致 KiCad 判定「引脚未连接」。
     因此本模块提供 `placed_origin()` 返回吸附后的原点，换算时用它作基准。

本模块提供可单测的纯函数，便于在 A2 中直接复用。
"""
from __future__ import annotations

import math

# KiCad 标准栅格 1.27mm = 50mil
GRID_MM = 1.27
# 1.27mm 在 0.1mil 单位下的整数倍，用于避免浮点误差
GRID_TOL = 1e-6


def placed_origin(origin_x: float, origin_y: float,
                  grid: float = GRID_MM, snap: bool = True) -> tuple[float, float]:
    """返回元件**实际写入原理图**的原点（已吸附到栅格，四舍五入）。

    换算引脚坐标时必须以此为基准，否则会引入 ≤1.27mm 的错位，
    在 KiCad 中表现为「引脚未连接」告警。
    """
    if not snap:
        return (origin_x, origin_y)
    return (snap_to_grid(origin_x, grid), snap_to_grid(origin_y, grid))


def snap_to_grid(value: float, grid: float = GRID_MM) -> float:
    """把坐标吸附到 KiCad 栅格点（**四舍五入**，与 kicad-sch-api 实测行为一致）。

    实测（kicad-sch-api 0.5.6 写入 .kicad_sch 的实际原点）：
        请求 (100, 100)     → 写入 (100.33, 100.33)
        请求 (120, 120)     → 写入 (119.38, 119.38)
        请求 (150, 150)     → 写入 (149.86, 149.86)
        请求 (125.4, 125.4) → 写入 (125.73, 125.73)
    即写入值 = round(请求值 / 1.27) * 1.27。
    ⚠️ 注意是「就近四舍五入」而非向上/向下取整：
       120/1.27 = 94.49 → 94 格 → 119.38（向下）
       150/1.27 = 118.11 → 118 格 → 149.86（向下）
       100/1.27 = 78.74 → 79 格 → 100.33（向上）
    """
    return round(round(round(value / grid, 9)) * grid, 6)


def rotate_point(x: float, y: float, angle_deg: float) -> tuple[float, float]:
    """绕原点旋转（逆时针，符号库 Y 轴向上）。"""
    a = math.radians(angle_deg)
    cos_a, sin_a = math.cos(a), math.sin(a)
    return (x * cos_a - y * sin_a, x * sin_a + y * cos_a)


def mirror_point(x: float, y: float, mirror: str | None) -> tuple[float, float]:
    """按 KiCad 镜像语义翻转坐标。mirror ∈ {None,'x','y'}。

    KiCad 约定：'x' 表示沿 X 轴镜像（左右翻转），'y' 表示沿 Y 轴镜像（上下翻转）。
    """
    if mirror == "x":
        return (-x, y)
    if mirror == "y":
        return (x, -y)
    return (x, y)


def library_to_schematic(
    lib_x: float,
    lib_y: float,
    origin_x: float,
    origin_y: float,
    angle: float = 0.0,
    mirror: str | None = None,
    grid: float = GRID_MM,
    snap: bool = True,
) -> tuple[float, float]:
    """把符号库内的引脚坐标换算为原理图中的绝对坐标。

    步骤：镜像 → 旋转 → Y 翻转 + 平移 → 栅格对齐
    参数
      lib_x, lib_y  : 符号库中引脚的原始坐标（mm，Y 轴向上）
      origin_x/y    : 元件在原理图中的放置原点（mm）
      angle         : 元件旋转角（度，0/90/180/270）
      mirror        : 镜像方式 None/'x'/'y'
      grid          : 栅格间距，默认 1.27mm
      snap          : 是否吸附到栅格
    返回
      (x, y) : 原理图绝对坐标（mm，Y 轴向下）
    """
    # 基准点：必须是吸附后的实际原点（见 placed_origin 说明）
    ox, oy = placed_origin(origin_x, origin_y, grid, snap)
    x, y = mirror_point(lib_x, lib_y, mirror)
    x, y = rotate_point(x, y, angle)
    # 旋转后按 KiCad 规则重新定向（90/270 度时旋转轴互换）
    if angle % 180 != 0:
        x, y = -y, x
    # Y 轴翻转（库向上 → 图向下）+ 平移
    sx = ox + x
    sy = oy - y
    if snap:
        sx = snap_to_grid(sx, grid)
        sy = snap_to_grid(sy, grid)
    return (round(sx, 6), round(sy, 6))


def resolve_pin(
    pin_map: dict,
    lib_id: str,
    pin_name: str,
    origin_x: float,
    origin_y: float,
    angle: float = 0.0,
    mirror: str | None = None,
) -> list[dict]:
    """按引脚名解析出全部候选引脚及其原理图绝对坐标。

    同名多引脚（如 ATmega328P-P 的 GND 有 2 个）时返回多个结果，
    由调用方决定取哪一个 —— 这正是 M2 决策 A 规则 2 要求返回列表的原因。
    """
    entry = pin_map.get("symbols", {}).get(lib_id)
    if entry is None:
        raise KeyError(f"lib_id 不在 pin_map 中: {lib_id}")
    candidates = []
    for pin in entry.get("pins", []):
        if pin["name"] != pin_name:
            continue
        x, y = library_to_schematic(
            pin["x"], pin["y"], origin_x, origin_y, angle, mirror
        )
        candidates.append({
            "number": pin["number"],
            "name": pin["name"],
            "lib_x": pin["x"],
            "lib_y": pin["y"],
            "sch_x": x,
            "sch_y": y,
        })
    return candidates
