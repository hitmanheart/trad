from __future__ import annotations

import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

from zservices.jobs.data_update_scheduler.scheduler import DataUpdateScheduler
from zservices.jobs.data_update_scheduler.scheduler_config import DataUpdateSchedulerConfig
from zservices.jobs.data_update_scheduler.task_defs import DataUpdateTaskType, TaskPriority
from zservices.jobs.data_update_scheduler.task_request_inbox import (
    TaskRequestPaths,
    _resolve_research_oos_budget,
    get_task_request_execution_status,
    list_active_data_download_tasks,
    process_task_request_inbox,
    submit_task_request,
    try_read_task_request_receipt,
)


def _require_object(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return {key: item for key, item in value.items() if isinstance(key, str)}


def _require_object_rows(value: object) -> list[dict[str, object]]:
    assert isinstance(value, list)
    return [_require_object(item) for item in value]


def test_research_oos_budget_scales_with_distinct_lookahead_groups() -> None:
    lookahead = {"stable": 13, "trend": 11, "opportunistic": 6, "explorer": 61}

    assert _resolve_research_oos_budget(label_lookahead_by_trader=lookahead) == (4, 480, 28_800)
    with pytest.raises(RuntimeError, match="timeout_budget_insufficient"):
        _resolve_research_oos_budget(
            label_lookahead_by_trader=lookahead,
            requested_estimated_minutes=480,
            requested_timeout_seconds=7_200,
        )


class _FakeScheduler:
    def __init__(self) -> None:
        self.created: list[tuple[object, object, dict[str, Any]]] = []
        self.daily_workflows: list[dict[str, Any]] = []
        self.weekly_lgbm_workflows: list[str] = []
        self.weekly_lgbm_training_metadata: list[dict[str, Any]] = []

    def create_task(
        self,
        task_type: DataUpdateTaskType,
        *,
        priority: TaskPriority = TaskPriority.NORMAL,
        depends_on: list[str] | None = None,
        metadata: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> str:
        _ = (depends_on, kwargs)
        tid = f"task_{len(self.created) + 1}"
        self.created.append((task_type, priority, dict(metadata or {})))
        return tid

    def _create_daily_workflow(
        self,
        *,
        as_of_date: str | None = None,
        workflow_id: str | None = None,
    ) -> str:
        resolved = str(workflow_id or f"daily_workflow_{len(self.daily_workflows) + 1}")
        self.daily_workflows.append({"as_of_date": as_of_date, "workflow_id": resolved})
        return resolved

    def _create_weekly_lgbm_training_workflow(
        self,
        *,
        workflow_id: str | None = None,
        lgbm_training_metadata: dict[str, Any] | None = None,
    ) -> str:
        resolved = str(workflow_id or f"weekly_lgbm_training_{len(self.weekly_lgbm_workflows) + 1}")
        self.weekly_lgbm_workflows.append(resolved)
        self.weekly_lgbm_training_metadata.append(dict(lgbm_training_metadata or {}))
        return resolved


def test_task_request_inbox_real_scheduler_data_download_keeps_default_task_type_metadata(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)

    paths = TaskRequestPaths(base_dir=Path("runtime_data") / "task_requests")
    req = submit_task_request(
        request_type="data_download",
        payload={
            "download_mode": "daily",
        },
        source="test",
        paths=paths,
    )

    scheduler = DataUpdateScheduler(
        config=DataUpdateSchedulerConfig(history_dir=str(tmp_path / "history")),
    )
    summary = process_task_request_inbox(
        scheduler=scheduler,
        paths=paths,
        max_per_tick=10,
        dedupe_ttl_seconds=0,
    )

    assert summary["accepted"] == 1
    queue = scheduler.task_queues[TaskPriority.HIGH]
    assert len(queue) == 1
    task = queue[0]
    assert task.task_type == DataUpdateTaskType.STOCK_PRICE
    assert task.metadata["data_type"] == "stock"
    assert task.metadata["use_full_market"] is True
    assert task.metadata["description"] == "数据采集（统一下载主线：按日快照->symbol派生）"
    assert task.metadata["download_mode"] == "daily"
    assert task.metadata["request_source"] == "test"
    assert task.metadata["request_id"] == str(req.get("request_id") or "")
    assert str(task.metadata.get("scheduler_boot_id") or "").strip()
    assert str(task.metadata.get("scheduler_started_at_utc") or "").strip()

    history_path = Path(scheduler.config.history_dir) / f"{task.task_id}.json"
    assert history_path.exists()
    receipt = try_read_task_request_receipt(
        request_id=str(req.get("request_id") or ""),
        paths=paths,
    )
    assert receipt and receipt.get("status") == "accepted"
    assert receipt.get("created_task_ids") == [task.task_id]
    resolved = _require_object(receipt.get("resolved"))
    assert resolved == {
        "download_mode": "daily",
        "requested_data_types": None,
        "task_type": DataUpdateTaskType.STOCK_PRICE.value,
        "task_id": task.task_id,
    }


def test_task_request_inbox_quarterly_repair_is_single_period_fina_only(tmp_path: Path) -> None:
    paths = TaskRequestPaths(base_dir=tmp_path / "task_requests")
    scheduler = _FakeScheduler()
    submit_task_request(
        request_type="data_download",
        payload={
            "download_mode": "quarterly_repair",
            "period": "20260331",
            "data_types": ["fina_indicator"],
        },
        source="test",
        paths=paths,
    )

    summary = process_task_request_inbox(
        scheduler=scheduler,
        paths=paths,
        max_per_tick=10,
        dedupe_ttl_seconds=0,
    )

    assert summary["accepted"] == 1
    assert len(scheduler.created) == 1
    metadata = scheduler.created[0][2]
    assert metadata["download_mode"] == "quarterly_repair"
    assert metadata["period"] == "20260331"
    assert metadata["data_types"] == ["fina_indicator"]


def test_task_request_inbox_quarterly_repair_rejects_invalid_period(tmp_path: Path) -> None:
    paths = TaskRequestPaths(base_dir=tmp_path / "task_requests")
    scheduler = _FakeScheduler()
    submit_task_request(
        request_type="data_download",
        payload={"download_mode": "quarterly_repair", "period": "202603"},
        source="test",
        paths=paths,
    )

    summary = process_task_request_inbox(
        scheduler=scheduler,
        paths=paths,
        max_per_tick=10,
        dedupe_ttl_seconds=0,
    )

    assert summary["rejected"] == 1
    assert not scheduler.created


def test_task_request_inbox_daily_workflow_creates_explicit_date_workflow(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)

    paths = TaskRequestPaths(base_dir=Path("runtime_data") / "task_requests")
    req = submit_task_request(
        request_type="daily_workflow",
        payload={"as_of_date": "2026-06-01"},
        source="test",
        paths=paths,
    )

    scheduler = _FakeScheduler()
    summary = process_task_request_inbox(
        scheduler=scheduler,
        paths=paths,
        max_per_tick=10,
        dedupe_ttl_seconds=0,
    )

    assert summary["accepted"] == 1
    assert scheduler.daily_workflows == [
        {
            "as_of_date": "2026-06-01",
            "workflow_id": f"daily_workflow_20260601_manual_{str(req['request_id'])[:8]}",
        }
    ]

    receipt = try_read_task_request_receipt(
        request_id=str(req.get("request_id") or ""),
        paths=paths,
    )
    assert receipt and receipt.get("status") == "accepted"
    resolved = _require_object(receipt.get("resolved"))
    assert resolved.get("as_of_date") == "2026-06-01"


def test_task_request_inbox_weekly_lgbm_workflow_uses_scheduler_dag(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)

    paths = TaskRequestPaths(base_dir=Path("runtime_data") / "task_requests")
    req = submit_task_request(
        request_type="weekly_lgbm_training_workflow",
        payload={},
        source="test",
        paths=paths,
    )

    scheduler = _FakeScheduler()
    summary = process_task_request_inbox(
        scheduler=scheduler,
        paths=paths,
        max_per_tick=10,
        dedupe_ttl_seconds=0,
    )

    expected_workflow_id = f"weekly_lgbm_training_manual_{str(req['request_id'])[:8]}"
    assert summary["accepted"] == 1
    assert scheduler.weekly_lgbm_workflows == [expected_workflow_id]

    receipt = try_read_task_request_receipt(
        request_id=str(req.get("request_id") or ""),
        paths=paths,
    )
    assert receipt and receipt.get("status") == "accepted"
    assert receipt.get("created_task_ids") == [expected_workflow_id]
    resolved = _require_object(receipt.get("resolved"))
    assert resolved == {
        "workflow_id": expected_workflow_id,
        "training_chain_source": "stock_selection_lgbm_weekly_workflow",
    }


def test_task_request_inbox_weekly_lgbm_only_passes_completed_oos_path(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    paths = TaskRequestPaths(base_dir=Path("runtime_data") / "task_requests")
    submit_task_request(
        request_type="weekly_lgbm_training_workflow",
        payload={
                "lgbm_training_metadata": {
                    "prequential_oos_evidence_path": "stock_selector_prequential_oos/completed/prequential_oos_evidence.json",
                "prequential_oos_evidence_request_id": "research-request-1",
                "prequential_oos_evidence_research_run_id": "research-run-1",
                "train_window_months": 18,
            }
        },
        source="test",
        paths=paths,
    )

    scheduler = _FakeScheduler()
    summary = process_task_request_inbox(
        scheduler=scheduler,
        paths=paths,
        max_per_tick=10,
        dedupe_ttl_seconds=0,
    )

    assert summary["accepted"] == 1
    assert scheduler.weekly_lgbm_training_metadata == [
        {
            "prequential_oos_evidence_path": "stock_selector_prequential_oos/completed/prequential_oos_evidence.json",
            "prequential_oos_evidence_request_id": "research-request-1",
            "prequential_oos_evidence_research_run_id": "research-run-1",
        }
    ]


@pytest.mark.parametrize("allow_timeout_continuation", [True, False, "true", None])
def test_task_request_inbox_freezes_research_only_shadow_binding(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    allow_timeout_continuation: object,
) -> None:
    monkeypatch.chdir(tmp_path)
    paths = TaskRequestPaths(base_dir=Path("runtime_data") / "task_requests")
    binding = {
        "manifest_path": (
            "runtime_data/stock_selector_prequential_oos/shadow_pit_test__prequential_oos/"
            "market_env_shadow/runs/market_env_shadow_test/manifest.json"
        ),
        "manifest_sha256": "a" * 64,
        "model_sha256": "b" * 64,
        "index_sha256": "c" * 64,
    }
    submit_task_request(
        request_type="research_only_lgbm_oos",
        payload={
            "as_of_date": "2026-10-16",
            "trader_types": ["stable", "trend", "opportunistic", "explorer"],
            "research_run_id": "shadow_pit_test",
            "candidate_recipe": {"train_window_months": 6},
            "incumbent_recipe": {"train_window_months": 6},
            "label_lookahead_by_trader": {
                "stable": 13,
                "trend": 11,
                "opportunistic": 6,
                "explorer": 61,
            },
            "comparison_mode": "weekly_refresh_vs_prior_week_hold_v1",
            "allow_timeout_continuation": allow_timeout_continuation,
            "market_env_source_scope": "research_only_shadow",
            "market_env_shadow_binding": binding,
        },
        source="test",
        paths=paths,
    )

    scheduler = _FakeScheduler()
    summary = process_task_request_inbox(
        scheduler=scheduler,
        paths=paths,
        max_per_tick=10,
        dedupe_ttl_seconds=0,
    )

    assert summary["accepted"] == 1
    metadata = scheduler.created[0][2]
    assert metadata["market_env_source_scope"] == "research_only_shadow"
    assert metadata["market_env_shadow_binding"] == binding
    assert metadata["research_only_oos"] is True
    assert metadata["registry_write_enabled"] is False
    assert metadata["no_promotion"] is True
    assert metadata["lookahead_group_count"] == 4
    assert metadata["estimated_duration_minutes"] == 480
    assert metadata["task_timeout_seconds"] == 28_800
    assert metadata["allow_timeout_continuation"] is (allow_timeout_continuation is True)


def test_task_request_inbox_rejects_shadow_binding_outside_oos_run_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    paths = TaskRequestPaths(base_dir=Path("runtime_data") / "task_requests")
    submit_task_request(
        request_type="research_only_lgbm_oos",
        payload={
            "as_of_date": "2026-10-16",
            "trader_types": ["stable", "trend", "opportunistic", "explorer"],
            "research_run_id": "shadow_pit_test",
            "candidate_recipe": {"train_window_months": 6},
            "incumbent_recipe": {"train_window_months": 6},
            "label_lookahead_by_trader": {
                "stable": 13,
                "trend": 11,
                "opportunistic": 6,
                "explorer": 61,
            },
            "market_env_source_scope": "research_only_shadow",
            "market_env_shadow_binding": {
                "manifest_path": "runtime_data/tmp/market_env_shadow_training/manifest.json",
                "manifest_sha256": "a" * 64,
                "model_sha256": "b" * 64,
                "index_sha256": "c" * 64,
            },
        },
        source="test",
        paths=paths,
    )

    scheduler = _FakeScheduler()
    summary = process_task_request_inbox(
        scheduler=scheduler,
        paths=paths,
        max_per_tick=10,
        dedupe_ttl_seconds=0,
    )

    assert summary["rejected"] == 1
    assert not scheduler.created


def test_task_request_inbox_fair25d_baseline_refresh_uses_existing_scheduler_task(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    paths = TaskRequestPaths(base_dir=Path("runtime_data") / "task_requests")
    req = submit_task_request(
        request_type="trading_plan_fair25d_baseline_refresh",
        payload={},
        source="goal-test",
        paths=paths,
    )

    scheduler = _FakeScheduler()
    summary = process_task_request_inbox(
        scheduler=scheduler,
        paths=paths,
        max_per_tick=10,
        dedupe_ttl_seconds=0,
    )

    assert summary["accepted"] == 1
    task_type, priority, metadata = scheduler.created[0]
    assert task_type == DataUpdateTaskType.TRADING_PLAN_OFFLINE_EVAL
    assert priority == TaskPriority.NORMAL
    assert metadata["schedule_job_id"] == "trading_plan_fair25d_baseline_refresh"
    assert metadata["horizons"] == [25]
    assert metadata["research_initial_cash"] == 200000.0
    assert metadata["task_timeout_seconds"] == 7200
    assert metadata["execution_lane"] == "research_iofast"
    assert metadata["preferred_container"] == "scheduler_iofast"
    assert metadata["request_id"] == str(req["request_id"])


def test_manual_plan_export_submits_exact_date_to_scheduler(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    from tools.run_trader_plan_export_once import main

    monkeypatch.chdir(tmp_path)
    snapshot = Path("runtime_data/stock_selection_history/2026-01-01_stock_selection_by_trader.json")
    snapshot.parent.mkdir(parents=True)
    newer = snapshot.with_name("2026-01-02_stock_selection_by_trader.json")
    newer.write_text('{"as_of_date":"2026-01-02"}', encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["plan_export", "--as-of-date", "2026-01-01"])
    paths = TaskRequestPaths.default()
    with pytest.raises(SystemExit, match="2"):
        main()
    assert not paths.inbox_dir.exists()
    capsys.readouterr()

    snapshot.write_text('{"as_of_date":"2026-01-01"}', encoding="utf-8")
    assert main() == 0
    result = _require_object(json.loads(capsys.readouterr().out))
    assert result["status"] == "submitted"
    assert not Path("reports/trader_plans").exists()
    assert not Path("runtime_data/trading_plan_brief_last.json").exists()

    scheduler = _FakeScheduler()
    summary = process_task_request_inbox(scheduler=scheduler, paths=paths, dedupe_ttl_seconds=0)
    assert summary["accepted"] == 1
    [(task_type, _, metadata)] = scheduler.created
    assert task_type == DataUpdateTaskType.TRADER_PLAN_EXPORT
    assert metadata["as_of_date"] == "2026-01-01"
    assert metadata["stock_selection_snapshot_paths"] == {"runtime_history": snapshot.as_posix()}
    assert metadata["plan_generation"] == {"mode": "generate_if_missing"}
    receipt = try_read_task_request_receipt(request_id=str(result["request_id"]), paths=paths)
    assert receipt and receipt["created_task_ids"] == ["task_1"]


def test_task_request_inbox_trader_plan_export_creates_task(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)

    paths = TaskRequestPaths(base_dir=Path('runtime_data') / 'task_requests')

    req = submit_task_request(
        request_type='trader_plan_export',
        payload={
            'as_of_date_mode': 'explicit',
            'as_of_date': '2026-01-01',
            'stock_selection_snapshot_path': 'runtime_data/stock_selection_history/2026-01-01_stock_selection_by_trader.json',
            'plan_generation': {'mode': 'force_regenerate'},
        },
        source='test',
        paths=paths,
    )

    scheduler = _FakeScheduler()
    summary = process_task_request_inbox(scheduler=scheduler, paths=paths, max_per_tick=10, dedupe_ttl_seconds=0)

    assert summary['accepted'] == 1
    assert len(scheduler.created) == 1

    task_type, priority, md = scheduler.created[0]
    assert task_type == DataUpdateTaskType.TRADER_PLAN_EXPORT
    assert priority == TaskPriority.LOW
    assert md.get('as_of_date') == '2026-01-01'
    assert md.get('plan_output_root') == 'reports/trader_plans'
    assert md.get('plan_generation', {}).get('mode') == 'force_regenerate'
    assert md.get('trader_types') == ['stable', 'trend', 'opportunistic', 'explorer']
    assert md.get('stock_selection_snapshot_paths', {}).get('runtime_history')

    receipt = try_read_task_request_receipt(request_id=str(req.get('request_id') or ''), paths=paths)
    assert isinstance(receipt, dict)
    assert receipt.get('status') == 'accepted'
    assert receipt.get('created_task_ids') == ['task_1']


def test_task_request_inbox_trader_plan_export_passes_distribution_t_track_controls(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)

    paths = TaskRequestPaths(base_dir=Path("runtime_data") / "task_requests")

    _ = submit_task_request(
        request_type="trader_plan_export",
        payload={
            "as_of_date_mode": "explicit",
            "as_of_date": "2026-05-30",
            "stock_selection_snapshot_path": "runtime_data/stock_selection_history/2026-05-30_stock_selection_by_trader.json",
            "plan_generation": {"mode": "force_regenerate"},
            "distribution_t_track_adjustment_enabled": True,
            "distribution_t_track_usage_boundary": "formal_candidate",
            "distribution_t_track_formal_active_manual_signoff_approved": True,
            "refresh_trading_plan_brief": True,
            "refresh_daily_signals": True,
        },
        source="test",
        paths=paths,
    )

    scheduler = _FakeScheduler()
    summary = process_task_request_inbox(
        scheduler=scheduler,
        paths=paths,
        max_per_tick=10,
        dedupe_ttl_seconds=0,
    )

    assert summary["accepted"] == 1
    assert len(scheduler.created) == 1
    _, _, md = scheduler.created[0]
    assert md.get("distribution_t_track_adjustment_enabled") is True
    assert md.get("distribution_t_track_usage_boundary") == "formal_candidate"
    assert md.get("distribution_t_track_formal_active_manual_signoff_approved") is True
    assert md.get("distribution_t_track_refresh_trading_plan_brief") is True
    assert md.get("distribution_t_track_refresh_daily_signals") is True


def test_task_request_inbox_dedupes_recent_payload(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)

    paths = TaskRequestPaths(base_dir=Path('runtime_data') / 'task_requests')

    scheduler = _FakeScheduler()

    payload = {'download_mode': 'daily'}

    req1 = submit_task_request(
        request_type='data_download',
        payload=payload,
        source='test',
        paths=paths,
    )
    _ = process_task_request_inbox(scheduler=scheduler, paths=paths, max_per_tick=10, dedupe_ttl_seconds=600)

    req2 = submit_task_request(
        request_type='data_download',
        payload=payload,
        source='test',
        paths=paths,
    )
    _ = process_task_request_inbox(scheduler=scheduler, paths=paths, max_per_tick=10, dedupe_ttl_seconds=600)

    # First request creates a task; second is skipped (deduped).
    assert len(scheduler.created) == 1

    receipt1 = try_read_task_request_receipt(request_id=str(req1.get('request_id') or ''), paths=paths)
    receipt2 = try_read_task_request_receipt(request_id=str(req2.get('request_id') or ''), paths=paths)
    assert receipt1 and receipt1.get('status') == 'accepted'
    assert receipt2 and receipt2.get('status') == 'skipped'

    # A skipped duplicate must not extend the accepted request's TTL forever.
    receipt1_path = paths.receipts_dir / f"{str(req1.get('request_id') or '')}.json"
    receipt1_data = _require_object(json.loads(receipt1_path.read_text(encoding='utf-8')))
    receipt1_data['processed_at_ts'] = time.time() - 601
    receipt1_path.write_text(json.dumps(receipt1_data), encoding='utf-8')

    req3 = submit_task_request(
        request_type='data_download',
        payload=payload,
        source='test',
        paths=paths,
    )
    _ = process_task_request_inbox(scheduler=scheduler, paths=paths, max_per_tick=10, dedupe_ttl_seconds=600)

    assert len(scheduler.created) == 2
    receipt3 = try_read_task_request_receipt(request_id=str(req3.get('request_id') or ''), paths=paths)
    assert receipt3 and receipt3.get('status') == 'accepted'


def test_task_request_inbox_dedupes_margin_retry_by_date_and_attempt(
    tmp_path: Path,
) -> None:
    paths = TaskRequestPaths(base_dir=tmp_path / "task_requests")
    scheduler = _FakeScheduler()
    requests = []
    for request_id, parent in (
        ("margin_retry_parent_a", "daily_workflow_a"),
        ("margin_retry_parent_b", "daily_workflow_b"),
    ):
        requests.append(
            submit_task_request(
                request_type="data_download",
                payload={
                    "download_mode": "daily",
                    "data_types": ["margin"],
                    "extra_metadata": {
                        "date": "2026-10-30",
                        "margin_retry_attempt": 1,
                        "margin_retry_parent_task_id": parent,
                    },
                },
                source="scheduler:margin_retry",
                request_id=request_id,
                paths=paths,
            )
        )

    summary = process_task_request_inbox(
        scheduler=scheduler,
        paths=paths,
        max_per_tick=10,
        dedupe_ttl_seconds=0,
    )

    assert summary["accepted"] == 1
    assert summary["skipped"] == 1
    assert len(scheduler.created) == 1
    receipts = [
        try_read_task_request_receipt(request_id=str(request["request_id"]), paths=paths)
        for request in requests
    ]
    assert sorted(str(receipt.get("status")) for receipt in receipts if receipt) == [
        "accepted",
        "skipped",
    ]
    skipped = next(receipt for receipt in receipts if receipt and receipt.get("status") == "skipped")
    assert skipped.get("reasons") == ["duplicate_margin_retry_attempt"]
    assert _require_object(skipped.get("resolved")).get("margin_retry_attempt") == 1


def test_margin_retry_dedupe_uses_the_date_passed_to_the_task(tmp_path: Path) -> None:
    paths = TaskRequestPaths(base_dir=tmp_path / "task_requests")
    scheduler = _FakeScheduler()

    receipts = []
    for request_id, top_level_date, metadata_date, expected_date, expected_status in (
        ("first", "2026-10-30", "2026-10-29", "2026-10-30", "accepted"),
        ("other_day", "", "2026-10-29", "2026-10-29", "accepted"),
        ("same_day", "", "20261030", "2026-10-30", "skipped"),
    ):
        payload: dict[str, object] = {
            "download_mode": "daily",
            "data_types": ["margin"],
            "extra_metadata": {"date": metadata_date, "margin_retry_attempt": 1},
        }
        if top_level_date:
            payload["date"] = top_level_date
        submit_task_request(
            request_type="data_download",
            payload=payload,
            source="scheduler:margin_retry",
            request_id=request_id,
            paths=paths,
        )
        process_task_request_inbox(scheduler=scheduler, paths=paths, dedupe_ttl_seconds=0)
        receipt = try_read_task_request_receipt(request_id=request_id, paths=paths)
        assert receipt is not None
        assert receipt["status"] == expected_status
        receipts.append((_require_object(receipt.get("resolved")), expected_date))

    assert [metadata["date"] for _, _, metadata in scheduler.created] == ["2026-10-30", "2026-10-29"]
    assert all(resolved.get("date") == date for resolved, date in receipts)


def test_task_request_inbox_force_rerun_bypasses_recent_payload_dedupe(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    paths = TaskRequestPaths(base_dir=Path("runtime_data") / "task_requests")
    scheduler = _FakeScheduler()
    payload = {"force_rerun": True, "as_of_date": "2026-07-28"}

    first = submit_task_request(
        request_type="trading_plan_fair25d_baseline_refresh",
        payload=payload,
        source="test",
        paths=paths,
    )
    process_task_request_inbox(
        scheduler=scheduler,
        paths=paths,
        max_per_tick=10,
        dedupe_ttl_seconds=600,
    )
    second = submit_task_request(
        request_type="trading_plan_fair25d_baseline_refresh",
        payload=payload,
        source="test",
        paths=paths,
    )
    process_task_request_inbox(
        scheduler=scheduler,
        paths=paths,
        max_per_tick=10,
        dedupe_ttl_seconds=600,
    )

    assert len(scheduler.created) == 2
    first_receipt = try_read_task_request_receipt(
        request_id=str(first["request_id"]),
        paths=paths,
    )
    second_receipt = try_read_task_request_receipt(
        request_id=str(second["request_id"]),
        paths=paths,
    )
    assert first_receipt and first_receipt["status"] == "accepted"
    assert second_receipt and second_receipt["status"] == "accepted"


def test_task_request_inbox_defers_not_before_data_download(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)

    paths = TaskRequestPaths(base_dir=Path('runtime_data') / 'task_requests')
    scheduler = _FakeScheduler()

    req = submit_task_request(
        request_type='data_download',
        payload={'download_mode': 'daily'},
        source='test',
        not_before='2099-01-01T00:00:00Z',
        paths=paths,
    )

    summary = process_task_request_inbox(scheduler=scheduler, paths=paths, max_per_tick=10, dedupe_ttl_seconds=0)

    assert summary['accepted'] == 0
    assert summary['deferred'] == 1
    assert len(scheduler.created) == 0
    assert (paths.inbox_dir / f"{req['request_id']}.json").exists()
    assert try_read_task_request_receipt(request_id=str(req.get('request_id') or ''), paths=paths) is None


def test_task_request_inbox_does_not_consume_an_active_claim(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    paths = TaskRequestPaths(base_dir=Path("runtime_data") / "task_requests")
    req = submit_task_request(
        request_type="weekly_governance_review",
        payload={},
        source="test",
        paths=paths,
    )
    request_path = paths.inbox_dir / f"{req['request_id']}.json"
    claimed_path = paths.processing_dir / request_path.name
    claimed_path.parent.mkdir(parents=True, exist_ok=True)
    request_path.replace(claimed_path)

    scheduler = _FakeScheduler()
    summary = process_task_request_inbox(
        scheduler=scheduler,
        paths=paths,
        max_per_tick=10,
        dedupe_ttl_seconds=0,
        claim_ttl_seconds=3600,
    )

    assert summary["accepted"] == 0
    assert summary["recovered_claims"] == 0
    assert scheduler.created == []
    assert claimed_path.exists()


def test_task_request_inbox_recovers_stale_claim_once(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    paths = TaskRequestPaths(base_dir=Path("runtime_data") / "task_requests")
    req = submit_task_request(
        request_type="weekly_governance_review",
        payload={},
        source="test",
        paths=paths,
    )
    request_path = paths.inbox_dir / f"{req['request_id']}.json"
    claimed_path = paths.processing_dir / request_path.name
    claimed_path.parent.mkdir(parents=True, exist_ok=True)
    request_path.replace(claimed_path)
    stale_at = time.time() - 121
    os.utime(claimed_path, (stale_at, stale_at))

    scheduler = _FakeScheduler()
    summary = process_task_request_inbox(
        scheduler=scheduler,
        paths=paths,
        max_per_tick=10,
        dedupe_ttl_seconds=0,
        claim_ttl_seconds=120,
    )

    assert summary["recovered_claims"] == 1
    assert summary["accepted"] == 1
    assert len(scheduler.created) == 1
    assert not claimed_path.exists()


def test_task_request_inbox_settles_stale_claim_with_existing_receipt(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    paths = TaskRequestPaths(base_dir=Path("runtime_data") / "task_requests")
    req = submit_task_request(
        request_type="weekly_governance_review",
        payload={},
        source="test",
        paths=paths,
    )
    request_path = paths.inbox_dir / f"{req['request_id']}.json"
    claimed_path = paths.processing_dir / request_path.name
    claimed_path.parent.mkdir(parents=True, exist_ok=True)
    request_path.replace(claimed_path)
    receipt_path = paths.receipts_dir / f"{req['request_id']}.json"
    receipt_path.parent.mkdir(parents=True, exist_ok=True)
    receipt_path.write_text(json.dumps({"request_id": req["request_id"], "status": "accepted"}), encoding="utf-8")
    stale_at = time.time() - 121
    os.utime(claimed_path, (stale_at, stale_at))

    scheduler = _FakeScheduler()
    summary = process_task_request_inbox(
        scheduler=scheduler,
        paths=paths,
        max_per_tick=10,
        dedupe_ttl_seconds=0,
        claim_ttl_seconds=120,
    )

    assert summary["settled_claims"] == 1
    assert scheduler.created == []
    assert (paths.processed_dir / request_path.name).exists()


def test_task_request_execution_status_joins_receipt_task_and_artifact_paths(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    paths = TaskRequestPaths(base_dir=Path("runtime_data") / "task_requests")
    req = submit_task_request(
        request_type="weekly_governance_review",
        payload={},
        source="test",
        paths=paths,
    )
    scheduler = _FakeScheduler()
    _ = process_task_request_inbox(scheduler=scheduler, paths=paths, dedupe_ttl_seconds=0)
    receipt = try_read_task_request_receipt(
        request_id=str(req["request_id"]),
        paths=paths,
    )
    assert receipt is not None
    task_id = str(receipt["created_task_ids"][0])
    history_dir = tmp_path / "history"
    history_dir.mkdir()
    (history_dir / f"{task_id}.json").write_text(
        json.dumps(
            {
                "task_id": task_id,
                "status": "completed",
                "metadata": {"output_path": "reports/governance/review.json"},
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.task_request_inbox._resolve_task_history_dir",
        lambda: history_dir,
    )

    status = get_task_request_execution_status(
        request_id=str(req["request_id"]),
        paths=paths,
    )

    assert status is not None
    assert status["receipt_status"] == "accepted"
    assert status["terminal"] is True
    assert status["tasks"] == [{"task_id": "task_1", "status": "completed", "error_message": ""}]
    assert status["artifact_paths"] == ["reports/governance/review.json"]


def test_task_request_execution_status_prefers_research_runner_terminal_state(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    paths = TaskRequestPaths(base_dir=Path("runtime_data") / "task_requests")
    req = submit_task_request(
        request_type="weekly_governance_review",
        payload={},
        source="test",
        paths=paths,
    )
    scheduler = _FakeScheduler()
    _ = process_task_request_inbox(scheduler=scheduler, paths=paths, dedupe_ttl_seconds=0)
    receipt = try_read_task_request_receipt(
        request_id=str(req["request_id"]),
        paths=paths,
    )
    assert receipt is not None
    task_id = str(receipt["created_task_ids"][0])
    history_dir = tmp_path / "history"
    history_dir.mkdir()
    (history_dir / f"{task_id}.json").write_text(
        json.dumps(
            {
                "task_id": task_id,
                "status": "pending",
                "metadata": {"output_path": "runtime_data/research/run/result.json"},
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.task_request_inbox._resolve_task_history_dir",
        lambda: history_dir,
    )

    class _FailedResearchJobStore:
        def get_job(self, *, job_id: str) -> dict[str, object] | None:
            if job_id != task_id:
                return None
            return {
                "status": "failed",
                "task": {
                    "status": "failed",
                    "error_message": "research_worker_hard_timeout:7200s",
                    "metadata": {"evidence_path": "runtime_data/research/run/evidence.json"},
                },
            }

    from zservices.jobs.data_update_scheduler import research_iofast_runner

    monkeypatch.setattr(research_iofast_runner, "ResearchJobStore", _FailedResearchJobStore)
    status = get_task_request_execution_status(request_id=str(req["request_id"]), paths=paths)

    assert status is not None
    assert status["terminal"] is True
    assert status["tasks"] == [
        {
            "task_id": task_id,
            "status": "failed",
            "error_message": "research_worker_hard_timeout:7200s",
        }
    ]
    assert status["artifact_paths"] == [
        "runtime_data/research/run/evidence.json",
        "runtime_data/research/run/result.json",
    ]


def test_task_request_execution_status_includes_successful_rerun_for_same_request(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    paths = TaskRequestPaths(base_dir=Path("runtime_data") / "task_requests")
    req = submit_task_request(
        request_type="research_only_lgbm_oos",
        payload={},
        source="test",
        paths=paths,
    )
    request_id = str(req["request_id"])
    receipt = {
        "request_id": request_id,
        "status": "accepted",
        "created_task_ids": ["initial-job"],
    }
    paths.receipts_dir.mkdir(parents=True, exist_ok=True)
    (paths.receipts_dir / f"{request_id}.json").write_text(
        json.dumps(receipt), encoding="utf-8"
    )

    class _RerunAwareStore:
        def get_job(self, *, job_id: str) -> dict[str, object] | None:
            if job_id == "initial-job":
                return {
                    "status": "failed",
                    "task": {
                        "status": "failed",
                        "error_message": "worker_stopped",
                        "metadata": {"evidence_path": "run/failed.json"},
                    },
                }
            if job_id == "rerun-job":
                return {
                    "status": "succeeded",
                    "task": {
                        "status": "completed",
                        "error_message": "",
                        "metadata": {"evidence_path": "run/success.json"},
                    },
                }
            return None

        def list_jobs_for_request(self, *, request_id: str) -> list[dict[str, object]]:
            assert request_id == expected_request_id
            return [{"job_id": "rerun-job"}]

    expected_request_id = request_id

    from zservices.jobs.data_update_scheduler import research_iofast_runner

    monkeypatch.setattr(research_iofast_runner, "ResearchJobStore", _RerunAwareStore)
    status = get_task_request_execution_status(request_id=request_id, paths=paths)

    assert status is not None
    assert status["created_task_ids"] == ["initial-job", "rerun-job"]
    assert status["tasks"] == [
        {"task_id": "initial-job", "status": "failed", "error_message": "worker_stopped"},
        {"task_id": "rerun-job", "status": "completed", "error_message": ""},
    ]
    assert status["terminal"] is True
    assert status["artifact_paths"] == ["run/failed.json", "run/success.json"]


def test_task_request_inbox_merges_extra_metadata_into_data_download_task(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)

    paths = TaskRequestPaths(base_dir=Path('runtime_data') / 'task_requests')
    scheduler = _FakeScheduler()

    _ = submit_task_request(
        request_type='data_download',
        payload={
            'download_mode': 'daily',
            'data_types': ['margin'],
            'extra_metadata': {
                'date': '2026-04-08',
                'margin_retry_attempt': 1,
            },
        },
        source='test',
        paths=paths,
    )

    summary = process_task_request_inbox(scheduler=scheduler, paths=paths, max_per_tick=10, dedupe_ttl_seconds=0)

    assert summary['accepted'] == 1
    assert len(scheduler.created) == 1
    task_type, priority, md = scheduler.created[0]
    assert task_type == DataUpdateTaskType.STOCK_PRICE
    assert priority == TaskPriority.HIGH
    assert md.get('download_mode') == 'daily'
    assert md.get('date') == '2026-04-08'
    assert md.get('margin_retry_attempt') == 1
    assert md.get('data_types') == ['margin']


@pytest.mark.parametrize(
    ("mode", "raw_data_types"),
    [
        ("daily", []),
        ("initial_download", []),
        ("weekly_redownload", []),
        ("daily", [""]),
        ("daily", "margin"),
    ],
)
def test_task_request_inbox_rejects_invalid_explicit_download_data_types(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mode: str,
    raw_data_types: object,
) -> None:
    monkeypatch.chdir(tmp_path)
    paths = TaskRequestPaths(base_dir=Path("runtime_data") / "task_requests")
    scheduler = _FakeScheduler()

    req = submit_task_request(
        request_type="data_download",
        payload={"download_mode": mode, "data_types": raw_data_types},
        source="test",
        paths=paths,
    )
    summary = process_task_request_inbox(
        scheduler=scheduler,
        paths=paths,
        max_per_tick=10,
        dedupe_ttl_seconds=0,
    )

    assert summary["rejected"] == 1
    assert scheduler.created == []
    receipt = try_read_task_request_receipt(
        request_id=str(req["request_id"]),
        paths=paths,
    )
    assert receipt is not None
    assert receipt["status"] == "rejected"
    assert "data_download_data_types" in str(receipt.get("reasons"))


@pytest.mark.parametrize("raw_mode", ["", "unknown", "sector_snapshot", 123])
def test_task_request_inbox_rejects_invalid_external_download_mode(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    raw_mode: object,
) -> None:
    monkeypatch.chdir(tmp_path)
    paths = TaskRequestPaths(base_dir=Path("runtime_data") / "task_requests")
    scheduler = _FakeScheduler()
    request = submit_task_request(
        request_type="data_download",
        payload={"download_mode": raw_mode},
        source="test",
        paths=paths,
    )

    summary = process_task_request_inbox(
        scheduler=scheduler,
        paths=paths,
        max_per_tick=10,
        dedupe_ttl_seconds=0,
    )

    assert summary["rejected"] == 1
    assert scheduler.created == []
    receipt = try_read_task_request_receipt(
        request_id=str(request["request_id"]),
        paths=paths,
    )
    assert receipt is not None
    assert receipt["status"] == "rejected"
    assert "download_mode" in str(receipt.get("reasons"))


def test_task_request_inbox_canonical_download_mode_overrides_extra_metadata(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    paths = TaskRequestPaths(base_dir=Path("runtime_data") / "task_requests")
    scheduler = _FakeScheduler()
    submit_task_request(
        request_type="data_download",
        payload={
            "download_mode": "daily",
            "extra_metadata": {"download_mode": "unknown", "request_id": "forged"},
        },
        source="test",
        paths=paths,
    )

    summary = process_task_request_inbox(
        scheduler=scheduler,
        paths=paths,
        max_per_tick=10,
        dedupe_ttl_seconds=0,
    )

    assert summary["accepted"] == 1
    assert len(scheduler.created) == 1
    metadata = scheduler.created[0][2]
    assert metadata["download_mode"] == "daily"
    assert metadata["request_id"] != "forged"


@pytest.mark.parametrize("extra_date", ["", "2026-06-03"])
def test_task_request_inbox_promotes_top_level_data_download_date_into_task_metadata(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    extra_date: str,
) -> None:
    monkeypatch.chdir(tmp_path)

    paths = TaskRequestPaths(base_dir=Path("runtime_data") / "task_requests")
    scheduler = _FakeScheduler()

    req = submit_task_request(
        request_type="data_download",
        payload={
            "download_mode": "daily",
            "date": "2026-06-04",
            "data_types": ["margin", "index_minute_30m"],
            "extra_metadata": {"date": extra_date} if extra_date else {},
        },
        source="test",
        paths=paths,
    )

    summary = process_task_request_inbox(
        scheduler=scheduler,
        paths=paths,
        max_per_tick=10,
        dedupe_ttl_seconds=0,
    )

    assert summary["accepted"] == 1
    assert len(scheduler.created) == 1
    task_type, priority, md = scheduler.created[0]
    assert task_type == DataUpdateTaskType.STOCK_PRICE
    assert priority == TaskPriority.HIGH
    assert md.get("download_mode") == "daily"
    receipt = try_read_task_request_receipt(request_id=req["request_id"], paths=paths)
    assert receipt is not None
    assert receipt["resolved"]["date"] == "2026-06-04"
    assert md.get("date") == "2026-06-04"
    assert md.get("data_types") == ["margin", "index_minute_30m"]


def test_task_request_inbox_skips_conflicting_active_data_download(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)

    paths = TaskRequestPaths(base_dir=Path('runtime_data') / 'task_requests')
    scheduler = _FakeScheduler()

    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.task_request_inbox.list_active_data_download_tasks",
        lambda **_: [
            {
                "task_id": "task_running_1",
                "status": "running",
                "metadata": {
                    "download_mode": "initial_download",
                    "data_types": ["cyq_perf", "moneyflow_ind_ths"],
                    "request_id": "req_running_1",
                },
            }
        ],
    )

    req = submit_task_request(
        request_type='data_download',
        payload={
            'download_mode': 'initial_download',
            'years': 1.5,
            'data_types': ['cyq_perf'],
        },
        source='test',
        paths=paths,
    )

    summary = process_task_request_inbox(scheduler=scheduler, paths=paths, max_per_tick=10, dedupe_ttl_seconds=0)

    assert summary['skipped'] == 1
    assert len(scheduler.created) == 0

    receipt = try_read_task_request_receipt(request_id=str(req.get('request_id') or ''), paths=paths)
    assert receipt and receipt.get('status') == 'skipped'
    assert receipt.get('reasons') == ['active_data_download_conflict']
    resolved = _require_object(receipt.get('resolved'))
    assert resolved.get('requested_data_types') == ['cyq_perf']
    conflicts = _require_object_rows(resolved.get('active_conflicts'))
    assert len(conflicts) == 1
    assert conflicts[0].get('task_id') == 'task_running_1'


def test_margin_retry_conflict_is_deferred_for_recovery(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    paths = TaskRequestPaths(base_dir=Path('runtime_data') / 'task_requests')
    scheduler = _FakeScheduler()
    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.task_request_inbox.list_active_data_download_tasks",
        lambda **_: [{"task_id": "daily_running", "status": "running", "metadata": {"data_types": ["margin"]}}],
    )
    req = submit_task_request(
        request_type='data_download',
        payload={
            'download_mode': 'daily',
            'data_types': ['margin'],
            'extra_metadata': {'margin_retry_attempt': 2},
        },
        source='scheduler:margin_retry',
        paths=paths,
    )
    summary = process_task_request_inbox(scheduler=scheduler, paths=paths, max_per_tick=10, dedupe_ttl_seconds=0)
    assert summary['deferred'] == 1
    assert summary['skipped'] == 0
    assert not try_read_task_request_receipt(request_id=str(req.get('request_id') or ''), paths=paths)
    assert (paths.inbox_dir / f"{req['request_id']}.json").exists()


def test_list_active_data_download_tasks_ignores_different_scheduler_boot_id(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)

    hb_dir = Path("runtime_data") / "background_services"
    hb_dir.mkdir(parents=True, exist_ok=True)
    (hb_dir / "scheduler.json").write_text(
        json.dumps(
            {
                "service_id": "scheduler",
                "boot_id": "boot_current",
                "started_at_utc": "2026-04-08T07:00:00Z",
                "last_heartbeat_utc": "2026-04-08T07:00:20Z",
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    history_dir = tmp_path / "history"
    history_dir.mkdir(parents=True, exist_ok=True)
    (history_dir / "task_old.json").write_text(
        json.dumps(
            {
                "task_id": "task_old",
                "task_type": "stock_price",
                "status": "running",
                "created_at": "2026-04-08T07:00:10+00:00",
                "started_at": "2026-04-08T07:00:12+00:00",
                "metadata": {
                    "download_mode": "daily",
                    "data_types": ["margin"],
                    "scheduler_boot_id": "boot_previous",
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    rows = list_active_data_download_tasks(history_dir=str(history_dir), limit=20)
    assert rows == []


def test_list_active_data_download_tasks_ignores_stale_running_snapshot(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)

    now_utc = datetime.now(timezone.utc).replace(microsecond=0)
    hb_dir = Path("runtime_data") / "background_services"
    hb_dir.mkdir(parents=True, exist_ok=True)
    (hb_dir / "scheduler.json").write_text(
        json.dumps(
            {
                "service_id": "scheduler",
                "boot_id": "boot_current",
                "started_at_utc": (now_utc - timedelta(minutes=10)).isoformat().replace("+00:00", "Z"),
                "last_heartbeat_utc": now_utc.isoformat().replace("+00:00", "Z"),
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    history_dir = tmp_path / "history"
    history_dir.mkdir(parents=True, exist_ok=True)
    stale_started = now_utc - timedelta(seconds=1900)
    fresh_started = now_utc - timedelta(seconds=120)
    (history_dir / "task_stale.json").write_text(
        json.dumps(
            {
                "task_id": "task_stale",
                "task_type": "stock_price",
                "status": "running",
                "created_at": stale_started.isoformat(),
                "started_at": stale_started.isoformat(),
                "metadata": {
                    "download_mode": "daily",
                    "data_types": ["margin"],
                    "scheduler_boot_id": "boot_current",
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (history_dir / "task_fresh.json").write_text(
        json.dumps(
            {
                "task_id": "task_fresh",
                "task_type": "stock_price",
                "status": "running",
                "created_at": fresh_started.isoformat(),
                "started_at": fresh_started.isoformat(),
                "metadata": {
                    "download_mode": "daily",
                    "data_types": ["stk_limit"],
                    "scheduler_boot_id": "boot_current",
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    rows = list_active_data_download_tasks(history_dir=str(history_dir), limit=20)
    assert [row.get("task_id") for row in rows] == ["task_fresh"]


def test_data_download_conflict_respects_running_task_timeout_override(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    history_dir = tmp_path / "history"
    scheduler = DataUpdateScheduler(config=DataUpdateSchedulerConfig(history_dir=str(history_dir)))
    paths = TaskRequestPaths(base_dir=tmp_path / "task_requests")
    history_dir.mkdir(exist_ok=True)
    now = datetime.now(timezone.utc)
    started_at = (now - timedelta(minutes=35)).isoformat()
    task_path = history_dir / "daily_collection.json"
    snapshot = {
        "task_id": "daily_collection",
        "task_type": "stock_price",
        "status": "running",
        "created_at": started_at,
        "started_at": started_at,
        "metadata": {
            "download_mode": "daily",
            "data_types": ["stock"],
            "task_timeout_seconds": 3000,
        },
    }
    task_path.write_text(json.dumps(snapshot), encoding="utf-8")
    payload = {"date": "2026-11-18", "download_mode": "daily", "data_types": ["stock"]}
    submit_task_request(request_type="data_download", request_id="while_running", payload=payload, paths=paths)
    process_task_request_inbox(scheduler=scheduler, paths=paths, max_per_tick=5, dedupe_ttl_seconds=0)
    receipt = try_read_task_request_receipt(request_id="while_running", paths=paths)
    assert receipt is not None
    assert receipt.get("status") == "skipped"
    assert receipt.get("reasons") == ["active_data_download_conflict"]
    assert not scheduler.task_queues[TaskPriority.HIGH]

    snapshot["status"] = "completed"
    task_path.write_text(json.dumps(snapshot), encoding="utf-8")
    submit_task_request(request_type="data_download", request_id="after_completion", payload=payload, paths=paths)
    process_task_request_inbox(scheduler=scheduler, paths=paths, max_per_tick=5, dedupe_ttl_seconds=0)
    receipt = try_read_task_request_receipt(request_id="after_completion", paths=paths)
    assert receipt is not None
    assert receipt.get("status") == "accepted"
    assert len(scheduler.task_queues[TaskPriority.HIGH]) == 1


def test_list_active_data_download_tasks_uses_file_mtime_for_legacy_naive_running_snapshot(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)

    now_utc = datetime.now(timezone.utc).replace(microsecond=0)
    hb_dir = Path("runtime_data") / "background_services"
    hb_dir.mkdir(parents=True, exist_ok=True)
    (hb_dir / "scheduler.json").write_text(
        json.dumps(
            {
                "service_id": "scheduler",
                "boot_id": "boot_current",
                "started_at_utc": (now_utc - timedelta(minutes=5)).isoformat().replace("+00:00", "Z"),
                "last_heartbeat_utc": now_utc.isoformat().replace("+00:00", "Z"),
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    history_dir = tmp_path / "history"
    history_dir.mkdir(parents=True, exist_ok=True)
    stale_file = history_dir / "task_legacy_naive.json"
    stale_file.write_text(
        json.dumps(
            {
                "task_id": "task_legacy_naive",
                "task_type": "stock_price",
                "status": "running",
                "created_at": "2026-04-08T14:38:03.056906",
                "started_at": "2026-04-08T14:38:03.096153",
                "metadata": {
                    "download_mode": "daily",
                    "data_types": ["margin"],
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    old_epoch = (now_utc - timedelta(seconds=1900)).timestamp()
    import os
    os.utime(stale_file, (old_epoch, old_epoch))

    rows = list_active_data_download_tasks(history_dir=str(history_dir), limit=20)
    assert rows == []


def test_task_request_inbox_trader_plan_export_idempotent_when_plan_exists(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)

    # Prepare an existing default plan artifact only (per-trader plans are missing -> should schedule a task).
    plan_dir = Path('reports') / 'trader_plans' / '2026-01-02'
    plan_dir.mkdir(parents=True, exist_ok=True)
    (plan_dir / 'trading_plan_default.json').write_text('{"plan_metadata": {}}\n', encoding='utf-8')

    paths = TaskRequestPaths(base_dir=Path('runtime_data') / 'task_requests')

    req = submit_task_request(
        request_type='trader_plan_export',
        payload={
            'as_of_date_mode': 'explicit',
            'as_of_date': '2026-01-02',
            'stock_selection_snapshot_path': 'runtime_data/stock_selection_history/2026-01-02_stock_selection_by_trader.json',
            'plan_generation': {'mode': 'generate_if_missing'},
        },
        source='test',
        paths=paths,
    )

    scheduler = _FakeScheduler()
    summary = process_task_request_inbox(scheduler=scheduler, paths=paths, max_per_tick=10, dedupe_ttl_seconds=0)

    assert summary['accepted'] == 1
    assert len(scheduler.created) == 1

    receipt = try_read_task_request_receipt(request_id=str(req.get('request_id') or ''), paths=paths)
    assert receipt and receipt.get('status') == 'accepted'
    assert receipt.get('created_task_ids') == ['task_1']
    resolved = _require_object(receipt.get('resolved'))
    assert resolved.get('already_satisfied') is False
    assert resolved.get('missing_plan_files') == [
        'trading_plan_final.json',
        'trading_plan_baseline.json',
        'trading_plan_stable.json',
        'trading_plan_trend.json',
        'trading_plan_opportunistic.json',
        'trading_plan_explorer.json',
    ]


def test_task_request_inbox_routes_policy_raw_oos_only_for_formal_seed1(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    run_id = "rl_trend_seed1"
    run_dir = tmp_path / "runtime_data" / "training_runs" / run_id
    run_dir.mkdir(parents=True)
    (run_dir / "manifest.json").write_text(
        json.dumps({
            "status": "completed",
            "run_id": run_id,
            "trader_type": "trend",
            "metadata": {
                "schedule_mode": "formal",
                "training_release_lane": "formal_challenger",
                "repeat_index": 1,
                "repeat_total": 2,
                "registry_write_applied": False,
            },
        }),
        encoding="utf-8",
    )
    paths = TaskRequestPaths(base_dir=Path("runtime_data") / "task_requests")
    req = submit_task_request(
        request_type="research_only_policy_raw_oos",
        payload={
            "run_id": run_id,
            "evaluation_end_date": "2026-10-30",
            "research_only": True,
            "no_promotion": True,
            "registry_write_enabled": False,
        },
        source="test",
        paths=paths,
    )
    scheduler = _FakeScheduler()

    summary = process_task_request_inbox(
        scheduler=scheduler, paths=paths, max_per_tick=10, dedupe_ttl_seconds=0,
    )

    assert summary["accepted"] == 1
    assert len(scheduler.created) == 1
    task_type, _priority, metadata = scheduler.created[0]
    assert task_type == DataUpdateTaskType.RL_POLICY_RAW_OOS_RECHECK
    assert metadata["execution_lane"] == "research_iofast"
    assert metadata["run_dir"] == "runtime_data/training_runs/rl_trend_seed1"
    assert metadata["training_run_id"] == run_id
    assert metadata["trader_type"] == "trend"
    assert metadata["research_only"] is True
    assert metadata["research_only_oos"] is True
    assert metadata["no_promotion"] is True
    assert metadata["registry_write_enabled"] is False
    receipt = try_read_task_request_receipt(request_id=str(req["request_id"]), paths=paths)
    assert receipt and receipt["status"] == "accepted"


def test_task_request_inbox_rejects_non_seed1_policy_raw_oos(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    run_id = "rl_trend_seed2"
    run_dir = tmp_path / "runtime_data" / "training_runs" / run_id
    run_dir.mkdir(parents=True)
    (run_dir / "manifest.json").write_text(
        json.dumps({
            "status": "completed",
            "run_id": run_id,
            "trader_type": "trend",
            "metadata": {
                "schedule_mode": "formal",
                "training_release_lane": "formal_challenger",
                "repeat_index": 2,
                "repeat_total": 2,
                "registry_write_applied": False,
            },
        }),
        encoding="utf-8",
    )
    paths = TaskRequestPaths(base_dir=Path("runtime_data") / "task_requests")
    submit_task_request(
        request_type="research_only_policy_raw_oos",
        payload={
            "run_id": run_id,
            "evaluation_end_date": "2026-10-30",
            "research_only": True,
            "no_promotion": True,
            "registry_write_enabled": False,
        },
        source="test",
        paths=paths,
    )
    scheduler = _FakeScheduler()

    summary = process_task_request_inbox(
        scheduler=scheduler, paths=paths, max_per_tick=10, dedupe_ttl_seconds=0,
    )

    assert summary["rejected"] == 1
    assert not scheduler.created


def test_task_request_inbox_routes_post_training_oos_monitor_for_current_promoted_repeat_two(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    run_id = "rl_trend_promoted"
    artifact_id = "trend_promoted_artifact"
    run_dir = tmp_path / "runtime_data" / "training_runs" / run_id
    run_dir.mkdir(parents=True)
    (run_dir / "manifest.json").write_text(
        json.dumps({
            "status": "completed",
            "run_id": run_id,
            "trader_type": "trend",
            "stages": {"artifact": {"artifact_id": artifact_id}},
            "metadata": {
                "schedule_mode": "formal",
                "training_release_lane": "formal_challenger",
                "repeat_index": 2,
                "repeat_total": 2,
                "registry_write_applied": True,
                "formal_repeat_promotion_final": True,
            },
        }),
        encoding="utf-8",
    )
    registry_path = tmp_path / "runtime_data" / "trader_rl_incumbent_registry.json"
    registry_path.parent.mkdir(parents=True, exist_ok=True)
    registry_path.write_text(
        json.dumps({"incumbents": {"trend": {"artifact_id": artifact_id}}}),
        encoding="utf-8",
    )
    paths = TaskRequestPaths(base_dir=Path("runtime_data") / "task_requests")
    req = submit_task_request(
        request_type="research_only_policy_raw_oos",
        payload={
            "run_id": run_id,
            "evaluation_end_date": "2026-11-06",
            "research_only": True,
            "no_promotion": True,
            "registry_write_enabled": False,
            "post_training_oos_monitoring": True,
        },
        source="test",
        paths=paths,
    )
    scheduler = _FakeScheduler()

    summary = process_task_request_inbox(
        scheduler=scheduler, paths=paths, max_per_tick=10, dedupe_ttl_seconds=0,
    )

    assert summary["accepted"] == 1
    assert len(scheduler.created) == 1
    task_type, _priority, metadata = scheduler.created[0]
    assert task_type == DataUpdateTaskType.RL_POLICY_RAW_OOS_RECHECK
    assert metadata["post_training_oos_monitoring"] is True
    assert metadata["execution_lane"] == "research_iofast"
    receipt = try_read_task_request_receipt(request_id=str(req["request_id"]), paths=paths)
    assert receipt and receipt["status"] == "accepted"


def test_task_request_inbox_trader_plan_export_idempotent_when_all_plans_exist(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)

    plan_dir = Path('reports') / 'trader_plans' / '2026-01-02'
    plan_dir.mkdir(parents=True, exist_ok=True)
    for name in [
        'trading_plan_default.json',
        'trading_plan_final.json',
        'trading_plan_baseline.json',
        'trading_plan_stable.json',
        'trading_plan_trend.json',
        'trading_plan_opportunistic.json',
        'trading_plan_explorer.json',
    ]:
        (plan_dir / name).write_text('{"plan_metadata": {}}\n', encoding='utf-8')

    paths = TaskRequestPaths(base_dir=Path('runtime_data') / 'task_requests')

    req = submit_task_request(
        request_type='trader_plan_export',
        payload={
            'as_of_date_mode': 'explicit',
            'as_of_date': '2026-01-02',
            'stock_selection_snapshot_path': 'runtime_data/stock_selection_history/2026-01-02_stock_selection_by_trader.json',
            'plan_generation': {'mode': 'generate_if_missing'},
        },
        source='test',
        paths=paths,
    )

    scheduler = _FakeScheduler()
    summary = process_task_request_inbox(scheduler=scheduler, paths=paths, max_per_tick=10, dedupe_ttl_seconds=0)

    assert summary['accepted'] == 1
    assert len(scheduler.created) == 0

    receipt = try_read_task_request_receipt(request_id=str(req.get('request_id') or ''), paths=paths)
    assert receipt and receipt.get('status') == 'accepted'
    assert receipt.get('created_task_ids') == []
    resolved = _require_object(receipt.get('resolved'))
    assert resolved.get('already_satisfied') is True
    assert resolved.get('already_satisfied_reason') == 'plans_exist'


def test_task_request_inbox_accepts_position_sizing_mode_offline_compare(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)

    paths = TaskRequestPaths(base_dir=Path('runtime_data') / 'task_requests')

    req = submit_task_request(
        request_type='position_sizing_mode_offline_compare',
        payload={
            'window_ends_file': 'runtime_data/window_ends_position_sizing_52.txt',
            'eval_horizon_trading_days': 60,
            'account_snapshot_root': 'runtime_data/research_accounts/cash_200000',
            'mode_a': 'kelly_cap_only',
            'mode_b': 'bayes_kelly',
            'apply_mode': 'enforce',
            'skip_plan_generation': True,
            'allow_long_plan_rebuild': True,
            'max_plan_build_count': 180,
            'resume': True,
            'continue_on_error': True,
        },
        source='test',
        paths=paths,
    )

    scheduler = _FakeScheduler()
    summary = process_task_request_inbox(scheduler=scheduler, paths=paths, max_per_tick=10, dedupe_ttl_seconds=0)

    assert summary['accepted'] == 1
    assert len(scheduler.created) == 1

    task_type, priority, md = scheduler.created[0]
    assert task_type == DataUpdateTaskType.POSITION_SIZING_MODE_OFFLINE_COMPARE
    assert priority == TaskPriority.LOW
    assert md.get('window_ends_file') == 'runtime_data/window_ends_position_sizing_52.txt'
    assert md.get('eval_horizon_trading_days') == 60
    assert md.get('account_snapshot_root') == 'runtime_data/research_accounts/cash_200000'
    assert md.get('mode_a') == 'kelly_cap_only'
    assert md.get('mode_b') == 'bayes_kelly'
    assert md.get('skip_plan_generation') is True
    assert md.get('allow_long_plan_rebuild') is True
    assert md.get('max_plan_build_count') == 180
    assert md.get('resume') is True
    assert md.get('continue_on_error') is True
    assert md.get('execution_lane') == 'research_iofast'
    assert md.get('preferred_container') == 'scheduler_iofast'
    assert md.get('resource_class') == 'heavy_research'

    receipt = try_read_task_request_receipt(request_id=str(req.get('request_id') or ''), paths=paths)
    assert receipt and receipt.get('status') == 'accepted'
    assert receipt.get('created_task_ids') == ['task_1']



def test_task_request_inbox_accepts_max_position_size_offline_compare(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)

    paths = TaskRequestPaths(base_dir=Path('runtime_data') / 'task_requests')

    req = submit_task_request(
        request_type='max_position_size_offline_compare',
        payload={
            'window_ends_file': 'runtime_data/window_ends_position_sizing_52.txt',
            'eval_horizon_trading_days': 60,
            'position_sizes': ['0.10', '0.15', '0.20', '0.25', '0.30'],
            'position_sizing_mode_requested': 'auto',
            'apply_mode': 'enforce',
            'research_initial_cash': 200000.0,
            'skip_plan_generation': True,
            'plan_generation_workers': 3,
            'resume': True,
            'continue_on_error': True,
        },
        source='test',
        paths=paths,
    )

    scheduler = _FakeScheduler()
    summary = process_task_request_inbox(scheduler=scheduler, paths=paths, max_per_tick=10, dedupe_ttl_seconds=0)

    assert summary['accepted'] == 1
    assert len(scheduler.created) == 1

    task_type, priority, md = scheduler.created[0]
    assert task_type == DataUpdateTaskType.MAX_POSITION_SIZE_OFFLINE_COMPARE
    assert priority == TaskPriority.LOW
    assert md.get('window_ends_file') == 'runtime_data/window_ends_position_sizing_52.txt'
    assert md.get('eval_horizon_trading_days') == 60
    assert md.get('position_sizes') == ['0.10', '0.15', '0.20', '0.25', '0.30']
    assert md.get('position_sizing_mode_requested') == 'auto'
    assert md.get('research_initial_cash') == 200000.0
    assert md.get('skip_plan_generation') is True
    assert md.get('plan_generation_workers') == 3
    assert md.get('resume') is True
    assert md.get('continue_on_error') is True
    assert md.get('execution_lane') == 'research_iofast'
    assert md.get('preferred_container') == 'scheduler_iofast'
    assert md.get('resource_class') == 'heavy_research'

    receipt = try_read_task_request_receipt(request_id=str(req.get('request_id') or ''), paths=paths)
    assert receipt and receipt.get('status') == 'accepted'
    assert receipt.get('created_task_ids') == ['task_1']


def test_task_request_inbox_trading_account_reset_creates_emergency_task(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("TRADING_ACCOUNT_RESET_PASSWORD", "unit-secret")

    paths = TaskRequestPaths(base_dir=Path("runtime_data") / "task_requests")
    request_id = "req_reset_unit"
    from zservices.jobs.data_update_scheduler.task_request_inbox import (
        _build_trading_account_reset_auth_proof,
    )

    req = submit_task_request(
        request_type="trading_account_reset",
        payload={
            "reset_at": "2026-04-17",
            "initial_capital": 100000.0,
            "confirm_text": "确认重置",
            "auth_proof": _build_trading_account_reset_auth_proof(
                request_id=request_id,
                reset_at="2026-04-17",
                initial_capital=100000.0,
                confirm_text="确认重置",
                secret="unit-secret",
            ),
            "reason": "unit_test",
        },
        source="test",
        request_id=request_id,
        paths=paths,
    )

    scheduler = _FakeScheduler()
    summary = process_task_request_inbox(
        scheduler=scheduler,
        paths=paths,
        max_per_tick=10,
        dedupe_ttl_seconds=0,
    )

    assert summary["accepted"] == 1
    assert len(scheduler.created) == 1

    task_type, priority, metadata = scheduler.created[0]
    assert task_type == DataUpdateTaskType.TRADING_ACCOUNT_RESET
    assert priority == TaskPriority.EMERGENCY
    assert metadata["reset_at"] == "2026-04-17"
    assert metadata["initial_capital"] == 100000.0
    assert metadata["confirm_text_verified"] is True
    assert "password" not in json.dumps(metadata, ensure_ascii=False).lower()

    receipt = try_read_task_request_receipt(request_id=str(req.get("request_id") or ""), paths=paths)
    assert isinstance(receipt, dict)
    assert receipt.get("status") == "accepted"
    assert receipt.get("created_task_ids") == ["task_1"]


def test_task_request_inbox_manual_cash_event_creates_high_priority_task(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    paths = TaskRequestPaths(base_dir=Path("runtime_data") / "task_requests")
    request_id = "req_cash_event_unit"
    req = submit_task_request(
        request_type="trading_account_cash_event",
        payload={
            "event_type": "deposit",
            "amount": 1234.5,
            "event_time": "2026-07-15T00:00:00+08:00",
            "timezone": "Asia/Shanghai",
            "submission_nonce": request_id,
        },
        source="ui:trading_plan",
        request_id=request_id,
        paths=paths,
    )

    scheduler = _FakeScheduler()
    summary = process_task_request_inbox(
        scheduler=scheduler,
        paths=paths,
        max_per_tick=10,
        dedupe_ttl_seconds=600,
    )

    assert summary["accepted"] == 1
    task_type, priority, metadata = scheduler.created[0]
    assert task_type == DataUpdateTaskType.TRADING_ACCOUNT_CASH_EVENT
    assert priority == TaskPriority.HIGH
    assert metadata["request_id"] == request_id
    assert metadata["event_type"] == "deposit"
    assert metadata["amount"] == 1234.5
    receipt = try_read_task_request_receipt(request_id=str(req.get("request_id") or ""), paths=paths)
    assert isinstance(receipt, dict)
    assert receipt.get("status") == "accepted"
    resolved = receipt.get("resolved")
    assert isinstance(resolved, dict)
    assert resolved.get("event_id") == f"manual_cash:{request_id}"


def test_task_request_inbox_manual_cash_event_rejects_wrong_submission_nonce(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    paths = TaskRequestPaths(base_dir=Path("runtime_data") / "task_requests")
    req = submit_task_request(
        request_type="trading_account_cash_event",
        payload={
            "event_type": "withdraw",
            "amount": 100.0,
            "event_time": "2026-07-15T00:00:00+08:00",
            "timezone": "Asia/Shanghai",
            "submission_nonce": "different-request",
        },
        source="ui:trading_plan",
        request_id="req_cash_nonce_mismatch",
        paths=paths,
    )

    scheduler = _FakeScheduler()
    summary = process_task_request_inbox(scheduler=scheduler, paths=paths, max_per_tick=10)

    assert summary["rejected"] == 1
    assert scheduler.created == []
    receipt = try_read_task_request_receipt(request_id=str(req.get("request_id") or ""), paths=paths)
    assert isinstance(receipt, dict)
    assert "trading_account_cash_event_nonce_mismatch" in str(receipt.get("reasons"))


def test_task_request_inbox_manual_cash_events_keep_two_identical_business_operations(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    paths = TaskRequestPaths(base_dir=Path("runtime_data") / "task_requests")
    for request_id in ("req_cash_same_1", "req_cash_same_2"):
        submit_task_request(
            request_type="trading_account_cash_event",
            payload={
                "event_type": "deposit",
                "amount": 500.0,
                "event_time": "2026-07-15T00:00:00+08:00",
                "timezone": "Asia/Shanghai",
                "submission_nonce": request_id,
            },
            source="ui:trading_plan",
            request_id=request_id,
            paths=paths,
        )

    scheduler = _FakeScheduler()
    summary = process_task_request_inbox(
        scheduler=scheduler,
        paths=paths,
        max_per_tick=10,
        dedupe_ttl_seconds=600,
    )

    assert summary["accepted"] == 2
    assert [task[0] for task in scheduler.created] == [
        DataUpdateTaskType.TRADING_ACCOUNT_CASH_EVENT,
        DataUpdateTaskType.TRADING_ACCOUNT_CASH_EVENT,
    ]


def test_task_request_inbox_trading_account_reset_defaults_to_current_initial_capital(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("TRADING_ACCOUNT_RESET_PASSWORD", "unit-secret")

    paths = TaskRequestPaths(base_dir=Path("runtime_data") / "task_requests")
    request_id = "req_reset_default_capital"
    from zservices.jobs.data_update_scheduler.task_request_inbox import (
        _build_trading_account_reset_auth_proof,
    )

    req = submit_task_request(
        request_type="trading_account_reset",
        payload={
            "reset_at": "2026-04-17",
            "confirm_text": "确认重置",
            "auth_proof": _build_trading_account_reset_auth_proof(
                request_id=request_id,
                reset_at="2026-04-17",
                initial_capital=200000.0,
                confirm_text="确认重置",
                secret="unit-secret",
            ),
            "reason": "unit_test_default_capital",
        },
        source="test",
        request_id=request_id,
        paths=paths,
    )

    scheduler = _FakeScheduler()
    summary = process_task_request_inbox(
        scheduler=scheduler,
        paths=paths,
        max_per_tick=10,
        dedupe_ttl_seconds=0,
    )

    assert summary["accepted"] == 1
    assert len(scheduler.created) == 1
    _task_type, _priority, metadata = scheduler.created[0]
    assert metadata["initial_capital"] == 200000.0

    receipt = try_read_task_request_receipt(request_id=str(req.get("request_id") or ""), paths=paths)
    assert isinstance(receipt, dict)
    assert receipt.get("status") == "accepted"


def test_task_request_inbox_trading_account_reset_rejects_missing_confirm_text(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("TRADING_ACCOUNT_RESET_PASSWORD", "unit-secret")

    paths = TaskRequestPaths(base_dir=Path("runtime_data") / "task_requests")
    req = submit_task_request(
        request_type="trading_account_reset",
        payload={
            "reset_at": "2026-04-17",
            "initial_capital": 100000.0,
            "confirm_text": "reset",
        },
        source="test",
        paths=paths,
    )

    scheduler = _FakeScheduler()
    summary = process_task_request_inbox(
        scheduler=scheduler,
        paths=paths,
        max_per_tick=10,
        dedupe_ttl_seconds=0,
    )

    assert summary["rejected"] == 1
    assert scheduler.created == []
    receipt = try_read_task_request_receipt(request_id=str(req.get("request_id") or ""), paths=paths)
    assert isinstance(receipt, dict)
    assert receipt.get("status") == "rejected"
    assert "trading_account_reset_requires_confirm_text" in str(receipt.get("reasons"))


def test_task_request_inbox_trading_account_reset_rejects_bad_auth_proof(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("TRADING_ACCOUNT_RESET_PASSWORD", "unit-secret")

    paths = TaskRequestPaths(base_dir=Path("runtime_data") / "task_requests")
    req = submit_task_request(
        request_type="trading_account_reset",
        payload={
            "reset_at": "2026-04-17",
            "initial_capital": 100000.0,
            "confirm_text": "确认重置",
            "auth_proof": "bad",
        },
        source="test",
        request_id="req_bad_auth",
        paths=paths,
    )

    scheduler = _FakeScheduler()
    summary = process_task_request_inbox(
        scheduler=scheduler,
        paths=paths,
        max_per_tick=10,
        dedupe_ttl_seconds=0,
    )

    assert summary["rejected"] == 1
    assert scheduler.created == []
    receipt = try_read_task_request_receipt(request_id=str(req.get("request_id") or ""), paths=paths)
    assert isinstance(receipt, dict)
    assert receipt.get("status") == "rejected"
    assert "trading_account_reset_auth_failed" in str(receipt.get("reasons"))


def test_task_request_inbox_accepts_exit_policy_offline_compare(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)

    paths = TaskRequestPaths(base_dir=Path('runtime_data') / 'task_requests')

    req = submit_task_request(
        request_type='exit_policy_offline_compare',
        payload={
            'window_ends_file': 'runtime_data/window_ends_position_sizing_52.txt',
            'eval_horizon_trading_days': 60,
            'exit_policy_horizon_days': 5,
            'offline_eval_history_dir': 'runtime_data/research/replay/offline_eval_reports',
            'account_snapshot_root': 'runtime_data/research_accounts/current_200k',
            'position_sizing_mode_requested': 'market_regime_position_overlay_v1',
            'resume': True,
            'continue_on_error': True,
        },
        source='test',
        paths=paths,
    )

    scheduler = _FakeScheduler()
    summary = process_task_request_inbox(scheduler=scheduler, paths=paths, max_per_tick=10, dedupe_ttl_seconds=0)

    assert summary['accepted'] == 1
    assert len(scheduler.created) == 1

    task_type, priority, md = scheduler.created[0]
    assert task_type == DataUpdateTaskType.EXIT_POLICY_OFFLINE_COMPARE
    assert priority == TaskPriority.LOW
    assert md.get('window_ends_file') == 'runtime_data/window_ends_position_sizing_52.txt'
    assert md.get('eval_horizon_trading_days') == 60
    assert md.get('exit_policy_horizon_days') == 5
    assert md.get('offline_eval_history_dir') == 'runtime_data/research/replay/offline_eval_reports'
    assert md.get('account_snapshot_root') == 'runtime_data/research_accounts/current_200k'
    assert md.get('position_sizing_mode_requested') == 'market_regime_position_overlay_v1'
    assert md.get('resume') is True
    assert md.get('continue_on_error') is True
    assert md.get('execution_lane') == 'research_iofast'
    assert md.get('preferred_container') == 'scheduler_iofast'
    assert md.get('resource_class') == 'heavy_research'

    receipt = try_read_task_request_receipt(request_id=str(req.get('request_id') or ''), paths=paths)
    assert receipt and receipt.get('status') == 'accepted'
    assert receipt.get('created_task_ids') == ['task_1']


def test_task_request_inbox_rejects_exit_policy_compare_without_isolated_history(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    paths = TaskRequestPaths(base_dir=Path("runtime_data") / "task_requests")
    req = submit_task_request(
        request_type="exit_policy_offline_compare",
        payload={"window_end": "2026-03-06"},
        source="test",
        paths=paths,
    )

    scheduler = _FakeScheduler()
    summary = process_task_request_inbox(
        scheduler=scheduler,
        paths=paths,
        max_per_tick=10,
        dedupe_ttl_seconds=0,
    )

    assert summary["rejected"] == 1
    assert scheduler.created == []
    receipt = try_read_task_request_receipt(
        request_id=str(req.get("request_id") or ""),
        paths=paths,
    )
    assert isinstance(receipt, dict)
    assert "exit_policy_offline_compare_requires_isolated_offline_eval_history_dir" in str(
        receipt.get("reasons")
    )



def test_task_request_inbox_accepts_phase0_offline_compare(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)

    paths = TaskRequestPaths(base_dir=Path('runtime_data') / 'task_requests')

    req = submit_task_request(
        request_type='phase0_offline_compare',
        payload={
            'window_end': '2026-03-06',
            'eval_horizon_trading_days': 60,
            'max_trade_fraction_per_day': 0.5,
            'account_snapshot_root': 'runtime_data/research_accounts',
            'position_sizing_mode_off': 'market_regime_position_overlay_v1',
            'position_sizing_mode_on': 'market_regime_position_overlay_v1',
            'rebalance_scheduler_mode_off': 'static_urgency_v1',
            'rebalance_scheduler_mode_on': 'learning_intent_successor_v1',
            'rebalance_scheduler_apply_mode_off': 'enforce',
            'rebalance_scheduler_apply_mode_on': 'enforce',
            'target_gross_exposure_off': 0.8,
            'target_gross_exposure_on': 1.0,
        },
        source='test',
        paths=paths,
    )

    scheduler = _FakeScheduler()
    summary = process_task_request_inbox(scheduler=scheduler, paths=paths, max_per_tick=10, dedupe_ttl_seconds=0)

    assert summary['accepted'] == 1
    assert len(scheduler.created) == 1

    task_type, priority, md = scheduler.created[0]
    assert task_type == DataUpdateTaskType.PHASE0_OFFLINE_COMPARE
    assert priority == TaskPriority.LOW
    assert md.get('window_end') == '2026-03-06'
    assert md.get('eval_horizon_trading_days') == 60
    assert md.get('max_trade_fraction_per_day') == 0.5
    assert md.get('account_snapshot_root') == 'runtime_data/research_accounts'
    assert md.get('position_sizing_mode_off') == 'market_regime_position_overlay_v1'
    assert md.get('position_sizing_mode_on') == 'market_regime_position_overlay_v1'
    assert md.get('rebalance_scheduler_mode_off') == 'static_urgency_v1'
    assert md.get('rebalance_scheduler_mode_on') == 'learning_intent_successor_v1'
    assert md.get('rebalance_scheduler_apply_mode_off') == 'enforce'
    assert md.get('rebalance_scheduler_apply_mode_on') == 'enforce'
    assert md.get('target_gross_exposure_off') == 0.8
    assert md.get('target_gross_exposure_on') == 1.0
    assert md.get('execution_lane') == 'research_iofast'
    assert md.get('preferred_container') == 'scheduler_iofast'
    assert md.get('resource_class') == 'heavy_research'

    receipt = try_read_task_request_receipt(request_id=str(req.get('request_id') or ''), paths=paths)
    assert receipt and receipt.get('status') == 'accepted'
    assert receipt.get('created_task_ids') == ['task_1']



def test_task_request_inbox_accepts_trading_policy_tuning_batch(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)

    paths = TaskRequestPaths(base_dir=Path('runtime_data') / 'task_requests')

    req = submit_task_request(
        request_type='trading_policy_tuning_batch',
        payload={
            'window_ends_file': 'runtime_data/window_ends_position_sizing_last12.txt',
            'horizon_trading_days': 60,
            'resume': True,
            'continue_on_error': True,
        },
        source='test',
        paths=paths,
    )

    scheduler = _FakeScheduler()
    summary = process_task_request_inbox(scheduler=scheduler, paths=paths, max_per_tick=10, dedupe_ttl_seconds=0)

    assert summary['accepted'] == 1
    assert len(scheduler.created) == 1

    task_type, priority, md = scheduler.created[0]
    assert task_type == DataUpdateTaskType.TRADING_POLICY_TUNING_BATCH
    assert priority == TaskPriority.LOW
    assert md.get('window_ends_file') == 'runtime_data/window_ends_position_sizing_last12.txt'
    assert md.get('horizon_trading_days') == 60
    assert md.get('resume') is True
    assert md.get('continue_on_error') is True
    assert md.get('execution_lane') == 'research_iofast'
    assert md.get('preferred_container') == 'scheduler_iofast'
    assert md.get('resource_class') == 'heavy_research'

    receipt = try_read_task_request_receipt(request_id=str(req.get('request_id') or ''), paths=paths)
    assert receipt and receipt.get('status') == 'accepted'
    assert receipt.get('created_task_ids') == ['task_1']
