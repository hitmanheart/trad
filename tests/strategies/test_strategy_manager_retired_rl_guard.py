"""
文件路径：tests/strategies/test_strategy_manager_retired_rl_guard.py
文件名：test_strategy_manager_retired_rl_guard.py
文件职责：
- 保护已退役 StrategyManager 旧入口不得回流；
- 避免旧 `strategy_type=rl` / challenger registry 路径被误接回正式主链；
- 保护旧入口不得再生成 `config/strategy_registry.json`。
"""

from __future__ import annotations

from pathlib import Path


def test_strategy_manager_legacy_module_stays_removed() -> None:
    assert not Path("strategies/strategy_manager.py").exists()


def test_legacy_challenger_registry_path_stays_uncreated() -> None:
    assert not Path("config/strategy_registry.json").exists()
