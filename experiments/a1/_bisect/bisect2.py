import re, subprocess, os, itertools
K8 = r"D:/KiCad8/bin/kicad-cli.exe"

def load_k8lib_specimen():
    return open("specimen_k8lib.kicad_sch", encoding='utf-8').read()

def test(name, text):
    p = f"c_{name}.kicad_sch"; out = f"c_{name}.json"
    open(p,'w',encoding='utf-8').write(text)
    if os.path.exists(out): os.remove(out)
    subprocess.run([K8,"sch","erc","--format","json","--output",out,p],
                   capture_output=True, text=True, timeout=120)
    ok=os.path.exists(out)
    print(f"  {name:40s} {'✅成功' if ok else '❌失败'}")
    return ok

def rm_lines(t, pattern):
    return re.sub(pattern, '', t, flags=re.M)

T = load_k8lib_specimen()

print("[1] 原始(用KiCad8符号库):")
test("base", T)

print("\n[2] 逐个剔除新tag:")
tests = {
  "去顶层embedded_fonts":      lambda t: rm_lines(t, r'^\t\(embedded_fonts no\)\n'),
  "去symbol内embedded_fonts":  lambda t: rm_lines(t, r'^\t+\(embedded_fonts no\)\n'),
  "去in_pos_files":            lambda t: rm_lines(t, r'^\t+\(in_pos_files yes\)\n'),
  "去dup_pin_jumpers":         lambda t: rm_lines(t, r'^\t+\(duplicate_pin_numbers_are_jumpers no\)\n'),
  "去pin_numbers/hide换行":     lambda t: t.replace('\t\t(pin_numbers\n\t\t\t(hide yes)\n\t\t)', '\t\t(pin_numbers hide)'),
  "去do_not_autoplace":        lambda t: rm_lines(t, r'^\t+\(do_not_autoplace\)\n'),
  "去property/show_name":      lambda t: rm_lines(t, r'^\t+\(show_name yes\)\n'),
  "去property/hide":           lambda t: rm_lines(t, r'^\t+\(hide yes\)\n'),
  "去fields_autoplaced":       lambda t: rm_lines(t, r'^\t\(fields_autoplaced\)\n'),
}
cur = T
for name, fn in tests.items():
    new = fn(cur)
    if new == cur:
        print(f"  {name:40s} ⚠️ 无匹配（跳过）"); continue
    cur = new
    test(name, cur)

print("\n[3] 最终稿再测:")
test("final", cur)
