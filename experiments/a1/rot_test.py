import kicad_sch_api as ksa
from kicad_sch_api.library.cache import get_symbol_cache
cache=get_symbol_cache(); cache.discover_libraries([r"D:/KiCad8/share/kicad/symbols"])
sch=ksa.create_schematic("RotTest")
c=sch.components.add("Device:R","R1","10k",position=(100,100),rotation=90)
out=r"C:/Users/15224/Desktop/人工智能基础/AIagent作业/experiments/a1/rot90.kicad_sch"
sch.save(out)
print("saved")
