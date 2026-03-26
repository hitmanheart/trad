"""
Path: tests/strategies/moe/test_expert_model_loading.py
Role: Test that Expert _initialize_trader() attempts to load RL models
      via ModelArtifactStore + find_latest_rl_model.

Note: This is a temporary test for fix-xunlian-1 Phase 2.
      fix-xuangu-1 Stage 2B will replace Expert with factor ranking,
      at which point this test should be removed.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch


def test_stable_expert_calls_load_model() -> None:
    """StableExpert._initialize_trader should attempt to load latest RL model."""
    mock_store = MagicMock()
    mock_store.list_models.return_value = [
        {
            "artifact_id": "trader_rl_stable_2026-02-01_abc",
            "metadata": {
                "as_of_date": "2026-02-01",
                "quality_gate": {"passed": True},
            },
        }
    ]

    # 注意：StableExpert 里对 StableTrader 使用“延迟导入”（函数内 import）以避免循环依赖，
    # 因此需要 patch StableTrader 的原始定义位置（而不是 expert_models_stable 模块属性）。
    with (
        patch("strategies.ai_traders.trader_stable.StableTrader") as MockTrader,
        patch("zinfra.persistence.model_artifact_store.ModelArtifactStore", return_value=mock_store),
    ):
        mock_instance = MagicMock()
        mock_instance.load_model.return_value = True
        MockTrader.return_value = mock_instance

        from strategies.moe.expert_models_stable import StableExpert

        expert = StableExpert({"version": "1.0.0"})

        assert expert.stable_trader is not None
        mock_instance.set_model_artifact_store.assert_called_once_with(mock_store)
        mock_instance.load_model.assert_called_once()
