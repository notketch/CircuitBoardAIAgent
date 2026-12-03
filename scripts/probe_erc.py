"""
probe_erc.py — KiCad 8 ERC 行为探针（B1 调研的可复现脚本）

用途
----
一次性实测 KiCad 8.0.9 `kicad-cli sch erc` 的全部关键行为，产出 `experiments/b1/probe_report.json`。
B1 的调研结论（`docs/drc_notes.md`）全部以本脚本的输出为证据，B2 可直接复用其解析部分。

已实测并固化的结论（本脚本每次运行都会重新验证）
------------------------------------------------
1. `sch erc --format json` 可用，JSON 结构见 `docs/drc_notes.md` §3。
2. 退出码语义：0=成功无违规 / 3=**加载失败**（文件缺失或不可解析）/ 5=有违规（需 `--exit-code-violations`）。
3. **裸 `.kicad_sch`（无 `.kicad_pro`）会产生假的 `lib_symbol_issues` 告警**；补齐 `.kicad_pro` +
   项目级 `sym-lib-table`（绝对路径）后归零。
4. `--severity-*` **只影响控制台计数，不影响 JSON 内容**——过滤必须自己做。
5. JSON 的 `pos` 坐标比 `.rpt` 报告小 100 倍（KiCad 8.0.9 的单位换算问题）；
   `.rpt` 的坐标与 `.kicad_sch` 实际坐标一致。
6. `.kicad_pro` 的 `erc.rule_severities` 生效，可用来降噪。
7. `sch export netlist --format kicadxml` 可导出结构化网表 → 支撑「网表保真校验」。

用法
----
    python scripts/probe_erc.py                # 用默认黄金样例跑全部探针
    python scripts/probe_erc.py --sch <path>   # 指定待测原理图
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections import Counter

KICAD_CLI = os.environ.get("KICAD_CLI", r"D:\KiCad8\bin\kicad-cli.exe")
KICAD_SYMBOL_DIR = os.environ.get("KICAD_SYMBOL_DIR", r"D:/KiCad8/share/kicad/symbols")
SYM_LIB_TABLE_TEMPLATE = os.environ.get(
    "KICAD_SYM_LIB_TABLE", r"D:\KiCad8\share\kicad\template\sym-lib-table"
)

# 最小可用的 KiCad 8 工程文件。**缺了它，ERC 会报假的 lib_symbol_issues 告警。**
MINIMAL_PRO = {
    "board": {},
    "meta": {"filename": "probe.kicad_pro", "version": 1},
    "net_settings": {},
    "pcbnew": {},
    "schematic": {},
    "sheets": [],
    "text_variables": {},
}


def run_cli(args: list[str]) -> tuple[int, str]:
    """执行 kicad-cli，返回 (退出码, 合并输出)。"""
    proc = subprocess.run(
        [KICAD_CLI, *args], capture_output=True, text=True, encoding="utf-8", errors="replace"
    )
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def make_workspace(sch_path: str, tmpdir: str, with_project: bool = True) -> str:
    """把原理图复制到临时工作区，按需补齐 .kicad_pro 与 sym-lib-table。"""
    dst_sch = os.path.join(tmpdir, os.path.basename(sch_path))
    shutil.copy2(sch_path, dst_sch)

    if not with_project:
        return dst_sch

    # 项目级符号库表：模板里的 ${KICAD8_SYMBOL_DIR} 占位符在 CLI 环境下不会被解析，
    # 必须替换成绝对路径，否则符号库同样「找不到」。
    table = os.path.join(tmpdir, "sym-lib-table")
    with open(SYM_LIB_TABLE_TEMPLATE, encoding="utf-8") as f:
        text = f.read()
    text = text.replace("${KICAD8_SYMBOL_DIR}", KICAD_SYMBOL_DIR)
    with open(table, "w", encoding="utf-8") as f:
        f.write(text)

    base = os.path.basename(dst_sch).replace(".kicad_sch", "")
    pro = os.path.join(tmpdir, f"{base}.kicad_pro")
    with open(pro, "w", encoding="utf-8") as f:
        json.dump(MINIMAL_PRO, f, indent=2)
    return dst_sch


def parse_json_report(path: str) -> dict:
    """解析 ERC JSON 报告，摊平出所有违规项。"""
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    violations = []
    for sheet in data.get("sheets", []):
        for v in sheet.get("violations", []):
            violations.append(
                {
                    "type": v.get("type"),
                    "severity": v.get("severity"),
                    "description": v.get("description"),
                    "items": [
                        {
                            "description": it.get("description"),
                            "uuid": it.get("uuid"),
                            "pos": it.get("pos"),
                        }
                        for it in v.get("items", [])
                    ],
                }
            )
    return {
        "kicad_version": data.get("kicad_version"),
        "coordinate_units": data.get("coordinate_units"),
        "total": len(violations),
        "by_type": dict(Counter(v["type"] for v in violations)),
        "by_severity": dict(Counter(v["severity"] for v in violations)),
        "violations": violations,
    }


def probe(sch_path: str, workdir: str) -> dict:
    result: dict = {"schematic": sch_path, "kicad_cli": KICAD_CLI}

    # ── 探针 1：裸 .kicad_sch（无工程文件）────────────────────────────
    with tempfile.TemporaryDirectory(dir=workdir) as tmp:
        bare = make_workspace(sch_path, tmp, with_project=False)
        code, _ = run_cli(["sch", "erc", "--format", "json", "--severity-all",
                           "--output", os.path.join(tmp, "bare.json"), bare])
        report = os.path.join(tmp, "bare.json")
        result["bare_no_project"] = {
            "exit_code": code,
            "report_written": os.path.exists(report),
            "parsed": parse_json_report(report) if os.path.exists(report) else None,
        }

    # ── 探针 2：补齐 .kicad_pro + sym-lib-table ──────────────────────
    with tempfile.TemporaryDirectory(dir=workdir) as tmp:
        full = make_workspace(sch_path, tmp, with_project=True)
        code, _ = run_cli(["sch", "erc", "--format", "json", "--severity-all",
                           "--output", os.path.join(tmp, "full.json"), full])
        report = os.path.join(tmp, "full.json")
        result["with_project"] = {
            "exit_code": code,
            "report_written": os.path.exists(report),
            "parsed": parse_json_report(report) if os.path.exists(report) else None,
        }
        # 对照：.rpt 文本报告的坐标（用于验证 JSON 坐标的 100 倍问题）
        rpt = os.path.join(tmp, "full.rpt")
        run_cli(["sch", "erc", "--severity-all", "--output", rpt, full])
        result["with_project"]["rpt_first_lines"] = (
            open(rpt, encoding="utf-8").read().splitlines()[:8] if os.path.exists(rpt) else []
        )

    # ── 探针 3：退出码语义 ───────────────────────────────────────────
    with tempfile.TemporaryDirectory(dir=workdir) as tmp:
        full = make_workspace(sch_path, tmp, with_project=True)
        code_viol, _ = run_cli(["sch", "erc", "--format", "json", "--severity-all",
                                "--exit-code-violations", "--output", os.path.join(tmp, "a.json"), full])
        code_plain, _ = run_cli(["sch", "erc", "--format", "json", "--severity-all",
                                 "--output", os.path.join(tmp, "b.json"), full])
        code_missing, _ = run_cli(["sch", "erc", "--format", "json", "--severity-all",
                                   "--output", os.path.join(tmp, "c.json"),
                                   os.path.join(tmp, "definitely_missing.kicad_sch")])
        result["exit_codes"] = {
            "with_exit_code_flag": code_viol,
            "without_exit_code_flag": code_plain,
            "missing_file": code_missing,
        }

    # ── 探针 4：severity 过滤是否作用于 JSON ─────────────────────────
    with tempfile.TemporaryDirectory(dir=workdir) as tmp:
        full = make_workspace(sch_path, tmp, with_project=True)
        out = os.path.join(tmp, "sev.json")
        code, stdout = run_cli(["sch", "erc", "--format", "json", "--severity-error",
                                "--output", out, full])
        console_line = next((ln for ln in stdout.splitlines() if "违规" in ln), "")
        result["severity_filter"] = {
            "exit_code": code,
            "console_summary": console_line.strip(),
            "parsed": parse_json_report(out) if os.path.exists(out) else None,
        }

    # ── 探针 5：erc.rule_severities 降噪是否生效 ─────────────────────
    with tempfile.TemporaryDirectory(dir=workdir) as tmp:
        full = make_workspace(sch_path, tmp, with_project=True)
        pro = full.replace(".kicad_sch", ".kicad_pro")
        with open(pro, encoding="utf-8") as f:
            proj = json.load(f)
        proj["erc"] = {"rule_severities": {"lib_symbol_issues": "ignore"}}
        with open(pro, "w", encoding="utf-8") as f:
            json.dump(proj, f, indent=2)
        out = os.path.join(tmp, "rule.json")
        run_cli(["sch", "erc", "--format", "json", "--severity-all", "--output", out, full])
        result["rule_severities"] = parse_json_report(out) if os.path.exists(out) else None

    # ── 探针 6：网表导出（parity 校验的原料）────────────────────────
    with tempfile.TemporaryDirectory(dir=workdir) as tmp:
        full = make_workspace(sch_path, tmp, with_project=True)
        out = os.path.join(tmp, "net.xml")
        code, _ = run_cli(["sch", "export", "netlist", "--format", "kicadxml", "--output", out, full])
        nets = []
        if os.path.exists(out):
            import xml.etree.ElementTree as ET

            root = ET.parse(out).getroot()
            for net in root.findall(".//net"):
                nets.append(
                    {
                        "name": net.get("name"),
                        "nodes": [[n.get("ref"), n.get("pin")] for n in net.findall("./node")],
                    }
                )
        result["netlist_export"] = {"exit_code": code, "net_count": len(nets), "nets": nets}

    return result


def main() -> int:
    ap = argparse.ArgumentParser(description="KiCad 8 ERC 行为探针")
    ap.add_argument(
        "--sch",
        default=r"experiments\m3_artifacts\golden_v11.kicad_sch",
        help="待测 .kicad_sch 路径",
    )
    ap.add_argument("--out", default=r"experiments\b1\probe_report.json", help="报告输出路径")
    args = ap.parse_args()

    if not os.path.exists(KICAD_CLI):
        print(f"[FAIL] 找不到 kicad-cli: {KICAD_CLI}", file=sys.stderr)
        return 2
    if not os.path.exists(args.sch):
        print(f"[FAIL] 找不到原理图: {args.sch}", file=sys.stderr)
        return 2

    workdir = os.path.dirname(os.path.abspath(args.out))
    os.makedirs(workdir, exist_ok=True)

    report = probe(os.path.abspath(args.sch), workdir)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    # 控制台摘要
    print("=" * 68)
    print(f"原理图 : {args.sch}")
    print(f"KiCad  : {report['with_project']['parsed']['kicad_version'] if report['with_project']['parsed'] else '?'}")
    print("-" * 68)
    bare = report["bare_no_project"]["parsed"]
    full = report["with_project"]["parsed"]
    if bare and full:
        print(f"[坑1] 无工程文件 : {bare['total']} 条   |  补齐工程文件 : {full['total']} 条")
    print(f"[坑2] 退出码语义 : {report['exit_codes']}")
    if report["severity_filter"]["parsed"]:
        sf = report["severity_filter"]
        print(f"[坑3] severity 过滤: 控制台「{sf['console_summary']}」 vs JSON 内 {sf['parsed']['total']} 条")
    print(f"[坑4] 网表导出   : {report['netlist_export']['net_count']} 个网络")
    print("=" * 68)
    print(f"完整报告已写入: {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
