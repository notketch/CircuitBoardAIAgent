"""最终修复器：正则删除所有层级的 embedded_fonts 行 + 版本号转换"""
import subprocess, os, re, json
K8 = r"D:/KiCad8/bin/kicad-cli.exe"
K10= r"D:/KiCad/bin/kicad-cli.exe"
def run(kicad, sch, out):
    if os.path.exists(out): os.remove(out)
    subprocess.run([kicad,"sch","erc","--format","json","--output",out,sch],capture_output=True,timeout=120)
    return os.path.exists(out)

def fix_v9_to_v8(text: str) -> str:
    # 1) 版本号
    text = re.sub(r'\(version \d+\)', '(version 20231120)', text, count=1)
    text = re.sub(r'\(generator_version "[^"]*"\)', '(generator_version "8.0")', text, count=1)
    # 2) 删除所有层级的 embedded_fonts 节点（KiCad 9+ 特有）
    out=[]; i=0; lines=text.split('\n')
    while i < len(lines):
        if lines[i].strip()=="(embedded_fonts":
            d=0
            while i<len(lines):
                d+=lines[i].count('(')-lines[i].count(')'); i+=1
                if d<=0: break
            continue
        out.append(lines[i]); i+=1
    return '\n'.join(out)

for src in ["specimen_k8lib.kicad_sch", "specimen.kicad_sch"]:
    base = open(src, encoding='utf-8').read()
    fixed = fix_v9_to_v8(base)
    name = src.replace('.kicad_sch','_K8')
    open(name+'.kicad_sch','w',encoding='utf-8').write(fixed)
    a = "✅" if run(K8, name+'.kicad_sch', name+'_k8.json') else "❌"
    b = "✅" if run(K10, name+'.kicad_sch', name+'_k10.json') else "❌"
    print(f"{src}")
    print(f"   修复后 → KiCad8: {a}    KiCad10: {b}")
    if a=="✅":
        d=json.load(open(name+'_k8.json',encoding='utf-8'))
        n=sum(len(s['violations']) for s in d['sheets'])
        print(f"   KiCad8 ERC 报告可读，告警 {n} 条:")
        for sh in d['sheets']:
            for v in sh['violations']:
                print(f"      {v['severity']} | {v['description']}")
    print()
