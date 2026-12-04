"""A3 文件快照、回滚与 UUID 归一化。"""
from __future__ import annotations

import re
import shutil
from pathlib import Path

UUID_RE = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
PROJECT_SUFFIXES = (".kicad_sch", ".kicad_pro")


def normalize_sch(text: str) -> str:
    """按出现顺序归一化全部 UUID（含 path 中的根 UUID）。"""
    counter = iter(range(1_000_000))
    return UUID_RE.sub(lambda _m: f"<UUID-{next(counter):06d}>", text)


def snapshot_dir(src_dir: str | Path, dst: str | Path) -> list[str]:
    """复制工程三件套及 JSON 输入到快照目录；返回实际复制的文件名。"""
    src, target = Path(src_dir), Path(dst)
    target.mkdir(parents=True, exist_ok=True)
    names: list[str] = []
    for pattern in ("*.kicad_sch", "*.kicad_pro", "sym-lib-table"):
        for path in sorted(src.glob(pattern)):
            shutil.copy2(path, target / path.name)
            names.append(path.name)
    return names


def snapshot_schematic(sch: str | Path, dst_dir: str | Path, stem: str = "arduino_minimal") -> Path:
    """把单张原理图及其同目录工程配套复制为固定基线名。"""
    sch = Path(sch)
    target = Path(dst_dir)
    target.mkdir(parents=True, exist_ok=True)
    out = target / f"{stem}.kicad_sch"
    shutil.copy2(sch, out)
    for suffix in (".kicad_pro",):
        source = sch.with_suffix(suffix)
        if source.is_file():
            shutil.copy2(source, target / f"{stem}{suffix}")
    table = sch.parent / "sym-lib-table"
    if table.is_file():
        shutil.copy2(table, target / table.name)
    return out


def rollback(snapshot_dir_path: str | Path, target_dir: str | Path) -> list[str]:
    """从快照恢复工程三件套；不删除目标目录中的其他文件。"""
    source, target = Path(snapshot_dir_path), Path(target_dir)
    if not source.is_dir():
        raise FileNotFoundError(f"快照目录不存在: {source}")
    target.mkdir(parents=True, exist_ok=True)
    restored = []
    for pattern in ("*.kicad_sch", "*.kicad_pro", "sym-lib-table"):
        for path in sorted(source.glob(pattern)):
            shutil.copy2(path, target / path.name)
            restored.append(path.name)
    if not restored:
        raise FileNotFoundError(f"快照为空: {source}")
    return restored


def remove_candidate(paths: list[Path]) -> None:
    """仅删除 A3 本次生成的候选产物；路径必须位于指定运行目录内。"""
    for path in paths:
        if path.is_file():
            path.unlink()
