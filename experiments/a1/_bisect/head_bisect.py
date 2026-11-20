import subprocess, os, re
K8 = r"D:/KiCad8/bin/kicad-cli.exe"
def test(name, text, idx):
    p=f"h{idx}.kicad_sch"; out=f"h{idx}.json"
    open(p,'w',encoding='utf-8').write(text)
    if os.path.exists(out): os.remove(out)
    subprocess.run([K8,"sch","erc","--format","json","--output",out,p],
                   capture_output=True,text=True,timeout=120)
    ok=os.path.exists(out); print(f"  {name:50s} {'✅成功' if ok else '❌失败'}"); return ok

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
lls,lle = span(LIB,"(lib_symbols")
ls,le   = span(LIB,"(symbol")
ms,me   = span(MINE,"(symbol")

# 结构: [头][lib_symbols][symbol][尾]
# 手写 lib_symbols + 手写 symbol 都可用 => 拆出这两块
def build(head):
    return '\n'.join(head + MINE[mls:mle] + MINE[me-1:] if False else
                     head + MINE[mls:mle] + [x for x in MINE[ms:me]] + LIB[le:])

mine_hdr = MINE[:mls]
lib_hdr  = LIB[:lls]

print("[1] 库头 + 手写libsym + 手写symbol + 库尾:")
test("lib_head", build(lib_hdr), 1)

print("\n[2] 手写头 + 手写libsym + 手写symbol + 库尾:")
test("mine_head", build(mine_hdr), 2)

print("\n[3] 库头逐行替换为手写对应行:")
for i in range(min(len(lib_hdr), len(mine_hdr))):
    if lib_hdr[i] != mine_hdr[i]:
        mod = list(lib_hdr); mod[i] = mine_hdr[i]
        test(f"L{i}: {lib_hdr[i].strip()[:24]} -> {mine_hdr[i].strip()[:24]}", build(mod), i+3)
