"""parse_erc.py — ERC 报告解析器（B2 闸门 1）

用途
----
把 `kicad-cli sch erc --format json` 的原始报告解析成**分层器可直接消费**的结构：
按 severity 过滤、抽出 ref/pin/pin_name、保留 KiCad 的原始描述。

为什么需要它（B1 的四个坑）
---------------------------
B1 在 `docs/drc_notes.md` §3 实测出四个坑，本模块逐条规避：

| 坑 | 现象 | 本模块的处理 |
|---|---|---|
| ① | 裸 `.kicad_sch`（无 `.kicad_pro`）产生**假的 `lib_symbol_issues` 告警** | 每次 ERC 都在补齐 `.kicad_pro` + 绝对路径 `sym-lib-table` 的临时工作区里跑 |
| ② | `sym-lib-table` 里的 `${KICAD8_SYMBOL_DIR}` 占位符在 CLI 环境下不展开 | 强制替换成绝对路径 |
| ③ | `--severity-*` **只影响控制台计数，不影响 JSON 内容** | severity 过滤必须自己做（`include_warnings` 参数） |
| ④ | JSON 的 `pos` 坐标比 `.rpt` 小 100 倍 | **不使用 `pos`**；ref/pin 从 `description` 文本正则解析 |

用法
----
    python scripts/parse_erc.py --sch <原理图.kicad_sch> [--json-out <erc.json>]

退出码：0 成功（含「有违规」——违规不是脚本错误）/ 2 环境或参数错误
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]

DEFAULT_KICAD_CLI = r"D:\KiCad8\bin\kicad-cli.exe"
DEFAULT_SYMBOL_DIR = r"D:/KiCad8/share/kicad/symbols"
DEFAULT_SYM_LIB_TABLE = r"D:\KiCad8\share\kicad\template\sym-lib-table"

# KiCad 的最小可用工程文件。**缺了它，ERC 会报假的 lib_symbol_issues 告警（坑 ①）。**
MINIMAL_PRO = {
    "board": {},
    "meta": {"filename": "probe.kicad_pro", "version": 1},
    "net_settings": {},
    "pcbnew": {},
    "schematic": {},
    "sheets": [],
    "text_variables": {},
}

# 违规 item 的描述格式（实测）：
#   "Symbol J1 引脚 3 [D+, 双向, 图线]"
#   "标签 'USBDP'"
_PIN_ITEM_RE = re.compile(r"Symbol\s+(\S+)\s+引脚\s+(\S+)(?:\s*\[([^\]]*)\])?")
_LABEL_ITEM_RE = re.compile(r"标签\s+'([^']*)'")


def find_kicad_cli(explicit: str = "") -> str:
    """定位 kicad-cli：显式参数 > 环境变量 > 常见安装路径 > PATH。"""
    if explicit:
        return explicit
    env = os.environ.get("KICAD_CLI")
    if env and (shutil.which(env) or Path(env).is_file()):
        return env
    for cand in (DEFAULT_KICAD_CLI, r"D:\KiCad\bin\kicad-cli.exe"):
        if Path(cand).is_file():
            return cand
    return shutil.which("kicad-cli") or ""


def make_workspace(sch_path: Path, tmpdir: Path, kicad_cli: str = "") -> Path:
    """把原理图复制到工作区，并补齐 `.kicad_pro` + `sym-lib-table`（坑 ① ②）。

    复用 B1 的 `probe_erc.make_workspace` 逻辑，但允许覆盖 kicad-cli 路径。
    """
    dst = tmpdir / sch_path.name
    shutil.copy2(sch_path, dst)

    symbol_dir = os.environ.get("KICAD_SYMBOL_DIR", DEFAULT_SYMBOL_DIR)
    table_tpl = os.environ.get("KICAD_SYM_LIB_TABLE", DEFAULT_SYM_LIB_TABLE)
    table = tmpdir / "sym-lib-table"
    text = Path(table_tpl).read_text(encoding="utf-8")
    text = text.replace("${KICAD8_SYMBOL_DIR}", symbol_dir)
    table.write_text(text, encoding="utf-8")

    base = dst.stem
    pro = tmpdir / f"{base}.kicad_pro"
    pro.write_text(
        json.dumps({**MINIMAL_PRO, "meta": {"filename": f"{base}.kicad_pro", "version": 1}},
                   indent=2),
        encoding="utf-8",
    )
    return dst


def run_erc(sch_path: Path, kicad_cli: str = "", workdir: Path | None = None,
            include_warnings: bool = False) -> dict[str, Any]:
    """跑一次 ERC 并解析。返回 dict：

        { exit_code, report_path, total, by_type, by_severity, violations: [...] }

    `exit_code` 语义（B1 实测）：
        0  = 无违规
        5  = 有违规（因为传了 --exit-code-violations）
        3  = **原理图加载失败**（文件缺失或不可解析）→ 上层必须区分，不能当成「设计有错」
    """
    cli = find_kicad_cli(kicad_cli)
    if not cli:
        raise RuntimeError("找不到 kicad-cli；请设置 KICAD_CLI 环境变量或传 --kicad-cli")

    tmp_owner = workdir is None
    tmpdir = Path(tempfile.mkdtemp(prefix="erc_")) if tmp_owner else workdir  # type: ignore[arg-type]
    try:
        dst = make_workspace(sch_path, tmpdir, cli)
        report = tmpdir / "erc.json"
        cmd = [cli, "sch", "erc", "--format", "json", "--severity-all",
               "--exit-code-violations", "--output", str(report), str(dst)]
        proc = subprocess.run(cmd, capture_output=True, text=True,
                              encoding="utf-8", errors="replace")
        if not report.is_file():
            return {
                "exit_code": proc.returncode,
                "report_path": str(report),
                "total": 0,
                "by_type": {},
                "by_severity": {},
                "violations": [],
                "error": (proc.stderr or "")[-500:],
            }
        parsed = parse_report(report, include_warnings=include_warnings)
        parsed["exit_code"] = proc.returncode
        parsed["report_path"] = str(report)
        return parsed
    finally:
        if tmp_owner:
            shutil.rmtree(tmpdir, ignore_errors=True)


def _extract_ref_pin(item_desc: str) -> tuple[str, str, str]:
    """从违规 item 的描述里抽 (ref, pin, pin_name)。抽不到就返回空串。

    格式实测：`Symbol J1 引脚 3 [D+, 双向, 图线]`
    """
    if not item_desc:
        return ("", "", "")
    m = _PIN_ITEM_RE.search(item_desc)
    if not m:
        return ("", "", "")
    ref, pin, bracket = m.group(1), m.group(2), m.group(3) or ""
    pin_name = ""
    if bracket:
        # 括号内是逗号分隔：[名称, 类型, 形状]
        pin_name = bracket.split(",")[0].strip()
    return (ref, pin, pin_name)


def parse_report(report_path: Path, include_warnings: bool = False) -> dict[str, Any]:
    """解析 ERC JSON 报告，摊平出违规项（坑 ③：severity 过滤必须自己做）。"""
    data = json.loads(Path(report_path).read_text(encoding="utf-8"))
    violations: list[dict[str, Any]] = []
    for sheet in data.get("sheets", []):
        for v in sheet.get("violations", []):
            severity = v.get("severity") or ""
            if not include_warnings and severity != "error":
                continue
            items = []
            for it in v.get("items", []):
                desc = it.get("description") or ""
                ref, pin, pin_name = _extract_ref_pin(desc)
                label = ""
                lm = _LABEL_ITEM_RE.search(desc)
                if lm:
                    label = lm.group(1)
                items.append({
                    "description": desc,
                    "uuid": it.get("uuid"),
                    # 坑 ④：pos 坐标不可信（比 .rpt 小 100 倍），不作为定位依据
                    "ref": ref,
                    "pin": pin,
                    "pin_name": pin_name,
                    "label": label,
                })
            violations.append({
                "type": v.get("type"),
                "severity": severity,
                "description": v.get("description"),
                "items": items,
                "ref": items[0]["ref"] if items else "",
                "pin": items[0]["pin"] if items else "",
                "pin_name": items[0]["pin_name"] if items else "",
            })
    return {
        "kicad_version": data.get("kicad_version"),
        "coordinate_units": data.get("coordinate_units"),
        "total": len(violations),
        "by_type": dict(Counter(v["type"] for v in violations)),
        "by_severity": dict(Counter(v["severity"] for v in violations)),
        "violations": violations,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="parse_erc.py", description="ERC 报告解析器（B2）")
    ap.add_argument("--sch", required=True, help="待测 .kicad_sch")
    ap.add_argument("--kicad-cli", default="", help="kicad-cli 路径")
    ap.add_argument("--include-warnings", action="store_true", help="把 warning 也算进违规")
    ap.add_argument("--json-out", default="", help="解析结果写出路径")
    args = ap.parse_args(argv)

    sch = Path(args.sch)
    if not sch.is_file():
        print(f"[E-ERC] 原理图不存在: {sch}", file=sys.stderr)
        return 2
    try:
        result = run_erc(sch, args.kicad_cli, include_warnings=args.include_warnings)
    except Exception as exc:  # noqa: BLE001
        print(f"[E-ERC] {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2

    print(f"ERC 退出码={result['exit_code']}  违规={result['total']} 条  {result['by_type']}")
    for v in result["violations"][:20]:
        where = f" {v['ref']}.{v['pin']}" if v["ref"] else ""
        print(f"  [{v['severity']}] {v['type']}{where}: {v['description']}")
    if args.json_out:
        Path(args.json_out).write_text(
            json.dumps(result, ensure_ascii=False, indent=2, default=list), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
