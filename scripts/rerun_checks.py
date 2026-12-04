"""A3 回归闸门：G1 C-Lint / G2 H-Lint / G3 parity / G4 ERC + BOM 一致性。"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"


def _find_cli() -> str:
    env = os.environ.get("KICAD_CLI")
    candidates = [env, r"D:\KiCad8\bin\kicad-cli.exe", r"D:\KiCad\bin\kicad-cli.exe", shutil.which("kicad-cli")]
    return next((c for c in candidates if c and (Path(c).is_file() or shutil.which(c))), "")


def _run(cmd: list[str]) -> dict[str, Any]:
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return {"command": cmd, "exit": proc.returncode, "stdout": proc.stdout, "stderr": proc.stderr}


def run_checks(netlist_path: Path, bom_path: Path | None, sch_path: Path | None,
               run_dir: Path, dry_run: bool = False) -> dict[str, Any]:
    checks: dict[str, Any] = {}
    py = sys.executable

    def record(key: str, ok: bool, **kwargs: Any) -> bool:
        checks[key] = {"ok": bool(ok), **kwargs}
        return bool(ok)

    # G1：冻结校验器的 CLI 是唯一入口。
    cmd = [py, str(SCRIPTS / "check_netlist.py"), "--json", str(netlist_path), "--json-out", str(run_dir / "G1-c-lint.json")]
    if bom_path:
        cmd += ["--bom", str(bom_path)]
    proc = _run(cmd)
    if not record("G1_c_lint", proc["exit"] == 0, verdict="ALL PASS" if proc["exit"] == 0 else "FAIL", **proc):
        return checks

    # G2：H-Lint 只有目录入口，复制为 .raw.txt 后扫描，临时目录自动清理。
    with tempfile.TemporaryDirectory(prefix="a3_hlint_") as tmp:
        tmpdir = Path(tmp)
        shutil.copy2(netlist_path, tmpdir / "case.raw.txt")
        proc = _run([py, str(SCRIPTS / "hlint.py"), "--dir", str(tmpdir),
                     "--out", str(run_dir / "G2-h-lint.csv")])
    if proc["exit"] != 0:
        return record("G2_h_lint", False, exit=proc["exit"], error="H-Lint 运行失败", **proc)
    # CSV 是稳定产物；消息通过直接调用冻结规则函数提取，不复制规则实现。
    import hlint
    scan = hlint.scan_file(netlist_path)
    if scan is None:
        return record("G2_h_lint", False, passed=0, total=1, failures=["无法解析 H-Lint 输入"])
    if not record("G2_h_lint", scan["h_ok"], passed=0 if scan["h_err"] else 1, total=1,
                  failures=scan["h_msgs"], **proc):
        return checks

    # BOM 值一致性是独立断言（C-Lint 的 I2 不比对 value）。
    if bom_path:
        netlist = json.loads(netlist_path.read_text(encoding="utf-8"))
        bom = json.loads(bom_path.read_text(encoding="utf-8"))
        nv = {c["id"]: c.get("value") for c in netlist["components"]}
        bv = {c["id"]: c.get("value") for c in bom["components"]}
        mismatches = [{"id": k, "netlist": v, "bom": bv.get(k)} for k, v in nv.items() if v != bv.get(k)]
        if not record("bom_value_sync", not mismatches, mismatches=mismatches):
            return checks

    if dry_run:
        record("G3_parity", True, skipped=True, reason="--dry-run 不生成原理图")
        record("G4_erc", True, skipped=True, reason="--dry-run 不生成原理图")
        return checks
    if sch_path is None or not sch_path.is_file():
        return record("G3_parity", False, error="原理图不存在")

    cli = _find_cli()
    if not cli:
        return record("G3_parity", False, error="找不到 kicad-cli")
    proc = _run([py, str(SCRIPTS / "parity_check.py"), str(sch_path), str(netlist_path)])
    if not record("G3_parity", proc["exit"] == 0, **proc):
        return checks

    erc_path = run_dir / "G4-erc.json"
    proc = _run([cli, "sch", "erc", "--format", "json", "--exit-code-violations",
                 "--output", str(erc_path), str(sch_path)])
    types: dict[str, int] = {}
    if erc_path.is_file():
        data = json.loads(erc_path.read_text(encoding="utf-8"))
        for sheet in data.get("sheets", []):
            for violation in sheet.get("violations", []):
                key = violation.get("type", "unknown")
                types[key] = types.get(key, 0) + 1
    record("G4_erc", proc["exit"] == 0 and types.get("pin_not_connected", 0) == 0
           and types.get("endpoint_off_grid", 0) == 0,
           pin_not_connected=types.get("pin_not_connected", 0),
           endpoint_off_grid=types.get("endpoint_off_grid", 0), by_type=types, **proc)
    return checks


def checks_passed(checks: dict[str, Any]) -> bool:
    return bool(checks) and all(item.get("ok") for item in checks.values())
