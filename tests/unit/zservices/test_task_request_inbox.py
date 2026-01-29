from __future__ import annotations

from pathlib import Path

from typing import Any

import pytest

from zservices.jobs.data_update_scheduler.task_defs import DataUpdateTaskType, TaskPriority
from zservices.jobs.data_update_scheduler.task_request_inbox import (
    TaskRequestPaths,
    process_task_request_inbox,
    submit_task_request,
    try_read_task_request_receipt,
)


class _FakeScheduler:
    def __init__(self) -> None:
        self.created: list[tuple[Any, Any, dict[str, Any]]] = []

    def create_task(self, task_type: Any, *, priority: Any, metadata: dict[str, Any] | None = None, **_: Any) -> str:
        tid = f"task_{len(self.created) + 1}"
        self.created.append((task_type, priority, dict(metadata or {})))
        return tid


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
    resolved = receipt.get('resolved') or {}
    assert resolved.get('already_satisfied') is False
    assert resolved.get('missing_plan_files') == [
        'trading_plan_stable.json',
        'trading_plan_trend.json',
        'trading_plan_opportunistic.json',
        'trading_plan_explorer.json',
    ]


def test_task_request_inbox_trader_plan_export_idempotent_when_all_plans_exist(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)

    plan_dir = Path('reports') / 'trader_plans' / '2026-01-02'
    plan_dir.mkdir(parents=True, exist_ok=True)
    for name in [
        'trading_plan_default.json',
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
    resolved = receipt.get('resolved') or {}
    assert resolved.get('already_satisfied') is True
    assert resolved.get('already_satisfied_reason') == 'plans_exist'
