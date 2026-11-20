import subprocess, os, re
K8 = r"D:/KiCad8/bin/kicad-cli.exe"
def test(name, lines, idx):
    p=f"y{idx}.kicad_sch"; out=f"y{idx}.json"
    open(p,'w',encoding='utf-8').write('\n'.join(lines))
    if os.path.exists(out): os.remove(out)
    subprocess.run([K8,"sch","erc","--format","json","--output",out,p],
                   capture_output=True,text=True,timeout=120)
    ok=os.path.exists(out); print(f"  {name:52s} {'✅成功' if ok else '❌失败'}"); return ok

def span(lines, header):
    for i,l in enumerate(lines):
        if l.strip()==header:
            d=0;j=i
            while j<len(lines):
                d+=lines[j].count('(')-lines[j].count(')'); j+=1
                if d<=0: break
            return i,j
    return None,None

def drop_block(lines, header):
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

MINE=open("m3.kicad_sch",encoding='utf-8').read().split('\n')
LIB =open("specimen_k8lib.kicad_sch",encoding='utf-8').read().split('\n')
mls,mle = span(MINE,"(lib_symbols")
ms,me   = span(MINE,"(symbol")
lls,lle = span(LIB,"(lib_symbols")
ls,le   = span(LIB,"(symbol")

LIB_TAIL = LIB[le:]
print("库尾部的顶层段:")
i=0
while i < len(LIB_TAIL):
    l=LIB_TAIL[i]
    if l.startswith('\t(') and l.count('(')==1:
        s,e = span(LIB_TAIL, l.strip())
        print(f"   {l.strip()[:36]:40s} 行[{s}:{e}]")
        i = e
    else:
        i+=1

MINE_MID = MINE[mls:mle] + MINE[ms:me]
base = MINE[:mls] + MINE_MID + LIB_TAIL

print("\n[逐项从库尾部剥离]:")
cur = list(base)
for hdr in ["(sheet_instances", "(embedded_fonts", "(label"]:
    cur = drop_block(cur, hdr)
    test(f"剥离 {hdr}", cur, len(hdr))
