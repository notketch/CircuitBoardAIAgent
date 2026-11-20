import kicad_sch_api as ksa
from kicad_sch_api.library.cache import get_symbol_cache
cache=get_symbol_cache(); cache.discover_libraries([r"D:/KiCad8/share/kicad/symbols"])
info=ksa.get_symbol_info("Device:R")
pins=info.pins
print("pin 对象类型:", type(pins[0]))
print("全部属性:", [a for a in dir(pins[0]) if not a.startswith('_')])
for p in pins:
    print("  ---")
    for a in ['name','number','x','y','position','at','orientation','type','length','unit']:
        if hasattr(p,a):
            print(f"    {a} = {getattr(p,a)!r}")
