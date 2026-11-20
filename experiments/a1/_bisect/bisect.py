import re, subprocess, os

K8 = r"D:/KiCad8/bin/kicad-cli.exe"
BASE = open("specimen.kicad_sch", encoding='utf-8').read()

def test(name, text):
    p = f"b_{name}.kicad_sch"
    open(p, 'w', encoding='utf-8').write(text)
    out = f"b_{name}.json"
    if os.path.exists(out): os.remove(out)
    subprocess.run([K8, "sch", "erc", "--format", "json", "--output", out, p],
                   capture_output=True, text=True, timeout=120)
    ok = os.path.exists(out)
    print(f"  {name:34s} {'✅加载成功' if ok else '❌加载失败'}")
    return ok

def strip_block(text, header):
    """删除指定顶层段（含其子段）"""
    lines = text.split('\n'); out=[]; i=0
    while i < len(lines):
        if lines[i].strip() == header:
            depth = 0
            while i < len(lines):
                depth += lines[i].count('(') - lines[i].count(')')
                i += 1
                if depth <= 0: break
            continue
        out.append(lines[i]); i += 1
    return '\n'.join(out)

def set_ver(t, v="20231120", gv="8.0"):
    t = re.sub(r'\(version \d+\)', f'(version {v})', t)
    t = re.sub(r'\(generator_version "[^"]*"\)', f'(generator_version "{gv}")', t)
    return t

print("[基线] 原始文件(20250114):")
test("orig", BASE)

print("\n[逐项] 版本号改为v8:")
t = set_ver(BASE)
test("v8ver", t)

print("\n[逐项] v8版号 + 逐个去段:")
for hdr in ["(sheet_instances", "(embedded_fonts"]:
    # 只删顶层（1 tab缩进）的
    test(f"v8_{hdr.strip('(')}", strip_block(t, hdr))

print("\n[逐项] v8 + 去 lib_symbols 里的 embedded_fonts(在symbol内, 3tab):")
t2 = re.sub(r'\n\t+?\(embedded_fonts no\)', '', t)
test("v8_no_ef_all", t2)

print("\n[组合] v8 + 去所有embedded_fonts + 去sheet_instances:")
t3 = strip_block(re.sub(r'\n\t+\(embedded_fonts no\)', '', t), "(sheet_instances")
test("v8_combo", t3)
