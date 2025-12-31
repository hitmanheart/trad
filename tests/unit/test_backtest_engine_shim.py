"""
文件路径：tests/unit/test_backtest_engine_shim.py
文件名：test_backtest_engine_shim.py
主要功能/职责：验证 BacktestEngine 兼容入口的配置适配不发生“成本=0”静默漂移。
"""

from __future__ import annotations

from backtest.engine.backtest_engine import _coerce_eval_config
from share.contracts.evaluation_contracts import EvaluationConfig


def test_coerce_eval_config_uses_contract_defaults_when_missing() -> None:
    cfg = _coerce_eval_config(
        {
            "symbol": "000001.SZ",
            "start_date": "2023-01-01",
            "end_date": "2023-01-31",
        }
    )
    default_commission = float(EvaluationConfig.__dataclass_fields__["commission"].default)  # type: ignore[attr-defined]
    default_slippage = float(EvaluationConfig.__dataclass_fields__["slippage"].default)  # type: ignore[attr-defined]
    assert cfg.commission == default_commission
    assert cfg.slippage == default_slippage


def test_coerce_eval_config_respects_legacy_commission_rate_key() -> None:
    cfg = _coerce_eval_config(
        {
            "symbol": "000001.SZ",
            "start_date": "2023-01-01",
            "end_date": "2023-01-31",
            "commission_rate": 0.123,
            "slippage_rate": 0.456,
        }
    )
    assert cfg.commission == 0.123
    assert cfg.slippage == 0.456
