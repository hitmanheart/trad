"""文件路径：tests/unit/zservices/test_trader_prediction_adapter.py
文件名：test_trader_prediction_adapter.py
主要功能/职责：回归测试：production 计划生成的 trader 预测适配器必须 long-only 且确定性。
"""

from __future__ import annotations

import pandas as pd

from zservices.trading.trading_plan_generation_service import _predict_trader_decision


class _DummyIntTrader:
    def __init__(self, action: int, position_size: float = 0.12):
        self._action = int(action)
        self.position_size = float(position_size)

    def generate_signals(self, data: pd.DataFrame):  # noqa: ANN001
        _ = data
        return self._action


def test_predict_adapter_long_only_for_int_actions() -> None:
    df = pd.DataFrame({"close": [1.0, 1.01, 1.02]})

    out_buy = _predict_trader_decision(trader=_DummyIntTrader(1, 0.12), trader_type="opportunistic", ohlcv=df)
    assert out_buy["action"] == "buy"
    assert out_buy["position"] == 0.12
    assert 0.0 <= float(out_buy["confidence"]) <= 1.0

    out_neg = _predict_trader_decision(trader=_DummyIntTrader(-1, 0.12), trader_type="opportunistic", ohlcv=df)
    assert out_neg["action"] == "hold"
    assert out_neg["position"] == 0.0
    assert 0.0 <= float(out_neg["confidence"]) <= 1.0

    out_zero = _predict_trader_decision(trader=_DummyIntTrader(0, 0.12), trader_type="opportunistic", ohlcv=df)
    assert out_zero["action"] == "hold"
    assert out_zero["position"] == 0.0


def test_predict_adapter_is_deterministic_for_same_input() -> None:
    df = pd.DataFrame({"close": [1.0, 1.01, 1.02]})
    trader = _DummyIntTrader(1, 0.08)

    a = _predict_trader_decision(trader=trader, trader_type="opportunistic", ohlcv=df)
    b = _predict_trader_decision(trader=trader, trader_type="opportunistic", ohlcv=df)
    assert a == b


def test_opportunistic_trader_position_size_used_by_adapter() -> None:
    from strategies.ai_traders.trader_opportunistic import OpportunisticTrader

    inc = pd.DataFrame({"close": [1.0, 1.01, 1.02]})
    dec = pd.DataFrame({"close": [1.0, 0.99, 0.98]})

    trader = OpportunisticTrader({"position_size": 0.1})

    out_inc = _predict_trader_decision(trader=trader, trader_type="opportunistic", ohlcv=inc)
    assert out_inc["action"] in {"buy", "hold"}
    if out_inc["action"] == "buy":
        assert out_inc["position"] == 0.1

    out_dec = _predict_trader_decision(trader=trader, trader_type="opportunistic", ohlcv=dec)
    assert out_dec["action"] == "hold"
    assert out_dec["position"] == 0.0
