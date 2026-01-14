# 文件路径: tests/unit/test_strategy_manager_class_path_migration.py
# 文件名: test_strategy_manager_class_path_migration.py
# 功能: 回归保护——StrategyManager 必须兼容历史 class path（autogen.*）并显式迁移到 canonical（zservices.*）。

from __future__ import annotations

from strategies.strategy_manager import normalize_strategy_class_path


def test_normalize_strategy_class_path_migrates_autogen_generated_strategy() -> None:
    legacy = "autogen.generated_strategy.GeneratedStrategy"
    canonical = "zservices.autogen.generated_strategy.GeneratedStrategy"
    assert normalize_strategy_class_path(legacy) == canonical


def test_normalize_strategy_class_path_passthrough_unknown() -> None:
    unchanged = "strategies.some_strategy.SomeStrategy"
    assert normalize_strategy_class_path(unchanged) == unchanged
    assert normalize_strategy_class_path(None) is None
