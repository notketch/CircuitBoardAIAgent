"""KiCad8 兼容修复器：把 kicad-sch-api 生成的 v9 格式原理图转为 KiCad 8 可加载"""
import re, sys

def to_kicad8_version(text: str, version="20231120", generator_version="8.0") -> str:
    text = re.sub(r'\(version \d+\)', f'(version {version})', text, count=1)
    text = re.sub(r'\(generator_version "[^"]*"\)',
                  f'(generator_version "{generator_version}")', text, count=1)
    return text

if __name__ == "__main__":
    src, dst = sys.argv[1], sys.argv[2]
    t = open(src, encoding='utf-8').read()
    open(dst, 'w', encoding='utf-8').write(to_kicad8_version(t))
    print(f"已转换: {src} -> {dst}")
