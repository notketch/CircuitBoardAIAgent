"""
A1 · 端到端管线测试（KiCad 8 真实可执行文件验证）

验证三件事：
  1. kicad-sch-api 生成的 v9 格式原理图，经 kicad8_compat 转换后能被 KiCad 8 加载
  2. 用 coord_transform 算出的引脚坐标画的线，KiCad 8 的 ERC 不报「引脚未连接」
  3. 转换后的文件在 KiCad 10 上同样能加载（向前兼容）

运行： .venv/Scripts/python.exe scripts/test_kicad8_pipeline.py
"""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

from kicad8_compat import to_kicad8                     # noqa: E402
from coord_transform import resolve_pin, placed_origin  # noqa: E402

K8 = r"D:/KiCad8/bin/kicad-cli.exe"
K10 = r"D:/KiCad/bin/kicad-cli.exe"
SYMDIR = r"D:/KiCad8/share/kicad/symbols"
WORK = os.path.join(ROOT, "experiments", "a1")
PM = os.path.join(ROOT, "references", "pin_map.json")

fails = []


def check(name, cond, detail=""):
    print(f"  {'✅' if cond else '❌'} {name}  {detail}")
    if not cond:
        fails.append(name)


def erc(kicad, sch, out):
    if os.path.exists(out):
        os.remove(out)
    subprocess.run([kicad, "sch", "erc", "--format", "json", "--output", out, sch],
                   capture_output=True, timeout=180)
    if not os.path.exists(out):
        return None
    d = json.load(open(out, encoding="utf-8"))
    return [(v["severity"], v["description"]) for s in d["sheets"] for v in s["violations"]]


def main():
    import kicad_sch_api as ksa
    from kicad_sch_api.library.cache import get_symbol_cache

    cache = get_symbol_cache()
    cache.discover_libraries([SYMDIR])

    pm = json.load(open(PM, encoding="utf-8"))

    print("[1] 用 KiCad 8 符号库生成原理图（库输出 v9 格式）")
    sch = ksa.create_schematic("PipelineTest")
    sch.components.add("Device:R", "R1", "10k", position=(100, 100),
                        footprint="Resistor_SMD:R_0603_1608Metric")
    sch.components.add("Device:C", "C1", "100nF", position=(100, 120),
                        footprint="Capacitor_SMD:C_0603_1608Metric")
    raw = os.path.join(WORK, "pipeline_raw.kicad_sch")
    sch.save(raw)
    head = open(raw, encoding="utf-8").readline() + open(raw, encoding="utf-8").readlines()[1]
    check("库输出的是 v9 格式(20250114)", "20250114" in head, head.strip()[:40])

    print("\n[2] 未转换时 KiCad 8 加载（预期失败，验证问题真实存在）")
    r = erc(K8, raw, os.path.join(WORK, "pipeline_raw.json"))
    check("原始文件 KiCad8 无法加载", r is None, "← 这就是必须转换的原因")

    print("\n[3] 转换后 KiCad 8 加载")
    fixed = to_kicad8(open(raw, encoding="utf-8").read())
    out8 = os.path.join(WORK, "pipeline_k8.kicad_sch")
    open(out8, "w", encoding="utf-8", newline="").write(fixed)
    r8 = erc(K8, out8, os.path.join(WORK, "pipeline_k8.json"))
    check("转换后 KiCad8 加载成功", r8 is not None)
    check("已无 embedded_fonts 节点", "embedded_fonts" not in fixed)
    check("版本号已转为 20231120", "(version 20231120)" in fixed)

    print("\n[4] 向前兼容：KiCad 10 也能加载转换后的文件")
    r10 = erc(K10, out8, os.path.join(WORK, "pipeline_k10.json"))
    check("转换后 KiCad10 加载成功", r10 is not None)

    print("\n[5] 用 coord_transform 算坐标画线，验证 KiCad8 认可连通")
    r1 = resolve_pin(pm, "Device:R", "~", 100, 100)
    c1 = resolve_pin(pm, "Device:C", "~", 100, 120)
    r1p1 = [p for p in r1 if p["number"] == "1"][0]
    r1p2 = [p for p in r1 if p["number"] == "2"][0]
    c1p1 = [p for p in c1 if p["number"] == "1"][0]
    c1p2 = [p for p in c1 if p["number"] == "2"][0]

    print(f"       R1.1=({r1p1['sch_x']},{r1p1['sch_y']}) R1.2=({r1p2['sch_x']},{r1p2['sch_y']})")
    print(f"       C1.1=({c1p1['sch_x']},{c1p1['sch_y']}) C1.2=({c1p2['sch_x']},{c1p2['sch_y']})")

    def wire(a, b, u):
        return (f'\t(wire\n\t\t(pts\n\t\t\t(xy {a[0]} {a[1]}) (xy {b[0]} {b[1]})\n\t\t)\n'
                f'\t\t(stroke\n\t\t\t(width 0)\n\t\t\t(type default)\n\t\t)\n\t\t(uuid "{u}")\n\t)\n')

    W = wire((r1p1["sch_x"], r1p1["sch_y"]), (c1p1["sch_x"], c1p1["sch_y"]),
             "11111111-1111-1111-1111-111111111111")
    W += wire((r1p2["sch_x"], r1p2["sch_y"]), (c1p2["sch_x"], c1p2["sch_y"]),
              "22222222-2222-2222-2222-222222222222")
    base = open(raw, encoding="utf-8").read().rstrip()
    idx = base.rfind("\n")
    wired = base[:idx] + "\n" + W + ")\n"
    out_w = os.path.join(WORK, "pipeline_wired_k8.kicad_sch")
    open(out_w, "w", encoding="utf-8", newline="").write(to_kicad8(wired))
    rw = erc(K8, out_w, os.path.join(WORK, "pipeline_wired.json"))
    check("连线后 KiCad8 加载成功", rw is not None)
    if rw is not None:
        unconn = [x for x in rw if x[1] == "引脚未连接"]
        check("ERC 无「引脚未连接」告警", len(unconn) == 0,
              f"告警 {len(rw)} 条，其中未连接 {len(unconn)} 条")
        for x in rw:
            print(f"         {x[0]} | {x[1]}")

    print("\n[6] 栅格吸附与库实际写入值一致")
    for req, expect in [(100, 100.33), (120, 119.38), (150, 149.86), (125.4, 125.73)]:
        got = placed_origin(req, req)[0]
        check(f"原点 {req} → {expect}", abs(got - expect) < 1e-6, f"得到 {got}")

    print("\n" + ("✅ 全部通过" if not fails else f"❌ 失败 {len(fails)} 项: {fails}"))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
