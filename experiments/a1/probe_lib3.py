import kicad_sch_api as ksa
from kicad_sch_api.library.cache import get_symbol_cache
cache = get_symbol_cache()
cache.discover_libraries([r"D:/KiCad/share/kicad/symbols"])

print("=== ATmega328P 候选符号名探测 ===")
for libid in ["MCU_Microchip_ATmega:ATmega328P-P",
               "MCU_Microchip_ATmega:ATmega328P",
               "MCU_Microchip_ATmega:ATmega328P-A"]:
    info = ksa.get_symbol_info(libid)
    print(f"  {libid}: {'OK' if info else 'None'}")
    if info:
        pins = getattr(info, "pins", [])
        print(f"     引脚数={len(pins)}")
        for p in pins[:6]:
            print(f"       name={getattr(p,'name','?')} number={getattr(p,'number','?')}")
        # 查同名多引脚
        from collections import Counter
        c = Counter(getattr(p,'name','') for p in pins)
        multi = {k:v for k,v in c.items() if v>1}
        print(f"     同名多引脚: {multi}")
