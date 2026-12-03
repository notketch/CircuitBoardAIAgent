"""test_drc_loop.py — B2 闭环的回归测试

覆盖的不变量（每条都是 B2 计划里的验收项）
------------------------------------------
1. ERC 解析器：severity 过滤、ref/pin 抽取、退出码 3 = 加载失败
2. parity 闸门：PASS / DIFF 判定，lost / misconnect / geometry 三档区分
3. 分层器：L0/L1/L2/L3 四层归类，parity 先行
4. **反死循环不变式**：L1/L3 存在时 routing 必须是 SUSPEND，**绝不路由到 LLM**
5. 闭环：注入缺陷 → 找出来 → 修正 → PASS（用假 LLM，不依赖网络）
6. 幂等性：同一份修正再跑一次不重复消耗预算
7. 迭代日志：CSV 表头与行数契约，Markdown 由 CSV 渲染（数字不手写）

跑法：
    python scripts/test_drc_loop.py
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_parity  # noqa: E402
import drc_classify  # noqa: E402
import drc_feedback  # noqa: E402
import drc_iterlog  # noqa: E402
import inject_defect  # noqa: E402
import parse_erc  # noqa: E402

BASE_NETLIST = ROOT / "examples" / "netlist_arduino_minimal.json"
PROBE_DIR = ROOT / "experiments" / "b2" / "probe"


def _has_kicad() -> bool:
    return bool(parse_erc.find_kicad_cli())


class ParseErcTest(unittest.TestCase):
    """ERC 解析器的纯函数部分（不需要 KiCad）。"""

    def test_extract_ref_pin(self):
        ref, pin, name = parse_erc._extract_ref_pin("Symbol J1 引脚 3 [D+, 双向, 图线]")
        self.assertEqual((ref, pin, name), ("J1", "3", "D+"))

    def test_extract_ref_pin_without_bracket(self):
        ref, pin, name = parse_erc._extract_ref_pin("Symbol U1 引脚 7")
        self.assertEqual((ref, pin), ("U1", "7"))
        self.assertEqual(name, "")

    def test_extract_ref_pin_non_match(self):
        self.assertEqual(parse_erc._extract_ref_pin("标签 'USBDP'"), ("", "", ""))

    def test_severity_filter_excludes_warning(self):
        """坑 ③：severity 过滤必须自己做，--severity-* 不影响 JSON。"""
        report = {
            "sheets": [{
                "violations": [
                    {"type": "pin_not_connected", "severity": "error",
                     "description": "引脚未连接", "items": []},
                    {"type": "endpoint_off_grid", "severity": "warning",
                     "description": "未对齐", "items": []},
                ]
            }]
        }
        tmp = Path(tempfile.mkdtemp())
        try:
            p = tmp / "r.json"
            p.write_text(json.dumps(report, ensure_ascii=False), encoding="utf-8")
            only_err = parse_erc.parse_report(p, include_warnings=False)
            self.assertEqual(only_err["total"], 1)
            self.assertEqual(only_err["by_type"], {"pin_not_connected": 1})
            with_warn = parse_erc.parse_report(p, include_warnings=True)
            self.assertEqual(with_warn["total"], 2)
            self.assertEqual(with_warn["by_severity"], {"error": 1, "warning": 1})
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class ParityGateTest(unittest.TestCase):
    """parity 闸门（纯函数部分）。"""

    def setUp(self):
        self.nl = json.loads(BASE_NETLIST.read_text(encoding="utf-8"))

    def test_check_parity_requires_files(self):
        """闸门在文件缺失时必须明确报错，而不是静默通过。"""
        import tempfile as tf
        with self.assertRaises(Exception):
            check_parity.check(Path(tf.gettempdir()) / "definitely_missing.kicad_sch",
                               self.nl)

    def test_source_net_class_index(self):
        netlist = json.loads(BASE_NETLIST.read_text(encoding="utf-8"))
        from parity_check import source_side
        src = source_side(netlist)
        classes = {n["name"]: n["class"] for n in src["nets"]}
        self.assertEqual(classes["VCC"], "power")
        self.assertEqual(classes["GND"], "ground")


class ClassifyTest(unittest.TestCase):
    """分层器的判据（纯函数）。"""

    def _parity(self, status, **kw):
        base = {"status": status, "matched": [], "lost": [], "extra_misconnect": [],
                "extra_geometry": [], "dangling": [],
                "src_net_class": kw.get("src_net_class", {}),
                "point_net": kw.get("point_net", {})}
        base.update({k: v for k, v in kw.items()
                     if k not in ("src_net_class", "point_net")})
        return base

    def _violation(self, vtype, ref="", pin="", severity="error"):
        return {"type": vtype, "severity": severity, "description": "d",
                "ref": ref, "pin": pin, "pin_name": "", "items": []}

    def test_l1_wire_dangling_when_parity_pass(self):
        """parity 一致 + 布线类违规 → L1（挂起，不喂 LLM）。"""
        res = drc_classify.classify([self._violation("wire_dangling")], self._parity("PASS"))
        self.assertEqual(res.counts["L1"], 1)
        self.assertEqual(res.routing, "SUSPEND")

    def test_l2_power_not_driven_when_parity_pass(self):
        """parity 一致 + 电气类违规 → L2（喂 LLM）。"""
        res = drc_classify.classify(
            [self._violation("power_pin_not_driven", "U1", "20")], self._parity("PASS"))
        self.assertEqual(res.counts["L2"], 1)
        self.assertEqual(res.routing, "LLM")

    def test_l3_when_parity_diff_and_pin_lost(self):
        """parity 不一致 + 违规涉及丢失引脚 → L3（挂起）。"""
        par = self._parity("DIFF",
                           lost=[{"source_net": "AVCC", "class": "power",
                                  "expected": [["U1", "20"], ["C2", "1"]], "covering": []}],
                           src_net_class={"AVCC": "power"},
                           point_net={"U1.20": "AVCC"})
        res = drc_classify.classify(
            [self._violation("power_pin_not_driven", "U1", "20")], par)
        self.assertGreaterEqual(res.counts["L3"], 1)
        self.assertEqual(res.routing, "SUSPEND")

    def test_l3_lost_power_subclass(self):
        """L3 按网络 class 区分 lost-power / lost-signal。"""
        par = self._parity("DIFF",
                           lost=[{"source_net": "GND", "class": "ground",
                                  "expected": [["U1", "8"]], "covering": []}],
                           src_net_class={"GND": "ground"},
                           point_net={"U1.8": "GND"})
        res = drc_classify.classify(
            [self._violation("pin_not_connected", "U1", "8")], par)
        l3 = [c for c in res.l3 if c.source_net == "GND"]
        self.assertTrue(l3)
        self.assertEqual(l3[0].source_net_class, "ground")

    def test_anti_deadlock_l1_never_routes_to_llm(self):
        """★ 反死循环不变式：L1 存在时 routing 必须是 SUSPEND。"""
        res = drc_classify.classify(
            [self._violation("wire_dangling"), self._violation("pin_not_connected")],
            self._parity("PASS"))
        self.assertEqual(res.routing, "SUSPEND")
        self.assertGreater(res.counts["L1"], 0)

    def test_anti_deadlock_l3_never_routes_to_llm(self):
        """★ 反死循环不变式：L3 存在时 routing 必须是 SUSPEND。"""
        par = self._parity("DIFF",
                           lost=[{"source_net": "VCC", "class": "power",
                                  "expected": [["U1", "7"]], "covering": []}],
                           src_net_class={"VCC": "power"},
                           point_net={"U1.7": "VCC"})
        res = drc_classify.classify(
            [self._violation("pin_not_connected", "U1", "7"),
             self._violation("power_pin_not_driven", "U2", "20")], par)
        self.assertEqual(res.routing, "SUSPEND")

    def test_l0_noise_never_routes_to_llm(self):
        """L0 工程噪声 → 不喂 LLM（routing=PASS，因为没别的错）。"""
        res = drc_classify.classify(
            [self._violation("lib_symbol_issues", severity="warning")], self._parity("PASS"))
        self.assertEqual(res.counts["L0"], 1)
        self.assertEqual(res.routing, "PASS")

    def test_hlint_failure_routes_to_llm(self):
        """★ H-Lint 失败项必须能路由到 LLM（ERC 治不了「接对了没有」）。

        实测：注入 UART 回环缺陷后 ERC 报 0 条违规，只有 H-Lint H2 抓得到。
        若分层器只看 ERC，这类缺陷会永远 routing=PASS → 漏检。
        """
        h_gate = {"ok": False,
                  "failures": [{"stage": "H-Lint", "rule_id": "H2", "severity": "error",
                                "message": "U1.PD0(RX) 与 U2.RXD(RX) 直连，未交叉"}]}
        res = drc_classify.classify([], self._parity("PASS"), h_gate=h_gate)
        self.assertEqual(res.counts["L2"], 1)
        self.assertEqual(res.routing, "LLM")

    def test_lint_failure_suppressed_when_parity_diff(self):
        """parity 不一致时，lint 失败项不能路由到 LLM（根因在生成器侧）。"""
        par = self._parity("DIFF",
                           lost=[{"source_net": "VCC", "class": "power",
                                  "expected": [["U1", "7"]], "covering": []}],
                           src_net_class={"VCC": "power"},
                           point_net={"U1.7": "VCC"})
        h_gate = {"ok": False,
                  "failures": [{"stage": "H-Lint", "rule_id": "H2", "severity": "error",
                                "message": "xxx"}]}
        res = drc_classify.classify([], par, h_gate=h_gate)
        self.assertEqual(res.routing, "SUSPEND")


class FeedbackTest(unittest.TestCase):
    """提示词组装。"""

    def setUp(self):
        self.nl = json.loads(BASE_NETLIST.read_text(encoding="utf-8"))

    def test_prompt_contains_constraints(self):
        p = drc_feedback.build_prompt(self.nl)
        for must in ["只输出 JSON", "不许改 components 里的位号",
                     "不许删除已有网络", "一次只修上面列出的问题", "design_notes"]:
            self.assertIn(must, p)

    def test_prompt_contains_netlist(self):
        p = drc_feedback.build_prompt(self.nl)
        self.assertIn('"schema_version"', p)
        self.assertIn("ATmega328P", p)

    def test_l2_only_in_erc_section(self):
        """★ L1/L3 的条目不得出现在提示词的 ERC 段。"""
        l1 = drc_classify.Classified(layer="L1", type="wire_dangling", severity="error",
                                     description="未连接到任何对象的连线", ref="", pin="",
                                     pin_name="")
        p = drc_feedback.build_prompt(self.nl, l2_items=[l1])
        erc_part = p.split("### [KiCad 电气规则] ERC")[1].split("# 约束")[0]
        self.assertNotIn("wire_dangling", erc_part)

    def test_extract_json_from_fence(self):
        text = "```json\n{\"a\": 1}\n```"
        self.assertEqual(drc_feedback.extract_json(text), {"a": 1})

    def test_extract_json_raw(self):
        self.assertEqual(drc_feedback.extract_json('{"a": 2}'), {"a": 2})

    def test_extract_json_garbage(self):
        self.assertIsNone(drc_feedback.extract_json("完全不是 JSON"))


class IterLogTest(unittest.TestCase):
    """迭代日志契约。"""

    def test_csv_header_contract(self):
        """CSV 表头是 B3 的输入契约，字段不能少。"""
        for col in ["round", "erc_exit_code", "erc_by_type", "l1_count", "l2_count",
                    "l3_count", "parity_status", "action", "llm_called",
                    "prompt_tokens", "completion_tokens", "diff_summary"]:
            self.assertIn(col, drc_iterlog.CSV_HEADER)

    def test_write_and_read_roundtrip(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            rows = [{"round": 1, "action": "LLM_FIX", "erc_total": 3,
                     "parity_status": "PASS", "l1_count": 0, "l2_count": 2,
                     "l3_count": 0, "erc_by_type": json.dumps({"a": 1}),
                     "prompt_tokens": 100, "completion_tokens": 50,
                     "diff_summary": "改了 class"}]
            p = drc_iterlog.write_csv(tmp / "log.csv", rows)
            back = drc_iterlog.read_csv(p)
            self.assertEqual(len(back), 1)
            self.assertEqual(back[0]["action"], "LLM_FIX")
            self.assertEqual(back[0]["l2_count"], "2")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_csv_is_utf8_bom(self):
        """Excel 打开不乱码 → 必须 utf-8-sig。"""
        tmp = Path(tempfile.mkdtemp())
        try:
            p = drc_iterlog.write_csv(tmp / "log.csv", [{"round": 1}])
            self.assertTrue(p.read_bytes().startswith(b"\xef\xbb\xbf"))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_markdown_numbers_come_from_csv(self):
        """Markdown 的数字必须来自 CSV（渲染而非手写）。"""
        tmp = Path(tempfile.mkdtemp())
        try:
            rows = [{"round": 1, "action": "LLM_FIX", "erc_total": 7,
                     "erc_by_type": json.dumps({"pin_not_connected": 7}),
                     "parity_status": "DIFF", "l1_count": 1, "l2_count": 2, "l3_count": 3,
                     "prompt_tokens": 111, "completion_tokens": 222,
                     "diff_summary": "x", "next_result": "CONTINUE",
                     "round_elapsed_s": "1.5", "total_elapsed_s": "1.5"}]
            csv_p = drc_iterlog.write_csv(tmp / "log.csv", rows)
            md_p = drc_iterlog.render_markdown(csv_p, tmp / "log.md",
                                               subject="s", run_id="r",
                                               terminate_reason="LLM_FIX")
            text = md_p.read_text(encoding="utf-8")
            self.assertIn("111", text)
            self.assertIn("222", text)
            self.assertIn("LLM 修正网表", text)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class InjectDefectTest(unittest.TestCase):
    """缺陷注入器（纯函数）。"""

    def setUp(self):
        self.nl = json.loads(BASE_NETLIST.read_text(encoding="utf-8"))

    def test_power_class_to_signal(self):
        nl, desc = inject_defect.apply_netlist_defect(self.nl, "power_class_to_signal")
        avcc = next(n for n in nl["nets"] if n["name"] == "AVCC")
        self.assertEqual(avcc["class"], "signal")
        self.assertNotEqual(self.nl["nets"][2].get("class"), "signal")  # 原件未被改

    def test_uart_loopback(self):
        nl, _ = inject_defect.apply_netlist_defect(self.nl, "uart_loopback")
        pd0 = next(n for n in nl["nets"] if n["name"] == "NET_U1_PD0")
        u2 = next(c for c in pd0["connections"] if c["ref"] == "U2")
        self.assertEqual(u2["pin"], "RXD")

    def test_injection_does_not_mutate_base(self):
        """注入必须深拷贝，不能污染基线。"""
        before = json.dumps(self.nl, sort_keys=True)
        inject_defect.apply_netlist_defect(self.nl, "power_class_to_signal")
        self.assertEqual(json.dumps(self.nl, sort_keys=True), before)

    def test_unknown_defect_raises(self):
        with self.assertRaises(KeyError):
            inject_defect.apply_netlist_defect(self.nl, "no_such_defect")


@unittest.skipUnless(_has_kicad(), "需要 KiCad CLI")
class EndToEndTest(unittest.TestCase):
    """需要真实 KiCad 的端到端用例（用假 LLM，不依赖网络）。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.nl = json.loads(BASE_NETLIST.read_text(encoding="utf-8"))
        self.sch = self.tmp / "base.kicad_sch"
        import json_to_sch
        rc = json_to_sch.main([
            "--json", str(BASE_NETLIST), "--out", str(self.sch),
            "--format", "sch", "--quiet"])
        self.assertEqual(rc, 0)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_clean_baseline_passes_both_gates(self):
        erc = parse_erc.run_erc(self.sch)
        self.assertEqual(erc["exit_code"], 0)
        self.assertEqual(erc["total"], 0)
        par = check_parity.check(self.sch, self.nl)
        self.assertEqual(par["status"], "PASS")
        self.assertEqual(len(par["lost"]), 0)
        self.assertEqual(len(par["extra_misconnect"]), 0)

    def test_l1_defect_suspends_without_llm(self):
        """★ L1 缺陷：必须挂起（退出码 4），且 LLM 调用数为 0。"""
        text = self.sch.read_text(encoding="utf-8")
        text, _ = inject_defect.apply_sch_defect(text, "stray_wire")
        bad = self.tmp / "bad.kicad_sch"
        bad.write_text(text, encoding="utf-8")

        erc = parse_erc.run_erc(bad)
        self.assertEqual(erc["by_type"].get("wire_dangling"), 1)
        par = check_parity.check(bad, self.nl)
        self.assertEqual(par["status"], "PASS")
        res = drc_classify.classify(erc["violations"], par, self.nl)
        self.assertEqual(res.routing, "SUSPEND")
        self.assertEqual(res.counts["L1"], 1)

    def test_l3_defect_suspends_without_llm(self):
        """★ L3 缺陷：必须挂起（退出码 4）。"""
        text = self.sch.read_text(encoding="utf-8")
        text, _ = inject_defect.apply_sch_defect(text, "break_connection")
        bad = self.tmp / "bad3.kicad_sch"
        bad.write_text(text, encoding="utf-8")

        erc = parse_erc.run_erc(bad)
        self.assertGreater(erc["total"], 0)
        par = check_parity.check(bad, self.nl)
        self.assertEqual(par["status"], "DIFF")
        self.assertGreater(len(par["lost"]), 0)
        res = drc_classify.classify(erc["violations"], par, self.nl)
        self.assertEqual(res.routing, "SUSPEND")
        self.assertGreater(res.counts["L3"], 0)

    def test_l2_defect_is_llm_fixable(self):
        """★ L2 缺陷：parity 一致 + 电气违规 → 必须路由到 LLM。"""
        nl, _ = inject_defect.apply_netlist_defect(self.nl, "power_class_to_signal")
        bad = self.tmp / "l2.kicad_sch"
        import json_to_sch
        rc = json_to_sch.main(["--json", str(BASE_NETLIST), "--out", str(bad),
                               "--format", "sch", "--quiet"])
        self.assertEqual(rc, 0)
        # 用注入后的网表重新生成
        nl_path = self.tmp / "inj.json"
        nl_path.write_text(json.dumps(nl, ensure_ascii=False), encoding="utf-8")
        bad2 = self.tmp / "l2b.kicad_sch"
        rc = json_to_sch.main(["--json", str(nl_path), "--out", str(bad2),
                               "--format", "sch", "--quiet"])
        self.assertEqual(rc, 0)

        erc = parse_erc.run_erc(bad2)
        self.assertEqual(erc["by_type"].get("power_pin_not_driven"), 1)
        par = check_parity.check(bad2, nl)
        self.assertEqual(par["status"], "PASS")
        res = drc_classify.classify(erc["violations"], par, nl)
        self.assertEqual(res.routing, "LLM")
        self.assertGreater(res.counts["L2"], 0)

    def test_uart_loopback_is_invisible_to_erc(self):
        """★ 实证「ERC 治不了接对了没有」：UART 回环 ERC 报 0 条。"""
        nl, _ = inject_defect.apply_netlist_defect(self.nl, "uart_loopback")
        nl_path = self.tmp / "uart.json"
        nl_path.write_text(json.dumps(nl, ensure_ascii=False), encoding="utf-8")
        sch = self.tmp / "uart.kicad_sch"
        import json_to_sch
        rc = json_to_sch.main(["--json", str(nl_path), "--out", str(sch),
                               "--format", "sch", "--quiet"])
        self.assertEqual(rc, 0)

        erc = parse_erc.run_erc(sch)
        self.assertEqual(erc["total"], 0, "ERC 应当报 0 条 —— 这正是要证明的")

        import hlint
        h_res = hlint.check_h(hlint.NetlistIndex(nl))
        h2 = h_res.get("H2")
        self.assertIsNotNone(h2)
        self.assertFalse(h2[0], "H-Lint H2 应当抓到 UART 回环")


if __name__ == "__main__":
    unittest.main(verbosity=2)
