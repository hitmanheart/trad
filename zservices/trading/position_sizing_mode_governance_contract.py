"""
文件路径：zservices/trading/position_sizing_mode_governance_contract.py
文件名：position_sizing_mode_governance_contract.py
文件职责：统一 Bayes/Kelly 仓位治理的正式契约默认值，避免 compare 刷新、policy 判定、闭环工具各写一套门槛与节奏。
"""

from __future__ import annotations

JsonDict = dict[str, object]


def get_position_sizing_mode_governance_contract() -> JsonDict:
    """
    我们想做什么（目标）：
    - 给 Bayes/Kelly 仓位治理提供唯一默认契约来源。

    为什么要做（贴近炒股赚钱）：
    - 如果 compare 窗口、晋级门槛、自动复评节奏散落在多个地方，
      同一份历史证据就可能得到两种结论，直接导致真钱仓位忽大忽小。

    做完如何判断有没有用（验收）：
    - weekly_governance_review、显式 compare、policy service
      读取到的默认参数完全一致。
    """

    return {
        "schema_version": 1,
        "policy": {
            "mode_a": "kelly_cap_only",
            "mode_b": "bayes_kelly",
            "min_valid_windows": 8,
            "min_delta_total_return": 0.001,
            "max_drawdown_worsen_allowed": 0.0025,
            "max_age_days": 21,
            "release_scope": "manual_authorized_layer3_position_sizing_small_scope",
            "rollback_strategy": "manual_backup_restore_via_create_backup_v2",
        },
        "compare": {
            "cadence_weeks": 1,
            "window_ends_file": "runtime_data/window_ends_position_sizing_52.txt",
            "max_windows": 52,
            "eval_horizon_trading_days": 60,
            "calibration_path": None,
            "posterior_path": None,
            "mode_a": "kelly_cap_only",
            "mode_b": "bayes_kelly",
            "apply_mode": "enforce",
            "resume": True,
            "continue_on_error": True,
            "overwrite_plans": False,
            "max_trade_fraction_per_day": 0.5,
            "require_evidence": True,
        },
        "ui_notification": {
            "source": "weekly_governance_review.position_sizing_auto_review",
        },
    }


__all__ = ["get_position_sizing_mode_governance_contract"]
