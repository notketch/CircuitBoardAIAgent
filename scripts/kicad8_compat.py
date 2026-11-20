"""
kicad8_compat.py — KiCad 9/10 原理图 → KiCad 8 兼容格式转换器

背景（实测结论）：
  kicad-sch-api 0.5.6 输出 KiCad 9 格式 (version 20250114)。
  KiCad 8 的解析器对该文件报「加载原理图文件失败」，需同时满足两个条件才能加载：
    1. (version 20231120)     —— KiCad 8 只认 v8 格式版本号
    2. 删除 (embedded_fonts)  —— KiCad 9+ 特有节点，KiCad 8 解析器不识别
  经验证：单独满足任一条都不够，必须同时满足。
  转换后文件在 KiCad 8 与 KiCad 10 上均可正常加载。
"""
import re

KICAD8_VERSION = "20231120"
KICAD8_GENERATOR_VERSION = "8.0"


def _drop_node(lines, header_prefix):
    """删除所有以 header_prefix 开头的 S-expression 节点（含子行），支持嵌套与单行节点。"""
    out = []
    i = 0
    n = len(lines)
    while i < n:
        stripped = lines[i].strip()
        if stripped == header_prefix or stripped.startswith(header_prefix + " ") \
           or stripped.startswith(header_prefix + "\t"):
            depth = 0
            while i < n:
                depth += lines[i].count("(") - lines[i].count(")")
                i += 1
                if depth <= 0:
                    break
            continue
        out.append(lines[i])
        i += 1
    return out


def to_kicad8(text: str,
              version: str = KICAD8_VERSION,
              generator_version: str = KICAD8_GENERATOR_VERSION) -> str:
    """把 KiCad 9/10 格式的原理图文本转换为 KiCad 8 可加载的文本。"""
    text = re.sub(r"\(version \d+\)", f"(version {version})", text, count=1)
    text = re.sub(r'\(generator_version "[^"]*"\)',
                  f'(generator_version "{generator_version}")', text, count=1)
    lines = text.split("\n")
    while True:
        new = _drop_node(lines, "(embedded_fonts")
        if new == lines:
            break
        lines = new
    return "\n".join(lines)


def convert_file(src: str, dst: str) -> str:
    """读取 src，转换为 KiCad 8 兼容格式并写入 dst（保留 CRLF 行尾）。"""
    raw = open(src, "rb").read()
    newline = b"\r\n" if b"\r\n" in raw else b"\n"
    text = raw.decode("utf-8").replace("\r\n", "\n")
    fixed = to_kicad8(text)
    open(dst, "wb").write(fixed.replace("\n", newline.decode()).encode("utf-8"))
    return dst
