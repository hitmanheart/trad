# 文件路径: tests/autogen/test_monitor_compatibility.py
# 文件名: test_monitor_compatibility.py
# 功能: autogen.monitor 迁移期兼容包装类（EvolutionMonitor）契约测试

from __future__ import annotations

import importlib

import autogen.monitor as monitor_module


def test_evolution_monitor_emits_warning_on_first_init(caplog):
    caplog.clear()
    importlib.reload(monitor_module)

    monitor_module.EvolutionMonitor()

    assert any(
        rec.levelname == "WARNING"
        and rec.name == "autogen.monitor"
        and "EvolutionMonitor" in rec.getMessage()
        for rec in caplog.records
    )
