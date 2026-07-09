"""
文件路径：tests/unit/zcore/test_strategy_models_type_boundaries.py
文件名：test_strategy_models_type_boundaries.py
文件职责：保护 zcore.strategy.models 的策略配置、结果和任务状态数据模型不退回开放类型边界。
"""

from __future__ import annotations

from zcore.strategy.models import JsonDict, StrategyConfig, StrategyMetadata, StrategyResult, TaskStatus


def test_strategy_model_payload_annotations_use_json_dict_and_object() -> None:
    assert StrategyConfig.__annotations__["parameters"] == JsonDict
    assert StrategyMetadata.__annotations__["parameters"] == JsonDict
    assert StrategyMetadata.__annotations__["performance_metrics"] == JsonDict
    assert StrategyResult.__annotations__["data"] == object | None
    assert StrategyResult.__annotations__["metadata"] == JsonDict
    assert TaskStatus.__annotations__["result"] == object | None


def test_strategy_model_defaults_remain_mutable_per_instance() -> None:
    left = StrategyConfig(strategy_id="s1", name="left")
    right = StrategyConfig(strategy_id="s2", name="right")

    left.parameters["window"] = 20

    assert left.parameters == {"window": 20}
    assert right.parameters == {}
