"""
文件路径：tests/e2e/test_formal_trading_day_pipeline.py
文件名：test_formal_trading_day_pipeline.py
文件职责：以隔离的确定性数据验证正式选股快照到计划导出，以及连续交易日计划到离线评估的关键接线。
"""

from __future__ import annotations

import json
import threading
from collections.abc import Mapping
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pandas as pd
import pytest

from share.types import TaskStatus
from zservices.jobs.data_update_scheduler.context_utils import CompletedTaskLike
from zservices.jobs.data_update_scheduler.scheduler_config import DataUpdateSchedulerConfig
from zservices.jobs.data_update_scheduler.scheduler_selection_mixin import (
    DataUpdateSchedulerSelectionMixin,
)
from zservices.jobs.data_update_scheduler.scheduler_stock_selection import (
    CandidateGenerationOutputs,
    execute_stock_selection,
)
from zservices.jobs.data_update_scheduler.scheduler_trader_plan_export import (
    _LoggerLike,
    _SchedulerConfigLike,
    execute_trader_plan_export,
)
from zservices.jobs.data_update_scheduler.state_store import DataUpdateTask
from zservices.jobs.data_update_scheduler.task_defs import DataUpdateTaskType, TaskPriority

AS_OF_DATE = "2026-01-30"
SYMBOL = "000001.SZ"
TRADING_DAYS = [day.strftime("%Y-%m-%d") for day in pd.bdate_range("2026-01-02", periods=25)]


class _SelectionResult:
    selected_symbols = [SYMBOL]
    scores = [0.9]
    trace_id = "e2e-selection"
    diagnostics: dict[str, object] = {"selection_kind": "stable"}
    used_moe = False


class _Selector:
    def get_performance_report(self) -> Mapping[str, object]:
        return {"performance_stats": {}, "selector_runtime_path_summary": {}}


class _DataManager:
    def load_equity_market_data(self, *, as_of_date: str, universe: list[str]) -> pd.DataFrame:
        return pd.DataFrame(
            {
                "symbol": list(universe),
                "trade_date": [as_of_date] * len(universe),
                "open": [10.0] * len(universe),
                "high": [10.2] * len(universe),
                "low": [9.8] * len(universe),
                "close": [10.1] * len(universe),
                "volume": [1000.0] * len(universe),
            }
        )


class _SymbolService:
    is_initialized = True

    def get_stock_symbols(self, _config: object) -> SimpleNamespace:
        return SimpleNamespace(symbols=[SYMBOL], source="stock_pool")


class _TradeGate:
    gate_version_id = "gate_v0"

    def decide(self, **_kwargs: object) -> dict[str, object]:
        return {"status": "ok", "facts_only": True}


class _CompletedTask:
    def __init__(self, task: DataUpdateTask) -> None:
        self._task = task

    @property
    def task_type(self) -> object:
        return self._task.task_type

    @property
    def metadata(self) -> dict[str, object]:
        return self._task.metadata


class _Logger:
    def info(self, msg: str, *args: object, **kwargs: object) -> object:
        del msg, args, kwargs
        return None

    def warning(self, msg: str, *args: object, **kwargs: object) -> object:
        del msg, args, kwargs
        return None

    def error(self, msg: str, *args: object, **kwargs: object) -> object:
        del msg, args, kwargs
        return None


class _Scheduler(DataUpdateSchedulerSelectionMixin):
    def __init__(self) -> None:
        self.logger: _LoggerLike = _Logger()
        self.config: _SchedulerConfigLike = DataUpdateSchedulerConfig(
            history_dir="runtime_data/history"
        )
        self.market_env_judge: object | None = None
        self._completed_tasks: dict[str, CompletedTaskLike] = {}
        self.completed_tasks: Mapping[str, CompletedTaskLike] = self._completed_tasks
        self.lock = threading.Lock()

    def record_completed_task(self, task: DataUpdateTask) -> None:
        self._completed_tasks[task.task_id] = _CompletedTask(task)

    def _write_json(self, path: Path, payload: object) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def _json_safe(self, payload: object) -> object:
        return payload

    def _execute_signal_generation(self, _task: DataUpdateTask, _trace_id: str) -> bool:
        return True


