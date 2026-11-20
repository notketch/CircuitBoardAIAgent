"""双因素验证矩阵：version × embedded_fonts"""
import subprocess, os, re
K8 = r"D:/KiCad8/bin/kicad-cli.exe"
K10= r"D:/KiCad/bin/kicad-cli.exe"
def run(kicad, sch, out):
    if os.path.exists(out): os.remove(out)
    subprocess.run([kicad,"sch","erc","--format","json","--output",out,sch],
                   capture_output=True, timeout=120)
    return os.path.exists(out)

def drop(lines, header):
    out=[];i=0
    while i<len(lines):
        if lines[i].strip()==header:
            d=0
            while i<len(lines):
                d+=lines[i].count('(')-lines[i].count(')'); i+=1
                if d<=0: break
            continue
        out.append(lines[i]); i+=1
    return out

BASE = open("specimen_k8lib.kicad_sch", encoding='utf-8').read()  # version 20250114, 含 embedded_fonts
v8 = re.sub(r'\(version 20250114\)', '(version 20231120)', BASE)
noef = '\n'.join(drop(v8.split('\n'), "(embedded_fonts"))

print(f"{'变体':<34} {'KiCad8':<10} {'KiCad10':<10}")
for label, txt in [
    ("原始(v9格式 20250114)", BASE),
    ("仅改version→20231120", v8),
    ("仅去embedded_fonts", '\n'.join(drop(BASE.split('\n'), "(embedded_fonts"))),
    ("version+去embedded_fonts", noef),
]:
    idx = label.replace(' ','_').replace('(','').replace(')','').replace('→','')
    open(f"dm_{idx}.kicad_sch","w",encoding='utf-8').write(txt)
    a = "✅加载" if run(K8, f"dm_{idx}.kicad_sch", f"dm_{idx}.json") else "❌失败"
    b = "✅加载" if run(K10, f"dm_{idx}.kicad_sch", f"dm_{idx}_10.json") else "❌失败"
    print(f"{label:<34} {a:<10} {b:<10}")

print("\n=== 最终版 KiCad8 ERC 告警 ===")
if os.path.exists("dm_version_去embedded_fonts.json"):
    import json
    d=json.load(open("dm_version_去embedded_fonts.json",encoding='utf-8'))
    for sh in d['sheets']:
        for v in sh['violations']:
            print(f"   {v['severity']} | {v['description']}")
