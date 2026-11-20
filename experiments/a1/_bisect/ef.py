import subprocess, os, re
K8=r"D:/KiCad8/bin/kicad-cli.exe"
def run(sch,out):
    if os.path.exists(out): os.remove(out)
    subprocess.run([K8,"sch","erc","--format","json","--output",out,sch],capture_output=True,timeout=120)
    return os.path.exists(out)

txt = open("specimen_k8lib.kicad_sch",encoding='utf-8').read()
lines = txt.split('\n')
print("所有 embedded_fonts 行:")
for i,l in enumerate(lines):
    if "embedded_fonts" in l:
        print(f"   行{i+1}: {l!r}  缩进tab数={len(l)-len(l.lstrip(chr(9)))}")

# 只改 version，不动 embedded_fonts
v = re.sub(r'\(version 20250114\)','(version 20231120)',txt)
open("ef1.kicad_sch","w",encoding='utf-8').write(v)
print("\n[1] 仅改version (embedded_fonts 全保留):", "✅" if run("ef1.kicad_sch","ef1.json") else "❌")

# 逐个删 embedded_fonts 行
cur = v
for i,l in enumerate(list(lines)):
    if "embedded_fonts" in l:
        idx = cur.split('\n')
        # 找到对应行
        for j,x in enumerate(idx):
            if "embedded_fonts" in x:
                del idx[j]; break
        cur = '\n'.join(idx)
        open(f"ef2_{i}.kicad_sch","w",encoding='utf-8').write(cur)
        print(f"[删掉一个 embedded_fonts 后]:", "✅" if run(f"ef2_{i}.kicad_sch",f"ef2_{i}.json") else "❌")