def _write_plan(path: Path, *, as_of_date: str, trader_type: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "plan_metadata": {"as_of_date": as_of_date, "trader_type": trader_type},
        "trading_plan": {"status": "ok", "orders": [], "total_value": 100000.0},
        "signals": [{"symbol": SYMBOL, "target_position": 0.1, "signal_action": "buy"}],
        "diagnostics": {
            "trader": {
                "rl_serving_summary": {
                    "status": "ready",
                    "projection": {"selected_ranked_symbol_count": 1},
                    "action_counts": {"buy": 1},
                }
            }
        },
    }
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def _patch_selection_boundaries(monkeypatch: pytest.MonkeyPatch) -> None:
    import config
    import strategies.stock_selector as selector_module
    import zinfra.persistence.unified_data_manager as data_manager_module
    import zservices.data.unified_symbol_service as symbol_module
    import zservices.jobs.data_update_scheduler.scheduler_stock_selection as selection_module
    import zservices.trading.stock_selection_service as selection_service
    import zservices.trading.trade_gate_service as trade_gate_module
    import zservices.trading.trading_plan_generation_service as plan_service

    monkeypatch.setattr(config, "get_config_value", lambda *_args, **_kwargs: {})
    monkeypatch.setattr(selector_module, "create_stock_selector", lambda *_args, **_kwargs: _Selector())
    monkeypatch.setattr(data_manager_module, "get_local_unified_data_manager", lambda: _DataManager())
    monkeypatch.setattr(symbol_module, "get_unified_symbol_service", lambda: _SymbolService())
    monkeypatch.setattr(
        selection_module,
        "_try_run_candidate_generation",
        lambda **_kwargs: CandidateGenerationOutputs(),
    )
    monkeypatch.setattr(selection_service, "build_stock_selection_request", lambda **kwargs: kwargs)
    monkeypatch.setattr(selection_service, "run_stock_selection", lambda *_args, **_kwargs: _SelectionResult())
    monkeypatch.setattr(selection_service, "coerce_market_snapshot_df", lambda value: value)
    monkeypatch.setattr(
        selection_service,
        "filter_universe_tradable_as_of_snapshot",
        lambda **kwargs: (list(kwargs["universe"]), {"status": "ok"}),
    )
    monkeypatch.setattr(
        plan_service,
        "try_build_trading_plan_generation_config_from_ssot",
        lambda: SimpleNamespace(candidate_ohlcv_lookback_days=0),
    )
    monkeypatch.setattr(
        trade_gate_module,
        "get_trade_gate_service_factory",
        lambda: SimpleNamespace(create=lambda **_kwargs: _TradeGate()),
    )


