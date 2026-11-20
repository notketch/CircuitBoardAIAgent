import subprocess, os, re, itertools
K8 = r"D:/KiCad8/bin/kicad-cli.exe"
def test(name, text, idx):
    p=f"x{idx}.kicad_sch"; out=f"x{idx}.json"
    open(p,'w',encoding='utf-8').write(text)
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

MINE=open("m3.kicad_sch",encoding='utf-8').read().split('\n')
LIB =open("specimen_k8lib.kicad_sch",encoding='utf-8').read().split('\n')
mls,mle = span(MINE,"(lib_symbols")
ms,me   = span(MINE,"(symbol")
lls,lle = span(LIB,"(lib_symbols")
ls,le   = span(LIB,"(symbol")

def build(head, mid, tail):
    return '\n'.join(head + mid + tail)

MINE_MID = MINE[mls:mle] + MINE[ms:me]
LIB_TAIL = LIB[le:]

print("[A] 手写头+手写mid+手写尾(纯手写,已知可用):")
test("纯手写", '\n'.join(MINE), 1)

print("\n[B] 手写头+手写mid+库尾:")
test("mine_head_mine_mid_lib_tail", build(MINE[:mls], MINE_MID, LIB_TAIL), 2)

print("\n[C] 手写头+手写mid+库尾去掉sheet_instances:")
t = [l for l in LIB_TAIL if l.strip() != "(sheet_instances"]
# 需完整删除该段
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
t = drop_block(LIB_TAIL, "(sheet_instances")
test("  再去embedded_fonts", drop_block(t, "(embedded_fonts"), 3)

print("\n[D] 库头+库mid(完整库文件)逐步去尾部段:")
for hdr in ["(sheet_instances", "(embedded_fonts"]:
    ll = span(LIB, hdr)
    if ll[0] is None: continue
    mod = LIB[:ll[0]] + LIB[ll[1]:]
    test(f"库文件 去{hdr}", '\n'.join(mod), 10+len(hdr))
