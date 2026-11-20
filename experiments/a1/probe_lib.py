"""A1 验证：用 kicad-sch-api + 本机 KiCad 10 符号库生成最小原理图"""
import kicad_sch_api as ksa
from kicad_sch_api.core.config import config

# 指向本机 KiCad 10 符号库
KICAD_SYM = r"D:/KiCad/share/kicad/symbols"
print("[1] 配置 KiCad 路径...")
try:
    config.set_kicad_path(r"D:/KiCad")
    print("    config.set_kicad_path OK")
except Exception as e:
    print("    set_kicad_path 不可用:", type(e).__name__, e)

print("[2] 查符号是否存在...")
for libid in ["Device:R", "Device:C", "Device:Crystal", "MCU_Microchip_ATmega:ATmega328P"]:
    try:
        info = ksa.get_symbol_info(libid)
        print(f"    {libid}: {'OK' if info else 'None'}  pins={len(info.pins) if info and getattr(info,'pins',None) else '?'}")
    except Exception as e:
        print(f"    {libid}: ERROR {type(e).__name__}: {e}")
