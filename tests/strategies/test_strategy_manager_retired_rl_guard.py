"""
文件路径：tests/strategies/test_strategy_manager_retired_rl_guard.py
文件名：test_strategy_manager_retired_rl_guard.py
文件职责：
- 保护 StrategyManager 对已退役 `strategy_type=rl` 入口的 fail-fast 护栏；
- 避免旧配置被误接回时静默跳过或误导为“仍可正式加载”。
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
