"""
文件路径：tests/unit/zservices/jobs/test_scheduler_fundamental_analysis_boundary.py
文件名：test_scheduler_fundamental_analysis_boundary.py
文件职责：保护 scheduler 的 fundamental_analysis 任务只作为独立历史分析任务留存，不误接入正式赚钱主链。
"""

from __future__ import annotations

import pandas as pd

from zservices.jobs.data_update_scheduler.scheduler_training_mixin import (
    DataUpdateSchedulerTrainingMixin,
)
from zservices.jobs.data_update_scheduler.state_store import DataUpdateTask
from zservices.jobs.data_update_scheduler.task_defs import DataUpdateTaskType, TaskPriority


class _DummyStockPoolManager:
    is_initialized = True

    def initialize(self) -> None:
        return None

    def get_stock_pool(self):  # noqa: ANN201
        import pandas as pd

        return pd.DataFrame({"symbol": ["000001.SZ", "000002.SZ"]})


class _DummyFactory:
    @staticmethod
    def get_instance() -> "_DummyFactory":
        return _DummyFactory()

    def get_stock_pool_manager(self, config_manager=None):  # noqa: ANN001, ANN201
        _ = config_manager
        return _DummyStockPoolManager()


class _DummyCandidateResult:
    candidate_symbols_by_trader = {"stable": ["000001.SZ", "000002.SZ"]}
    candidate_scores_by_trader = {
        "stable": [
            {"symbol": "000001.SZ", "score": 0.8},
            {"symbol": "000002.SZ", "score": 0.7},
        ]
    }


class _Host(DataUpdateSchedulerTrainingMixin):
    pass


def test_scheduler_fundamental_analysis_writes_historical_boundary_metadata(monkeypatch) -> None:
    monkeypatch.setattr(
        "trad_data.stock_pool_factory.StockPoolManagerFactory.get_instance",
        lambda: _DummyFactory(),
    )
    monkeypatch.setattr(
        "zservices.trading.candidate_generation_service.generate_candidates_by_trader",
        lambda *args, **kwargs: _DummyCandidateResult(),
    )
    monkeypatch.setattr(
        "share.utils.daily_basic_fundamental_service.LocalDailyBasicFundamentalService.load_snapshot",
        lambda self, as_of_yyyymmdd: pd.DataFrame(
            {
                "symbol": ["000001.SZ", "000002.SZ"],
                "ts_code": ["000001.SZ", "000002.SZ"],
                "trade_date": [as_of_yyyymmdd, as_of_yyyymmdd],
                "pe": [10.0, 12.0],
                "pb": [1.1, 1.3],
                "ps": [2.0, 2.2],
                "dv_ttm": [3.0, 2.0],
            }
        ).set_index("symbol", drop=False),
    )

    task = DataUpdateTask(
        task_id="fa_1",
        task_type=DataUpdateTaskType.FUNDAMENTAL_ANALYSIS,
        priority=TaskPriority.LOW,
        metadata={"max_fundamental_symbols": 2, "top_n": 1, "as_of_date": "2026-03-31"},
    )

    ok = _Host()._execute_fundamental_analysis(task, "trace-fa-1")

    assert ok is True
    meta = task.metadata["fundamental_summary"]
    assert meta["chain_boundary"] == "historical_analysis_only"
    assert meta["mainline_affects_formal_selection"] is False
    assert meta["mainline_affects_formal_rl_training"] is False
    assert meta["mainline_affects_formal_trading_plan"] is False
    assert meta["fundamental_data_mode"] == "daily_basic"
    assert meta["analysis_backend"] == "local_daily_basic_fundamental_service"
    assert meta["analysis_as_of_date"] == "2026-03-31"
    assert meta["analyzed_count"] == 2
    assert meta["top_symbols"][0]["symbol"] == "000001.SZ"
