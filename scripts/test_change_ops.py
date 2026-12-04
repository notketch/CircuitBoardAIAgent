#!/usr/bin/env python3
"""A3 受控变更模型独立测试入口（10 个操作符 + 批次原子性）。"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_rerun import TestChangeOps  # noqa: E402

if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(TestChangeOps)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(0 if result.wasSuccessful() else 1)
