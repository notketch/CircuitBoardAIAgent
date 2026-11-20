import subprocess, os, re
K8 = r"D:/KiCad8/bin/kicad-cli.exe"
K10 = r"D:/KiCad/bin/kicad-cli.exe"

def run(kicad, sch, out):
    if os.path.exists(out): os.remove(out)
    subprocess.run([kicad,"sch","erc","--format","json","--output",out,sch],
                   capture_output=True,text=True,timeout=120)
    return os.path.exists(out)

SRC = "specimen_k8lib.kicad_sch"   # 库生成，version 20250114
txt = open(SRC, encoding='utf-8').read()

print("[验证1] 仅改 version → 20231120（保留 generator_version 9.0）:")
v1 = re.sub(r'\(version 20250114\)', '(version 20231120)', txt)
open("fin_v1.kicad_sch","w",encoding='utf-8').write(v1)
print("   KiCad8:", "✅加载成功" if run(K8,"fin_v1.kicad_sch","fin_v1.json") else "❌失败")
print("   KiCad10:", "✅加载成功" if run(K10,"fin_v1.kicad_sch","fin_v1b.json") else "❌失败")

print("\n[验证2] version → 20231120 + generator_version → 8.0:")
v2 = re.sub(r'\(generator_version "9\.0"\)', '(generator_version "8.0")', v1)
open("fin_v2.kicad_sch","w",encoding='utf-8').write(v2)
print("   KiCad8:", "✅加载成功" if run(K8,"fin_v2.kicad_sch","fin_v2.json") else "❌失败")
print("   KiCad10:", "✅加载成功" if run(K10,"fin_v2.kicad_sch","fin_v2b.json") else "❌失败")

print("\n[验证3] 原始 20250114 在 KiCad10:")
print("   KiCad10:", "✅加载成功" if run(K10,SRC,"fin_v3.json") else "❌失败")
print("   KiCad8:", "✅加载成功" if run(K8,SRC,"fin_v3b.json") else "❌失败")

print("\n[验证4] v2 的 ERC 告警内容（KiCad8 读出）:")
if os.path.exists("fin_v2.json"):
    import json
    d=json.load(open("fin_v2.json",encoding='utf-8'))
    for sh in d['sheets']:
        for v in sh['violations']:
            print(f"   {v['severity']} | {v['description']} | {[i['description'] for i in v.get('items',[])]}")
