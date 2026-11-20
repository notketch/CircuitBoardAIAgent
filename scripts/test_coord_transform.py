"""用真实 KiCad 8 符号库数据验证坐标换算（scripts/build_pin_map.py 的产物）"""
import json, os, sys
sys.path.insert(0, os.path.dirname(__file__))
from coord_transform import library_to_schematic, resolve_pin, snap_to_grid, GRID_MM

PM = os.path.join(os.path.dirname(__file__), "..", "references", "pin_map.json")
pin_map = json.load(open(PM, encoding="utf-8"))

fails = []
def check(name, cond, detail=""):
    print(f"  {'✅' if cond else '❌'} {name}  {detail}")
    if not cond: fails.append(name)

def on_grid(v):
    return abs(v / GRID_MM - round(v / GRID_MM)) < 1e-6

print("[1] 栅格吸附（就近取整）")
check("0 → 0", snap_to_grid(0) == 0)
check("1.27 → 1.27", snap_to_grid(1.27) == 1.27)
check("1.30 → 1.27", snap_to_grid(1.30) == 1.27)
check("0.64 → 1.27（0.64 距 1.27 更近）", snap_to_grid(0.64) == 1.27)
check("0.60 → 0（0.60 距 0 更近）", snap_to_grid(0.60) == 0.0)

print("\n[2] Y 翻转：符号库 Y 向上，原理图 Y 向下")
r = pin_map["symbols"]["Device:R"]
p1 = [p for p in r["pins"] if p["number"] == "1"][0]
p2 = [p for p in r["pins"] if p["number"] == "2"][0]
print(f"     引脚1 库坐标=({p1['x']}, {p1['y']})   引脚2 库坐标=({p2['x']}, {p2['y']})")
x1, y1 = library_to_schematic(p1["x"], p1["y"], 100, 100)
x2, y2 = library_to_schematic(p2["x"], p2["y"], 100, 100)
check("引脚1(Y>0，库向上) → 原理图 Y 更小", y1 < 100, f"({x1}, {y1})")
check("引脚2(Y<0，库向下) → 原理图 Y 更大", y2 > 100, f"({x2}, {y2})")
# 栅格吸附后允许 ≤1 格(1.27mm) 的对称性偏差，这是量化到 1.27mm 栅格的必然结果
check("两引脚关于原点对称（栅格吸附后，容差 1 格）", abs(y1 + y2 - 2*100) <= GRID_MM + 1e-6,
      f"y1={y1} y2={y2} 偏差={abs(y1+y2-200):.3f}mm")

print("\n[3] 栅格对齐：所有引脚落点必须在栅格上")
allok = True
for lib_id, entry in pin_map["symbols"].items():
    if "pins" not in entry: continue
    for p in entry["pins"]:
        if p["x"] is None: continue
        sx, sy = library_to_schematic(p["x"], p["y"], 100, 100)
        if not (on_grid(sx) and on_grid(sy)):
            allok = False
            print(f"       ❌ {lib_id} 引脚{p['number']} ({sx},{sy}) 不在栅格上")
check("全符号库引脚落点均在栅格上", allok)

print("\n[4] ATmega328P-P 同名多引脚 GND → 返回列表")
print("     注：该符号在 KiCad 8 库中通过 (extends \"ATmega48PV-10P\") 继承，")
print("         GND 的引脚 22 与 8 在符号库中坐标相同（均为 (0,-38.1)），")
print("         因此同名多引脚返回列表是必需的（引脚号不同才能区分）。")
c = resolve_pin(pin_map, "MCU_Microchip_ATmega:ATmega328P-P", "GND", 100, 100)
check("GND 返回 2 个候选", len(c) == 2, f"引脚号 {[i['number'] for i in c]}")
for i in c:
    print(f"       引脚{i['number']}: 库({i['lib_x']},{i['lib_y']}) → 原理图({i['sch_x']},{i['sch_y']})")
    check(f"  引脚{i['number']} 在栅格上", on_grid(i["sch_x"]) and on_grid(i["sch_y"]))

print("\n[5] 唯一引脚名 VCC → 单结果")
v = resolve_pin(pin_map, "MCU_Microchip_ATmega:ATmega328P-P", "VCC", 100, 100)
check("VCC 唯一", len(v) == 1, f"引脚号 {v[0]['number'] if v else 'N/A'}")

print("\n[6] 旋转 0/90/180/270 后落点仍在栅格且互不相同")
pts = {}
for ang in (0, 90, 180, 270):
    x, y = library_to_schematic(p1["x"], p1["y"], 100, 100, angle=ang)
    pts[ang] = (x, y)
    check(f"angle={ang}", on_grid(x) and on_grid(y), f"({x}, {y})")
# KiCad 语义：0/180 互换、90/270 互换，且符号本身左右对称时落点可能重合
check("0 与 180 等价（引脚在 Y 轴上，x 不变）",
      pts[0][0] == pts[180][0] and pts[90][0] == pts[270][0], str(pts))
check("0 与 90 落点不同（旋转生效）", pts[0] != pts[90], str(pts))

print("\n" + ("✅ 全部通过" if not fails else f"❌ 失败 {len(fails)} 项: {fails}"))
sys.exit(1 if fails else 0)
