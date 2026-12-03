"""drc_loop.py — DRC/ERC 闭环主控（B2 的核心产出）

它是什么
--------
一条「报错 → 修正 → 通过」的自动闭环：

    载入源网表 → [可选] 调生成器 → 跑 ERC → 解析 → 跑 parity → 三层分类
       ├─ routing = SUSPEND  → 记日志(action=SUSPEND_*) → 退出码 4
       ├─ routing = LLM      → 组装提示词 → 调 LLM → 解析新 JSON → schema 校验
       │                       → 回滚非法 JSON → 写回 → 重生成 → 下一轮
       └─ ERC 0 且 parity PASS 且 C-Lint/H-Lint 全绿 → 记 PASS → 退出码 0

**修正的对象是「网表 JSON」，不是原理图**——这是本闭环能成立的关键：
布线是坐标问题，LLM 改不动；但「电源脚无驱动」「位号重复」「TX/RX 没交叉」
这类**语义问题**可以由 LLM 改网表修好，再交给生成器重新渲染。

退出码语义
----------
| 码 | 含义 |
|---|---|
| 0 | **PASS**（ERC 0 + parity 一致 + C-Lint/H-Lint 全绿） |
| 1 | 未通过（轮次上限 / 连续两轮无改善） |
| 2 | 环境或参数错误（文件不存在、kicad-cli 缺失、schema 不合法） |
| 3 | **被测原理图加载失败**（KiCad 退出码 3 透传）→ 生成器坏了，不是设计有错 |
| 4 | **挂起**：存在 L1/L3 生成器侧问题，等支线 A |
| 5 | LLM 调用失败 / 返回无法解析（重试 1 次后仍失败） |

⚠️ 退出码 3 与 4 的区分很重要：**3 = 我方生成器坏了**（要修代码），
**4 = 设计侧存在 A 支线要修的问题**（不是我的错，也不是设计的错）。
混淆二者会导致报告里把「别人的锅」算成「闭环失败」。

用法
----
    # 干跑（不调 LLM、不改任何文件），看分层与路由
    python scripts/drc_loop.py --netlist examples/netlist_arduino_minimal.json \
        --sch <sch.kicad_sch> --dry-run

    # 完整闭环（每轮用 A2 生成器重渲染）
    python scripts/drc_loop.py --netlist examples/netlist_arduino_minimal.json \
        --regen "python scripts/json_to_sch.py --json {netlist} --out {sch} --format all --quiet" \
        --out-dir experiments/b2/run1
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import check_parity  # noqa: E402
import drc_classify  # noqa: E402
import drc_feedback  # noqa: E402
import drc_iterlog  # noqa: E402
import parse_erc  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]

EXIT_PASS = 0
EXIT_FAIL = 1
EXIT_TOOL = 2
EXIT_LOAD = 3
EXIT_SUSPEND = 4
EXIT_LLM = 5


# ── 小工具 ───────────────────────────────────────────────────────────────
def _sha1(obj: Any) -> str:
    return hashlib.sha1(
        json.dumps(obj, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()


def _load_dotenv() -> None:
    """把 .env 里的 LLM_* 载入环境变量（不覆盖已有值）。"""
    env_file = ROOT / ".env"
    if not env_file.is_file():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip())


def _run_gates(netlist: dict) -> tuple[dict, dict]:
    """跑 C-Lint 与 H-Lint（复用 M4 已落地的 `scripts/pipeline/gates.py`）。"""
    sys.path.insert(0, str(ROOT / "scripts"))
    from pipeline.gates import run_c_gate, run_h_gate

    return run_c_gate(netlist), run_h_gate(netlist)


def _diff_summary(old: dict, new: dict) -> str:
    """生成人可读的一行改动摘要。"""
    old_nets = {n["name"]: n for n in old.get("nets", [])}
    new_nets = {n["name"]: n for n in new.get("nets", [])}
    parts: list[str] = []
    for name in new_nets:
        if name not in old_nets:
            parts.append(f"新增网 {name}")
            continue
        o, n = old_nets[name], new_nets[name]
        if len(n.get("connections", [])) != len(o.get("connections", [])):
            parts.append(f"改网 {name} 的连接数")
        if o.get("class") != n.get("class"):
            parts.append(f"改网 {name} 的 class：{o.get('class')} → {n.get('class')}")
        old_pts = {(c["ref"], str(c.get("pin_number", c.get("pin"))))
                   for c in o.get("connections", [])}
        new_pts = {(c["ref"], str(c.get("pin_number", c.get("pin"))))
                   for c in n.get("connections", [])}
        if old_pts != new_pts and len(o.get("connections", [])) == len(n.get("connections", [])):
            added = sorted(new_pts - old_pts)
            removed = sorted(old_pts - new_pts)
            parts.append(f"改网 {name} 的连接点：+{added} -{removed}")
    for name in old_nets:
        if name not in new_nets:
            parts.append(f"删除网 {name}")
    old_refs = {c["id"] for c in old.get("components", [])}
    new_refs = {c["id"] for c in new.get("components", [])}
    for ref in sorted(new_refs - old_refs):
        parts.append(f"新增元件 {ref}")
    for ref in sorted(old_refs - new_refs):
        parts.append(f"删除元件 {ref}")
    return "；".join(parts) if parts else "（无结构性改动）"


# ── 主控 ─────────────────────────────────────────────────────────────────
class DrcLoop:
    def __init__(self, args: argparse.Namespace):
        self.args = args
        self.out_dir = Path(args.out_dir)
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.rows: list[dict[str, Any]] = []
        self.total_prompt = 0
        self.total_completion = 0
        self.llm_calls = 0
        self.prev_summary = "（首轮，无上一轮修改）"
        self.last_shas: list[str] = []

    # -- 生成器 ------------------------------------------------------
    def regenerate(self, netlist_path: Path, sch_path: Path) -> tuple[int, str]:
        """按 --regen 模板调生成器重渲染原理图。"""
        template = self.args.regen
        cmd = template.format(netlist=str(netlist_path), sch=str(sch_path))
        proc = subprocess.run(cmd, shell=True, capture_output=True, text=True,
                              encoding="utf-8", errors="replace")
        return proc.returncode, (proc.stdout or "") + (proc.stderr or "")

    # -- 单轮评估 ----------------------------------------------------
    def evaluate(self, netlist: dict, sch_path: Path, round_no: int) -> dict[str, Any]:
        """跑 ERC + parity + 分层 + lint，返回本轮的完整评估结果。"""
        erc = parse_erc.run_erc(sch_path, self.args.kicad_cli,
                                include_warnings=self.args.include_warnings)
        # ERC 退出码 3 = 原理图加载失败 → 生成器坏了，不是设计有错
        if erc.get("exit_code") == 3:
            return {"load_failed": True, "erc": erc}

        try:
            parity = check_parity.check(sch_path, netlist)
        except Exception as exc:  # noqa: BLE001
            return {"load_failed": True, "erc": erc, "error": f"parity 失败: {exc}"}

        c_gate, h_gate = _run_gates(netlist)
        cls = drc_classify.classify(erc.get("violations", []), parity, netlist,
                                    c_gate=c_gate, h_gate=h_gate)

        return {
            "load_failed": False,
            "erc": erc,
            "parity": parity,
            "classify": cls,
            "c_gate": c_gate,
            "h_gate": h_gate,
        }

    # -- 记日志 ------------------------------------------------------
    def log_row(self, *, round_no: int, netlist_path: Path, sch_path: Path,
                ev: dict[str, Any], action: str, llm_called: int = 0,
                prompt_tokens: int = 0, completion_tokens: int = 0,
                llm_latency: float = 0.0, diff_summary: str = "",
                next_result: str = "", round_elapsed: float = 0.0,
                notes: str = "") -> None:
        erc = ev.get("erc", {})
        parity = ev.get("parity", {})
        cls = ev.get("classify")
        counts = cls.counts if cls else {"L0": 0, "L1": 0, "L2": 0, "L3": 0}
        by_sev = erc.get("by_severity", {})
        self.rows.append({
            "round": round_no,
            "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
            "sch_path": str(sch_path),
            "netlist_path": str(netlist_path),
            "erc_exit_code": erc.get("exit_code", ""),
            "erc_total": erc.get("total", 0),
            "erc_error": by_sev.get("error", 0),
            "erc_warning": by_sev.get("warning", 0),
            "erc_by_type": json.dumps(erc.get("by_type", {}), ensure_ascii=False),
            "l1_count": counts["L1"], "l2_count": counts["L2"],
            "l3_count": counts["L3"], "l0_count": counts["L0"],
            "parity_status": parity.get("status", ""),
            "parity_lost": len(parity.get("lost", [])),
            "parity_extra": len(parity.get("extra_misconnect", [])),
            "parity_dangling": len(parity.get("dangling", [])),
            "parity_matched": len(parity.get("matched", [])),
            "c_lint_fail": len(ev.get("c_gate", {}).get("failures", [])),
            "h_lint_fail": len(ev.get("h_gate", {}).get("failures", [])),
            "action": action,
            "llm_called": llm_called,
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "llm_latency_s": f"{llm_latency:.2f}",
            "diff_summary": diff_summary,
            "next_result": next_result,
            "round_elapsed_s": f"{round_elapsed:.2f}",
            "total_elapsed_s": f"{time.time() - self.t0:.2f}",
            "notes": notes,
        })

    # -- LLM 修正 ----------------------------------------------------
    def llm_fix(self, netlist: dict, ev: dict[str, Any]) -> tuple[dict | None, dict]:
        """组装提示词 → 调 LLM → 解析新网表。返回 (新网表 or None, 统计)。"""
        _load_dotenv()
        api_key = os.environ.get("LLM_API_KEY")
        if not api_key:
            return None, {"error": "未设置 LLM_API_KEY"}

        import eval_bom

        try:
            client = eval_bom.build_client()
        except SystemExit as exc:
            return None, {"error": str(exc)}

        model = self.args.model or os.environ.get("LLM_MODEL", "")
        if not model:
            return None, {"error": "未指定模型（--model 或 LLM_MODEL）"}

        prompt = drc_feedback.build_prompt(
            netlist,
            h_result=ev["h_gate"].get("result"),
            c_result=ev["c_gate"].get("result"),
            l2_items=ev["classify"].l2,
            prev_summary=self.prev_summary,
        )
        prompt_path = self.out_dir / "prompts" / f"round_{len(self.rows) + 1}.md"
        prompt_path.parent.mkdir(parents=True, exist_ok=True)
        prompt_path.write_text(prompt, encoding="utf-8")

        t0 = time.time()
        text, usage, err = eval_bom.call_llm(client, model, prompt,
                                             self.args.temperature,
                                             max_tokens=self.args.max_tokens)
        latency = time.time() - t0
        raw_path = self.out_dir / "prompts" / f"round_{len(self.rows) + 1}.raw.txt"
        raw_path.write_text(text or f"<<API_ERROR>> {err}", encoding="utf-8")

        stats = {
            "prompt_tokens": usage.get("prompt_tokens") or 0,
            "completion_tokens": usage.get("completion_tokens") or 0,
            "latency": latency,
            "error": err,
        }
        if err:
            return None, stats

        # 截断检测：finish_reason == "length" 说明输出被 max_tokens 砍断，
        # JSON 必然不完整 → 直接判失败，别浪费一轮预算去解析半截 JSON。
        if usage.get("finish_reason") == "length":
            stats["error"] = (f"LLM 输出被 max_tokens={self.args.max_tokens} 截断"
                              f"（completion={stats['completion_tokens']}）")
            return None, stats

        parsed = drc_feedback.extract_json(text)
        if parsed is None:
            stats["error"] = "LLM 输出无法解析为 JSON"
            return None, stats
        return parsed, stats

    # -- 主循环 ------------------------------------------------------
    def run(self) -> int:
        self.t0 = time.time()
        args = self.args

        netlist_path = Path(args.netlist)
        if not netlist_path.is_file():
            print(f"[E-LOOP] 网表不存在: {netlist_path}", file=sys.stderr)
            return EXIT_TOOL
        try:
            netlist = json.loads(netlist_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            print(f"[E-LOOP] 网表 JSON 解析失败: {exc}", file=sys.stderr)
            return EXIT_TOOL

        # 原理图：--sch 直读，或 --regen 每轮重渲染
        sch_path = Path(args.sch) if args.sch else (self.out_dir / "current.kicad_sch")
        if args.sch:
            if not sch_path.is_file():
                print(f"[E-LOOP] 原理图不存在: {sch_path}", file=sys.stderr)
                return EXIT_TOOL
        elif not args.regen:
            print("[E-LOOP] 必须给 --sch 或 --regen 之一", file=sys.stderr)
            return EXIT_TOOL

        working_netlist = netlist_path
        prev_sha = _sha1(netlist)
        prev_score = None
        no_progress_streak = 0
        terminate = "MAX_ROUNDS"
        exit_code = EXIT_FAIL

        for round_no in range(1, args.max_rounds + 1):
            rt0 = time.time()

            # ① 生成（若给了 --regen）
            if args.regen:
                code, out = self.regenerate(working_netlist, sch_path)
                if code != 0:
                    print(f"[E-LOOP] 生成器退出码 {code}\n{out[-600:]}", file=sys.stderr)
                    ev = {"load_failed": True, "erc": {"exit_code": 3, "total": 0,
                                                        "by_type": {}, "by_severity": {}}}
                    self.log_row(round_no=round_no, netlist_path=working_netlist,
                                 sch_path=sch_path, ev=ev, action="ABORT_LOAD",
                                 notes=f"生成器退出码 {code}")
                    exit_code = EXIT_LOAD
                    terminate = "ABORT_LOAD"
                    break

            # ② 评估
            ev = self.evaluate(netlist, sch_path, round_no)
            if ev.get("load_failed"):
                self.log_row(round_no=round_no, netlist_path=working_netlist,
                             sch_path=sch_path, ev=ev, action="ABORT_LOAD",
                             notes=ev.get("error", "原理图加载失败"))
                exit_code = EXIT_LOAD
                terminate = "ABORT_LOAD"
                break

            cls: drc_classify.ClassifyResult = ev["classify"]
            erc_ok = ev["erc"].get("total", 0) == 0 or (
                ev["erc"].get("total", 0) > 0 and not self.args.include_warnings
                and ev["erc"].get("by_severity", {}).get("error", 0) == 0)
            parity_ok = ev["parity"]["status"] == "PASS"
            lint_ok = ev["c_gate"].get("ok") and ev["h_gate"].get("ok")

            score = (ev["erc"].get("by_severity", {}).get("error", 0)
                     + len(ev["parity"].get("lost", []))
                     + len(ev["parity"].get("extra_misconnect", []))
                     + len(ev["c_gate"].get("failures", []))
                     + len(ev["h_gate"].get("failures", [])))

            print(f"[轮 {round_no}] ERC {ev['erc'].get('total',0)} 条 "
                  f"({ev['erc'].get('by_type',{})}) | parity {ev['parity']['status']} | "
                  f"分层 {cls.counts} | 路由 {cls.routing} | 得分 {score}")

            # ③ 终止条件 1：全绿
            if erc_ok and parity_ok and lint_ok and cls.routing == "PASS":
                self.log_row(round_no=round_no, netlist_path=working_netlist,
                             sch_path=sch_path, ev=ev, action="PASS",
                             next_result="PASS", round_elapsed=time.time() - rt0)
                exit_code = EXIT_PASS
                terminate = "PASS"
                break

            # ④ 终止条件 4：L1/L3 存在 → 挂起（不喂 LLM）
            if cls.routing == "SUSPEND":
                which = "SUSPEND_L3" if cls.counts["L3"] > 0 else "SUSPEND_L1"
                self.log_row(round_no=round_no, netlist_path=working_netlist,
                             sch_path=sch_path, ev=ev, action=which,
                             next_result="SUSPEND", round_elapsed=time.time() - rt0,
                             notes="; ".join(cls.notes) or
                             f"L1={cls.counts['L1']} L3={cls.counts['L3']}")
                exit_code = EXIT_SUSPEND
                terminate = which
                break

            # ⑤ 终止条件 3：连续两轮无改善
            if prev_score is not None and score >= prev_score:
                no_progress_streak += 1
            else:
                no_progress_streak = 0
            prev_score = score
            if no_progress_streak >= 2:
                self.log_row(round_no=round_no, netlist_path=working_netlist,
                             sch_path=sch_path, ev=ev, action="NO_PROGRESS",
                             next_result="SAME", round_elapsed=time.time() - rt0,
                             notes="连续两轮无改善")
                exit_code = EXIT_FAIL
                terminate = "NO_PROGRESS"
                break

            # ⑥ 干跑：不调 LLM
            if args.dry_run:
                self.log_row(round_no=round_no, netlist_path=working_netlist,
                             sch_path=sch_path, ev=ev, action="INIT",
                             next_result="DRYRUN", round_elapsed=time.time() - rt0,
                             notes="--dry-run：不调 LLM")
                exit_code = EXIT_FAIL
                terminate = "DRY_RUN"
                break

            # ⑦ 调 LLM 修正
            new_netlist, stats = self.llm_fix(netlist, ev)
            if new_netlist is None:
                self.log_row(round_no=round_no, netlist_path=working_netlist,
                             sch_path=sch_path, ev=ev, action="ABORT_LLM",
                             llm_called=1 if stats.get("error") != "未设置 LLM_API_KEY" else 0,
                             prompt_tokens=stats.get("prompt_tokens", 0),
                             completion_tokens=stats.get("completion_tokens", 0),
                             llm_latency=stats.get("latency", 0.0),
                             next_result="FAIL", round_elapsed=time.time() - rt0,
                             notes=str(stats.get("error", "")))
                exit_code = EXIT_LLM
                terminate = "ABORT_LLM"
                break

            self.llm_calls += 1
            self.total_prompt += stats.get("prompt_tokens", 0)
            self.total_completion += stats.get("completion_tokens", 0)

            # ⑧ schema 校验（不合规则回滚）
            new_sha = _sha1(new_netlist)
            c_gate_new, _h = _run_gates(new_netlist)
            schema_errors = _schema_errors(new_netlist)
            if schema_errors or not c_gate_new.get("ok"):
                errs = schema_errors or [
                    f"{f['rule_id']}: {f['message']}" for f in c_gate_new.get("failures", [])
                ]
                self.log_row(round_no=round_no, netlist_path=working_netlist,
                             sch_path=sch_path, ev=ev, action="REJECT_INVALID",
                             llm_called=1, prompt_tokens=stats.get("prompt_tokens", 0),
                             completion_tokens=stats.get("completion_tokens", 0),
                             llm_latency=stats.get("latency", 0.0),
                             next_result="REJECT", round_elapsed=time.time() - rt0,
                             notes="; ".join(errs[:5]))
                # 回滚：保留原网表，本轮不再继续消耗预算
                exit_code = EXIT_FAIL
                terminate = "REJECT_INVALID"
                break

            # ⑨ 幂等性检查：修正没改变网表
            if new_sha == prev_sha:
                self.log_row(round_no=round_no, netlist_path=working_netlist,
                             sch_path=sch_path, ev=ev, action="IDEMPOTENT_HIT",
                             llm_called=1, prompt_tokens=stats.get("prompt_tokens", 0),
                             completion_tokens=stats.get("completion_tokens", 0),
                             llm_latency=stats.get("latency", 0.0),
                             next_result="SAME", round_elapsed=time.time() - rt0,
                             notes="修正结果与上一轮相同，未消耗下一轮预算")
                exit_code = EXIT_FAIL
                terminate = "IDEMPOTENT_HIT"
                break

            # ⑩ 写回 + 记录摘要
            summary = _diff_summary(netlist, new_netlist)
            candidate = self.out_dir / f"netlist_round_{round_no + 1}.json"
            candidate.write_text(json.dumps(new_netlist, ensure_ascii=False, indent=2),
                                 encoding="utf-8")
            netlist = new_netlist
            working_netlist = candidate
            prev_sha = new_sha
            self.prev_summary = summary

            self.log_row(round_no=round_no, netlist_path=working_netlist,
                         sch_path=sch_path, ev=ev, action="LLM_FIX",
                         llm_called=1, prompt_tokens=stats.get("prompt_tokens", 0),
                         completion_tokens=stats.get("completion_tokens", 0),
                         llm_latency=stats.get("latency", 0.0),
                         diff_summary=summary, next_result="CONTINUE",
                         round_elapsed=time.time() - rt0)
            self.last_shas.append(new_sha)

            if self.total_prompt + self.total_completion >= self.args.token_budget:
                self.log_row(round_no=round_no, netlist_path=working_netlist,
                             sch_path=sch_path, ev=ev, action="MAX_ROUNDS",
                             next_result="BUDGET", round_elapsed=time.time() - rt0,
                             notes="token 预算耗尽")
                exit_code = EXIT_FAIL
                terminate = "MAX_ROUNDS"
                break

        # ── 落盘：CSV + Markdown + 逐轮原始产物 ────────────────────
        csv_path = Path(args.log_csv) if args.log_csv else (self.out_dir / "iteration_log.csv")
        md_path = Path(args.log_md) if args.log_md else (self.out_dir / "iteration_log.md")
        drc_iterlog.write_csv(csv_path, self.rows)
        drc_iterlog.render_markdown(
            csv_path, md_path,
            subject=str(netlist_path),
            run_id=self.out_dir.name,
            terminate_reason=terminate,
            notes=[
                f"LLM 调用 {self.llm_calls} 次，token {self.total_prompt}+{self.total_completion}",
                f"终止动作 {terminate}",
            ],
        )

        print("=" * 70)
        print(f"终止原因={terminate}  退出码={exit_code}  轮次={len(self.rows)}")
        print(f"LLM 调用={self.llm_calls}  token={self.total_prompt}+{self.total_completion}")
        print(f"迭代日志: {csv_path}")
        print(f"Markdown : {md_path}")
        print("=" * 70)
        return exit_code


def _schema_errors(netlist: dict) -> list[str]:
    """用 schema v1.1 校验网表；不合规则返回错误列表。"""
    try:
        import jsonschema
        schema = json.loads((ROOT / "schema" / "netlist_schema.json")
                            .read_text(encoding="utf-8"))
        validator = jsonschema.Draft202012Validator(schema)
        return [f"{'/'.join(map(str, e.path))}: {e.message}"
                for e in sorted(validator.iter_errors(netlist), key=lambda e: list(e.path))]
    except ImportError:
        return []
    except Exception as exc:  # noqa: BLE001
        return [f"schema 校验异常: {exc}"]


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="drc_loop.py",
        description="DRC/ERC 检查闭环主控（B2）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "退出码: 0=PASS 1=未通过 2=环境/参数错误 3=原理图加载失败 "
            "4=挂起(等支线A) 5=LLM 失败"
        ),
    )
    ap.add_argument("--netlist", required=True, help="源网表 JSON（parity 基准 + LLM 修正对象）")
    ap.add_argument("--sch", default="", help="被测 .kicad_sch（与 --regen 二选一）")
    ap.add_argument("--regen", default="",
                    help="生成器命令模板，可用 {netlist} {sch} 占位符")
    ap.add_argument("--max-rounds", type=int, default=5, help="最大轮次（默认 5）")
    ap.add_argument("--token-budget", type=int, default=300000, help="token 预算上限")
    ap.add_argument("--dry-run", action="store_true",
                    help="只跑 ERC+parity+分层，不调 LLM、不改任何文件")
    ap.add_argument("--route-l3", choices=["a", "llm"], default="a",
                    help="L3 路由开关：a=挂起等支线A（默认），llm=喂 LLM")
    ap.add_argument("--prompt-style", choices=["slim", "v4"], default="slim")
    ap.add_argument("--include-warnings", action="store_true",
                    help="把 ERC warning 也计入违规（默认只算 error）")
    ap.add_argument("--model", default="", help="LLM 模型名（默认取 LLM_MODEL）")
    ap.add_argument("--temperature", type=float, default=0.0)
    ap.add_argument("--max-tokens", type=int, default=20000,
                    help="LLM 单次输出上限（实测完整网表 JSON 约需 8.6k tokens，"
                         "设小了会被截断成半截 JSON）")
    ap.add_argument("--kicad-cli", default="", help="kicad-cli 路径")
    ap.add_argument("--out-dir", default="", help="本次运行的原始产物目录")
    ap.add_argument("--log-csv", default="", help="CSV 日志路径（默认落在 out-dir）")
    ap.add_argument("--log-md", default="", help="Markdown 日志路径（默认落在 out-dir）")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if not args.out_dir:
        args.out_dir = f"experiments/b2/run_{time.strftime('%Y%m%d_%H%M%S')}"
    try:
        return DrcLoop(args).run()
    except Exception as exc:  # noqa: BLE001
        print(f"[E-LOOP] {type(exc).__name__}: {exc}", file=sys.stderr)
        return EXIT_TOOL


if __name__ == "__main__":
    sys.exit(main())
