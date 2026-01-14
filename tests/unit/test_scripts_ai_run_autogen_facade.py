# 文件路径: tests/unit/test_scripts_ai_run_autogen_facade.py
# 文件名: test_scripts_ai_run_autogen_facade.py
# 功能: 回归保护——scripts.ai.run_autogen 保持为薄 façade（可导入/可调用），避免旧入口直接崩溃。

from __future__ import annotations

import importlib


def test_scripts_ai_run_autogen_is_importable() -> None:
    mod = importlib.import_module("scripts.ai.run_autogen")
    assert hasattr(mod, "main")
