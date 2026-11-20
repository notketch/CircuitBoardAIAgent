import kicad_sch_api as ksa
from kicad_sch_api.library.cache import get_symbol_cache
cache=get_symbol_cache(); cache.discover_libraries([r"D:/KiCad8/share/kicad/symbols"])
sch=ksa.create_schematic("Truth")
sch.components.add("Device:R","R1","10k",position=(100,100),footprint="Resistor_SMD:R_0603_1608Metric")
sch.components.add("Device:C","C1","100nF",position=(120,120),footprint="Capacitor_SMD:C_0603_1608Metric")
w=sch.add_wire_between_pins("R1","1","C1","1")
print("wire obj:", w)
out=r"C:/Users/15224/Desktop/人工智能基础/AIagent作业/experiments/a1/truth.kicad_sch"
sch.save(out)
print("saved")
