"""把手写的最小可用文件，逐步替换成库生成的内容，找出破坏点"""
import subprocess, os, re

K8 = r"D:/KiCad8/bin/kicad-cli.exe"

def test(name, text, idx):
    p=f"g{idx}.kicad_sch"; out=f"g{idx}.json"
    open(p,'w',encoding='utf-8').write(text)
    if os.path.exists(out): os.remove(out)
    subprocess.run([K8,"sch","erc","--format","json","--output",out,p],
                   capture_output=True,text=True,timeout=120)
    ok=os.path.exists(out)
    print(f"  {name:44s} {'✅成功' if ok else '❌失败'}")
    return ok

MINE = open("m3.kicad_sch", encoding='utf-8').read()   # 手写可用版
LIB  = open("specimen_k8lib.kicad_sch", encoding='utf-8').read()  # 库生成(失败版)

# 提取库的 lib_symbols 段
def get_block(text, header):
    lines=text.split('\n'); out=[]; i=0
    while i<len(lines):
        if lines[i].strip()==header:
            depth=0
            while i<len(lines):
                depth+=lines[i].count('(')-lines[i].count(')')
                out.append(lines[i]); i+=1
                if depth<=0: break
            continue
        out.append(lines[i]); i+=1
    return '\n'.join(out)

lib_libsym = get_block(LIB, "(lib_symbols")
lib_syminst = get_block(LIB, "(symbol")

print("[1] 手写可用版基线:")
test("mine_baseline", MINE, 1)

print("\n[2] 手写版 + 库的 lib_symbols 段:")
print("[3] 手写版 + 库的 symbol 实例段:")
print("[4] 手写版 + 库的两段全替换:")

# 构造：保留手写的头，替换 lib_symbols 和 symbol
mine_lines = MINE.split('\n')
# 找到手写版 lib_symbols 段范围
def extract(text, header):
    lines=text.split('\n'); res=[]; i=0
    while i<len(lines):
        if lines[i].strip()==header:
            depth=0
            while i<len(lines):
                depth+=lines[i].count('(')-lines[i].count(')')
                res.append(lines[i]); i+=1
                if depth<=0: break
            continue
        res.append(lines[i]); i+=1
    return res

# 逐个symbol替换：用库的 lib_symbols 替换手写的
mine_lib = extract(MINE, "(lib_symbols")
lib_lib  = extract(LIB,  "(lib_symbols")
# 找手写版 header 结束位置
hdr_end = next(i for i,l in enumerate(mine_lines) if l.strip()=="(lib_symbols")
print(f"    手写lib_symbols行数={len(mine_lib)}  库lib_symbols行数={len(lib_lib)}")

# 方案：手写头 + 库lib_symbols + 手写symbol
comb1 = mine_lines[:hdr_end] + lib_lib + mine_lines[hdr_end+len(mine_lib):]
test("mine + LIB lib_symbols", '\n'.join(comb1), 2)

# 手写头 + 手写lib_symbols + 库symbol
mine_sym_idx = next(i for i,l in enumerate(mine_lines) if l.strip()=="(symbol")
comb2 = mine_lines[:mine_sym_idx] + lib_syminst.split('\n') + mine_lines[mine_sym_idx+len(extract(MINE,"(symbol")):]
test("mine + LIB symbol", '\n'.join(comb2), 3)

# 全用库
test("pure LIB", LIB, 4)
