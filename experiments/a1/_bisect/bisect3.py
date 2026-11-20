import sexpdata, subprocess, os, copy

K8 = r"D:/KiCad8/bin/kicad-cli.exe"
SRC = "specimen_k8lib.kicad_sch"

def dump(node):
    return sexpdata.dumps(node)

def test(name, text, idx):
    p = f"d{idx}.kicad_sch"; out = f"d{idx}.json"
    open(p,'w',encoding='utf-8').write(text)
    if os.path.exists(out): os.remove(out)
    subprocess.run([K8,"sch","erc","--format","json","--output",out,p],
                   capture_output=True, text=True, timeout=120)
    ok=os.path.exists(out)
    print(f"  {name:44s} {'✅成功' if ok else '❌失败'}")
    return ok

base = sexpdata.parse(open(SRC, encoding='utf-8').read())
print("[0] 基线:")
test("baseline", dump(base), 0)

# 候选可疑 tag（标本独有，v8 无）
CANDIDATES = ["embedded_fonts", "fields_autoplaced", "in_pos_files",
              "duplicate_pin_numbers_are_jumpers", "show_name", "do_not_autoplace",
              "hide", "justify"]

def remove_tag(node, tag):
    """递归移除所有指定 tag 的节点"""
    if not isinstance(node, (list, tuple)): return node
    out = []
    for c in node:
        if isinstance(c, (list, tuple)):
            if c and c[0] == tag:
                continue
            out.append(remove_tag(c, tag))
        else:
            out.append(c)
    return out

print("\n[1] 逐个单独移除（看哪个能救活）:")
for i, tag in enumerate(CANDIDATES):
    test(f"remove_{tag}", dump(remove_tag(copy.deepcopy(base), tag)), i+1)

print("\n[2] 全部移除:")
allrm = base
for tag in CANDIDATES:
    allrm = remove_tag(allrm, tag)
test("remove_all", dump(allrm), 99)
