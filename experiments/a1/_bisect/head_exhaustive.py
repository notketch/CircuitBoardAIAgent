import subprocess, os
K8 = r"D:/KiCad8/bin/kicad-cli.exe"
def test(name, lines, idx):
    p=f"e{idx}.kicad_sch"; out=f"e{idx}.json"
    open(p,'w',encoding='utf-8').write('\n'.join(lines))
    if os.path.exists(out): os.remove(out)
    subprocess.run([K8,"sch","erc","--format","json","--output",out,p],
                   capture_output=True,text=True,timeout=120)
    ok=os.path.exists(out); print(f"  {name:56s} {'✅成功' if ok else '❌失败'}"); return ok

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
MINE_HEAD=MINE[:mls]; MINE_LIBSYM=MINE[mls:mle]; MINE_SYM=MINE[ms:me]
LIB_HEAD=LIB[:span(LIB,"(lib_symbols")[0]]

print("库头部内容:")
for i,l in enumerate(LIB_HEAD): print(f"   [{i}] {l!r}")
print("\n手写头部内容:")
for i,l in enumerate(MINE_HEAD): print(f"   [{i}] {l!r}")

REST = MINE_LIBSYM + MINE_SYM + [')']
print("\n[穷举] 库头逐行删除（每删一行测一次）:")
for i in range(len(LIB_HEAD)):
    h = LIB_HEAD[:i] + LIB_HEAD[i+1:]
    test(f"库头去[{i}] {LIB_HEAD[i].strip()[:34]}", h + REST, i)

print("\n[穷举] 用手写头逐行替换库头:")
for i in range(min(len(LIB_HEAD), len(MINE_HEAD))):
    if LIB_HEAD[i] != MINE_HEAD[i]:
        h = list(LIB_HEAD); h[i] = MINE_HEAD[i]
        test(f"库头[{i}]→手写: {LIB_HEAD[i].strip()[:20]}", h + REST, 20+i)
