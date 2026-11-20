"""穷举：库文件(改version后) 的 lib_symbols 段替换为手写版，其余保持库版本"""
import subprocess, os, re
K8 = r"D:/KiCad8/bin/kicad-cli.exe"
def run(sch, out):
    if os.path.exists(out): os.remove(out)
    subprocess.run([K8,"sch","erc","--format","json","--output",out,sch],
                   capture_output=True, timeout=120)
    return os.path.exists(out)

def span(lines, header):
    for i,l in enumerate(lines):
        if l.strip()==header:
            d=0;j=i
            while j<len(lines):
                d+=lines[j].count('(')-lines[j].count(')'); j+=1
                if d<=0: break
            return i,j
    return None,None

LIB = open("specimen_k8_fixed.kicad_sch", encoding='utf-8').read().split('\n')
MINE= open("m3.kicad_sch", encoding='utf-8').read().split('\n')
lls,lle = span(LIB,"(lib_symbols")
ls,le   = span(LIB,"(symbol")
mls,mle = span(MINE,"(lib_symbols")
ms,me   = span(MINE,"(symbol")

LIB_LIBSYM = LIB[lls:lle]
LIB_SYM    = LIB[ls:le]
LIB_WIRE_TAIL = LIB[le:]

print("[替换实验] 库头 + 手写libsym + 库sym + 库尾:")
open("r1.kicad_sch","w",encoding='utf-8').write('\n'.join(LIB[:lls]+MINE[mls:mle]+LIB_SYM+LIB_WIRE_TAIL))
print("   ", "✅" if run("r1.kicad_sch","r1.json") else "❌")

print("库头 + 库libsym + 手写sym + 库尾:")
open("r2.kicad_sch","w",encoding='utf-8').write('\n'.join(LIB[:lls]+LIB_LIBSYM+MINE[ms:me]+LIB_WIRE_TAIL))
print("   ", "✅" if run("r2.kicad_sch","r2.json") else "❌")

print("库头 + 库libsym + 库sym + 空尾:")
open("r3.kicad_sch","w",encoding='utf-8').write('\n'.join(LIB[:lls]+LIB_LIBSYM+LIB_SYM+[')']))
print("   ", "✅" if run("r3.kicad_sch","r3.json") else "❌")

print("库头 + 库libsym + 库sym(仅R1) + 空尾:")
# 只取库的第一个 symbol
ls2,le2 = span(LIB_SYM, "(symbol")
open("r4.kicad_sch","w",encoding='utf-8').write('\n'.join(LIB[:lls]+LIB_LIBSYM+LIB_SYM[ls2:le2]+[')']))
print("   ", "✅" if run("r4.kicad_sch","r4.json") else "❌")
