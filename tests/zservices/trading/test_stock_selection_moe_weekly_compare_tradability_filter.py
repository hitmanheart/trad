from __future__ import annotations

from dataclasses import dataclass

import pandas as pd


def test_run_selection_applies_tradability_filter_on_recompute(monkeypatch) -> None:
    # We only test the local behavior of `_run_selection`:
    # - does not download
    # - filters out non-tradable symbols (volume<=0) before calling selector
    from zservices.trading.stock_selection_moe_weekly_compare_service import _run_selection

    @dataclass(frozen=True)
    class _SymbolsResult:
        symbols: list[str]

    class _FakeUnifiedSymbolService:
        is_initialized = True

        def initialize(self) -> None:
            return None

        def get_stock_symbols(self, _cfg) -> _SymbolsResult:  # noqa: ANN001
            return _SymbolsResult(symbols=["AAA", "BBB"])

    class _FakeDM:
        def load_equity_market_data(self, *, as_of_date: str, universe: list[str]):  # noqa: ANN001
            # AAA tradable, BBB suspended/non-trading (volume=0)
            out = {}
            for s in universe:
                if s == "AAA":
                    out[s] = pd.DataFrame([{"volume": 100.0, "close": 10.0}], index=[as_of_date])
                else:
                    out[s] = pd.DataFrame([{"volume": 0.0, "close": 10.0}], index=[as_of_date])
            return out

    class _FakeDMFactory:
        def get_instance(self, *, source: str):  # noqa: ANN001
            assert source == "local"
            return _FakeDM()

    class _FakeSelector:
        def __init__(self) -> None:
            self._pool: list[str] = []

        def set_stock_pool(self, pool: list[str]) -> None:
            self._pool = list(pool)

        def select_stocks(self, _market_snapshot, *, trader_type: str):  # noqa: ANN001
            _ = trader_type
            # Echo the pool to prove filtering happened before selection.
            return list(self._pool)

    def _fake_create_stock_selector(_cfg, *, data_manager):  # noqa: ANN001
        _ = _cfg, data_manager
        return _FakeSelector()

    monkeypatch.setattr(
        "zservices.data.unified_symbol_service.UnifiedSymbolService",
        _FakeUnifiedSymbolService,
    )
    monkeypatch.setattr(
        "zinfra.persistence.unified_data_manager_factory.get_unified_data_manager_factory",
        lambda: _FakeDMFactory(),
    )
    monkeypatch.setattr(
        "strategies.stock_selector_moe.create_stock_selector",
        _fake_create_stock_selector,
    )

    res = _run_selection(as_of_date="2026-01-26", trader_type="stable", mode="sl", trace_id="t")
    assert bool(res.get("success")) is True
    assert res.get("selected_symbols") == ["AAA"]
    assert int(res.get("universe_size_raw") or 0) == 2
    assert int(res.get("universe_excluded_not_tradable") or 0) == 1
    excl = res.get("universe_exclusions") or {}
    assert str(excl.get("status") or "") in {"success", "skipped"}


def test_run_selection_passes_manifest_bound_lgbm_config_to_selector(monkeypatch) -> None:
    from zservices.trading.stock_selection_moe_weekly_compare_service import _run_selection

    captured: dict[str, object] = {}

    class _FakeDM:
        def load_equity_market_data(self, *, as_of_date: str, universe: list[str]):  # noqa: ANN001
            return {s: pd.DataFrame([{"volume": 100.0, "close": 10.0}], index=[as_of_date]) for s in universe}

    class _FakeSelector:
        def __init__(self) -> None:
            self._pool: list[str] = []

        def set_stock_pool(self, pool: list[str]) -> None:
            self._pool = list(pool)

        def select_stocks(self, _market_snapshot, *, trader_type: str):  # noqa: ANN001
            _ = trader_type
            return list(self._pool)

    def _fake_create_stock_selector(cfg, *, data_manager):  # noqa: ANN001
        captured["cfg"] = dict(cfg)
        captured["data_manager"] = data_manager
        return _FakeSelector()

    class _Ctx:
        universe = ["AAA", "BBB"]
        data_manager = _FakeDM()
        stock_pool = None
        selector_cache = {}

    monkeypatch.setattr("strategies.stock_selector_moe.create_stock_selector", _fake_create_stock_selector)

    res = _run_selection(
        as_of_date="2026-03-25",
        trader_type="stable",
        mode="lgbm_ranker",
        trace_id="t:lgbm",
        runner_ctx=_Ctx(),
        selector_config_override={
            "lgbm_ranker_model_paths": {"stable": "models/stock_selection_lgbm_ranker/stable__job_v5.pkl"},
            "lgbm_ranker_manifest_path": "runtime_data/stock_selection_lgbm_ranker/job_v5.json",
            "lgbm_ranker_binding_job_id": "job_v5",
        },
    )

    assert bool(res.get("success")) is True
    assert res.get("selected_symbols") == ["AAA", "BBB"]
    cfg = captured["cfg"]
    assert isinstance(cfg, dict)
    assert cfg["lgbm_ranker_enabled"] is True
    assert cfg["lgbm_ranker_model_paths"] == {"stable": "models/stock_selection_lgbm_ranker/stable__job_v5.pkl"}
    assert cfg["lgbm_ranker_manifest_path"] == "runtime_data/stock_selection_lgbm_ranker/job_v5.json"
