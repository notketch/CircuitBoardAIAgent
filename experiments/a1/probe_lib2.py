import kicad_sch_api as ksa
from kicad_sch_api.library.cache import get_symbol_cache

KICAD_SYM = r"D:/KiCad/share/kicad/symbols"
cache = get_symbol_cache()
print("[1] discover_libraries...")
try:
    cache.discover_libraries([KICAD_SYM])
    print("    OK")
except Exception as e:
    print("    ERROR:", type(e).__name__, e)

print("[2] add_library_path...")
try:
    cache.add_library_path(KICAD_SYM + r"\Device.kicad_sym")
    cache.add_library_path(KICAD_SYM + r"\MCU_Microchip_ATmega.kicad_sym")
    print("    OK")
except Exception as e:
    print("    ERROR:", type(e).__name__, e)

print("[3] 查询符号...")
for libid in ["Device:R", "Device:C", "Device:Crystal", "MCU_Microchip_ATmega:ATmega328P"]:
    try:
        info = ksa.get_symbol_info(libid)
        if info:
            pins = getattr(info, "pins", None)
            print(f"    {libid}: OK  pin数={len(pins) if pins else '?'}")
        else:
            print(f"    {libid}: None")
    except Exception as e:
        print(f"    {libid}: ERROR {type(e).__name__}: {e}")
