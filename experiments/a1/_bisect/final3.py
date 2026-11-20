"""修正版修复器：正则安全删除 embedded_fonts 节点"""
import subprocess, os, re, json
K8 = r"D:/KiCad8/bin/kicad-cli.exe"
K10= r"D:/KiCad/bin/kicad-cli.exe"

def run(kicad, sch, out):
    if os.path.exists(out): os.remove(out)
    subprocess.run([kicad,"sch","erc","--format","json","--output",out,sch],capture_output=True,timeout=120)
    return os.path.exists(out)

def drop_node(lines, header):
    """删除指定顶层节点（支持嵌套），单行节点也能正确删除"""
    out=[]; i=0
    while i < len(lines):
        if lines[i].strip() == header:
            depth = 0
            started = False
            while i < len(lines):
                depth += lines[i].count('(') - lines[i].count(')')
                started = True
                i += 1
                if started and depth <= 0:
                    break
            continue
        out.append(lines[i]); i += 1
    return out

def fix_v9_to_v8(text: str) -> str:
    text = re.sub(r'\(version \d+\)', '(version 20231120)', text, count=1)
    text = re.sub(r'\(generator_version "[^"]*"\)', '(generator_version "8.0")', text, count=1)
    lines = text.split('\n')
    # 删掉所有 embedded_fonts 节点（顶层 & 符号内）
    while True:
        new = drop_node(lines, "(embedded_fonts")
        if new == lines: break
        lines = new
    return '\n'.join(lines)

for src in ["specimen_k8lib.kicad_sch", "specimen.kicad_sch"]:
    base = open(src, encoding='utf-8').read()
    fixed = fix_v9_to_v8(base)
    name = src.replace('.kicad_sch','_K8')
    open(name+'.kicad_sch','w',encoding='utf-8').write(fixed)
    a = "✅" if run(K8, name+'.kicad_sch', name+'_k8.json') else "❌"
    b = "✅" if run(K10, name+'.kicad_sch', name+'_k10.json') else "❌"
    print(f"{src}")
    print(f"   → KiCad8: {a}    KiCad10: {b}")
    if a=="✅":
        d=json.load(open(name+'_k8.json',encoding='utf-8'))
        n=sum(len(s['violations']) for s in d['sheets'])
        print(f"   ERC 报告可读，告警 {n} 条:")
        for sh in d['sheets']:
            for v in sh['violations']:
                print(f"      {v['severity']} | {v['description']}")
    print()
