#!/usr/bin/env python3
"""AI Agent 电路板设计 · 实时 LLM 后端服务

一个零第三方依赖（仅标准库）的 HTTP 服务，用于给前端网页提供「实时 LLM 调用」能力。

安全设计：
- LLM 密钥只在本服务进程内读取（从 .env 或环境变量），绝不返回给前端。
- 前端只通过 POST /api/generate 提交自然语言需求，拿到的是流水线「结果」，不是密钥。

复用：
- 直接调用 scripts/main.py（M4 统一入口）跑完整流水线：需求 → BOM → 网表 → 原理图 → ERC。
- 不重写任何业务逻辑，只做 HTTP 包装。

启动：
  python server.py --port 8080
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent
SCRIPTS = ROOT / "scripts"
WEB_DIR = ROOT / "website"
MAIN_PY = SCRIPTS / "main.py"

# 允许跨域（前端可能部署在不同源）
CORS_HEADERS = {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "POST, GET, OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type",
}

MIME = {
    ".html": "text/html; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
}


def load_env():
    """从项目根目录 .env 加载 LLM 配置到环境变量。

    .env 是权威来源，无条件覆盖（防止父进程残留空值/脏值导致 load_env 跳过）。
    """
    env_file = ROOT / ".env"
    if not env_file.exists():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key:
            os.environ[key] = value


def run_pipeline(requirement: str) -> dict:
    """调用 main.py 跑完整流水线，返回结构化结果。"""
    load_env()  # 每次调用前确保 .env 已加载（兜底，防止环境变量丢失）

    if not MAIN_PY.exists():
        return {"ok": False, "error": "找不到 scripts/main.py，无法执行流水线"}

    if not os.environ.get("LLM_API_KEY"):
        return {
            "ok": False,
            "error": "后端未配置 LLM_API_KEY（.env 缺失或为空）",
            "hint": "在项目根目录 .env 中填写 LLM_API_KEY / LLM_BASE_URL / LLM_MODEL",
        }

    out_dir = Path(tempfile.mkdtemp(prefix="web_run_", dir=str(ROOT / "runs")))
    cmd = [
        sys.executable, str(MAIN_PY),
        "--requirement", requirement,
        "--stage", "sch",
        "--max-iters", "3",
        "--out", str(out_dir),
    ]

    started = datetime.now().isoformat(timespec="seconds")
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=600, env=os.environ.copy(),
        )
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "流水线执行超时（>600s，LLM 多轮修正 + KiCad 生成耗时较长）", "run_dir": str(out_dir)}
    except Exception as exc:
        return {"ok": False, "error": f"subprocess 启动异常: {exc}", "run_dir": str(out_dir)}

    stdout = proc.stdout or ""
    stderr = proc.stderr or ""

    result: dict = {
        "ok": proc.returncode == 0,
        "exit_code": proc.returncode,
        "run_dir": str(out_dir),
        "stdout_tail": stdout[-2000:],
        "stderr_tail": stderr[-2000:],
        "started_at": started,
        "finished_at": datetime.now().isoformat(timespec="seconds"),
    }

    # 尽量提取结构化产物
    for name in ("bom.json", "netlist.json", "summary.json", "check.json", "hlint.json",
                 "check_summary.json", "erc.json"):
        p = out_dir / name
        if p.exists():
            try:
                result[name.replace(".json", "")] = json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                pass

    # 原理图 SVG 预览：KiCad 8 的 sch export svg 把 --output 当目录，
    # 实际 SVG 在 sch/preview.svg/<name>.svg 里
    preview = _find_svg(out_dir)
    if preview:
        try:
            result["schematic_preview"] = preview.read_text(encoding="utf-8")
        except Exception:
            pass

    return result


def _find_svg(out_dir: Path) -> Path | None:
    """在 run 目录里找原理图 SVG 预览文件。"""
    sch_dir = out_dir / "sch"
    if not sch_dir.exists():
        return None
    # 情况 1：sch/preview.svg 是目录（KiCad 8 导出），里面有 <name>.svg
    for p in sch_dir.rglob("*.svg"):
        if p.is_file():
            return p
    # 情况 2：sch/preview.svg 直接是文件
    direct = sch_dir / "preview.svg"
    if direct.is_file():
        return direct
    return None


class Handler(BaseHTTPRequestHandler):
    server_version = "PCB-Agent/1.0"

    def _send(self, code: int, body: bytes, ctype: str):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for k, v in CORS_HEADERS.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, code: int, obj: dict):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def do_OPTIONS(self):
        self.send_response(204)
        for k, v in CORS_HEADERS.items():
            self.send_header(k, v)
        self.end_headers()

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        if path == "/api/health":
            return self._send_json(200, {"ok": True, "llm_configured": bool(os.environ.get("LLM_API_KEY")), "model": os.environ.get("LLM_MODEL", "")})
        # 静态文件服务
        rel = "index.html" if path in ("/", "") else path.lstrip("/")
        # 防目录穿越
        target = (WEB_DIR / rel).resolve()
        if WEB_DIR.resolve() not in target.parents and target != WEB_DIR.resolve():
            return self._send_json(404, {"error": "not found"})
        if not target.is_file():
            return self._send_json(404, {"error": "not found"})
        ext = target.suffix.lower()
        return self._send(200, target.read_bytes(), MIME.get(ext, "application/octet-stream"))

    def do_POST(self):
        parsed = urlparse(self.path)
        if parsed.path != "/api/generate":
            return self._send_json(404, {"error": "not found"})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            data = json.loads(raw.decode("utf-8") or "{}")
        except Exception:
            return self._send_json(400, {"ok": False, "error": "请求体必须是合法 JSON"})

        requirement = (data.get("requirement") or "").strip()
        if not requirement:
            return self._send_json(400, {"ok": False, "error": "缺少 requirement 字段"})
        if len(requirement) > 500:
            return self._send_json(400, {"ok": False, "error": "需求文本过长（>500 字符）"})

        result = run_pipeline(requirement)
        return self._send_json(200, result)

    def log_message(self, fmt, *args):
        sys.stderr.write("[%s] %s\n" % (self.log_date_time_string(), fmt % args))


def main():
    parser = argparse.ArgumentParser(description="AI Agent 电路板设计后端服务")
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8080")))
    parser.add_argument("--host", default="0.0.0.0")
    args = parser.parse_args()

    load_env()

    server = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"[server] 监听 http://{args.host}:{args.port}")
    print(f"[server] LLM 已配置: {bool(os.environ.get('LLM_API_KEY'))} / model={os.environ.get('LLM_MODEL', '')}")
    print(f"[server] 项目根目录: {ROOT}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[server] 停止")


if __name__ == "__main__":
    main()
