"""test_json_to_sch.py — A2 自动化测试

跑法
----
    .venv/Scripts/python.exe scripts/test_json_to_sch.py

覆盖
----
1. 引脚三级解析（A2 计划 §4 步骤 1 的 6 条断言）
2. 布局栅格合规（§4 步骤 2）
3. 端到端生成 + ERC 零违规 + parity 完全一致（§4 步骤 5）
4. **ERC 零违规不得靠抑制规则** —— 生成的 .kicad_pro 里不许有 pin_to_pin / pin_not_connected 的降级
5. 幂等性：两次运行字节级完全一致
6. 错误契约：5 个坏样例的退出码 1/2/3/4/1，且失败后不残留半成品
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import layout as layout_mod  # noqa: E402
from pin_resolver import resolve_pin_numbers  # noqa: E402

PY = sys.executable
GOLDEN = REPO_ROOT / "examples" / "netlist_arduino_minimal.json"


def run_json_to_sch(*args: str) -> subprocess.CompletedProcess:
    cmd = [PY, str(REPO_ROOT / "scripts" / "json_to_sch.py"), *args]
    return subprocess.run(cmd, capture_output=True, text=True, cwd=str(REPO_ROOT))


class TestPinResolver(unittest.TestCase):
    """A2 决策 B：三级解析，各分支都要命中。"""

    def test_three_levels(self):
        cases = [
            ("MCU_Microchip_ATmega:ATmega328P-P", "GND", ["8", "22"]),  # ① alias
            ("Interface_USB:FT232RL", "GND", ["7", "18", "21"]),  # ① alias（3 脚同名）
            ("Interface_USB:FT232RL", "TEST", ["26"]),  # ② pin_map 兜底
            ("Device:FerriteBead", "1", ["1"]),  # ③ 动态符号库兜底
            ("Device:FerriteBead", "2", ["2"]),  # ③ 动态符号库兜底
            ("Device:R", "1", ["1"]),  # 无源件按号
        ]
        for lib_id, name, want in cases:
            with self.subTest(lib=lib_id, pin=name):
                got = resolve_pin_numbers(lib_id, name)
                self.assertEqual(sorted(got, key=_k), sorted(want, key=_k))

    def test_hidden_pin_is_found(self):
        """⚠️ 回归：ATmega 的 GND pin 22 在库里带 `hide` 后缀，正则漏掉会导致 parity 差 1 个连接点。"""
        pins = _symbol_pin_numbers("MCU_Microchip_ATmega:ATmega328P-P")
        self.assertIn("22", pins, "ATmega328P-P 应有 28 个引脚（含 hide 的 GND pin 22）")
        self.assertEqual(len(pins), 28)


def _k(n: str):
    try:
        return (0, float(n), "")
    except ValueError:
        return (1, 0.0, str(n))


def _symbol_pin_numbers(lib_id: str) -> list[str]:
    import symbol_lib

    return list(symbol_lib.symbol_pins(lib_id).keys())


class TestLayout(unittest.TestCase):
    def test_grid_snap(self):
        netlist = json.loads(GOLDEN.read_text(encoding="utf-8"))
        lay = layout_mod.plan_layout(netlist["components"])
        self.assertEqual(len(lay), 23)
        self.assertEqual(layout_mod.validate_grid(lay), [])

    def test_deterministic(self):
        netlist = json.loads(GOLDEN.read_text(encoding="utf-8"))
        a = layout_mod.plan_layout(netlist["components"])
        b = layout_mod.plan_layout(netlist["components"])
        self.assertEqual(a, b)


class TestEndToEnd(unittest.TestCase):
    """端到端：生成 → ERC 零违规 → parity 一致。"""

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="a2_test_"))
        cls.sch = cls.tmp / "out.kicad_sch"
        proc = run_json_to_sch(
            "--json", str(GOLDEN), "--out", str(cls.sch), "--format", "all", "--quiet"
        )
        cls.proc = proc
        if proc.returncode != 0:
            raise AssertionError(f"json_to_sch 失败 exit={proc.returncode}\n{proc.stdout}\n{proc.stderr}")
        cls.result = json.loads(proc.stdout)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_erc_zero_violations(self):
        erc = self.result["erc"]
        self.assertEqual(erc["violations"], 0, f"ERC 应零违规，实际: {erc.get('details')}")
        self.assertEqual(erc["exit_code"], 0)

    def test_erc_not_suppressed(self):
        """⚠️ 关键：ERC 零违规必须是真的，不能靠 .kicad_pro 降级规则。

        f3 参考产物的「零违规」是靠 `pin_to_pin: ignore` 压掉 4 条真实 error 得到的 ——
        答辩一旦被追问就穿帮。本实现不许出现这类抑制。
        """
        pro = json.loads((self.sch.parent / self.sch.with_suffix(".kicad_pro").name).read_text(encoding="utf-8"))
        sev = pro.get("erc", {}).get("rule_severities", {})
        for forbidden in ("pin_to_pin", "pin_not_connected", "pin_not_driven", "power_pin_not_driven"):
            self.assertNotIn(forbidden, sev, f"不得抑制 {forbidden}（自欺欺人）")
        # 只允许 ignore lib_symbol_issues（符号库版本提示噪声）
        for key in sev:
            self.assertIn(key, ("lib_symbol_issues",), f"出现未预期的规则抑制: {key}")

    def test_parity_pass(self):
        proc = subprocess.run(
            [PY, str(REPO_ROOT / "scripts" / "parity_check.py"), str(self.sch), str(GOLDEN)],
            capture_output=True,
            text=True,
            cwd=str(REPO_ROOT),
        )
        self.assertEqual(proc.returncode, 0, f"parity 应一致:\n{proc.stdout}\n{proc.stderr}")
        self.assertIn("PARITY PASS: 16 nets, 71 pin-level connections, 0 diffs", proc.stdout)

    def test_counts(self):
        s = self.result["stats"]
        self.assertEqual(s["components"], 23)
        self.assertEqual(s["nets"], 16)
        self.assertEqual(s["labels"], 27)
        self.assertEqual(s["no_connects"], 29)
        # PWR_FLAG 只挂 1 条轨（AVCC），其余轨已有 power_out 驱动
        self.assertEqual(s["pwr_flags"], 1)

    def test_idempotent(self):
        """两次运行字节级完全一致（确定性 UUID）。"""
        a = self.tmp / "a.kicad_sch"
        b = self.tmp / "b.kicad_sch"
        for out in (a, b):
            p = run_json_to_sch("--json", str(GOLDEN), "--out", str(out), "--format", "all", "--quiet", "--no-erc")
            self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(a.read_bytes(), b.read_bytes(), "两次输出应字节级一致")

    def test_no_connect_count(self):
        """未使用引脚的 no_connect 数 = 全部引脚 − 68 个已声明引脚展开。"""
        s = self.result["stats"]
        # 23 个元件共 140 引脚（展开同名多脚后），已声明 71 个连接点
        self.assertEqual(s["no_connects"], 29)


class TestErrorContract(unittest.TestCase):
    """5 个坏样例的退出码契约，且失败后不残留半成品。"""

    BAD = {
        "bad_missing_symbol": 1,
        "bad_unknown_symbol": 2,
        "bad_unresolvable_pin": 3,
        "bad_pin_conflict": 4,
        "bad_single_point_net": 1,
    }

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="a2_bad_"))
        cls.bad_dir = REPO_ROOT / "experiments" / "a2" / "badcases"
        if not cls.bad_dir.is_dir():
            _make_badcases(cls.bad_dir, GOLDEN)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_exit_codes(self):
        for name, want in self.BAD.items():
            with self.subTest(case=name):
                src = self.bad_dir / f"{name}.json"
                self.assertTrue(src.is_file(), f"缺少坏样例 {src}")
                out = self.tmp / f"{name}.kicad_sch"
                proc = run_json_to_sch("--json", str(src), "--out", str(out), "--format", "all")
                self.assertEqual(proc.returncode, want, f"{name} 期望 exit={want}，实际 {proc.returncode}\n{proc.stderr}")

    def test_no_partial_output(self):
        """失败时不得残留半成品文件（下游会无脑读输出目录）。"""
        for name in self.BAD:
            with self.subTest(case=name):
                src = self.bad_dir / f"{name}.json"
                out = self.tmp / f"{name}.kicad_sch"
                run_json_to_sch("--json", str(src), "--out", str(out), "--format", "all")
                self.assertFalse(out.exists(), f"{name} 失败后残留了 {out}")
                self.assertFalse(out.with_suffix(".kicad_pro").exists(), f"{name} 失败后残留了工程文件")


def _make_badcases(out_dir: Path, golden: Path) -> None:
    """生成 5 个坏样例（A2 计划 §4 步骤 3 的验收要求）。"""
    import copy

    out_dir.mkdir(parents=True, exist_ok=True)
    base = json.loads(golden.read_text(encoding="utf-8"))

    d = copy.deepcopy(base)
    del d["components"][3]["symbol"]
    (out_dir / "bad_missing_symbol.json").write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")

    d = copy.deepcopy(base)
    d["components"][3]["symbol"] = "Foo:BarNotExist"
    (out_dir / "bad_unknown_symbol.json").write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")

    d = copy.deepcopy(base)
    d["components"][0]["pins"].append({"number": "99", "name": "NO_SUCH_PIN_XYZ", "role": "io"})
    (out_dir / "bad_unresolvable_pin.json").write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")

    d = copy.deepcopy(base)
    d["nets"][0]["connections"].append({"ref": "U1", "pin": "RESET", "pin_number": "1"})
    (out_dir / "bad_pin_conflict.json").write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")

    d = copy.deepcopy(base)
    d["nets"][0]["connections"] = d["nets"][0]["connections"][:1]
    (out_dir / "bad_single_point_net.json").write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    unittest.main(verbosity=2)
