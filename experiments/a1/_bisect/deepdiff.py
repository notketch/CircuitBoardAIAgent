import sexpdata, sys

def tree_sig(node, depth=0, maxdepth=6, path=""):
    """提取结构签名：段名路径集合"""
    sigs=set()
    def walk(n, p, d):
        if isinstance(n, (list, tuple)):
            if n and isinstance(n[0], str):
                name = n[0]
                key = f"{p}/{name}"
                sigs.add((key, d))
                for c in n[1:]:
                    if isinstance(c,(list,tuple)): walk(c, key, d+1)
            else:
                for c in n: walk(c, p, d)
    walk(node, path, depth)
    return sigs

def load(p):
    return sexpdata.parse(open(p, encoding='utf-8').read())

v8 = load(r"D:/KiCad8/share/kicad/demos/complex_hierarchy/complex_hierarchy.kicad_sch")
sp = load("specimen.kicad_sch")

sv, ss = tree_sig(v8), tree_sig(sp)

def norm(sigs):
    # 只保留 tag 名，去掉具体层级路径差异，做集合比较
    return set(k for k,_ in sigs)

nv, ns = norm(sv), norm(ss)
print("=== 标本有、v8样本没有的 tag ===")
for x in sorted(ns-nv): print("  +", x)
print("\n=== v8样本有、标本没有的 tag ===")
for x in sorted(nv-ns): print("  -", x)
