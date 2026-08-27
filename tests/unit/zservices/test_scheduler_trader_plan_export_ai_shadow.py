"""
文件路径：tests/unit/zservices/test_scheduler_trader_plan_export_ai_shadow.py
文件名：test_scheduler_trader_plan_export_ai_shadow.py
文件职责：验证正式计划成功后的唯一 AI research shadow prepare 与失败隔离。
"""

from __future__ import annotations

import inspect
import logging
from pathlib import Path

import pytest

from zservices.jobs.data_update_scheduler.scheduler_trader_plan_export import (
    _prepare_ai_trading_decision_shadow_after_plan_export,
)
from zservices.jobs.data_update_scheduler.state_store import DataUpdateTask
from zservices.jobs.data_update_scheduler.task_defs import DataUpdateTaskType, TaskPriority


class _Scheduler:
    def __init__(self) -> None:
        self.logger = logging.getLogger("test_scheduler_trader_plan_export_ai_shadow")


def _task(*, extra: dict[str, object] | None = None) -> DataUpdateTask:
    return DataUpdateTask(
        task_id="ai-shadow-test",
        task_type=DataUpdateTaskType.TRADER_PLAN_EXPORT,
        priority=TaskPriority.LOW,
        metadata={"as_of_date": "2026-08-26", **dict(extra or {})},
    )


def _call(task: DataUpdateTask, *, output_root: object = "reports/trader_plans") -> None:
    _prepare_ai_trading_decision_shadow_after_plan_export(
        _Scheduler(),
        task=task,
        trace_id="trace-ai-shadow",
        as_of_date="2026-08-26",
        output_root=output_root,
        formal_plan_path="reports/trader_plans/2026-08-26/trading_plan_final.json",
    )


def test_ai_shadow_policy_disabled_does_not_call_prepare(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.preflight import (
        ai_trading_decision_exchange_service as exchange,
        ai_trading_decision_shadow_service as shadow,
    )

    monkeypatch.setattr(
        exchange,
        "load_ai_trading_decision_policy",
        lambda **_kwargs: {"enabled": False, "policy_version": "disabled-v1"},
    )
    monkeypatch.setattr(
        shadow,
        "prepare_ai_trading_decision_shadow_day",
        lambda **_kwargs: (_ for _ in ()).throw(AssertionError("prepare_called")),
    )
    task = _task()

    _call(task)

    assert task.metadata["ai_trading_decision_shadow"] == {
        "status": "disabled",
        "as_of_date": "2026-08-26",
        "track_id": "A",
        "research_only": True,
        "policy_version": "disabled-v1",
    }


def test_ai_shadow_prepare_uses_canonical_defaults_and_records_result(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.preflight import (
        ai_trading_decision_exchange_service as exchange,
        ai_trading_decision_shadow_service as shadow,
    )

    captured: dict[str, object] = {}
    monkeypatch.setattr(
        exchange,
        "load_ai_trading_decision_policy",
        lambda **_kwargs: {"enabled": True, "policy_version": "enabled-v1"},
    )

    def _prepare(**kwargs: object) -> dict[str, object]:
        captured.update(kwargs)
        return {
            "status": "prepared",
            "request_id": "atd_request",
            "ai_input_fingerprint": "a" * 64,
        }

    monkeypatch.setattr(shadow, "prepare_ai_trading_decision_shadow_day", _prepare)
    task = _task()

    _call(task)

    result = task.metadata["ai_trading_decision_shadow"]
    assert result["status"] == "prepared"
    assert result["request_id"] == "atd_request"
    assert captured["selector_snapshot_path"] == (
        "runtime_data/stock_selection_history/2026-08-26_stock_selection_by_trader.json"
    )
    assert captured["seed_account_root"] == "runtime_data/accounting"
    assert "previous_as_of_date" not in captured


def test_ai_shadow_explicit_research_inputs_are_forwarded(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.preflight import (
        ai_trading_decision_exchange_service as exchange,
        ai_trading_decision_shadow_service as shadow,
    )

    captured: dict[str, object] = {}
    monkeypatch.setattr(
        exchange,
        "load_ai_trading_decision_policy",
        lambda **_kwargs: {"enabled": True, "policy_version": "enabled-v1"},
    )
    monkeypatch.setattr(
        shadow,
        "prepare_ai_trading_decision_shadow_day",
        lambda **kwargs: captured.update(kwargs) or {"status": "prepared"},
    )
    task = _task(
        extra={
            "ai_trading_decision_selector_snapshot_path": "test/selector.json",
            "ai_trading_decision_seed_account_root": "test/seed",
            "ai_trading_decision_research_root": "runtime_data/test/ai-shadow",
            "ai_trading_decision_market_breadth_path": "test/breadth.json",
            "ai_trading_decision_trader_rl_serving_registry_path": "test/registry.json",
        }
    )

    _call(task)

    assert captured["selector_snapshot_path"] == "test/selector.json"
    assert captured["seed_account_root"] == "test/seed"
    assert captured["research_root"] == "runtime_data/test/ai-shadow"
    assert captured["market_breadth_path"] == "test/breadth.json"
    assert captured["trader_rl_serving_registry_path"] == "test/registry.json"


def test_ai_shadow_prepare_failure_does_not_escape_helper(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.preflight import (
        ai_trading_decision_exchange_service as exchange,
        ai_trading_decision_shadow_service as shadow,
    )

    monkeypatch.setattr(
        exchange,
        "load_ai_trading_decision_policy",
        lambda **_kwargs: {"enabled": True, "policy_version": "enabled-v1"},
    )
    monkeypatch.setattr(
        shadow,
        "prepare_ai_trading_decision_shadow_day",
        lambda **_kwargs: (_ for _ in ()).throw(OSError("disk unavailable")),
    )
    task = _task()

    _call(task)

    result = task.metadata["ai_trading_decision_shadow"]
    assert result["status"] == "failed"
    assert result["error"] == "disk unavailable"


def test_ai_shadow_non_formal_root_never_loads_policy(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.preflight import ai_trading_decision_exchange_service as exchange

    monkeypatch.setattr(
        exchange,
        "load_ai_trading_decision_policy",
        lambda **_kwargs: (_ for _ in ()).throw(AssertionError("policy_loaded")),
    )
    task = _task()

    _call(task, output_root=Path("reports/research/trader_plans"))

    assert task.metadata["ai_trading_decision_shadow"] == {
        "status": "skipped",
        "as_of_date": "2026-08-26",
        "track_id": "A",
        "research_only": True,
        "reason": "non_formal_plan_output_root",
    }


def test_ai_shadow_scheduler_helper_has_no_host_runner_or_inbox_consumer() -> None:
    source = inspect.getsource(_prepare_ai_trading_decision_shadow_after_plan_export)

    assert "codex" not in source.lower()
    assert "finalize_ai_trading_decision" not in source
    assert "validate_and_publish" not in source
    assert "inbox" not in source.lower()
