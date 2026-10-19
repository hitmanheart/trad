"""
文件路径：tests/unit/zservices/data/test_trad_data_snapshot_runtime.py
文件名：test_trad_data_snapshot_runtime.py
文件职责：验证数据层快照运行时的状态检查、显式刷新和统一事实回执。
"""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, cast

import pytest

import zservices.data.trad_data_snapshot_runtime as snapshot_runtime
from zinfra.utils.run_receipts import RunReceiptPayload, Stage, best_effort_write_run_receipt
from zservices.data.trad_data_snapshot_runtime import (
    SNAPSHOT_GENERATION_MARKER_NAME,
    SnapshotInputFileRequirement,
    _write_json,
    build_snapshot_input_receipt,
    build_snapshot_status,
    ensure_snapshot_ready,
    hold_unified_snapshot_read_lease,
    refresh_unified_snapshot,
)


@pytest.fixture(autouse=True)
def _isolate_run_receipts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep unit-test state and receipts out of the repository runtime directory."""

    runtime_tmp = tmp_path / "runtime_data" / "tmp"
    monkeypatch.setattr(
        snapshot_runtime,
        "SNAPSHOT_STATUS_LAST_PATH",
        runtime_tmp / "trad_data_snapshot_status_last.json",
    )
    monkeypatch.setattr(
        snapshot_runtime,
        "SNAPSHOT_REFRESH_LOCK_PATH",
        str(runtime_tmp / "locks" / "trad_data_unified_snapshot_refresh.lock"),
    )
    monkeypatch.setattr(
        snapshot_runtime,
        "SNAPSHOT_READER_LOCK_DIR",
        runtime_tmp / "locks" / "trad_data_unified_snapshot_readers",
    )

    def _write_test_receipt(
        *,
        tool: str,
        kind: str,
        stage: Stage,
        receipt_id: str | None = None,
        payload: RunReceiptPayload | None = None,
    ) -> str | None:
        return best_effort_write_run_receipt(
            tool=tool,
            kind=kind,
            stage=stage,
            receipt_id=receipt_id,
            payload=payload,
            root_dir=str(tmp_path / "run_receipts"),
        )

    monkeypatch.setattr(snapshot_runtime, "best_effort_write_run_receipt", _write_test_receipt)


def _write_daily_file(path: Path, name: str) -> None:
    path.mkdir(parents=True, exist_ok=True)
    (path / name).write_text("x\n", encoding="utf-8")


def _write_trading_calendar(path: Path, days: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["cal_date,is_open"] + [f"{day.replace('-', '')},1" for day in days]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _write_sector_snapshot(path: Path, name: str) -> None:
    path.mkdir(parents=True, exist_ok=True)
    (path / name).write_text("ts_code,type\n886110.TI,N\n", encoding="utf-8")


def test_snapshot_status_writes_do_not_share_a_fixed_temporary_path(tmp_path: Path) -> None:
    status_path = tmp_path / "trad_data_snapshot_status_last.json"
    payloads = [{"writer": index} for index in range(32)]

    with ThreadPoolExecutor(max_workers=8) as executor:
        list(executor.map(lambda payload: _write_json(status_path, payload), payloads))

    assert json.loads(status_path.read_text(encoding="utf-8")) in payloads
    assert list(tmp_path.glob(f".{status_path.name}.*.tmp")) == []


def test_build_snapshot_status_detects_stale_snapshot(tmp_path: Path) -> None:
    host = tmp_path / "host"
    snapshot = tmp_path / "snapshot"
    _write_daily_file(host / "raw" / "stock" / "stock_daily" / "daily", "20260323_stock_daily.csv")
    _write_daily_file(host / "raw" / "index" / "daily", "20260323_index_daily.csv")
    _write_daily_file(snapshot / "raw" / "stock" / "stock_daily" / "daily", "20260313_stock_daily.csv")
    _write_daily_file(snapshot / "raw" / "index" / "daily", "20260313_index_daily.csv")
    _write_trading_calendar(host / "trading_calendar.csv", ["2026-03-20", "2026-03-23"])
    _write_trading_calendar(snapshot / "trading_calendar.csv", ["2026-03-10", "2026-03-13"])

    out = build_snapshot_status(
        host_root=host,
        snapshot_root=snapshot,
        required_end_date="2026-03-23",
        refresh_reason="unit_test",
    )

    assert out["host_ready"] is True
    assert out["snapshot_ready"] is False
    assert out["status"] == "stale"


def test_ensure_snapshot_ready_refreshes_stale_snapshot(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    host = tmp_path / "host"
    snapshot = tmp_path / "snapshot"
    status_path = tmp_path / "runtime_data" / "tmp" / "trad_data_snapshot_status_last.json"
    lock_root = tmp_path / "runtime_data" / "tmp" / "locks"
    lock_path = str(lock_root / "trad_data_unified_snapshot_refresh.lock")
    _write_daily_file(host / "raw" / "stock" / "stock_daily" / "daily", "20260323_stock_daily.csv")
    _write_daily_file(host / "raw" / "index" / "daily", "20260323_index_daily.csv")
    _write_daily_file(snapshot / "raw" / "stock" / "stock_daily" / "daily", "20260313_stock_daily.csv")
    _write_daily_file(snapshot / "raw" / "index" / "daily", "20260313_index_daily.csv")
    _write_trading_calendar(host / "trading_calendar.csv", ["2026-03-20", "2026-03-23"])
    _write_trading_calendar(snapshot / "trading_calendar.csv", ["2026-03-10", "2026-03-13"])

    monkeypatch.setattr("zservices.data.trad_data_snapshot_runtime.SNAPSHOT_STATUS_LAST_PATH", status_path)
    monkeypatch.setattr("zservices.data.trad_data_snapshot_runtime.SNAPSHOT_REFRESH_LOCK_PATH", lock_path)
    monkeypatch.setattr(
        "zservices.data.trad_data_snapshot_runtime.SNAPSHOT_READER_LOCK_DIR",
        lock_root / "trad_data_unified_snapshot_readers",
    )

    out = ensure_snapshot_ready(
        required_end_date="2026-03-23",
        refresh_reason="unit_test_refresh",
        host_root=host,
        snapshot_root=snapshot,
        wait_timeout_seconds=5,
        wait_poll_seconds=0.1,
    )

    assert out["status"] == "ready_after_refresh"
    assert json.loads(status_path.read_text(encoding="utf-8"))["status"] == "ready_after_refresh"
    snapshot_payload = cast(dict[str, Any], out.get("snapshot") or {})
    assert (
        str((cast(dict[str, Any], snapshot_payload.get("stock_daily") or {})).get("latest_trade_date") or "")
        == "20260323"
    )
    assert (
        str((cast(dict[str, Any], snapshot_payload.get("index_daily") or {})).get("latest_trade_date") or "")
        == "20260323"
    )
    assert (
        str((cast(dict[str, Any], snapshot_payload.get("trading_calendar") or {})).get("max_trade_date") or "")
        == "20260323"
    )
    assert out["calendar_in_sync"] is True


def test_ensure_snapshot_ready_can_report_stale_without_refresh(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    host = tmp_path / "host"
    snapshot = tmp_path / "snapshot"
    status_path = tmp_path / "runtime_data" / "tmp" / "trad_data_snapshot_status_last.json"
    _write_daily_file(host / "raw" / "stock" / "stock_daily" / "daily", "20260323_stock_daily.csv")
    _write_daily_file(host / "raw" / "index" / "daily", "20260323_index_daily.csv")
    _write_daily_file(snapshot / "raw" / "stock" / "stock_daily" / "daily", "20260313_stock_daily.csv")
    _write_daily_file(snapshot / "raw" / "index" / "daily", "20260313_index_daily.csv")
    _write_trading_calendar(host / "trading_calendar.csv", ["2026-03-23"])
    _write_trading_calendar(snapshot / "trading_calendar.csv", ["2026-03-13"])

    monkeypatch.setattr("zservices.data.trad_data_snapshot_runtime.SNAPSHOT_STATUS_LAST_PATH", status_path)

    out = ensure_snapshot_ready(
        required_end_date="2026-03-23",
        refresh_reason="unit_test_no_refresh",
        host_root=host,
        snapshot_root=snapshot,
        refresh_if_needed=False,
    )

    assert out["status"] == "stale_no_refresh"
    assert out["refresh_skipped"] is True
    assert (snapshot / "raw" / "stock" / "stock_daily" / "daily" / "20260313_stock_daily.csv").is_file()
    assert not (snapshot / "raw" / "stock" / "stock_daily" / "daily" / "20260323_stock_daily.csv").exists()


def test_ensure_snapshot_ready_reports_host_not_ready(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    host = tmp_path / "host"
    snapshot = tmp_path / "snapshot"
    status_path = tmp_path / "runtime_data" / "tmp" / "trad_data_snapshot_status_last.json"
    _write_daily_file(host / "raw" / "stock" / "stock_daily" / "daily", "20260323_stock_daily.csv")
    _write_daily_file(snapshot / "raw" / "stock" / "stock_daily" / "daily", "20260313_stock_daily.csv")
    _write_daily_file(snapshot / "raw" / "index" / "daily", "20260313_index_daily.csv")
    _write_trading_calendar(host / "trading_calendar.csv", ["2026-03-20", "2026-03-23"])
    _write_trading_calendar(snapshot / "trading_calendar.csv", ["2026-03-10", "2026-03-13"])

    monkeypatch.setattr("zservices.data.trad_data_snapshot_runtime.SNAPSHOT_STATUS_LAST_PATH", status_path)

    out = ensure_snapshot_ready(
        required_end_date="2026-03-23",
        refresh_reason="unit_test_host_not_ready",
        host_root=host,
        snapshot_root=snapshot,
        wait_timeout_seconds=5,
        wait_poll_seconds=0.1,
    )

    assert out["status"] == "host_not_ready"


@pytest.mark.parametrize("wait_for_refresh_lock", [False, True])
def test_matching_snapshot_dates_without_generation_never_report_ready(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, wait_for_refresh_lock: bool,
) -> None:
    host = tmp_path / "host"
    snapshot = tmp_path / "snapshot"
    for root in (host, snapshot):
        _write_daily_file(root / "raw" / "stock" / "stock_daily" / "daily", "20260323_stock_daily.csv")
        _write_daily_file(root / "raw" / "index" / "daily", "20260323_index_daily.csv")
        _write_trading_calendar(root / "trading_calendar.csv", ["2026-03-20", "2026-03-23"])
    lock_path = str(tmp_path / "runtime" / "refresh.lock")
    monkeypatch.setattr(snapshot_runtime, "SNAPSHOT_STATUS_LAST_PATH", tmp_path / "runtime" / "status.json")
    monkeypatch.setattr(snapshot_runtime, "SNAPSHOT_REFRESH_LOCK_PATH", lock_path)
    monkeypatch.setattr(snapshot_runtime, "SNAPSHOT_READER_LOCK_DIR", tmp_path / "runtime" / "readers")
    assert build_snapshot_status(host_root=host, snapshot_root=snapshot, required_end_date="2026-03-23",
        refresh_reason="isolated_coverage_only")["snapshot_ready"] is True
    assert not (snapshot / SNAPSHOT_GENERATION_MARKER_NAME).exists()
    lock = snapshot_runtime.try_acquire_process_lock(path=lock_path) if wait_for_refresh_lock else None
    if wait_for_refresh_lock:
        assert lock is not None
    try:
        result = ensure_snapshot_ready(
            required_end_date="2026-03-23", refresh_reason="isolated_unpublished_generation",
            host_root=host, snapshot_root=snapshot, refresh_if_needed=wait_for_refresh_lock,
            wait_timeout_seconds=1, wait_poll_seconds=0.2,
        )
    finally:
        if lock is not None:
            lock.release()
    assert result["status"] == (
        "refresh_timeout_waiting_for_lock" if wait_for_refresh_lock else "stale_no_refresh"
    )
    assert result["snapshot_ready"] is False
    assert not (snapshot / SNAPSHOT_GENERATION_MARKER_NAME).exists()
    assert snapshot_runtime._active_snapshot_reader_locks() == []


def test_snapshot_refresh_refuses_to_wipe_while_reader_lease_is_active(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    host = tmp_path / "host"
    snapshot = tmp_path / "snapshot"
    status_path = tmp_path / "runtime_data" / "tmp" / "trad_data_snapshot_status_last.json"
    lock_root = tmp_path / "runtime_data" / "tmp" / "locks"
    _write_daily_file(host / "raw" / "stock" / "stock_daily" / "daily", "20260323_stock_daily.csv")
    _write_daily_file(host / "raw" / "index" / "daily", "20260323_index_daily.csv")
    _write_daily_file(snapshot / "raw" / "stock" / "stock_daily" / "daily", "20260313_stock_daily.csv")
    _write_daily_file(snapshot / "raw" / "index" / "daily", "20260313_index_daily.csv")
    _write_trading_calendar(host / "trading_calendar.csv", ["2026-03-20", "2026-03-23"])
    _write_trading_calendar(snapshot / "trading_calendar.csv", ["2026-03-10", "2026-03-13"])
    monkeypatch.setattr("zservices.data.trad_data_snapshot_runtime.SNAPSHOT_STATUS_LAST_PATH", status_path)
    monkeypatch.setattr(
        "zservices.data.trad_data_snapshot_runtime.SNAPSHOT_REFRESH_LOCK_PATH",
        str(lock_root / "refresh.lock"),
    )
    monkeypatch.setattr(
        "zservices.data.trad_data_snapshot_runtime.SNAPSHOT_READER_LOCK_DIR",
        lock_root / "readers",
    )

    with hold_unified_snapshot_read_lease(purpose="unit_test_reader"):
        out = ensure_snapshot_ready(
            required_end_date="2026-03-23",
            refresh_reason="unit_test_refresh",
            host_root=host,
            snapshot_root=snapshot,
            wait_timeout_seconds=1,
            wait_poll_seconds=0.1,
        )

    assert out["status"] == "snapshot_in_use"
    assert out["active_reader_count"] == 1
    assert (snapshot / "raw" / "stock" / "stock_daily" / "daily" / "20260313_stock_daily.csv").exists()


def test_build_snapshot_status_marks_snapshot_stale_when_only_calendar_differs(tmp_path: Path) -> None:
    host = tmp_path / "host"
    snapshot = tmp_path / "snapshot"
    _write_daily_file(host / "raw" / "stock" / "stock_daily" / "daily", "20260323_stock_daily.csv")
    _write_daily_file(host / "raw" / "index" / "daily", "20260323_index_daily.csv")
    _write_daily_file(snapshot / "raw" / "stock" / "stock_daily" / "daily", "20260323_stock_daily.csv")
    _write_daily_file(snapshot / "raw" / "index" / "daily", "20260323_index_daily.csv")
    _write_trading_calendar(host / "trading_calendar.csv", ["2026-03-20", "2026-03-21", "2026-03-23"])
    _write_trading_calendar(snapshot / "trading_calendar.csv", ["2026-03-20", "2026-03-23"])

    out = build_snapshot_status(
        host_root=host,
        snapshot_root=snapshot,
        required_end_date="2026-03-23",
        refresh_reason="unit_test_calendar_only_diff",
    )

    assert out["host_market_ready"] is True
    assert out["snapshot_market_ready"] is True
    assert out["host_calendar_ready"] is True
    assert out["snapshot_calendar_ready"] is True
    assert out["calendar_in_sync"] is False
    assert out["snapshot_ready"] is False
    assert out["status"] == "stale"


def test_build_snapshot_status_marks_snapshot_stale_when_sector_dictionary_differs(tmp_path: Path) -> None:
    host = tmp_path / "host"
    snapshot = tmp_path / "snapshot"
    for root in (host, snapshot):
        _write_daily_file(root / "raw" / "stock" / "stock_daily" / "daily", "20260323_stock_daily.csv")
        _write_daily_file(root / "raw" / "index" / "daily", "20260323_index_daily.csv")
        _write_trading_calendar(root / "trading_calendar.csv", ["2026-03-20", "2026-03-23"])
        _write_sector_snapshot(root / "raw" / "sector" / "ths_member", "ths_member_20260319.csv")
    _write_sector_snapshot(host / "raw" / "sector" / "ths_index", "ths_index_20260323.csv")
    _write_sector_snapshot(snapshot / "raw" / "sector" / "ths_index", "ths_index_20260319.csv")

    out = build_snapshot_status(
        host_root=host,
        snapshot_root=snapshot,
        required_end_date="2026-03-23",
        refresh_reason="unit_test_sector_dictionary_diff",
    )

    assert out["calendar_in_sync"] is True
    assert out["sector_global_snapshots_in_sync"] is False
    assert out["snapshot_ready"] is False
    assert out["status"] == "stale"


def test_snapshot_input_receipt_is_root_independent_and_content_bound(
    tmp_path: Path,
) -> None:
    roots = [tmp_path / "mount_a", tmp_path / "mount_b"]
    requirement = SnapshotInputFileRequirement(
        family="stock_behavior",
        relative_path="derived/day.csv",
        trade_date="2026-08-25",
        required_columns=("trade_date", "symbol", "feature_version"),
    )
    for root in roots:
        path = root / "derived" / "day.csv"
        path.parent.mkdir(parents=True)
        path.write_text(
            "trade_date,symbol,feature_version\n20260825,000001.SZ,v1\n",
            encoding="utf-8",
        )

    first = build_snapshot_input_receipt(
        unified_root=roots[0],
        requirements=[requirement],
        coverage_start_date="2026-08-25",
        coverage_end_date="2026-08-25",
    )
    second = build_snapshot_input_receipt(
        unified_root=roots[1],
        requirements=[requirement],
        coverage_start_date="2026-08-25",
        coverage_end_date="2026-08-25",
    )
    assert first["status"] == "ready"
    assert first["content_digest"] == second["content_digest"]

    (roots[1] / "derived" / "day.csv").write_text(
        "trade_date,symbol,feature_version\n20260825,000001.SZ,v2\n",
        encoding="utf-8",
    )
    changed = build_snapshot_input_receipt(
        unified_root=roots[1],
        requirements=[requirement],
        coverage_start_date="2026-08-25",
        coverage_end_date="2026-08-25",
    )
    assert changed["content_digest"] != first["content_digest"]


@pytest.mark.parametrize(
    ("requirements", "reason"),
    [
        (
            [
                SnapshotInputFileRequirement(
                    family="escape",
                    relative_path="../outside.csv",
                )
            ],
            "invalid_snapshot_input_relative_path:../outside.csv",
        ),
        (
            [
                SnapshotInputFileRequirement(family="first", relative_path="same.csv"),
                SnapshotInputFileRequirement(family="second", relative_path="same.csv"),
            ],
            "duplicate_snapshot_input_path",
        ),
    ],
)
def test_snapshot_input_receipt_rejects_invalid_requirements(
    tmp_path: Path,
    requirements: list[SnapshotInputFileRequirement],
    reason: str,
) -> None:
    (tmp_path / "same.csv").write_text("value\n1\n", encoding="utf-8")
    receipt = build_snapshot_input_receipt(
        unified_root=tmp_path,
        requirements=requirements,
        coverage_start_date="2026-08-25",
        coverage_end_date="2026-08-25",
    )
    assert receipt["status"] == "not_ready"
    issues = cast(list[dict[str, object]], receipt["issues"])
    assert any(str(issue.get("reason")) == reason for issue in issues)


def test_snapshot_input_receipt_rejects_missing_columns_and_json_values(
    tmp_path: Path,
) -> None:
    (tmp_path / "day.csv").write_text("trade_date,symbol\n20260825,000001.SZ\n", encoding="utf-8")
    (tmp_path / "manifest.json").write_text(
        json.dumps({"status": "partial", "schema_version": "wrong"}),
        encoding="utf-8",
    )
    receipt = build_snapshot_input_receipt(
        unified_root=tmp_path,
        requirements=[
            SnapshotInputFileRequirement(
                family="stock_behavior",
                relative_path="day.csv",
                required_columns=("trade_date", "symbol", "feature_version"),
            ),
            SnapshotInputFileRequirement(
                family="stock_behavior_manifest",
                relative_path="manifest.json",
                expected_json_values=(("status", "ready"),),
            ),
        ],
        coverage_start_date="2026-08-25",
        coverage_end_date="2026-08-25",
    )
    reasons = {
        str(issue.get("reason"))
        for issue in cast(list[dict[str, object]], receipt["issues"])
    }
    assert reasons == {
        "snapshot_input_columns_missing",
        "snapshot_input_json_values_mismatch",
    }


def test_snapshot_refresh_writes_generation_marker(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    host = tmp_path / "host"
    snapshot = tmp_path / "snapshot"
    status_path = tmp_path / "runtime_data" / "status.json"
    snapshot.mkdir()
    _write_daily_file(host / "raw" / "stock" / "stock_daily" / "daily", "20260323_stock_daily.csv")
    _write_daily_file(host / "raw" / "index" / "daily", "20260323_index_daily.csv")
    _write_trading_calendar(host / "trading_calendar.csv", ["2026-03-23"])
    monkeypatch.setattr(
        "zservices.data.trad_data_snapshot_runtime.SNAPSHOT_STATUS_LAST_PATH",
        status_path,
    )
    monkeypatch.setattr(
        "zservices.data.trad_data_snapshot_runtime.SNAPSHOT_READER_LOCK_DIR",
        tmp_path / "runtime_data" / "readers",
    )

    result = refresh_unified_snapshot(
        source_root=host,
        snapshot_root=snapshot,
        required_end_date="2026-03-23",
        refresh_reason="unit_test_generation_marker",
    )

    marker = json.loads(
        (snapshot / SNAPSHOT_GENERATION_MARKER_NAME).read_text(encoding="utf-8")
    )
    assert result["status"] == "ready_after_refresh"
    assert marker["schema_version"] == "trad_data_snapshot_generation_v1"
    assert marker["generation_id"] == result["receipt_id"]
    assert marker["required_end_ymd"] == "20260323"


def test_iofast_generation_binds_real_stock_behavior_and_rejects_resume_after_force_refresh(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from config.path_manager import get_path_manager
    from zservices.data.stock_behavior_runtime import (
        STOCK_BEHAVIOR_EXTENDED_FEATURE_COLUMNS,
        STOCK_BEHAVIOR_FEATURE_VERSION,
        load_stock_behavior_daily_frame,
    )
    from zservices.providers.stock_behavior_provider import StockBehaviorProvider
    from zservices.training.rl_training_runtime_schedule import resolve_policy_raw_snapshot_input_digest
    from zservices.training.rl_training_runtime_training_setup_helpers import bind_policy_raw_snapshot_input_receipt

    host = tmp_path / "host"
    snapshot = tmp_path / "snapshot"
    snapshot.mkdir()
    runtime = tmp_path / "runtime"
    monkeypatch.setattr(snapshot_runtime, "SNAPSHOT_STATUS_LAST_PATH", runtime / "status.json")
    monkeypatch.setattr(snapshot_runtime, "SNAPSHOT_REFRESH_LOCK_PATH", str(runtime / "refresh.lock"))
    monkeypatch.setattr(snapshot_runtime, "SNAPSHOT_READER_LOCK_DIR", runtime / "readers")
    monkeypatch.setenv("SCHEDULER_EXECUTION_LANE", "research_iofast")
    monkeypatch.delenv("TRAD_STOCK_BEHAVIOR_DERIVED_ROOT", raising=False)
    monkeypatch.setattr(get_path_manager(), "get_data_dir", lambda *_args: snapshot)
    _write_daily_file(host / "raw" / "stock" / "stock_daily" / "daily", "20260323_stock_daily.csv")
    _write_daily_file(host / "raw" / "index" / "daily", "20260323_index_daily.csv")
    _write_trading_calendar(host / "trading_calendar.csv", ["2026-03-20", "2026-03-23"])
    behavior_relative = Path("derived/stock_behavior/daily/20260323_stock_behavior.csv")
    host_behavior = host / behavior_relative
    host_behavior.parent.mkdir(parents=True)
    columns = ["trade_date", "symbol", "feature_version", *STOCK_BEHAVIOR_EXTENDED_FEATURE_COLUMNS,
               "ready_flag", "missing_reason"]

    def write_behavior(value: float) -> None:
        values = ["2026-03-23", "000001.SZ", STOCK_BEHAVIOR_FEATURE_VERSION,
                  *[str(value) for _ in STOCK_BEHAVIOR_EXTENDED_FEATURE_COLUMNS], "1", ""]
        host_behavior.write_text(
            ",".join(columns) + "\n" + ",".join(values) + "\n", encoding="utf-8",
        )

    write_behavior(0.1)
    first = refresh_unified_snapshot(
        source_root=host, snapshot_root=snapshot, required_end_date="2026-03-23",
        refresh_reason="isolated_iofast_generation_initial",
    )
    assert first["status"] == "ready_after_refresh"
    marker_path = snapshot / SNAPSHOT_GENERATION_MARKER_NAME
    initial_marker = marker_path.read_bytes()
    initial_behavior = (snapshot / behavior_relative).read_bytes()
    _, diagnostic = load_stock_behavior_daily_frame(trade_date="20260323")
    assert diagnostic["status"] == "ready"
    old_provider = StockBehaviorProvider()
    old_features = old_provider.get_stock_behavior_features(symbol="000001.SZ", trade_date="20260323")
    assert old_features.ready_flag == 1
    assert old_features.amplitude_mean_20d == 0.1
    request_path = tmp_path / "sidecar" / "request.json"
    request_path.parent.mkdir()
    request: dict[str, object] = {
        "start_date": "2026-03-20", "end_date": "2026-03-23",
        "generated_plan_root_base": str(tmp_path / "plans" / "challenger"),
        "incumbent_generated_plan_root_base": str(tmp_path / "plans" / "incumbent"),
        "trajectory_output_dir": str(tmp_path / "trajectories" / "challenger"),
        "incumbent_trajectory_output_dir": str(tmp_path / "trajectories" / "incumbent"),
    }
    request_path.write_text(json.dumps(request), encoding="utf-8")
    receipt = bind_policy_raw_snapshot_input_receipt(request_path=request_path, request_payload=request)
    saved_request = request_path.read_bytes()
    compare = {
        "evaluation_snapshot_input_receipt": receipt,
        "compare_window_start": "2026-03-23", "compare_window_end": "2026-03-23",
    }
    assert resolve_policy_raw_snapshot_input_digest(compare) == receipt["content_digest"]
    assert json.loads(saved_request)["evaluation_snapshot_input_receipt"] == receipt
    write_behavior(0.9)
    assert host_behavior.read_bytes() != initial_behavior
    # Same-date corrections require a controlled force refresh; ready alone is not a content check.
    with hold_unified_snapshot_read_lease(purpose="isolated_iofast_generation_reader"):
        blocked = ensure_snapshot_ready(
            required_end_date="2026-03-23", refresh_reason="isolated_same_date_correction",
            host_root=host, snapshot_root=snapshot, force_refresh=True,
        )
        assert blocked["status"] == "snapshot_in_use"
        assert blocked["active_reader_count"] == 1
        assert marker_path.read_bytes() == initial_marker
        assert (snapshot / behavior_relative).read_bytes() == initial_behavior
        assert StockBehaviorProvider().get_stock_behavior_features(
            symbol="000001.SZ", trade_date="20260323",
        ) == old_features
        assert bind_policy_raw_snapshot_input_receipt(request_path=request_path, request_payload=request) == receipt
        assert request_path.read_bytes() == saved_request
    refreshed = ensure_snapshot_ready(
        required_end_date="2026-03-23", refresh_reason="isolated_same_date_correction",
        host_root=host, snapshot_root=snapshot, force_refresh=True,
    )
    assert refreshed["status"] == "ready_after_refresh"
    assert refreshed["receipt_id"] != first["receipt_id"]
    assert marker_path.read_bytes() != initial_marker
    assert (snapshot / behavior_relative).read_bytes() == host_behavior.read_bytes()
    new_features = StockBehaviorProvider().get_stock_behavior_features(symbol="000001.SZ", trade_date="20260323")
    assert new_features.ready_flag == 1
    assert new_features.amplitude_mean_20d == 0.9
    assert resolve_policy_raw_snapshot_input_digest(compare) == receipt["content_digest"]
    with pytest.raises(ValueError, match="policy_raw_snapshot_generation_changed_recheck_required"):
        bind_policy_raw_snapshot_input_receipt(request_path=request_path, request_payload=request)
    assert request_path.read_bytes() == saved_request
    assert request["evaluation_snapshot_input_receipt"] == receipt
    assert snapshot_runtime._active_snapshot_reader_locks() == []


def test_snapshot_refresh_does_not_mark_an_incomplete_generation_ready(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    host = tmp_path / "host"
    snapshot = tmp_path / "snapshot"
    snapshot.mkdir()
    _write_daily_file(
        host / "raw" / "stock" / "stock_daily" / "daily",
        "20260320_stock_daily.csv",
    )
    _write_daily_file(
        host / "raw" / "index" / "daily",
        "20260320_index_daily.csv",
    )
    _write_trading_calendar(host / "trading_calendar.csv", ["2026-03-20"])
    monkeypatch.setattr(
        "zservices.data.trad_data_snapshot_runtime.SNAPSHOT_STATUS_LAST_PATH",
        tmp_path / "runtime_data" / "status.json",
    )
    monkeypatch.setattr(
        "zservices.data.trad_data_snapshot_runtime.SNAPSHOT_READER_LOCK_DIR",
        tmp_path / "runtime_data" / "readers",
    )

    result = refresh_unified_snapshot(
        source_root=host,
        snapshot_root=snapshot,
        required_end_date="2026-03-23",
        refresh_reason="unit_test_incomplete_generation",
    )

    assert result["status"] == "stale_after_refresh"
    assert not (snapshot / SNAPSHOT_GENERATION_MARKER_NAME).exists()


@pytest.mark.parametrize("failure_stage", ["partial_wipe", "partial_copy"])
def test_failed_snapshot_wipe_invalidates_generation_before_partial_input_removal(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    failure_stage: str,
) -> None:
    import shutil
    import subprocess

    from config.path_manager import get_path_manager
    from zservices.training.rl_training_runtime_training_setup_helpers import bind_policy_raw_snapshot_input_receipt

    host = tmp_path / "host"
    snapshot = tmp_path / "snapshot"
    snapshot.mkdir()
    runtime = tmp_path / "runtime"
    monkeypatch.setattr(snapshot_runtime, "SNAPSHOT_STATUS_LAST_PATH", runtime / "status.json")
    monkeypatch.setattr(snapshot_runtime, "SNAPSHOT_REFRESH_LOCK_PATH", str(runtime / "refresh.lock"))
    monkeypatch.setattr(snapshot_runtime, "SNAPSHOT_READER_LOCK_DIR", runtime / "readers")
    monkeypatch.setenv("SCHEDULER_EXECUTION_LANE", "research_iofast")
    monkeypatch.setattr(get_path_manager(), "get_data_dir", lambda *_args: snapshot)
    _write_daily_file(host / "raw" / "stock" / "stock_daily" / "daily", "20260323_stock_daily.csv")
    _write_daily_file(host / "raw" / "index" / "daily", "20260323_index_daily.csv")
    _write_trading_calendar(host / "trading_calendar.csv", ["2026-03-20", "2026-03-23"])
    relative_behavior = Path("derived/stock_behavior/daily/20260323_stock_behavior.csv")
    behavior_path = host / relative_behavior
    behavior_path.parent.mkdir(parents=True)
    behavior_path.write_text("trade_date,symbol,amplitude_mean_20d\n20260323,000001.SZ,0.1\n", encoding="utf-8")
    initial = refresh_unified_snapshot(
        source_root=host, snapshot_root=snapshot, required_end_date="2026-03-23",
        refresh_reason="isolated_before_partial_wipe_failure",
    )
    assert initial["status"] == "ready_after_refresh"
    marker_path = snapshot / SNAPSHOT_GENERATION_MARKER_NAME
    assert marker_path.is_file()
    request_path = tmp_path / "request.json"
    request: dict[str, object] = {"start_date": "2026-03-20", "end_date": "2026-03-23"}
    request_path.write_text(json.dumps(request), encoding="utf-8")
    receipt = bind_policy_raw_snapshot_input_receipt(request_path=request_path, request_payload=request)
    saved_request = request_path.read_bytes()

    def fail_after_partial_wipe(root: Path) -> dict[str, object]:
        assert root == snapshot
        (root / relative_behavior).unlink()
        raise OSError("isolated_partial_wipe_failure")

    with monkeypatch.context() as failure_patch:
        if failure_stage == "partial_wipe":
            failure_patch.setattr(snapshot_runtime, "_wipe_dir_contents", fail_after_partial_wipe)
        else:
            # A live source carrying a stale marker cannot make a failed copy look ready.
            (host / SNAPSHOT_GENERATION_MARKER_NAME).write_bytes(marker_path.read_bytes())

            def fail_after_partial_copy(command: list[str], *, check: bool) -> None:
                assert check is True
                shutil.copy2(host / SNAPSHOT_GENERATION_MARKER_NAME, marker_path)
                raise subprocess.CalledProcessError(1, command, stderr="isolated_partial_copy_failure")

            failure_patch.setattr(snapshot_runtime.subprocess, "run", fail_after_partial_copy)
        failed = ensure_snapshot_ready(
            required_end_date="2026-03-23", refresh_reason="isolated_partial_wipe_failure",
            host_root=host, snapshot_root=snapshot, force_refresh=True,
        )
    assert failed["status"] == "failed_after_refresh"
    if failure_stage == "partial_wipe":
        assert "isolated_partial_wipe_failure" in str(failed["error"])
    assert not (snapshot / relative_behavior).exists()
    assert not marker_path.exists()
    with pytest.raises((OSError, ValueError)):
        bind_policy_raw_snapshot_input_receipt(request_path=request_path, request_payload=request)
    assert request_path.read_bytes() == saved_request
    assert request["evaluation_snapshot_input_receipt"] == receipt
    assert snapshot_runtime._active_snapshot_reader_locks() == []
    retried = ensure_snapshot_ready(
        required_end_date="2026-03-23", refresh_reason="isolated_retry_after_failed_refresh",
        host_root=host, snapshot_root=snapshot,
    )
    assert retried["status"] == "ready_after_refresh"
    assert retried["receipt_id"] != initial["receipt_id"]
    retry_marker = json.loads(marker_path.read_text(encoding="utf-8"))
    assert retry_marker["generation_id"] == retried["receipt_id"]
    assert (snapshot / relative_behavior).read_bytes() == behavior_path.read_bytes()
    with pytest.raises(ValueError, match="policy_raw_snapshot_generation_changed_recheck_required"):
        bind_policy_raw_snapshot_input_receipt(request_path=request_path, request_payload=request)
    assert request_path.read_bytes() == saved_request
    new_request_path = tmp_path / "retry_request.json"
    new_request: dict[str, object] = {"start_date": "2026-03-20", "end_date": "2026-03-23"}
    new_request_path.write_text(json.dumps(new_request), encoding="utf-8")
    new_receipt = bind_policy_raw_snapshot_input_receipt(request_path=new_request_path, request_payload=new_request)
    assert new_receipt["content_digest"] != receipt["content_digest"]
    assert json.loads(new_request_path.read_text(encoding="utf-8"))["evaluation_snapshot_input_receipt"] == new_receipt
    assert snapshot_runtime._active_snapshot_reader_locks() == []