@pytest.mark.e2e
def test_formal_selection_stops_when_candidate_generation_is_not_ready(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    import zservices.jobs.data_update_scheduler.scheduler_stock_selection as selection_module

    _patch_selection_boundaries(monkeypatch)
    monkeypatch.setattr(
        selection_module,
        "_try_run_candidate_generation",
        lambda **_kwargs: CandidateGenerationOutputs(error="RuntimeError:point_in_time_pool_missing"),
    )
    scheduler = _Scheduler()
    task = DataUpdateTask(
        task_id="daily_20260130_selection_candidate_not_ready",
        task_type=DataUpdateTaskType.STOCK_SELECTION,
        priority=TaskPriority.NORMAL,
        metadata={
            "workflow_id": "daily_20260130",
            "as_of_date": AS_OF_DATE,
            "trader_types": ["stable"],
            "max_selections": 1,
            "max_selections_by_trader": {"stable": 1},
        },
    )

    assert execute_stock_selection(scheduler, task, "e2e-candidate-not-ready") is False
    assert task.metadata["candidate_generation_error"] == "RuntimeError:point_in_time_pool_missing"
    assert "CandidateGeneration 数据未就绪" in str(task.error_message)


@pytest.mark.e2e
def test_formal_selection_snapshot_flows_into_plan_export(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """正式选股入口生成的快照必须被同一 workflow 的计划导出消费。"""
    monkeypatch.chdir(tmp_path)
    import zservices.accounting.account_snapshot_service as account_snapshot_module

    monkeypatch.setattr(
        account_snapshot_module,
        "_configured_account_snapshot_service_provider",
        account_snapshot_module.AccountSnapshotService,
    )
    accounting_dir = tmp_path / "runtime_data" / "accounting"
    accounting_dir.mkdir(parents=True, exist_ok=True)
    (accounting_dir / "account_epoch.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "epoch_id": "e2e_formal_pipeline_20260130",
                "reset_at": AS_OF_DATE,
                "initial_capital": 200000.0,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    _patch_selection_boundaries(monkeypatch)

    scheduler = _Scheduler()
    selection_task = DataUpdateTask(
        task_id="daily_20260130_selection",
        task_type=DataUpdateTaskType.STOCK_SELECTION,
        priority=TaskPriority.NORMAL,
        metadata={
            "workflow_id": "daily_20260130",
            "as_of_date": AS_OF_DATE,
            "trader_types": ["stable"],
            "max_selections": 1,
            "max_selections_by_trader": {"stable": 1},
            "enable_execution_short_history_filter": False,
        },
    )

    assert execute_stock_selection(scheduler, selection_task, "e2e-selection") is True
    snapshot_paths = selection_task.metadata.get("stock_selection_snapshot_paths")
    assert isinstance(snapshot_paths, dict)
    history_path = Path(str(snapshot_paths["runtime_history"]))
    assert history_path.exists()
    snapshot = json.loads(history_path.read_text(encoding="utf-8"))
    assert snapshot["stock_selection_by_trader"]["stable"]["selected_symbols"] == [SYMBOL]

    selection_task.status = TaskStatus.COMPLETED
    scheduler.record_completed_task(selection_task)
    generation_calls: list[dict[str, object]] = []

    def _generate_plan(**kwargs: Any) -> None:
        generation_calls.append(dict(kwargs))
        output_dir = Path(str(kwargs["output_dir"]))
        trader_types = kwargs.get("trader_types")
        if isinstance(trader_types, list):
            _write_plan(
                output_dir / f"trading_plan_{trader_types[0]}.json",
                as_of_date=str(kwargs["as_of_date"]),
                trader_type=str(trader_types[0]),
            )
            return
        _write_plan(
            output_dir / "trading_plan_final.json",
            as_of_date=str(kwargs["as_of_date"]),
            trader_type="default",
        )

    import zservices.jobs.data_update_scheduler.scheduler_trader_plan_export as export_module
    import zservices.preflight.local_data_coverage_service as coverage_module
    import zservices.preflight.paper_trading_feedback_service as feedback_module
    import zservices.trading.trading_plan_generation_service as plan_module
    import zservices.trading.trading_plan_offline_evaluation_service as evaluation_module

    monkeypatch.setattr(plan_module, "generate_trading_plan_for_date", _generate_plan)
    monkeypatch.setattr(
        coverage_module,
        "ensure_local_stock_daily_covers_trading_day_window",
        lambda **_kwargs: {"status": "ok", "excluded_symbols": []},
    )
    monkeypatch.setattr(export_module, "_persist_trader_plan_summary_snapshot", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(export_module, "_write_summary_csv", lambda **_kwargs: "summary.csv")
    monkeypatch.setattr(
        evaluation_module,
        "generate_paper_trading_last_report",
        lambda **_kwargs: {"status": "no_data"},
    )
    monkeypatch.setattr(feedback_module, "generate_paper_trading_feedback_report", lambda **_kwargs: {"status": "ok"})

    plan_task = DataUpdateTask(
        task_id="daily_20260130_plan",
        task_type=DataUpdateTaskType.TRADER_PLAN_EXPORT,
        priority=TaskPriority.LOW,
        metadata={
            "workflow_id": "daily_20260130",
            "as_of_date": AS_OF_DATE,
            "trader_types": ["stable"],
            "plan_output_root": "reports/trader_plans",
            "plan_generation": {"mode": "force_regenerate"},
                "accounting_health_gate_enabled": False,
            "trade_executability_snapshot_gate_enabled": False,
        },
    )

    assert execute_trader_plan_export(scheduler, plan_task, "e2e-plan") is True
    assert (tmp_path / "reports/trader_plans" / AS_OF_DATE / "trading_plan_final.json").exists()
    assert (tmp_path / "reports/trader_plans" / AS_OF_DATE / "trading_plan_stable.json").exists()
    stable_call = next(call for call in generation_calls if call.get("trader_types") == ["stable"])
    plan_inputs = stable_call.get("plan_inputs")
    assert isinstance(plan_inputs, dict)
    stable_inputs = plan_inputs["stable"]
    assert stable_inputs["candidate_pool"]["preview"] == [SYMBOL]
    assert stable_inputs["candidate_pool"]["stock_selection_snapshot_paths"]["runtime_history"] == str(
        history_path
    ).replace("\\", "/")


class _Calendar:
    def get_trading_days(self, *, start_date: str, end_date: str) -> SimpleNamespace:
        days = [day for day in TRADING_DAYS if start_date <= day <= end_date]
        return SimpleNamespace(trading_days=days, source="e2e_fixture", cache_hit=True, error_message=None)


class _ReplayDataManager:
    def get_stock_data(
        self,
        symbol: str,
        start_date: str,
        end_date: str,
        with_indicators: bool = False,
    ) -> pd.DataFrame:
        _ = (symbol, with_indicators)
        dates = [day for day in TRADING_DAYS if start_date <= day <= end_date]
        close = pd.Series([10.0 + index * 0.1 for index in range(len(dates))], index=pd.to_datetime(dates))
        return pd.DataFrame(
            {"open": close, "high": close + 0.1, "low": close - 0.1, "close": close, "volume": 1000.0}
        )


@pytest.mark.e2e
def test_formal_offline_eval_runs_real_25_day_replay(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """连续 25 个计划日必须通过真实回测引擎形成可消费的离线评估产物。"""
    monkeypatch.chdir(tmp_path)
    import backtest.engine.real_daily_backtest as engine_module
    import zinfra.persistence.unified_data_manager as data_manager_module
    import zservices.preflight.data_readiness_service as readiness_module
    import zservices.trading.trading_plan_offline_evaluation_service as evaluation_module

    calendar = _Calendar()
    replay_data = _ReplayDataManager()
    monkeypatch.setattr(evaluation_module, "get_calendar_service", lambda: calendar)
    monkeypatch.setattr(
        engine_module,
        "ensure_trading_calendar_ready",
        lambda **_kwargs: list(TRADING_DAYS),
    )
    monkeypatch.setattr(
        readiness_module,
        "ensure_trading_calendar_ready",
        lambda **_kwargs: list(TRADING_DAYS),
    )
    monkeypatch.setattr(readiness_module, "get_local_unified_data_manager", lambda: replay_data)
    monkeypatch.setattr(engine_module, "get_local_unified_data_manager", lambda: replay_data)
    monkeypatch.setattr(data_manager_module, "get_local_unified_data_manager", lambda: replay_data)

    plan_root = tmp_path / "reports" / "trader_plans"
    for day in TRADING_DAYS:
        _write_plan(plan_root / day / "trading_plan_stable.json", as_of_date=day, trader_type="stable")

    report = evaluation_module.generate_trading_plan_offline_evaluation_report(
        plan_root=str(plan_root),
        window_end=TRADING_DAYS[-1],
        trader_types=["stable"],
        horizons=[25],
        index_symbol=None,
        write=False,
    )

    assert isinstance(report, dict)
    results = report.get("results")
    assert isinstance(results, dict)
    result = results.get("stable__25")
    assert isinstance(result, dict)
    assert report.get("window_end") == TRADING_DAYS[-1]
    assert result.get("plan_coverage_ratio") == pytest.approx(1.0)
    candidate = result.get("candidate")
    assert isinstance(candidate, dict)
    effective_evidence = result.get("effective_25d_evidence")
    assert isinstance(effective_evidence, dict)
    assert effective_evidence.get("status") == "ok", json.dumps(
        effective_evidence, ensure_ascii=False, sort_keys=True
    )
    metrics = candidate.get("metrics")
    assert isinstance(metrics, dict)
    assert metrics.get("success") is True
    assert effective_evidence.get("days_with_valid_decision") == 25
