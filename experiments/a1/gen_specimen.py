"""A1 端到端验证：生成最小原理图 -> kicad-cli ERC/导出"""
import kicad_sch_api as ksa
from kicad_sch_api.library.cache import get_symbol_cache

cache = get_symbol_cache()
cache.discover_libraries([r"D:/KiCad/share/kicad/symbols"])

sch = ksa.create_schematic("A1Specimen")
r1 = sch.components.add("Device:R", "R1", "10k", position=(100, 100),
                         footprint="Resistor_SMD:R_0603_1608Metric")
c1 = sch.components.add("Device:C", "C1", "100nF", position=(100, 130),
                         footprint="Capacitor_SMD:C_0603_1608Metric")
print("元件已放置:", [c.reference for c in sch.components])

# 连线 R1.1 <-> C1.1
try:
    w = sch.add_wire_between_pins("R1", "1", "C1", "1")
    print("wire R1.1<->C1.1:", "OK" if w else "None")
except Exception as e:
    print("wire ERROR:", type(e).__name__, e)

try:
    sch.add_label("VCC", position=(100, 90))
    sch.add_label("GND", position=(100, 140))
    print("标签已添加")
except Exception as e:
    print("label ERROR:", type(e).__name__, e)

out = r"C:/Users/15224/Desktop/人工智能基础/AIagent作业/experiments/a1/specimen.kicad_sch"
sch.save(out)
print("已保存:", out)
