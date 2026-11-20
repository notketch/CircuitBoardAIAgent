"""
A1 · 端到端验证：用 coord_transform 算出的坐标实际画线，
     看 KiCad 8 是否认为线真的接到了引脚上（ERC 不报未连接）。
"""
import sys, os, json, subprocess
sys.path.insert(0, r"C:/Users/15224/Desktop/人工智能基础/AIagent作业/scripts")
from coord_transform import library_to_schematic, resolve_pin

import kicad_sch_api as ksa
from kicad_sch_api.library.cache import get_symbol_cache

PM = r"C:/Users/15224/Desktop/人工智能基础/AIagent作业/references/pin_map.json"
pin_map = json.load(open(PM, encoding="utf-8"))
K8 = r"D:/KiCad8/bin/kicad-cli.exe"

cache = get_symbol_cache(); cache.discover_libraries([r"D:/KiCad8/share/kicad/symbols"])

sch = ksa.create_schematic("E2E")
sch.components.add("Device:R", "R1", "10k", position=(100, 100),
                    footprint="Resistor_SMD:R_0603_1608Metric")
sch.components.add("Device:C", "C1", "100nF", position=(100, 120),
                    footprint="Capacitor_SMD:C_0603_1608Metric")

# 用本项目坐标换算求出 R1 引脚1 与 C1 引脚1 的原理图绝对坐标
r1 = resolve_pin(pin_map, "Device:R", "~", 100, 100)
c1 = resolve_pin(pin_map, "Device:C", "~", 120, 120)
r1_p1 = [p for p in r1 if p["number"] == "1"][0]
c1_p1 = [p for p in c1 if p["number"] == "1"][0]
print(f"R1.1 → ({r1_p1['sch_x']}, {r1_p1['sch_y']})")
print(f"C1.1 → ({c1_p1['sch_x']}, {c1_p1['sch_y']})")

out = r"C:/Users/15224/Desktop/人工智能基础/AIagent作业/experiments/a1/e2e.kicad_sch"
sch.save(out)
print("已保存:", out)
