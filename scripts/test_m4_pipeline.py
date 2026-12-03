#!/usr/bin/env python3
"""Offline regression tests for the M4 integration layer."""
from __future__ import annotations

import copy
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from pipeline.gates import (  # noqa: E402
    ensure_project_file, find_kicad_cli, parity_report, run_c_gate,
    run_fallback_check, run_h_gate,
)
from main import apply_modification  # noqa: E402


# Tracked fixtures only: these two are byte-identical to the ones under
# experiments/b1/ but live in Git, so the regression suite runs on a fresh
# clone without branch B's in-progress files.
GOLDEN_SCH = ROOT / "experiments/m3_artifacts/golden_v11.kicad_sch"
CLEAN_SCH = ROOT / "experiments/a1/pipeline_wired_k8.kicad_sch"


class M4PipelineTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.golden = json.loads((ROOT / "examples/netlist_arduino_minimal.json").read_text(encoding="utf-8"))
        cls.bom = json.loads((ROOT / "examples/bom_arduino_minimal.json").read_text(encoding="utf-8"))

    def test_golden_passes_both_gates(self):
        self.assertTrue(run_c_gate(self.golden, self.bom)["ok"])
        self.assertTrue(run_h_gate(self.golden)["ok"])

    def test_c9_change_is_safe(self):
        changed, change = apply_modification(self.golden, "把 C9 换成 100nF")
        self.assertEqual(change["old"], "10uF")
        self.assertEqual(change["new"], "100nF")
        self.assertTrue(run_c_gate(changed, self.bom)["ok"])
        self.assertTrue(run_h_gate(changed)["ok"])

    def test_c5_change_is_rejected_by_h3(self):
        changed, _ = apply_modification(self.golden, "把 C5 换成 100nF")
        c_gate = run_c_gate(changed, self.bom)
        h_gate = run_h_gate(changed)
        self.assertTrue(c_gate["ok"], "C-Lint should miss the crystal load-cap error")
        self.assertFalse(h_gate["ok"])
        self.assertIn("H3", {item["rule_id"] for item in h_gate["failures"]})

    def test_golden_parity_is_diff_with_expected_counts(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            sch = tmp_path / "golden.kicad_sch"
            shutil.copy2(GOLDEN_SCH, sch)
            ensure_project_file(sch)
            result = run_fallback_check(self.golden, sch, tmp_path)
            parity = result["parity"]
            self.assertEqual(result["exit_code"], 5)
            self.assertEqual(parity["status"], "DIFF")
            self.assertEqual((parity["lost"], parity["extra"], parity["dangling"]), (5, 1, 71))
            self.assertEqual(parity["actual_multi_pin_points"], 29)
            # 源侧已按同名多引脚展开（M2 决策 A 规则 2）：
            # U1.GND → 8+22、U2.GND → 7+18+21，68 个 JSON 连接点展开后 = 71 个引脚级连接点。
            self.assertEqual(parity["expected_pin_points"], 71)

    def test_parity_extra_is_split_into_two_buckets(self):
        """extra 必须分两档：extra-misconnect（真缺陷，阻断 PASS）与 extra-geometry（几何副作用，不阻断）。

        黄金图的 `Net-(U1-GND-Pad22)` 属 extra-geometry ——
        U1.22[GND] 与 U1.8[GND] 在 ATmega328P-P 符号里坐标完全相同 (25.40, 63.50)，
        KiCad 导出器同址合并所致，**不是生成器误连**，A 支线修不了也不该修。
        """
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            sch = tmp_path / "golden.kicad_sch"
            shutil.copy2(GOLDEN_SCH, sch)
            ensure_project_file(sch)
            result = run_fallback_check(self.golden, sch, tmp_path)
            parity = result["parity"]
            self.assertIn("extra_misconnect", parity)
            self.assertIn("extra_geometry", parity)
            self.assertEqual(parity["extra"], parity["extra_misconnect"] + parity["extra_geometry"])
            # 黄金图唯一的 extra 是几何副作用，不是误连
            self.assertEqual(parity["extra_misconnect"], 0)
            self.assertEqual(parity["extra_geometry"], 1)

    def test_clean_fixture_passes_erc_and_parity(self):
        try:
            find_kicad_cli()
        except Exception as exc:
            self.skipTest(str(exc))
        fixture = json.loads((ROOT / "experiments/m4/fixtures/rc_netlist.json").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            # Copy the fixture into the run directory and let ensure_project_file()
            # generate the KiCad 8 project file, so ERC sees a self-contained
            # project context without depending on branch B's in-progress files.
            sch = tmp_path / "pipeline_wired_k8.kicad_sch"
            shutil.copy2(CLEAN_SCH, sch)
            ensure_project_file(sch)
            result = run_fallback_check(fixture, sch, tmp_path)
            self.assertTrue(result["ok"])
            self.assertEqual(result["erc"]["total"], 0)
            self.assertEqual(result["parity"]["status"], "PASS")

    def test_rerun_cli_rolls_back_without_touching_old_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            old = tmp_path / "old"
            old.mkdir()
            shutil.copy2(ROOT / "examples/netlist_arduino_minimal.json", old / "netlist.json")
            shutil.copy2(ROOT / "examples/bom_arduino_minimal.json", old / "bom.json")
            before = (old / "netlist.json").read_bytes()
            new = tmp_path / "new"
            proc = subprocess.run([
                sys.executable, str(SCRIPTS / "main.py"), "--rerun", str(old),
                "--modify", "把 C5 换成 100nF", "--stage", "netlist", "--out", str(new),
            ], capture_output=True, text=True, encoding="utf-8", errors="replace")
            self.assertEqual(proc.returncode, 5, proc.stderr)
            self.assertEqual((old / "netlist.json").read_bytes(), before)
            self.assertEqual(json.loads((new / "rollback.json").read_text(encoding="utf-8"))["status"], "ROLLED_BACK")
            rejected = json.loads((new / "netlist.rejected.json").read_text(encoding="utf-8"))
            self.assertEqual(next(c["value"] for c in rejected["components"] if c["id"] == "C5"), "100nF")


if __name__ == "__main__":
    unittest.main(verbosity=2)
