"""
文件路径：tests/unit/zservices/jobs/test_scheduler_stock_selection_short_history_fill.py
文件名：test_scheduler_stock_selection_short_history_fill.py
文件职责：
- 验证"短历史新股过滤 + 从更深排名补齐 top_k"的执行语义：
  即使 top_k 前缀含短历史标的，最终落盘 selected_symbols 仍尽量保持固定 top_k（可补齐时）。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest


@dataclass
class _DummySelectionResult:
    selected_symbols: object
    scores: object
    diagnostics: object
    used_moe: object = False
    trace_id: object = "dummy-trace"
    ranked_symbols: object = None
    ranked_scores: object = None


class _SelectorStub:
    def get_performance_report(self) -> dict[str, Any]:
        return {}


class _RunSelectorStub:
    def __init__(self, *, ranked: list[str], scores: list[float]) -> None:
        self._ranked = ranked
        self._scores = scores

    def __call__(self, selector: object, request: object, market_data: object) -> _DummySelectionResult:
        _ = selector
        _ = request
        _ = market_data
        return _DummySelectionResult(
            selected_symbols=self._ranked,
            scores=self._scores,
            diagnostics={"mode": "dummy"},
            used_moe=False,
            trace_id="t1",
        )


def _write_symbol_daily(sym_dir: Path, symbol: str, first_day: str, last_day: str) -> None:
    p = sym_dir / f"{symbol}_stock_daily.csv"
    p.write_text(
        "trade_date,symbol,open,high,low,close,volume\n"
        f"{first_day},{symbol},1,1,1,1,1\n"
        f"{last_day},{symbol},1,1,1,1,1\n",
        encoding="utf-8",
    )


def _as_object_dict(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        return {}
    return {key: item for key, item in value.items() if isinstance(key, str)}


def test_short_history_filter_fills_to_top_k(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("TRAD_DATA_DIR", str(tmp_path / "trad_data_root"))

    from config.path_manager import PathManager
    from zservices.jobs.data_update_scheduler.scheduler_stock_selection import (
        _run_selection_for_traders,
    )

    pm = PathManager()
    raw = pm.get_data_dir("raw")
    sym_dir = raw / "stock" / "stock_daily" / "symbol"
    sym_dir.mkdir(parents=True, exist_ok=True)

    # as_of=2026-02-04, lookback=180 calendar days -> need_start=2025-08-08
    long_ok = ["000001.SZ", "000002.SZ", "000004.SZ"]
    short_bad = ["688809.SH", "301638.SZ"]

    for s in long_ok:
        _write_symbol_daily(sym_dir, s, first_day="2025-08-08", last_day="2026-02-04")
    for s in short_bad:
        _write_symbol_daily(sym_dir, s, first_day="2025-12-30", last_day="2026-02-04")

    ranked = [short_bad[0], short_bad[1], *long_ok]
    scores = [5.0, 4.0, 3.0, 2.0, 1.0]

    def _build_req(**kwargs: Any) -> dict[str, Any]:
        return kwargs

    # Use >1200 universe to force "universe-level" history gate to be skipped; we rely on the
    # final enforcement + fill logic on ranked results.
    big_universe = [f"X{i:04d}.SZ" for i in range(1201)]

    by_trader, _shadow, _primary = _run_selection_for_traders(
        normalized_trader_types=["stable"],
        primary_trader_type="stable",
        universe=big_universe,
        universe_source="stock_pool",
        candidate_universe_by_trader=None,
        challenger_candidate_universe_by_trader=None,
        selector=_SelectorStub(),
        build_stock_selection_request=_build_req,
        run_stock_selection=_RunSelectorStub(ranked=ranked, scores=scores),
        as_of_date="2026-02-04",
        risk_profile="neutral",
        trace_id="trace",
        market_data=None,
        max_by_trader={},
        default_top_k=3,
        tradable_symbols=None,
        execution_short_history_calendar_lookback_days=180,
        enable_execution_short_history_filter=True,
    )

    stable = _as_object_dict(by_trader.get("stable"))
    selected = stable.get("selected_symbols")
    out_scores = stable.get("scores")
    assert isinstance(selected, list)
    assert isinstance(out_scores, list)

    assert selected == long_ok
    assert len(selected) == 3
    assert len(out_scores) == 3
    assert out_scores == [3.0, 2.0, 1.0]
    assert stable.get("ranked_symbols") == ranked
    assert stable.get("ranked_scores") == scores
    assert stable.get("ranked_score_schema_version") == "v1_float_aligned"

    gate = _as_object_dict(stable.get("execution_history_gate"))
    assert gate.get("enabled") is True
    fill_target_top_k = gate.get("fill_target_top_k")
    assert isinstance(fill_target_top_k, int)
    assert fill_target_top_k == 3
    assert gate.get("fill_status") == "full"


def test_explicit_complete_rank_is_preserved_while_execution_is_top_k() -> None:
    from zservices.jobs.data_update_scheduler.scheduler_stock_selection import (
        _run_selection_for_traders,
    )

    class _ExplicitRunSelector:
        def __call__(self, selector: object, request: object, market_data: object) -> _DummySelectionResult:
            _ = selector
            _ = request
            _ = market_data
            return _DummySelectionResult(
                selected_symbols=["AAA.SZ", "BBB.SZ", "CCC.SZ", "DDD.SZ"],
                scores=[0.9, 0.8, 0.7, 0.6],
                diagnostics={"mode": "lgbm_ranker", "candidate_count": 4},
                ranked_symbols=["AAA.SZ", "BBB.SZ", "CCC.SZ", "DDD.SZ"],
                ranked_scores=[0.9, 0.8, 0.7, 0.6],
            )

    by_trader, _shadow, _primary = _run_selection_for_traders(
        normalized_trader_types=["stable"],
        primary_trader_type="stable",
        universe=["AAA.SZ", "BBB.SZ", "CCC.SZ", "DDD.SZ"],
        universe_source="candidate_generation",
        candidate_universe_by_trader={"stable": ["AAA.SZ", "BBB.SZ", "CCC.SZ", "DDD.SZ"]},
        challenger_candidate_universe_by_trader=None,
        selector=object(),
        build_stock_selection_request=lambda **kwargs: kwargs,
        run_stock_selection=_ExplicitRunSelector(),
        as_of_date="2026-08-28",
        risk_profile="neutral",
        trace_id="trace",
        market_data=None,
        max_by_trader={},
        default_top_k=2,
        tradable_symbols=None,
        execution_short_history_calendar_lookback_days=0,
        enable_execution_short_history_filter=False,
    )

    stable = _as_object_dict(by_trader["stable"])
    assert stable["selected_symbols"] == ["AAA.SZ", "BBB.SZ"]
    assert stable["scores"] == [0.9, 0.8]
    assert stable["ranked_symbols"] == ["AAA.SZ", "BBB.SZ", "CCC.SZ", "DDD.SZ"]
    assert stable["ranked_scores"] == [0.9, 0.8, 0.7, 0.6]


def test_lgbm_missing_complete_rank_fails_fast_instead_of_emitting_empty_selection() -> None:
    from zservices.jobs.data_update_scheduler.scheduler_stock_selection import (
        _run_selection_for_traders,
    )

    class _IncompleteRunSelector:
        def __call__(self, selector: object, request: object, market_data: object) -> _DummySelectionResult:
            _ = selector
            _ = request
            _ = market_data
            return _DummySelectionResult(
                selected_symbols=["AAA.SZ", "BBB.SZ"],
                scores=[0.9, 0.8],
                diagnostics={"mode": "lgbm_ranker", "candidate_count": 10},
            )

    with pytest.raises(RuntimeError, match="lgbm_complete_rank_trace_missing"):
        _run_selection_for_traders(
            normalized_trader_types=["stable"],
            primary_trader_type="stable",
            universe=["AAA.SZ", "BBB.SZ"],
            universe_source="candidate_generation",
            candidate_universe_by_trader={"stable": ["AAA.SZ", "BBB.SZ"]},
            challenger_candidate_universe_by_trader=None,
            selector=object(),
            build_stock_selection_request=lambda **kwargs: kwargs,
            run_stock_selection=_IncompleteRunSelector(),
            as_of_date="2026-08-28",
            risk_profile="neutral",
            trace_id="trace",
            market_data=None,
            max_by_trader={},
            default_top_k=2,
            tradable_symbols=None,
            execution_short_history_calendar_lookback_days=0,
            enable_execution_short_history_filter=False,
        )
