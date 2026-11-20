"""用 KiCad 8 自带符号库重新生成标本，验证是否因符号定义版本差异导致加载失败"""
import kicad_sch_api as ksa
from kicad_sch_api.library.cache import get_symbol_cache

cache = get_symbol_cache()
cache.discover_libraries([r"D:/KiCad8/share/kicad/symbols"])
print("[配置] 符号库 → D://KiCad8//share//kicad//symbols")

sch = ksa.create_schematic("A1K8")
r1 = sch.components.add("Device:R", "R1", "10k", position=(100, 100),
                         footprint="Resistor_SMD:R_0603_1608Metric")
c1 = sch.components.add("Device:C", "C1", "100nF", position=(100, 130),
                         footprint="Capacitor_SMD:C_0603_1608Metric")
print("[放置]", [c.reference for c in sch.components])

sch.add_wire_between_pins("R1", "1", "C1", "1")
sch.add_label("VCC", position=(100, 90))
sch.add_label("GND", position=(100, 140))

out = r"C://Users//15224//Desktop//人工智能基础//AIagent作业//experiments//a1//specimen_k8lib.kicad_sch"
sch.save(out)
print("[保存]", out)
