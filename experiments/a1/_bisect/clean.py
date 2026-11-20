import subprocess, os
K8 = r"D:/KiCad8/bin/kicad-cli.exe"
def test(name, lines, idx):
    p=f"z{idx}.kicad_sch"; out=f"z{idx}.json"
    open(p,'w',encoding='utf-8').write('\n'.join(lines))
    if os.path.exists(out): os.remove(out)
    subprocess.run([K8,"sch","erc","--format","json","--output",out,p],
                   capture_output=True,text=True,timeout=120)
    ok=os.path.exists(out); print(f"  {name:48s} {'✅成功' if ok else '❌失败'}"); return ok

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

# 明确的三段式
MINE_HEAD = MINE[:mls]
MINE_LIBSYM = MINE[mls:mle]
MINE_SYM = MINE[ms:me]
MINE_TAIL = MINE[me:]          # 含最后的 ")"
LIB_HEAD = LIB[:lls]
LIB_LIBSYM = LIB[lls:lle]
LIB_SYM = LIB[ls:le]
LIB_TAIL = LIB[le:]

print("[1] 纯手写:", test("mine", MINE, 1))
print("[2] 手写头 + 手写libsym + 手写sym + 手写尾:", test("mine_rebuild", MINE_HEAD+MINE_LIBSYM+MINE_SYM+MINE_TAIL, 2))
print("[3] 手写头 + 手写libsym + 手写sym + 库尾(去尾只留')'):",
      test("mine+lib_tail", MINE_HEAD+MINE_LIBSYM+MINE_SYM+[')'], 3))
print("[4] 手写头 + 库libsym + 手写sym + ')' :",
      test("liblibsym", MINE_HEAD+LIB_LIBSYM+MINE_SYM+[')'], 4))
print("[5] 手写头 + 手写libsym + 库sym + ')' :",
      test("libsym", MINE_HEAD+MINE_LIBSYM+LIB_SYM+[')'], 5))
print("[6] 库头 + 库libsym + 手写sym + ')' :",
      test("libhead_libsym", LIB_HEAD+LIB_LIBSYM+MINE_SYM+[')'], 6))
print("[7] 库头 + 手写libsym + 手写sym + ')' :",
      test("libhead_minesym", LIB_HEAD+MINE_LIBSYM+MINE_SYM+[')'], 7))
