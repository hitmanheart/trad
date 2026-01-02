# 文件路径: tests/autogen/test_evolution_zoned_compatibility.py
# 文件名: test_evolution_zoned_compatibility.py
# 功能: autogen.evolution_zoned 迁移期兼容别名契约测试（env_type/strategies/execute_zoned_evolution）

from __future__ import annotations

import importlib

import pandas as pd

import autogen.evolution_zoned as evolution_zoned


def _reload_module():
    return importlib.reload(evolution_zoned)


def test_env_type_alias_emits_warning_on_first_access(caplog):
    module = _reload_module()
    caplog.clear()

    result = module.ZonedEvolutionResult(
        environment="stable",
        strategy_id="s1",
        performance_metrics={},
        strategy_config={"p": 1},
        success=True,
    )

    _ = result.env_type

    assert any(
        rec.levelname == "WARNING"
        and rec.name == "autogen.evolution_zoned"
        and "env_type" in rec.getMessage()
        for rec in caplog.records
    )


def test_strategies_alias_emits_warning_on_first_access(caplog):
    module = _reload_module()
    caplog.clear()

    result = module.ZonedEvolutionResult(
        environment="stable",
        strategy_id="s1",
        performance_metrics={},
        strategy_config={"p": 1},
        success=True,
    )

    _ = result.strategies

    assert any(
        rec.levelname == "WARNING"
        and rec.name == "autogen.evolution_zoned"
        and "strategies" in rec.getMessage()
        for rec in caplog.records
    )


def test_execute_zoned_evolution_emits_warning_on_first_call(caplog):
    module = _reload_module()
    caplog.clear()

    # 避免触发 ZonedEvolutionRunner.__init__ 的重依赖：直接构造一个最小壳实例。
    runner = module.ZonedEvolutionRunner.__new__(module.ZonedEvolutionRunner)
    runner.run_zoned_evolution = lambda **_kwargs: []  # type: ignore[method-assign]

    _ = runner.execute_zoned_evolution(data=pd.DataFrame(), symbol="000001.SH")

    assert any(
        rec.levelname == "WARNING"
        and rec.name == "autogen.evolution_zoned"
        and "execute_zoned_evolution" in rec.getMessage()
        for rec in caplog.records
    )

