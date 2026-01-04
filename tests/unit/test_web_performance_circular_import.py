# 路径：tests/unit/test_web_performance_circular_import.py
# 文件：test_web_performance_circular_import.py
# 职责：回归测试：确保 web_performance 合同层与实现层导入不会触发循环导入。

from __future__ import annotations

import importlib


def test_import_i_optimizer_does_not_trigger_circular_import() -> None:
    importlib.import_module("zinfra.web_performance.contracts.i_optimizer")


def test_import_optimization_engine_does_not_trigger_circular_import() -> None:
    importlib.import_module("zinfra.web_performance.optimization_engine")
