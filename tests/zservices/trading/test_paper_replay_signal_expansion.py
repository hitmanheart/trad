# tests/zservices/trading/test_paper_replay_signal_expansion.py

from __future__ import annotations

from zservices.trading.trading_plan_offline_evaluation_service import (
    _expand_replay_signals_with_zero_targets,
)


def _signal_target_position(signal: dict[str, object]) -> float:
    value = signal.get("target_position")
    assert isinstance(value, int | float | str)
    return float(value)


def test_expand_replay_signals_adds_zero_for_tracked_dropped_symbols() -> None:
    tracked: set[str] = set()

    # Day 1: A, B
    sigs1 = [{"symbol": "AAA", "target_position": 0.1}, {"symbol": "BBB", "target_position": 0.2}]
    out1, tracked = _expand_replay_signals_with_zero_targets(engine_signals=sigs1, tracked_symbols=tracked)
    assert set(tracked) == {"AAA", "BBB"}
    assert {"AAA", "BBB"} == {s["symbol"] for s in out1}
    assert all(_signal_target_position(s) > 0 for s in out1)

    # Day 2: only A appears => B must be explicitly 0 for sell.
    sigs2 = [{"symbol": "AAA", "target_position": 0.1}]
    out2, tracked2 = _expand_replay_signals_with_zero_targets(engine_signals=sigs2, tracked_symbols=tracked)
    assert tracked2 == {"AAA", "BBB"}
    by_sym = {
        str(signal["symbol"]): _signal_target_position(signal)
        for signal in out2
    }
    assert by_sym["AAA"] == 0.1
    assert by_sym["BBB"] == 0.0
