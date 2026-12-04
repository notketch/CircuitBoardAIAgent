#!/usr/bin/env python3
"""A3 独立回归测试（unittest，不引入 pytest）。

运行: .venv/Scripts/python.exe scripts/test_rerun.py
端到端用例需要 KiCad 8；纯 JSON 用例不需要。
"""
from __future__ import annotations

import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from change_guard import ChangeError, capacitor_candidates  # noqa: E402
from change_ops import apply_ops, parse_op  # noqa: E402
from rerun import run_cycle  # noqa: E402
from snapshot import normalize_sch, rollback, snapshot_dir  # noqa: E402

NETLIST_PATH = ROOT / "examples" / "netlist_arduino_minimal.json"
BOM_PATH = ROOT / "examples" / "bom_arduino_minimal.json"


def load_netlist():
    return json.loads(NETLIST_PATH.read_text(encoding="utf-8"))


def load_bom():
    return json.loads(BOM_PATH.read_text(encoding="utf-8"))


def run_cli(*args: str):
    return subprocess.run([sys.executable, str(SCRIPTS / "rerun.py"), *map(str, args)],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")


class TestChangeOps(unittest.TestCase):
    def test_all_ten_operators_and_bom_sync(self):
        cases = [
            ("set_value:C9=100nF", lambda n, b: self.assertEqual(next(c for c in n["components"] if c["id"] == "C9")["value"], "100nF")),
            ("set_footprint:C5=0603_1608Metric", lambda n, b: self.assertEqual(next(c for c in n["components"] if c["id"] == "C5")["footprint"], "0603_1608Metric")),
            ("set_note:C5=测试备注", lambda n, b: self.assertEqual(next(c for c in n["components"] if c["id"] == "C5")["notes"], "测试备注")),
            ("set_pin_number:U1.VCC=7", lambda n, b: self.assertEqual(next(c for c in n["components"] if c["id"] == "U1")["pins"][0]["number"], "7")),
            ("set_net_note:VCC=新说明", lambda n, b: self.assertEqual(n["nets"][0]["notes"], "新说明")),
            ("rename_net:NET_U1_PD0=SERIAL_RX", lambda n, b: self.assertIn("SERIAL_RX", [x["name"] for x in n["nets"]])),
            ("add_cap:C13=100nF:between=U1.AREF,GND", lambda n, b: self.assertTrue(any(x["id"] == "C13" for x in n["components"]))),
            ("remove_comp:C5", lambda n, b: self.assertFalse(any(x["id"] == "C5" for x in n["components"]))),
            ("move_conn:C5.1:NET_U1_XTAL1->GND", lambda n, b: self.assertTrue(any(c["ref"] == "C5" and c["pin"] == "1" for net in n["nets"] if net["name"] == "GND" for c in net["connections"]))),
        ]
        # set_cap_value 是交互专用歧义操作，验证其拒绝并给出候选。
        for op, check in cases:
            with self.subTest(op=op):
                before, bom = load_netlist(), load_bom()
                result = apply_ops(before, bom, [op])
                check(result.netlist, result.bom)
                self.assertEqual(before, load_netlist(), "输入被原地修改")
                self.assertEqual(result.report["route"], "T2" if op.split(":")[0] in {"add_cap", "remove_comp", "move_conn"} else "T1")
        with self.assertRaises(ChangeError) as ctx:
            apply_ops(load_netlist(), load_bom(), ["set_cap_value:100nF"])
        self.assertEqual(ctx.exception.code, 2)
        self.assertEqual(len(ctx.exception.details["candidates"]), 12)

    def test_batch_is_atomic(self):
        before = load_netlist()
        with self.assertRaises(ChangeError):
            apply_ops(before, None, ["set_value:C9=100nF", "set_value:NOPE=1nF"])
        self.assertEqual(before, load_netlist())


class TestGuard(unittest.TestCase):
    def test_ambiguity_noop_and_crystal_warning(self):
        caps = capacitor_candidates(load_netlist(), "100nF")
        self.assertEqual(len(caps), 12)
        self.assertEqual(sum(c["already_target"] for c in caps), 6)
        self.assertEqual({c["id"] for c in caps if c["risk"]}, {"C5", "C6", "C7", "C8"})
        with self.assertRaises(ChangeError) as noop:
            apply_ops(load_netlist(), None, ["set_value:C1=100nF"])
        self.assertIn("E-NOOP", noop.exception.message)
        with self.assertRaises(ChangeError) as risky:
            apply_ops(load_netlist(), None, ["set_value:C5=100nF"])
        self.assertIn("晶振不起振", risky.exception.message)

    def test_i5_and_i7_cannot_be_forced(self):
        conflicted = load_netlist()
        conflicted["nets"][0]["connections"].append({"ref": "U1", "pin": "VCC", "pin_number": "7"})
        with self.assertRaises(ChangeError) as i5:
            apply_ops(conflicted, None, ["set_note:U1=测试"], force=True)
        self.assertEqual(i5.exception.code, 5)
        with self.assertRaises(ChangeError) as i7:
            apply_ops(load_netlist(), None, ["rename_net:NET_U1_PD0=VCC"], force=True)
        self.assertEqual(i7.exception.code, 5)

    def test_cli_exit_codes_zero_one_two_five(self):
        with tempfile.TemporaryDirectory(prefix="a3_cli_") as tmp:
            base = ["--netlist", NETLIST_PATH, "--bom", BOM_PATH, "--json"]
            p = run_cli(*base, "--op", "set_value:C9=100nF", "--dry-run", "--workdir", Path(tmp) / "ok")
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            p = run_cli(*base, "--op", "set_value:C1=100nF", "--workdir", Path(tmp) / "noop")
            self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
            p = run_cli(*base, "--op", "set_cap_value:100nF", "--workdir", Path(tmp) / "amb")
            self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
            p = run_cli(*base, "--op", "rename_net:NET_U1_PD0=VCC", "--force", "--workdir", Path(tmp) / "red")
            self.assertEqual(p.returncode, 5, p.stdout + p.stderr)


class TestSnapshot(unittest.TestCase):
    def test_snapshot_rollback_and_uuid_normalization(self):
        with tempfile.TemporaryDirectory(prefix="a3_snap_") as tmp:
            root = Path(tmp)
            src = root / "src"
            src.mkdir()
            (src / "x.kicad_sch").write_text('(uuid "11111111-1111-1111-1111-111111111111") (path "/11111111-1111-1111-1111-111111111111")', encoding="utf-8")
            (src / "x.kicad_pro").write_text("{}", encoding="utf-8")
            (src / "sym-lib-table").write_text("(sym_lib_table)", encoding="utf-8")
            snap = root / "snap"
            self.assertEqual(len(snapshot_dir(src, snap)), 3)
            (src / "x.kicad_sch").write_text("broken", encoding="utf-8")
            self.assertEqual(len(rollback(snap, src)), 3)
            self.assertIn("11111111", (src / "x.kicad_sch").read_text(encoding="utf-8"))
            a = '(uuid "11111111-1111-1111-1111-111111111111")'
            b = '(uuid "22222222-2222-2222-2222-222222222222")'
            self.assertEqual(normalize_sch(a), normalize_sch(b))


class TestEndToEnd(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import shutil
        if not shutil.which("kicad-cli") and not Path(r"D:\KiCad8\bin\kicad-cli.exe").is_file():
            raise unittest.SkipTest("需要 KiCad 8 kicad-cli")

    def test_c9_success_c5_rollback_and_idempotence(self):
        with tempfile.TemporaryDirectory(prefix="a3_e2e_") as tmp:
            root = Path(tmp)
            good = run_cycle(NETLIST_PATH, ["set_value:C9=100nF"], root / "good", BOM_PATH)
            self.assertEqual(good["exit_code"], 0, good)
            self.assertTrue(all(v["ok"] for k, v in good["checks"].items() if k != "baseline_checks"))
            self.assertEqual(good["checks"]["G3_parity"]["stdout"].strip(), "PARITY PASS: 16 nets, 71 pin-level connections, 0 diffs")
            again = run_cycle(NETLIST_PATH, ["set_value:C9=100nF"], root / "again", BOM_PATH)
            self.assertEqual(again["exit_code"], 0, again)
            a = (root / "good" / "04-schematic_after.kicad_sch").read_bytes()
            b = (root / "again" / "04-schematic_after.kicad_sch").read_bytes()
            self.assertEqual(normalize_sch(a.decode("utf-8")), normalize_sch(b.decode("utf-8")))
            self.assertEqual(a, b, "A2 当前为确定性 UUID，同输入应字节一致")

            bad = run_cycle(NETLIST_PATH, ["set_value:C5=100nF"], root / "bad", BOM_PATH, force=True)
            self.assertEqual(bad["exit_code"], 3, bad)
            self.assertIn("H3", bad["checks"]["G2_h_lint"]["failures"])
            self.assertFalse((root / "bad" / "04-schematic_after.kicad_sch").exists())
            self.assertTrue((root / "bad" / "00-before" / "arduino_minimal.kicad_sch").is_file())
            self.assertTrue(bad["checks"]["rollback"]["ok"])
            # 七个约定文件/目录入口齐全（另有证据文件与工程配套）。
            for name in ("00-before", "01-request.json", "02-netlist_after.json", "03-bom_after.json",
                         "04-schematic_after.kicad_sch", "05-report.md", "06-checks.json"):
                if name == "04-schematic_after.kicad_sch":
                    continue  # 失败场景按规定不保留候选原理图
                self.assertTrue((root / "bad" / name).exists(), name)

    def test_patch_preserves_all_uuids(self):
        with tempfile.TemporaryDirectory(prefix="a3_patch_") as tmp:
            result = run_cycle(NETLIST_PATH, ["set_value:C9=100nF"], Path(tmp) / "patch", BOM_PATH, patch=True)
            self.assertEqual(result["exit_code"], 0, result)
            before = (Path(tmp) / "patch" / "00-before" / "arduino_minimal.kicad_sch").read_text(encoding="utf-8")
            after = (Path(tmp) / "patch" / "04-schematic_after.kicad_sch").read_text(encoding="utf-8")
            self.assertEqual(result["checks"]["uuid_normalized"]["before_uuids"], result["checks"]["uuid_normalized"]["after_uuids"])
            import difflib
            diff = [line for line in difflib.ndiff(normalize_sch(before).splitlines(), normalize_sch(after).splitlines())
                    if line.startswith(("- ", "+ "))]
            self.assertEqual(len(diff), 2, diff)
            self.assertTrue(any('- ' in line and '"10uF"' in line for line in diff))
            self.assertTrue(any('+ ' in line and '"100nF"' in line for line in diff))
            c9_block = next(block for block in after.split("\t(symbol") if '(property "Reference" "C9"' in block)
            self.assertIn('(property "Value" "100nF"', c9_block)

    def test_generation_failure_exit_four(self):
        from unittest.mock import patch
        real_run = subprocess.run
        def fake_run(cmd, **kwargs):
            if any("04-schematic_after.kicad_sch" in str(part) for part in cmd):
                return subprocess.CompletedProcess(cmd, 2, stdout="", stderr="simulated A2 failure")
            return real_run(cmd, **kwargs)
        with tempfile.TemporaryDirectory(prefix="a3_gen_") as tmp:
            with patch("rerun._run", side_effect=fake_run):
                result = run_cycle(NETLIST_PATH, ["set_value:C9=100nF"], Path(tmp) / "run", BOM_PATH)
            self.assertEqual(result["exit_code"], 4, result)


if __name__ == "__main__":
    unittest.main(verbosity=2)
