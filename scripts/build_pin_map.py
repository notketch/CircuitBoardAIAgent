"""
A1 · 从 KiCad 8 符号库反查引脚映射，产出 references/pin_map.json

用途（M2 决策 A 规则 2「引脚名是主键、引脚号由脚本从符号库反查」的落地）：
  BOM 里写的是「器件型号 + 引脚名」（如 ATmega328P 的 VCC），
  但 KiCad 原理图连线需要「引脚号」（如 7）。
  本脚本建立 器件型号 → 引脚名 → (引脚号, 库内坐标) 的映射。

关键事实（实测）：
  - KiCad 8 符号库路径：D://KiCad8//share//kicad//symbols
  - lib_id 必须与 KiCad 8 符号名严格一致（如 MCU_Microchip_ATmega:ATmega328P-P）
  - 同一符号可能有同名多引脚（如 ATmega328P-P 的 GND 有 2 个）→ 必须返回列表
"""
import json
import os
import sys
from collections import defaultdict

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "experiments", "a1"))
from kicad_sch_api.library.cache import get_symbol_cache

KICAD_SYMBOLS = os.environ.get("KICAD8_SYMBOL_DIR", r"D:/KiCad8/share/kicad/symbols")
OUT = os.path.join(os.path.dirname(__file__), "..", "references", "pin_map.json")

# 覆盖 Arduino 最小系统板 + 常见外设的关键符号
# M2 补充：FT232RL / CH340G / USB_B / ESP32-WROOM-32（网表样例集 C1-C6 的符号都要能反查）
TARGETS = [
    ("Device:R", "电阻"),
    ("Device:C", "电容"),
    ("Device:Crystal", "晶振"),
    ("Device:LED", "LED"),
    ("Device:D", "二极管"),
    ("Device:R_Small", "小电阻"),
    ("MCU_Microchip_ATmega:ATmega328P-P", "Arduino Uno 主控（DIP-28）"),
    ("Regulator_Linear:AMS1117-3.3", "3.3V 线性稳压"),
    ("Switch:SW_Push", "按钮"),
    ("Connector_Generic:Conn_01x02", "2Pin 连接器"),
    ("Connector_Generic:Conn_01x08", "排针"),
    ("Transistor_FET:2N7000", "MOSFET"),
    ("Interface_USB:FT232RL", "USB 转串口（Arduino Uno 方案）"),
    ("Interface_USB:CH340G", "USB 转串口（国产替代方案）"),
    ("Connector:USB_B", "USB-B 母座"),
    ("RF_Module:ESP32-WROOM-32", "ESP32 模组（自带晶振，用于 C3 样例）"),
]


def main():
    cache = get_symbol_cache()
    cache.discover_libraries([KICAD_SYMBOLS])

    result = {
        "_meta": {
            "description": "KiCad 8 符号库引脚反查表（引脚名 → 引脚号 + 库内坐标）",
            "kicad_symbol_dir": KICAD_SYMBOLS,
            "kicad_version": "8.0.9",
            "generator": "scripts/build_pin_map.py",
            "notes": [
                "pins 为列表：同一符号可能存在同名多引脚（同名多引脚返回列表，不做去重）",
                "库内坐标为符号库定义中的原始坐标（单位 mm，Y 轴向上）",
                "放置到原理图后的实际坐标需经 Y 翻转 + 栅格对齐换算，见 scripts/coord_transform.py",
            ],
        },
        "symbols": {},
    }

    for lib_id, desc in TARGETS:
        try:
            info = get_symbol_info(lib_id)
        except Exception as exc:  # noqa: BLE001
            result["symbols"][lib_id] = {"description": desc, "error": f"{type(exc).__name__}: {exc}"}
            print(f"[MISS] {lib_id}: {exc}")
            continue

        if info is None:
            result["symbols"][lib_id] = {"description": desc, "error": "symbol not found"}
            print(f"[MISS] {lib_id}: not found")
            continue

        pins = getattr(info, "pins", None) or []
        pin_list = []
        for p in pins:
            # 实测：SchematicPin 的属性为 position(Point) / rotation / length / pin_type
            pos = getattr(p, "position", None)
            px = getattr(pos, "x", None) if pos is not None else None
            py = getattr(pos, "y", None) if pos is not None else None
            rot = getattr(p, "rotation", None)
            ptype = getattr(p, "pin_type", None)
            pin_list.append({
                "number": str(getattr(p, "number", "")),
                "name": str(getattr(p, "name", "")),
                "x": px,
                "y": py,
                "rotation": rot,
                "length": getattr(p, "length", None),
                "pin_type": str(ptype) if ptype is not None else None,
            })

        by_name = defaultdict(list)
        for p in pin_list:
            by_name[p["name"]].append(p["number"])

        multi = {k: v for k, v in by_name.items() if len(v) > 1}

        result["symbols"][lib_id] = {
            "description": desc,
            "pin_count": len(pin_list),
            "pins": pin_list,
            "name_to_numbers": {k: v for k, v in sorted(by_name.items())},
            "multi_pin_names": multi,
        }
        print(f"[OK]   {lib_id:42s} 引脚 {len(pin_list):>3} 个"
              f"{'  ⚠同名多引脚: ' + ','.join(multi) if multi else ''}")

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    print(f"\n已写出: {os.path.abspath(OUT)}")
    print(f"覆盖符号数: {len(result['symbols'])}")


def get_symbol_info(lib_id):
    import kicad_sch_api as ksa
    return ksa.get_symbol_info(lib_id)


if __name__ == "__main__":
    main()
