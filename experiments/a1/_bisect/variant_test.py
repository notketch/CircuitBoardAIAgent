import re, subprocess, os, sys

BASE = "specimen.kicad_sch"
K8 = r"D:/KiCad8/bin/kicad-cli.exe"

def strip_embedded_fonts(t):
    return re.sub(r'\n\t*\(embedded_fonts no\)', '', t)

def strip_sheet_instances(t):
    # 删除顶层 sheet_instances 段（缩进为 1 个 tab 的段 + 其子段）
    lines = t.split('\n')
    out, i = [], 0
    while i < len(lines):
        if lines[i].strip() == '(sheet_instances':
            depth = 0
            while i < len(lines):
                depth += lines[i].count('(') - lines[i].count(')')
                i += 1
                if depth <= 0: break
            continue
        out.append(lines[i]); i += 1
    return '\n'.join(out)

def set_version(t, v, gv):
    t = re.sub(r'\(version \d+\)', f'(version {v})', t)
    t = re.sub(r'\(generator_version "[^"]*"\)', f'(generator_version "{gv}")', t)
    return t

variants = {
  "A_仅改版本号":            lambda t: set_version(t, "20231120", "8.0"),
  "B_去embedded_fonts":      lambda t: set_version(strip_embedded_fonts(t), "20231120", "8.0"),
  "C_去sheet_instances":     lambda t: set_version(strip_sheet_instances(t), "20231120", "8.0"),
  "D_两者都去":              lambda t: set_version(strip_sheet_instances(strip_embedded_fonts(t)), "20231120", "8.0"),
}

for name, fn in variants.items():
    src = fn(open(BASE, encoding='utf-8').read())
    p = f"var_{name}.kicad_sch"
    open(p, 'w', encoding='utf-8').write(src)
    r = subprocess.run([K8, "sch", "erc", "--format", "json", "--output", f"var_{name}.json", p],
                       capture_output=True, text=True, timeout=120)
    ok = os.path.exists(f"var_{name}.json")
    msg = (r.stdout + r.stderr).strip().replace('\n', ' | ')[:90]
    print(f"{name:24s} 加载={'✅成功' if ok else '❌失败'}  {msg}")
