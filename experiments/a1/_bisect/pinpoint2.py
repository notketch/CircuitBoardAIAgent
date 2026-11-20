import subprocess, os, re
K8 = r"D:/KiCad8/bin/kicad-cli.exe"
def test(name, text, idx):
    p=f"q{idx}.kicad_sch"; out=f"q{idx}.json"
    open(p,'w',encoding='utf-8').write(text)
    if os.path.exists(out): os.remove(out)
    subprocess.run([K8,"sch","erc","--format","json","--output",out,p],
                   capture_output=True,text=True,timeout=120)
    ok=os.path.exists(out); print(f"  {name:44s} {'✅成功' if ok else '❌失败'}"); return ok

def split_top(text):
    """返回 (头, 各顶层段list)"""
    lines=text.split('\n')
    return lines

def get_block_span(lines, header):
    """返回 (start_idx, end_idx_exclusive)"""
    for i,l in enumerate(lines):
        if l.strip()==header:
            d=0; j=i
            while j < len(lines):
                d+=lines[j].count('(')-lines[j].count(')')
                j+=1
                if d<=0: break
            return i,j
    return None,None

MINE=open("m3.kicad_sch",encoding='utf-8').read().split('\n')
LIB =open("specimen_k8lib.kicad_sch",encoding='utf-8').read().split('\n')

# 手写版的 symbol 段 span
ms,me = get_block_span(MINE,"(symbol")
ls,le = get_block_span(LIB,"(symbol")
print(f"手写symbol段: [{ms}:{me}]  库symbol段: [{ls}:{le}]")

# 构造 A: 手写头 + 库symbol段
A = MINE[:ms] + LIB[ls:le] + MINE[me:]
test("手写头 + 库symbol段", '\n'.join(A), 1)

# 构造 B: 手写头 + 手写lib_symbols + 库symbol段
mls,mle = get_block_span(MINE,"(lib_symbols")
B = MINE[:mls] + MINE[mls:mle] + MINE[mle:ms] + LIB[ls:le] + MINE[me:]
test("手写头 + 手写libsym + 库symbol", '\n'.join(B), 2)

# 构造 C: 库头 + 手写symbol段
cls,cle = get_block_span(LIB,"(lib_symbols")
C = LIB[:cls] + LIB[cls:cle] + LIB[cle:ls] + MINE[ms:me] + LIB[le:]
test("库头 + 库libsym + 手写symbol", '\n'.join(C), 3)

# 构造 D: 库头 + 手写libsym + 手写symbol
D = LIB[:cls] + MINE[mls:mle] + LIB[cle:ls] + MINE[ms:me] + LIB[le:]
test("库头 + 手写libsym + 手写symbol", '\n'.join(D), 4)

# 构造 E: 库头 + 手写libsym + 手写symbol + 库其余
print(f"\n  库头行数={cls}, 手写libsym={mle-mls}行")
