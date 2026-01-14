# 文件路径: tests/unit/test_autogen_run_autogen_facade.py
# 文件名: test_autogen_run_autogen_facade.py
# 功能: 回归保护——autogen.run_autogen 保持为薄 façade（可导入/可调用），避免外部旧入口直接崩溃。

from __future__ import annotations

import importlib


def test_autogen_run_autogen_module_is_importable() -> None:
    mod = importlib.import_module("autogen.run_autogen")
    assert hasattr(mod, "main")
