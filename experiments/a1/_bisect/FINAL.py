"""最终验证：完整修复方案 (改version + 去embedded_fonts)"""
import subprocess, os, re, json
K8 = r"D:/KiCad8/bin/kicad-cli.exe"
K10= r"D:/KiCad/bin/kicad-cli.exe"
def run(kicad, sch, out):
    if os.path.exists(out): os.remove(out)
    subprocess.run([kicad,"sch","erc","--format","json","--output",out,sch],capture_output=True,timeout=120)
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

for src in ["specimen_k8lib.kicad_sch", "specimen.kicad_sch"]:
    base = open(src, encoding='utf-8').read()
    fixed = re.sub(r'\(version 20250114\)','(version 20231120)', base)
    fixed = re.sub(r'\(generator_version "9\.0"\)','(generator_version "8.0")', fixed)
    fixed = '\n'.join(drop(fixed.split('\n'), "(embedded_fonts"))
    name = src.replace('.kicad_sch','_FIXED')
    open(name+'.kicad_sch','w',encoding='utf-8').write(fixed)
    a = "✅" if run(K8, name+'.kicad_sch', name+'_k8.json') else "❌"
    b = "✅" if run(K10, name+'.kicad_sch', name+'_k10.json') else "❌"
    print(f"{src}")
    print(f"   修复后 → KiCad8: {a}   KiCad10: {b}")
    if a=="✅":
        d=json.load(open(name+'_k8.json',encoding='utf-8'))
        n=sum(len(s['violations']) for s in d['sheets'])
        print(f"   KiCad8 ERC 读取成功，告警 {n} 条")
        for sh in d['sheets']:
            for v in sh['violations']:
                print(f"      {v['severity']} | {v['description']}")
