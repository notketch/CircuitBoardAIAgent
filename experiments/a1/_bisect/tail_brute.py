import subprocess, os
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

def drop(lines, header):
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

LIB = open("specimen_k8_fixed.kicad_sch", encoding='utf-8').read().split('\n')
lls,lle = span(LIB,"(lib_symbols")
ls,le   = span(LIB,"(symbol")
HEAD = LIB[:lls]; LIBSYM = LIB[lls:lle]; SYM = LIB[ls:le]; TAIL = LIB[le:]

# 列出尾部段
print("尾部段清单:")
i=0
while i<len(TAIL):
    l=TAIL[i]
    if l.startswith('\t(') and l.count('(')==1:
        s,e=span(TAIL,l.strip()); print(f"   {l.strip()[:34]:38s} 行[{s}:{e}]"); i=e
    else: i+=1

print("\n逐个加入测试（库头+库libsym+库sym+该段+'）'):")
for hdr in ["(wire", '(label "VCC"', "(sheet_instances", "(embedded_fonts"]:
    seg = TAIL
    s,e = span(TAIL, hdr)
    if s is None: continue
    seg = TAIL[s:e]
    open("s_x.kicad_sch","w",encoding='utf-8').write('\n'.join(HEAD+LIBSYM+SYM+seg+[')']))
    print(f"   + {hdr:22s}", "✅" if run("s_x.kicad_sch","s_x.json") else "❌")

print("\n累加测试（按尾部顺序逐段加入）:")
cur = list(HEAD+LIBSYM+SYM)
i=0; segs=[]
while i<len(TAIL):
    l=TAIL[i]
    if l.startswith('\t(') and l.count('(')==1:
        s,e=span(TAIL,l.strip()); segs.append((l.strip(), TAIL[s:e])); i=e
    else: i+=1
for name, seg in segs:
    cur = cur + seg
    open("s_y.kicad_sch","w",encoding='utf-8').write('\n'.join(cur+[')']))
    print(f"   累加到 {name:22s}", "✅" if run("s_y.kicad_sch","s_y.json") else "❌")
