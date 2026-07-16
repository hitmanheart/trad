#!/usr/bin/env python3
"""
文件路径：tools/run_rl_high_budget_training.py
文件名：run_rl_high_budget_training.py
文件职责：
- 作为旧 `high_budget` 入口的薄兼容壳，转发到新的手工正式训练兼容外壳实现。
- 保留旧导入面与旧 CLI 路径，避免现有测试、脚本、文档和人工习惯立即断裂。
"""

import sys

from tools import run_rl_manual_compat_training as _impl

main = _impl.main

sys.modules[__name__] = _impl


if __name__ == "__main__":
    raise SystemExit(_impl.main())
