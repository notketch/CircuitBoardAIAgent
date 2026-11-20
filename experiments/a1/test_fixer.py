import subprocess, os, json, sys
sys.path.insert(0,'.')
from FIXER import convert_file
K8=r"D:/KiCad8/bin/kicad-cli.exe"; K10=r"D:/KiCad/bin/kicad-cli.exe"
def run(k,sch,out):
    if os.path.exists(out): os.remove(out)
    subprocess.run([k,"sch","erc","--format","json","--output",out,sch],capture_output=True,timeout=120)
    return os.path.exists(out)
for src in ["specimen_k8lib.kicad_sch","specimen.kicad_sch"]:
    dst = src.replace('.kicad_sch','_K8FIX.kicad_sch')
    convert_file(src,dst)
    a="✅" if run(K8,dst,dst+".k8.json") else "❌"
    b="✅" if run(K10,dst,dst+".k10.json") else "❌"
    print(f"{src} → KiCad8:{a}  KiCad10:{b}")
    if a=="✅":
        d=json.load(open(dst+".k8.json",encoding='utf-8'))
        n=sum(len(s['violations']) for s in d['sheets'])
        print(f"   KiCad8 ERC 成功，告警 {n} 条")
