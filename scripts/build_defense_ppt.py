#!/usr/bin/env python3
"""Build the C3 defense deck from docs/defense_ppt_outline.md.

The Markdown file is the single source of truth. This script only parses the
slide blocks and maps their content into fixed presentation layouts; it does
not rewrite or summarize the content.
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable


ROOT = Path(__file__).resolve().parents[1]
MD_PATH = ROOT / "docs" / "defense_ppt_outline.md"
PPTX_PATH = ROOT / "docs" / "defense_ppt.pptx"

NAVY = "#0E3F8C"
BLUE = "#1E4FA8"
MID_BLUE = "#3D7BD9"
PALE_BLUE = "#E8EFF8"
LIGHT_BLUE = "#F0F5FC"
BG = "#F7F9FC"
WHITE = "#FFFFFF"
TEXT = "#1A2230"
MUTED = "#4A5568"
GRAY = "#8B97A8"
LINE = "#D6DCE5"
RED = "#D9534F"
PALE_RED = "#FDECEC"
YELLOW = "#FFC107"
PALE_YELLOW = "#FFF7E6"


@dataclass
class Block:
    kind: str
    text: str = ""
    rows: list[list[str]] = field(default_factory=list)


@dataclass
class Slide:
    sid: str
    title: str
    budget: int
    owner: str
    section: str
    body_md: str
    blocks: list[Block] = field(default_factory=list)


def parse_meta(line: str) -> dict[str, str]:
    meta: dict[str, str] = {}
    for part in line.split("|"):
        if "=" in part:
            key, value = part.split("=", 1)
            meta[key.strip()] = value.strip()
    return meta


def parse_markdown_blocks(text: str) -> list[Block]:
    lines = text.splitlines()
    blocks: list[Block] = []
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        if not line:
            i += 1
            continue
        if line.startswith("```"):
            i += 1
            code: list[str] = []
            while i < len(lines) and not lines[i].strip().startswith("```"):
                code.append(lines[i])
                i += 1
            i += 1
            blocks.append(Block("code", "\n".join(code)))
            continue
        if line.startswith("|") and i + 1 < len(lines) and re.match(r"^\|?[\s:\-|]+\|$", lines[i + 1].strip()):
            rows: list[list[str]] = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                raw = lines[i].strip().strip("|")
                rows.append([cell.strip() for cell in raw.split("|")])
                i += 1
            if len(rows) >= 2:
                blocks.append(Block("table", rows=rows[0:1] + rows[2:]))
            continue
        if line.startswith("- "):
            items: list[str] = []
            while i < len(lines) and lines[i].strip().startswith("- "):
                items.append(lines[i].strip()[2:])
                i += 1
            blocks.append(Block("bullets", "\n".join(items)))
            continue
        if re.match(r"^\d+\.\s", line):
            items = []
            while i < len(lines) and re.match(r"^\d+\.\s", lines[i].strip()):
                items.append(re.sub(r"^\d+\.\s+", "", lines[i].strip()))
                i += 1
            blocks.append(Block("bullets", "\n".join(items)))
            continue
        paragraph = [line]
        i += 1
        while i < len(lines):
            nxt = lines[i].strip()
            if not nxt or nxt.startswith(("|", "```", "- ", "#")):
                break
            if re.match(r"^\d+\.\s", nxt):
                break
            paragraph.append(nxt)
            i += 1
        blocks.append(Block("paragraph", " ".join(paragraph)))
    return blocks


def parse_slides(md: str) -> list[Slide]:
    slides: list[Slide] = []
    pattern = re.compile(r"<!--\s*slide:\s*(.*?)\s*-->(.*?)<!--\s*/slide\s*-->", re.S)
    for match in pattern.finditer(md):
        meta = parse_meta(match.group(1))
        body = match.group(2).strip()
        content = body.split("### 放映内容", 1)[1] if "### 放映内容" in body else body
        content = content.split("### 讲稿要点", 1)[0].strip()
        slide = Slide(
            sid=meta["id"],
            title=meta["title"],
            budget=int(meta.get("budget", "0")),
            owner=meta.get("owner", "C"),
            section=meta.get("section", ""),
            body_md=content,
            blocks=parse_markdown_blocks(content),
        )
        slides.append(slide)
    return slides


def validate(slides: list[Slide]) -> None:
    expected = ["P-1", "P-2", "T-0", "E-1", "T-1", "T-2", "X-1", "X-2", "F-1", "F-2", "S-1", "Z-1", "B-1"]
    actual = [s.sid for s in slides]
    if actual != expected:
        raise ValueError(f"slide order mismatch: {actual}")
    if len(slides) != 13:
        raise ValueError(f"deck must contain 13 slides, got {len(slides)}")
    total = sum(s.budget for s in slides)
    if total != 277:
        raise ValueError(f"budget must be 277, got {total}")
    required_sections = ["背景", "目标", "Agent架构", "关键技术", "实验结果", "失败与反思", "总结"]
    section_text = "|".join(s.section for s in slides if s.sid != "B-1")
    for section in required_sections:
        if section not in section_text:
            raise ValueError(f"missing section: {section}")
    s1 = next(s for s in slides if s.sid == "S-1")
    if "主线本人" not in s1.owner:
        raise ValueError("S-1 owner must be the main author")
    if "建议你这样说" in s1.body_md or "建议这样说" in s1.body_md:
        raise ValueError("S-1 must not contain finished speech")
    b1 = next(s for s in slides if s.sid == "B-1")
    b1_table = next((b for b in b1.blocks if b.kind == "table"), None)
    if not b1_table or len(b1_table.rows) != 13:
        raise ValueError("B-1 must contain 12 data rows")


def js(value: object) -> str:
    return json.dumps(value, ensure_ascii=False)


def inline(text: str) -> str:
    escaped = html.escape(text, quote=False)
    escaped = re.sub(r"\*\*(.+?)\*\*", r'<span style={{ fontWeight: "bold" }}>\1</span>', escaped)
    escaped = re.sub(r"`([^`]+)`", r'<span style={{ color: "#1E4FA8" }}>\1</span>', escaped)
    return escaped.replace("\n", "<br />")


def text_component(text: str, size: int = 20, color: str = TEXT, bold: bool = False, align: str = "left") -> str:
    weight = "bold" if bold else "normal"
    return f'<Text style={{{{ fontSize: {size}, color: "{color}", fontWeight: "{weight}", lineHeight: 1.35, textAlign: "{align}" }}}}>{inline(text)}</Text>'


def paragraph_block(block: Block, size: int = 19) -> str:
    return text_component(block.text, size=size)


def bullets_block(block: Block, size: int = 20) -> str:
    items = block.text.splitlines()
    rendered = "<br />".join(f"• {inline(item)}" for item in items)
    return f'<Text style={{{{ fontSize: {size}, color: "{TEXT}", lineHeight: 1.45 }}}}>{rendered}</Text>'


def table_component(rows: list[list[str]], width: int | str, height: int, font_size: int = 16, highlight_rows: Iterable[int] = ()) -> str:
    highlight_rows = set(highlight_rows)
    cells = []
    for r_idx, row in enumerate(rows):
        out_row = []
        for cell in row:
            if r_idx == 0:
                out_row.append({
                    "text": cell,
                    "textStyle": {"bold": True, "color": WHITE, "fontSize": font_size},
                    "cellStyle": {"background": {"color": NAVY}},
                })
            else:
                cell_style = {"background": {"color": PALE_YELLOW if r_idx in highlight_rows else (WHITE if r_idx % 2 else LIGHT_BLUE)}}
                text_style = {"fontSize": font_size, "color": TEXT}
                if r_idx in highlight_rows:
                    text_style["bold"] = True
                out_row.append({"text": cell, "textStyle": text_style, "cellStyle": cell_style})
        cells.append(out_row)
    border = {side: {"width": 1, "color": LINE} for side in ("left", "right", "top", "bottom")}
    return (
        f'<Table style={{{{ width: {js(width)}, height: {height} }}}} '
        f'defaultTextStyle={{{{ fontSize: {font_size}, textAlign: "center", color: "{TEXT}" }}}} '
        f'defaultCellStyle={{{{"border": {js(border)}}}}} cells={{{js(cells)}}} />'
    )


def code_component(block: Block, height: int = 180, font_size: int = 15) -> str:
    return (
        f'<CodeBlock code={{{js(block.text)}}} language="text" width={{1160}} '
        f'fontSize={{{font_size}}} theme="github-light" macHeader={{false}} />'
    )


def header(slide: Slide, page_no: int) -> str:
    return f'''
    <Box style={{{{ flexDirection: "column", gap: 10, height: 82 }}}}>
      <Text style={{{{ fontSize: 14, color: "{BLUE}", fontWeight: "bold", letterSpacing: 1 }}}}>{html.escape(slide.section)}</Text>
      <Text style={{{{ fontSize: 30, color: "{NAVY}", fontWeight: "bold", lineHeight: 1.15 }}}}>{html.escape(slide.title)}</Text>
    </Box>
    '''


def footer(slide: Slide, page_no: int) -> str:
    budget = "备用" if slide.budget == 0 else f"{slide.budget}s"
    return f'''
    <Box style={{{{ position: "absolute", left: 60, right: 60, bottom: 16, flexDirection: "row", justifyContent: "space-between", alignItems: "center" }}}}>
      <Text style={{{{ fontSize: 12, color: "{GRAY}" }}}}>{html.escape(slide.sid)} · {budget} · {html.escape(slide.owner)}</Text>
      <Text style={{{{ fontSize: 12, color: "{GRAY}" }}}}>{page_no:02d} / 13</Text>
    </Box>
    '''


def body_container(content: str, background: str = WHITE, border: str = "none", padding: int = 18) -> str:
    return f'''
    <Box style={{{{ height: 500, background: "{background}", border: "{border}", borderRadius: 12, padding: {padding}, flexDirection: "column", gap: 14 }}}}>
      {content}
    </Box>
    '''


def render_cover(slide: Slide) -> str:
    kpis = next(b for b in slide.blocks if b.kind == "table").rows
    cards = []
    for idx, row in enumerate(kpis):
        value, desc = row[0], row[1]
        cards.append(f'''
        <Box style={{{{ flex: 1, height: 210, background: "{PALE_BLUE}", borderRadius: 14, padding: 22, flexDirection: "column", justifyContent: "space-between" }}}}>
          <Text style={{{{ fontSize: 44 if idx != 1 else 38, color: "{NAVY}", fontWeight: "bold", lineHeight: 1.1 }}}}>{html.escape(value)}</Text>
          <Text style={{{{ fontSize: 18, color: "{MUTED}", lineHeight: 1.4 }}}}>{html.escape(desc)}</Text>
        </Box>
        ''')
    intro = next((b.text for b in slide.blocks if b.kind == "paragraph"), "")
    boundary = slide.blocks[-1].text if slide.blocks else ""
    return f'''
    <Box style={{{{ height: 500, flexDirection: "column", justifyContent: "space-between" }}}}>
      <Box style={{{{ flexDirection: "column", gap: 18 }}}}>
        {text_component(intro, size=28, color=NAVY, bold=True)}
        <Box style={{{{ flexDirection: "row", gap: 18 }}}}>{''.join(cards)}</Box>
      </Box>
      <Box style={{{{ background: "{LIGHT_BLUE}", borderRadius: 10, padding: 16 }}}}>{text_component(boundary, size=18, color=MUTED)}</Box>
    </Box>
    '''


def render_standard(slide: Slide, table_font: int = 16, paragraph_size: int = 18, code_height: int = 170) -> str:
    rendered = []
    table_index = 0
    for block in slide.blocks:
        if block.kind == "table":
            rows = len(block.rows)
            height = min(300, max(120, rows * 42))
            if slide.sid == "E-1":
                height = 270
            elif slide.sid == "X-2":
                height = 210 if table_index == 0 else 170
            elif slide.sid == "F-1":
                height = 235
            elif slide.sid == "B-1":
                height = 300
            else:
                height = min(260, max(130, rows * 40))
            highlight = []
            if slide.sid == "X-2" and table_index == 0:
                highlight = [3]
            rendered.append(table_component(block.rows, "100%", height, table_font, highlight))
            table_index += 1
        elif block.kind == "code":
            rendered.append(code_component(block, height=code_height, font_size=14 if slide.sid != "F-1" else 13))
        elif block.kind == "bullets":
            rendered.append(bullets_block(block, size=paragraph_size + 1))
        else:
            rendered.append(paragraph_block(block, size=paragraph_size))
    return body_container("".join(rendered))


def render_p2(slide: Slide) -> str:
    tables = [b for b in slide.blocks if b.kind == "table"]
    paragraph = next(b for b in slide.blocks if b.kind == "paragraph")
    content = f'''
      {table_component(tables[0].rows, "100%", 150, 15)}
      {table_component(tables[1].rows, "100%", 175, 14)}
      {paragraph_block(paragraph, size=15)}
    '''
    return body_container(content, padding=14)


def render_x2(slide: Slide) -> str:
    tables = [b for b in slide.blocks if b.kind == "table"]
    paragraphs = [b for b in slide.blocks if b.kind == "paragraph"]
    content = f'''
      {table_component(tables[0].rows, "100%", 205, 16, [3])}
      {table_component(tables[1].rows, "100%", 160, 15)}
      <Box style={{{{ flexDirection: "column", gap: 8 }}}}>
        {paragraph_block(paragraphs[0], size=16)}
        {paragraph_block(paragraphs[1], size=16)}
      </Box>
    '''
    return body_container(content, padding=14)


def render_f1(slide: Slide) -> str:
    table = next(b for b in slide.blocks if b.kind == "table")
    code = next(b for b in slide.blocks if b.kind == "code")
    paragraphs = [b for b in slide.blocks if b.kind == "paragraph"]
    content = f'''
      {table_component(table.rows, "100%", 220, 14)}
      {paragraph_block(paragraphs[0], size=16)}
      {code_component(code, height=145, font_size=12)}
      {paragraph_block(paragraphs[-1], size=17)}
    '''
    return body_container(content, padding=14)


def render_blank(slide: Slide) -> str:
    table = next(b for b in slide.blocks if b.kind == "table")
    paragraphs = [b for b in slide.blocks if b.kind == "paragraph"]
    content = f'''
      <Box style={{{{ background: "{PALE_YELLOW}", border: "2px dashed #D97706", borderRadius: 12, padding: 18 }}}}>
        {text_component(paragraphs[0].text, size=25, color="#92400E", bold=True)}
      </Box>
      {table_component(table.rows, "100%", 235, 17)}
      {paragraph_block(paragraphs[-1], size=16)}
    '''
    return body_container(content, background="#FFFCF5", border="2px dashed #D97706", padding=18)


def render_summary(slide: Slide) -> str:
    bullets = next(b for b in slide.blocks if b.kind == "bullets")
    paragraph = next(b for b in slide.blocks if b.kind == "paragraph")
    items = bullets.text.splitlines()
    cards = []
    for idx, item in enumerate(items, 1):
        cards.append(f'''
        <Box style={{{{ flex: 1, background: "{LIGHT_BLUE}", borderRadius: 10, padding: 14, flexDirection: "row", gap: 12, alignItems: "flex-start" }}}}>
          <Text style={{{{ fontSize: 24, color: "{BLUE}", fontWeight: "bold" }}}}>{idx:02d}</Text>
          {text_component(item, size=17)}
        </Box>
        ''')
    content = f'''
      <Box style={{{{ flexDirection: "column", gap: 10 }}}}>{''.join(cards)}</Box>
      <Box style={{{{ background: "{PALE_BLUE}", borderRadius: 10, padding: 16 }}}}>{paragraph_block(paragraph, size=18)}</Box>
    '''
    return body_container(content)


def render_appendix(slide: Slide) -> str:
    table = next(b for b in slide.blocks if b.kind == "table")
    paragraph = next(b for b in slide.blocks if b.kind == "paragraph")
    left = [table.rows[0]] + table.rows[1:7]
    right = [table.rows[0]] + table.rows[7:13]
    content = f'''
      <Box style={{{{ flexDirection: "row", gap: 14, height: 385 }}}}>
        <Box style={{{{ flex: 1 }}}}>{table_component(left, "100%", 385, 11)}</Box>
        <Box style={{{{ flex: 1 }}}}>{table_component(right, "100%", 385, 11)}</Box>
      </Box>
      {paragraph_block(paragraph, size=15)}
    '''
    return body_container(content, padding=14)


def render_slide(slide: Slide, page_no: int) -> str:
    if slide.sid == "P-1":
        body = render_cover(slide)
    elif slide.sid == "P-2":
        body = render_p2(slide)
    elif slide.sid == "X-2":
        body = render_x2(slide)
    elif slide.sid == "F-1":
        body = render_f1(slide)
    elif slide.sid == "S-1":
        body = render_blank(slide)
    elif slide.sid == "Z-1":
        body = render_summary(slide)
    elif slide.sid == "B-1":
        body = render_appendix(slide)
    else:
        fonts = {"P-2": 17, "P-3": 17, "T-0": 18, "E-1": 14, "T-1": 16, "T-2": 15, "X-1": 15, "F-2": 15}
        body = render_standard(slide, table_font=fonts.get(slide.sid, 16), paragraph_size=17 if slide.sid != "T-0" else 16)
    return f'''<Slide style={{{{ width: "1280px", height: "720px", padding: 60, background: "{BG}", position: "relative", fontFamily: "Microsoft YaHei, Noto Sans CJK SC, sans-serif" }}}}>
  {header(slide, page_no)}
  {body}
  {footer(slide, page_no)}
</Slide>'''


def run_command(cmd: list[str], *, check: bool = True) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run(cmd, text=True, capture_output=True, encoding="utf-8", errors="replace")
    if check and proc.returncode != 0:
        raise RuntimeError(f"command failed: {' '.join(cmd)}\n{proc.stdout}\n{proc.stderr}")
    return proc


def build_pptx(slides: list[Slide]) -> None:
    slidep = shutil.which("slidep")
    if not slidep:
        raise RuntimeError("slidep not found in PATH")
    temp_dir = Path(tempfile.mkdtemp(prefix="c3_defense_ppt_"))
    temp_pptx = temp_dir / "defense_ppt.pptx"
    try:
        run_command([slidep, "create", str(temp_pptx)])
        for index, slide in enumerate(slides):
            dsl_path = temp_dir / f"{index + 1:02d}_{slide.sid}.slide"
            dsl_path.write_text(render_slide(slide, index + 1), encoding="utf-8")
            proc = run_command([slidep, "upsert-dsl", str(temp_pptx), "--dsl-file", str(dsl_path)], check=False)
            if proc.returncode != 0 or '"ok":false' in proc.stdout.replace(" ", ""):
                raise RuntimeError(f"failed to insert {slide.sid}:\n{proc.stdout}\n{proc.stderr}")
            lint = run_command([slidep, "lint", str(temp_pptx), "--dsl-file", str(dsl_path), "--page-index", str(index)], check=False)
            if lint.returncode != 0 or '"ok":false' in lint.stdout.replace(" ", ""):
                raise RuntimeError(f"layout check failed for {slide.sid}:\n{lint.stdout}\n{lint.stderr}")
        PPTX_PATH.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(temp_pptx, PPTX_PATH)
        print(f"OK: generated {PPTX_PATH} with {len(slides)} slides; budget={sum(s.budget for s in slides)}s")
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", choices=["md", "pptx", "md,pptx"], default="md,pptx")
    args = parser.parse_args()
    if not MD_PATH.exists():
        raise FileNotFoundError(MD_PATH)
    md = MD_PATH.read_text(encoding="utf-8")
    slides = parse_slides(md)
    validate(slides)
    if args.only in ("md", "md,pptx"):
        print(f"OK: markdown validated; slides={len(slides)}; budget={sum(s.budget for s in slides)}s")
    if args.only in ("pptx", "md,pptx"):
        build_pptx(slides)


if __name__ == "__main__":
    main()
