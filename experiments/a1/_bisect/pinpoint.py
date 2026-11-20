import subprocess, os, re
K8 = r"D:/KiCad8/bin/kicad-cli.exe"
def test(name, text, idx):
    p=f"p{idx}.kicad_sch"; out=f"p{idx}.json"
    open(p,'w',encoding='utf-8').write(text)
    if os.path.exists(out): os.remove(out)
    subprocess.run([K8,"sch","erc","--format","json","--output",out,p],
                   capture_output=True,text=True,timeout=120)
    ok=os.path.exists(out); print(f"  {name:46s} {'✅成功' if ok else '❌失败'}"); return ok

LIB = open("specimen_k8lib.kicad_sch", encoding='utf-8').read()
def get_block(text, header):
    lines=text.split('\n'); out=[]; i=0
    while i<len(lines):
        if lines[i].strip()==header:
            d=0
            while i<len(lines):
                d+=lines[i].count('(')-lines[i].count(')'); out.append(lines[i]); i+=1
                if d<=0: break
            continue
        out.append(lines[i]); i+=1
    return '\n'.join(out)

lib_sym = get_block(LIB, "(symbol")
MINE = open("m3.kicad_sch", encoding='utf-8').read()
mine_sym = get_block(MINE, "(symbol")

print("[1] 手写可用版:")
test("mine", MINE, 1)

print("\n[2] 库symbol段 逐项修补:")
v = lib_sym
v2 = re.sub(r'\n\t\t\(fields_autoplaced no\)', '', v)
test("库symbol - fields_autoplaced", v2, 2)

v3 = re.sub(r'\n\t+\(justify left\)', '', v2)
test("  再 - justify left", v3, 3)

# 补 Datasheet property
v4 = v3.replace('''\t\t(pin "1"''', '''\t\t(property "Datasheet" "~"
\t\t\t(at 100.33 100.33 0)
\t\t\t(effects
\t\t\t\t(font
\t\t\t\t\t(size 1.27 1.27)
\t\t\t\t)
\t\t\t\t(hide yes)
\t\t\t)
\t\t)
\t\t(pin "1"''')
test("  再 + Datasheet property", v4, 4)

print("\n[3] 只加 Datasheet（不动其它）:")
v5 = lib_sym.replace('''\t\t(pin "1"''', '''\t\t(property "Datasheet" "~"
\t\t\t(at 100.33 100.33 0)
\t\t\t(effects
\t\t\t\t(font
\t\t\t\t\t(size 1.27 1.27)
\t\t\t\t)
\t\t\t\t(hide yes)
\t\t\t)
\t\t)
\t\t(pin "1"''')
test("库symbol + Datasheet only", v5, 5)

print("\n[4] 只去 fields_autoplaced:")
v6 = re.sub(r'\n\t\t\(fields_autoplaced no\)', '', lib_sym)
test("库symbol - fields_autoplaced only", v6, 6)

print("\n[5] 只去 justify:")
v7 = re.sub(r'\n\t+\(justify left\)', '', lib_sym)
test("库symbol - justify only", v7, 7)
