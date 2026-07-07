"""
文件路径：tests/unit/zservices/jobs/test_scheduler_trading_plan_offline_eval_horizons.py
文件名：test_scheduler_trading_plan_offline_eval_horizons.py
文件职责：保护 scheduled trading_plan_offline_eval 的 horizon 解析，确保默认只跟踪正式 fair25d 权重主窗口。
"""

from __future__ import annotations


def test_resolve_offline_eval_horizons_includes_formal_weight_horizon(monkeypatch) -> None:
    monkeypatch.setattr(
        "config.unified_config_v2.get_config_value",
        lambda path, default=None: 25
        if path == "trading_plan_generation.offline_eval_horizon"
        else default,
    )

    from zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_trading_plan_offline_eval import (
        _resolve_offline_eval_horizons,
    )

    assert _resolve_offline_eval_horizons(task_metadata={}) == [25]


def test_resolve_offline_eval_horizons_keeps_explicit_request_windows(monkeypatch) -> None:
    monkeypatch.setattr(
        "config.unified_config_v2.get_config_value",
        lambda path, default=None: 25
        if path == "trading_plan_generation.offline_eval_horizon"
        else default,
    )

    from zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_trading_plan_offline_eval import (
        _resolve_offline_eval_horizons,
    )

    assert _resolve_offline_eval_horizons(task_metadata={"horizons": [10, "bad", 0]}) == [
        10,
        25,
    ]
