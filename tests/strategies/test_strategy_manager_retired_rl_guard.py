"""
文件路径：tests/strategies/test_strategy_manager_retired_rl_guard.py
文件名：test_strategy_manager_retired_rl_guard.py
文件职责：
- 保护 StrategyManager 对已退役 `strategy_type=rl` 入口的 fail-fast 护栏；
- 避免旧配置被误接回时静默跳过或误导为“仍可正式加载”；
- 保护旧 challenger registry 写入口不得再生成 `config/strategy_registry.json`。
"""

from __future__ import annotations

import pytest

from strategies.strategy_manager import StrategyManager


def test_strategy_manager_rejects_retired_rl_strategy_type_explicitly() -> None:
    manager = StrategyManager(config={"strategies": []}, auto_initialize=False)

    with pytest.raises(ValueError, match="strategy_type=rl"):
        manager._load_single_strategy(
            "legacy_rl_strategy",
            {
                "name": "legacy_rl_strategy",
                "enabled": True,
                "type": "rl",
                "class": "strategies.anything.LegacyRlStrategy",
            },
        )


def test_strategy_manager_rejects_legacy_challenger_registry_write() -> None:
    manager = StrategyManager(config={"strategies": []}, auto_initialize=False)

    with pytest.raises(RuntimeError, match="legacy StrategyManager challenger registry writes"):
        manager.add_challenger_strategy(
            "legacy_challenger",
            "strategies.anything.LegacyChallenger",
            parameters={},
            parent_strategy="legacy_parent",
            generation_report={"best_individual": {"id": "legacy_challenger"}},
        )


def test_strategy_manager_private_registry_update_is_retired(tmp_path) -> None:
    manager = StrategyManager(config={"strategies": []}, auto_initialize=False)
    registry_path = tmp_path / "strategy_registry.json"
    manager.registry_path = str(registry_path)

    with pytest.raises(RuntimeError, match="legacy StrategyManager challenger registry writes"):
        manager._update_registry()

    assert not registry_path.exists()
