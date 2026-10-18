"""
文件路径：tests/unit/zservices/jobs/test_scheduler_stock_selection_style_fit_refresh.py
文件名：test_scheduler_stock_selection_style_fit_refresh.py
文件职责：
- 验证正式 stock_selection 快照写盘后会自动刷新 style_fit shadow 报告；
- 验证部分 trader 快照不会误刷新 style_fit shadow last，避免把半成品影子证据当正式结论。
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import pytest

from share.utils.structure_intent_runtime_resolver import FULLSCOPE_RELATIVE_PATH
from zservices.jobs.data_update_scheduler.scheduler_stock_selection import (
    SCORE_RETURN_BLEND_FAIL_FAST_PREFIX,
    SCORE_RETURN_BLEND_VERSION,
    _apply_score_return_blend_to_by_trader,
    _handle_stock_selection_snapshot_persist_error,
    _persist_stock_selection_snapshots,
    _refresh_stock_selection_quality,
    _SchedulerLike,
)
from zservices.jobs.data_update_scheduler.state_store import DataUpdateTask
from zservices.jobs.data_update_scheduler.task_defs import DataUpdateTaskType, TaskPriority
from zservices.preflight.structure_intent_phase1a_probe_service import OUT_MANIFEST_LAST
from zservices.preflight.style_fit_shadow_report_service import OUT_LAST_RELATIVE_PATH as STYLE_FIT_OUT_LAST_RELATIVE_PATH
from zservices.training import stock_selection_quality_service as quality_service


def _write_json(path: Path, payload: dict[Any, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _as_dict(value: object) -> dict[Any, Any]:
    return value if isinstance(value, dict) else {}


def _as_json_mapping(value: Mapping[str, object]) -> dict[str, object]:
    return dict(value)


def _require_mapping(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    result: dict[str, object] = {}
    for key, item in value.items():
        assert isinstance(key, str)
        result[key] = item
    return result


@dataclass
class _DummyConfig:
    history_dir: str = "data_cache/data_update_history"


class _DummyScheduler:
    def __init__(self) -> None:
        self.config = _DummyConfig()
        self.logger = _DummyLogger()

    def persist_stock_selection_snapshot(self, **kwargs: object) -> dict[str, str]:
        return self._persist_stock_selection_snapshot(**kwargs)

    def _persist_stock_selection_snapshot(self, **kwargs: object) -> dict[str, str]:
        runtime_dir = Path(str(kwargs["runtime_dir"]))
        as_of_date = str(kwargs["as_of_date"])
        payload = _as_dict(kwargs["payload"])
        update_latest = bool(kwargs["update_latest"])
        history_suffix = str(kwargs["history_suffix"]) if kwargs.get("history_suffix") is not None else None
        history_dir = runtime_dir / "stock_selection_history"
        history_dir.mkdir(parents=True, exist_ok=True)
        suffix = f"__{history_suffix}" if history_suffix else ""
        history_path = history_dir / f"{as_of_date}_stock_selection_by_trader{suffix}.json"
        _write_json(history_path, payload)
        paths = {"runtime_history": history_path.as_posix()}
        if update_latest:
            latest_path = runtime_dir / "stock_selection_by_trader.json"
            _write_json(latest_path, payload)
            paths["runtime_latest"] = latest_path.as_posix()
        return paths


class _DummySelector:
    def get_performance_report(self) -> dict[str, object]:
        return {
            "performance_stats": {"win_rate": 0.6},
            "selector_runtime_path_summary": {
                "last_runtime_path": "formal_lgbm_ranker_primary",
                "formal_lgbm_primary_count": 7,
            },
        }


class _DummyLogger:
    def __init__(self) -> None:
        self.infos: list[tuple[tuple[object, ...], dict[str, object]]] = []
        self.errors: list[tuple[tuple[object, ...], dict[str, object]]] = []
        self.warnings: list[tuple[tuple[object, ...], dict[str, object]]] = []

    def info(self, msg: str, *args: object, **kwargs: object) -> None:
        self.infos.append(((msg, *args), kwargs))

    def error(self, msg: str, *args: object, **kwargs: object) -> None:
        self.errors.append(((msg, *args), kwargs))

    def warning(self, msg: str, *args: object, **kwargs: object) -> None:
        self.warnings.append(((msg, *args), kwargs))


def _dummy_scheduler() -> _SchedulerLike:
    return cast(_SchedulerLike, _DummyScheduler())


def _prepare_live_quality_inputs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    runtime = tmp_path / "runtime_data"
    unified = tmp_path / "unified"
    raw = unified / "raw" / "stock" / "stock_daily" / "daily"
    adj = unified / "raw" / "stock" / "adj_factor" / "daily"
    raw.mkdir(parents=True)
    adj.mkdir(parents=True)
    symbols = [f"S{i}" for i in range(10)]
    for day_index, day in enumerate(("02", "05", "06", "07", "08", "09", "12", "13")):
        rows = ["symbol,open,high,low"]
        for index, symbol in enumerate(symbols):
            price = (100 + index) * (1 + 0.001 * index * day_index)
            rows.append(f"{symbol},{price},{price + 1},{price - 1}")
        (raw / f"202601{day}_stock_daily.csv").write_text("\n".join(rows) + "\n", encoding="utf-8")
        (adj / f"202601{day}_adj_factor.csv").write_text(
            "symbol,adj_factor\n" + "".join(f"{symbol},1\n" for symbol in symbols), encoding="utf-8",
        )
    monkeypatch.setattr(quality_service, "_resolve_unified_root", lambda explicit_root=None: explicit_root or unified)
    traders = ("stable", "trend", "opportunistic", "explorer")
    manifest = runtime / "manifest.json"
    _write_json(manifest, {"models": [
        {"trader_type": trader, "horizon_days": 5, "label_version": "label_demo"}
        for trader in traders
    ]})
    _write_json(runtime / "stock_selector_registry__global.json", {
        "current": {"version_id": "selector_demo", "metadata": {"manifest_path": str(manifest)}},
    })
    _write_json(runtime / "stock_selection_history" / "2026-01-02_stock_selection_by_trader.json", {
        "as_of_date": "2026-01-02", "stock_selector_version_id": "selector_demo",
        "stock_selection_by_trader": {trader: {
            "selected_symbols": ["S9", "S8"], "scores": [9.0, 8.0],
            "ranked_symbols": list(reversed(symbols)), "ranked_scores": list(range(9, -1, -1)),
            "ranked_score_schema_version": "v1_float_aligned",
            "diagnostics": {"label_version": "label_demo"},
        } for trader in traders},
    })
    return runtime


def _run_quality_refresh(runtime: Path, task: DataUpdateTask, *, day: str = "2026-01-13", version: str = "selector_demo") -> None:
    _refresh_stock_selection_quality(
        _dummy_scheduler(), task=task, runtime_dir=runtime, as_of_date=day,
        selector_version_id=version, trace_id="quality-test",
    )


def test_live_quality_refresh_real_producer_persistence_and_consumer_repeat(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    runtime = _prepare_live_quality_inputs(tmp_path, monkeypatch)
    task = DataUpdateTask(task_id="quality", task_type=DataUpdateTaskType.STOCK_SELECTION)
    for _ in range(2):
        _run_quality_refresh(runtime, task)
        summary = _require_mapping(task.metadata["stock_selection_quality_refresh"])
        assert summary["status"] == "ok"
        assert summary["weekly_rollup_status"] == "ok"
        latest = json.loads((runtime / "stock_selection_quality_last.json").read_text(encoding="utf-8"))
        assert latest["as_of_date"] == "2026-01-13"
        assert latest["source"] == "stock_selection_history_live_scores"
        assert set(latest["by_trader"]) == {"stable", "trend", "opportunistic", "explorer"}
        assert latest["metadata"]["short_mature_readout"]["requested_signal_days"] == 12
        consumer = quality_service.load_latest_trader_quality_manifest_summary(
            runtime_dir=runtime, trader_type="stable", as_of_date="2026-01-13",
        )
        assert consumer["status"] == "ready"
    assert len(list((runtime / "stock_selection_quality_history").glob("*.json"))) == 1


@pytest.mark.parametrize("failure", ["missing_registry", "bad_registry", "missing_manifest", "missing_trader", "old_version", "missing_task_version", "market_date"])
def test_live_quality_refresh_failure_preserves_previous_quality(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str) -> None:
    runtime = _prepare_live_quality_inputs(tmp_path, monkeypatch)
    registry_path = runtime / "stock_selector_registry__global.json"
    if failure == "missing_registry":
        registry_path.rename(runtime / "registry.backup")
    elif failure == "bad_registry":
        registry_path.write_text("{", encoding="utf-8")
    elif failure == "missing_manifest":
        _write_json(registry_path, {"current": {"version_id": "selector_demo"}})
    elif failure == "missing_trader":
        _write_json(runtime / "manifest.json", {"models": [{"trader_type": "stable", "horizon_days": 5, "label_version": "label_demo"}]})
    _write_json(runtime / "stock_selection_quality_last.json", {"as_of_date": "2026-01-12", "previous": True})
    previous = (runtime / "stock_selection_quality_last.json").read_bytes()
    task = DataUpdateTask(task_id="quality", task_type=DataUpdateTaskType.STOCK_SELECTION)
    version = "old" if failure == "old_version" else "" if failure == "missing_task_version" else "selector_demo"
    _run_quality_refresh(runtime, task, day="2026-01-14" if failure == "market_date" else "2026-01-13", version=version)
    assert _require_mapping(task.metadata["stock_selection_quality_refresh"])["status"] == "failed"
    assert (runtime / "stock_selection_quality_last.json").read_bytes() == previous
    assert not (runtime / "stock_selection_quality_history").exists()


def test_live_quality_refresh_retries_after_failure_and_preserves_newer_latest(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    runtime = _prepare_live_quality_inputs(tmp_path, monkeypatch)
    task = DataUpdateTask(task_id="quality", task_type=DataUpdateTaskType.STOCK_SELECTION)
    _run_quality_refresh(runtime, task, version="old")
    assert _require_mapping(task.metadata["stock_selection_quality_refresh"])["status"] == "failed"
    _run_quality_refresh(runtime, task)
    assert _require_mapping(task.metadata["stock_selection_quality_refresh"])["status"] == "ok"
    before = {p: p.read_bytes() for p in runtime.rglob("*.json")}
    _run_quality_refresh(runtime, task, day="2026-01-12")
    assert _require_mapping(task.metadata["stock_selection_quality_refresh"])["status"] == "skipped_newer_quality_latest"
    assert all(p.read_bytes() == contents for p, contents in before.items())


def test_live_quality_refresh_insufficient_trader_writes_history_only(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    runtime = _prepare_live_quality_inputs(tmp_path, monkeypatch)
    manifest_path = runtime / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["models"][-1]["horizon_days"] = 60
    _write_json(manifest_path, manifest)
    task = DataUpdateTask(task_id="quality", task_type=DataUpdateTaskType.STOCK_SELECTION)
    _run_quality_refresh(runtime, task)
    summary = _require_mapping(task.metadata["stock_selection_quality_refresh"])
    assert summary["status"] == "history_only"
    assert summary["derived_readout_eligible"] is False
    assert not (runtime / "stock_selection_quality_last.json").exists()
    assert not (runtime / "stock_selection_quality_weekly_rollup_last.json").exists()
    history = list((runtime / "stock_selection_quality_history").glob("*.json"))
    assert len(history) == 1
    assert "explorer" not in json.loads(history[0].read_text(encoding="utf-8"))["by_trader"]


@pytest.mark.parametrize("scenario", ["normal", "quality_failure", "partial"])
def test_canonical_selection_persistence_calls_live_quality_without_blocking(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, scenario: str,
) -> None:
    runtime = _prepare_live_quality_inputs(tmp_path, monkeypatch)
    _stub_score_return_blend_applied(monkeypatch)
    monkeypatch.setattr(
        "zservices.preflight.structure_intent_phase1a_probe_service.generate_structure_intent_phase1a_probe_report",
        lambda **kwargs: {"status": "unavailable"},
    )
    monkeypatch.setattr(
        "zservices.preflight.style_fit_shadow_report_service.generate_style_fit_shadow_report",
        lambda **kwargs: {"status": "unavailable"},
    )
    if scenario == "quality_failure":
        (runtime / "stock_selector_registry__global.json").write_text("{", encoding="utf-8")
    task = DataUpdateTask(task_id="selection", task_type=DataUpdateTaskType.STOCK_SELECTION)
    by_trader = _build_full_by_trader()
    for row in by_trader.values():
        diagnostics = _require_mapping(row["diagnostics"])
        diagnostics["label_version"] = "label_demo"
        row["diagnostics"] = diagnostics
    if scenario == "partial":
        by_trader = {"stable": by_trader["stable"]}
    _persist_stock_selection_snapshots(
        _dummy_scheduler(), task=task, trace_id="selection-quality-integration",
        as_of_date="2026-01-13", universe_source="stock_pool",
        candidate_generation_version_id="cg_demo", selector_version_id="selector_demo",
        selector=_DummySelector(), by_trader=by_trader, shadow_by_trader={},
        challenger_candidate_generation_version_id=None, requested_trader_types=list(by_trader),
    )
    if scenario == "partial":
        assert "stock_selection_quality_refresh" not in task.metadata
        assert not (runtime / "stock_selection_quality_history").exists()
        return
    persisted_selection = json.loads((runtime / "stock_selection_by_trader.json").read_text(encoding="utf-8"))
    assert persisted_selection["stock_selector_version_id"] == "selector_demo"
    assert persisted_selection["as_of_date"] == "2026-01-13"
    summary = _require_mapping(task.metadata["stock_selection_quality_refresh"])
    assert summary["status"] == ("ok" if scenario == "normal" else "failed"), summary
    assert (runtime / "stock_selection_quality_last.json").exists() == (scenario == "normal")


def test_live_quality_refresh_empty_market_data_preserves_previous_state(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    runtime = _prepare_live_quality_inputs(tmp_path, monkeypatch)
    monkeypatch.setattr(quality_service, "_collect_trading_days_from_unified", lambda **kwargs: [])
    before = {p: p.read_bytes() for p in runtime.rglob("*.json")}
    task = DataUpdateTask(task_id="quality", task_type=DataUpdateTaskType.STOCK_SELECTION)
    _run_quality_refresh(runtime, task)
    summary = _require_mapping(task.metadata["stock_selection_quality_refresh"])
    assert summary["status"] == "failed"
    assert "no_stock_daily_snapshots" in str(summary["error"])
    assert all(p.read_bytes() == contents for p, contents in before.items())
    assert not (runtime / "stock_selection_quality_history").exists()


def test_live_quality_refresh_rejects_registry_change_before_persistence(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    runtime = _prepare_live_quality_inputs(tmp_path, monkeypatch)
    original = quality_service.build_current_live_stock_selection_quality_snapshot

    def build_then_change_registry(**kwargs: object):
        snapshot = original(**kwargs)
        _write_json(runtime / "stock_selector_registry__global.json", {"current": {"version_id": "new_selector"}})
        return snapshot

    monkeypatch.setattr(quality_service, "build_current_live_stock_selection_quality_snapshot", build_then_change_registry)
    task = DataUpdateTask(task_id="quality", task_type=DataUpdateTaskType.STOCK_SELECTION)
    _run_quality_refresh(runtime, task)
    summary = _require_mapping(task.metadata["stock_selection_quality_refresh"])
    assert summary["status"] == "failed"
    assert summary["error"] == "live_quality_selector_changed_during_build"
    assert not (runtime / "stock_selection_quality_history").exists()


@pytest.mark.parametrize("old_contents", ["{", "{}", '{"as_of_date":"invalid"}'])
def test_live_quality_refresh_rebuilds_invalid_previous_readout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, old_contents: str) -> None:
    runtime = _prepare_live_quality_inputs(tmp_path, monkeypatch)
    (runtime / "stock_selection_quality_last.json").write_text(old_contents, encoding="utf-8")
    task = DataUpdateTask(task_id="quality", task_type=DataUpdateTaskType.STOCK_SELECTION)
    _run_quality_refresh(runtime, task)
    assert _require_mapping(task.metadata["stock_selection_quality_refresh"])["status"] == "ok"
    latest = json.loads((runtime / "stock_selection_quality_last.json").read_text(encoding="utf-8"))
    assert latest["as_of_date"] == "2026-01-13"


@pytest.mark.parametrize("failure_stage", ["latest", "history", "weekly"])
def test_live_quality_refresh_reports_write_failure_and_recovers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure_stage: str) -> None:
    runtime = _prepare_live_quality_inputs(tmp_path, monkeypatch)
    task = DataUpdateTask(task_id="quality", task_type=DataUpdateTaskType.STOCK_SELECTION)
    original_write = quality_service._write_json_atomic

    def fail_target_write(path: Path, payload: Mapping[str, object]) -> None:
        if (failure_stage == "latest" and path.name == "stock_selection_quality_last.json") or (
            failure_stage == "history" and path.parent.name == "stock_selection_quality_history"
        ):
            raise OSError("isolated_quality_write_failure")
        original_write(path, payload)

    def fail_weekly(**kwargs: object) -> dict[str, object]:
        raise OSError("isolated_weekly_write_failure")

    with monkeypatch.context() as patch:
        if failure_stage == "weekly":
            patch.setattr(
                "zservices.training.stock_selection_quality_weekly_rollup_service.generate_stock_selection_quality_weekly_rollup", fail_weekly,
            )
        else:
            patch.setattr(quality_service, "_write_json_atomic", fail_target_write)
        _run_quality_refresh(runtime, task)
    assert _require_mapping(task.metadata["stock_selection_quality_refresh"])["status"] == "failed"
    # Existing persistence is atomic per file, not a transaction across latest,
    # history and derivatives: later failures can leave a valid new latest.
    assert (runtime / "stock_selection_quality_last.json").exists() == (failure_stage != "latest")
    _run_quality_refresh(runtime, task)
    assert _require_mapping(task.metadata["stock_selection_quality_refresh"])["status"] == "ok"
    assert len(list((runtime / "stock_selection_quality_history").glob("*.json"))) == 1


def _build_full_by_trader() -> dict[str, dict[str, object]]:
    return {
        "stable": {
            "selected_symbols": ["600001.SH"],
            "scores": [{"symbol": "600001.SH", "score": 0.81, "rank": 1}],
            "diagnostics": {"top_candidate_diagnostics": [{"symbol": "600001.SH", "score_style_fit": 0.81, "score_composite": 0.91}]},
        },
        "trend": {
            "selected_symbols": ["300001.SZ"],
            "scores": [0.72],
            "diagnostics": {"top_candidate_diagnostics": [{"symbol": "300001.SZ", "score_style_fit": 0.72, "score_composite": 0.95}]},
        },
        "opportunistic": {
            "selected_symbols": ["300002.SZ"],
            "scores": [0.31],
            "diagnostics": {
                "top_candidate_diagnostics": [{"symbol": "300002.SZ", "score_style_fit": 0.31, "score_composite": 0.99}],
                "price_adjustment_semantics": "raw_ohlcv_v1",
            },
        },
        "explorer": {
            "selected_symbols": ["300003.SZ"],
            "scores": [0.44],
            "diagnostics": {
                "top_candidate_diagnostics": [{"symbol": "300003.SZ", "score_style_fit": 0.44, "score_composite": 0.76}],
                "price_adjustment_semantics": "raw_ohlcv_v1",
            },
        },
    }


def _write_stock_daily_symbol(root: Path, symbol: str, closes: list[float]) -> None:
    path = root / f"{symbol}_stock_daily.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = ["trade_date,close"]
    for idx, close in enumerate(closes, start=1):
        rows.append(f"2026010{idx},{float(close)}")
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")


def _stub_score_return_blend_applied(monkeypatch: pytest.MonkeyPatch) -> None:
    def _apply_stub(
        by_trader: dict[str, object], *args: object, **kwargs: object
    ) -> dict[str, object]:
        for trader_type, raw_payload in by_trader.items():
            payload = _require_mapping(raw_payload)
            payload["score_schema_version"] = SCORE_RETURN_BLEND_VERSION
            diagnostics = dict(_require_mapping(payload.get("diagnostics")))
            diagnostics["score_return_blend"] = {"status": "applied", "version": SCORE_RETURN_BLEND_VERSION}
            payload["diagnostics"] = diagnostics
            by_trader[trader_type] = payload
        return {"status": "applied", "version": SCORE_RETURN_BLEND_VERSION}

    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_stock_selection._apply_score_return_blend_to_by_trader",
        _apply_stub,
    )


def test_score_return_blend_applies_to_complete_snapshot_with_history(tmp_path: Path) -> None:
    runtime_dir = tmp_path / "runtime_data"
    stock_root = tmp_path / "stock_daily_symbol"
    by_trader = {
        trader: {
            "selected_symbols": ["AAA.SZ", "BBB.SZ"],
            "scores": [0.9, 0.1],
            "diagnostics": {"mode": "lgbm_ranker"},
        }
        for trader in ["stable", "trend", "opportunistic", "explorer"]
    }
    history_payload = {
        "stock_selection_by_trader": {
            trader: {"selected_symbols": ["AAA.SZ", "BBB.SZ"], "scores": [0.9, 0.1]}
            for trader in ["stable", "trend", "opportunistic", "explorer"]
        }
    }
    _write_json(
        runtime_dir / "stock_selection_history" / "2026-01-01_stock_selection_by_trader.json",
        history_payload,
    )
    _write_stock_daily_symbol(stock_root, "AAA.SZ", [10, 11, 12, 13, 14, 15, 16, 17])
    _write_stock_daily_symbol(stock_root, "BBB.SZ", [10, 9, 8, 7, 6, 5, 4, 3])

    summary = _apply_score_return_blend_to_by_trader(
        _as_json_mapping(by_trader),
        runtime_dir=runtime_dir,
        as_of_date="2026-01-09",
        requested_trader_types=["stable", "trend", "opportunistic", "explorer"],
        stock_daily_symbol_root=stock_root,
        min_samples=1,
    )

    assert summary["status"] == "applied"
    stable_payload = by_trader["stable"]
    assert stable_payload["score_schema_version"] == SCORE_RETURN_BLEND_VERSION
    assert stable_payload["scores"] != [0.9, 0.1]
    blend = _as_dict(_as_dict(stable_payload["diagnostics"]).get("score_return_blend"))
    assert blend["status"] == "applied"
    assert blend["version"] == SCORE_RETURN_BLEND_VERSION
    assert blend["formal_scores_replaced"] is True


def test_score_return_blend_skips_partial_snapshot_without_mutating_scores(tmp_path: Path) -> None:
    by_trader = {
        "stable": {
            "selected_symbols": ["AAA.SZ", "BBB.SZ"],
            "scores": [0.9, 0.1],
            "diagnostics": {"mode": "lgbm_ranker"},
        }
    }

    summary = _apply_score_return_blend_to_by_trader(
        _as_json_mapping(by_trader),
        runtime_dir=tmp_path / "runtime_data",
        as_of_date="2026-01-03",
        requested_trader_types=["stable"],
        min_samples=1,
    )

    assert summary["status"] == "skipped_partial_snapshot"
    assert by_trader["stable"]["scores"] == [0.9, 0.1]
    assert by_trader["stable"].get("score_schema_version") is None
    assert "score_return_blend" not in _as_dict(by_trader["stable"]["diagnostics"])


def test_score_return_blend_fails_complete_snapshot_when_calibration_is_insufficient(tmp_path: Path) -> None:
    runtime_dir = tmp_path / "runtime_data"
    stock_root = tmp_path / "stock_daily_symbol"
    by_trader = {
        trader: {
            "selected_symbols": ["AAA.SZ", "BBB.SZ"],
            "scores": [0.9, 0.1],
            "diagnostics": {"mode": "lgbm_ranker"},
        }
        for trader in ["stable", "trend", "opportunistic", "explorer"]
    }
    history_payload = {
        "stock_selection_by_trader": {
            trader: {"selected_symbols": ["AAA.SZ", "BBB.SZ"], "scores": [0.9, 0.1]}
            for trader in ["stable", "trend", "opportunistic", "explorer"]
        }
    }
    _write_json(
        runtime_dir / "stock_selection_history" / "2026-01-01_stock_selection_by_trader.json",
        history_payload,
    )
    _write_stock_daily_symbol(stock_root, "AAA.SZ", [10, 11, 12, 13, 14, 15, 16, 17])
    _write_stock_daily_symbol(stock_root, "BBB.SZ", [10, 9, 8, 7, 6, 5, 4, 3])

    try:
        _apply_score_return_blend_to_by_trader(
            _as_json_mapping(by_trader),
            runtime_dir=runtime_dir,
            as_of_date="2026-01-03",
            requested_trader_types=["stable", "trend", "opportunistic", "explorer"],
            stock_daily_symbol_root=stock_root,
            min_samples=3,
        )
    except RuntimeError as exc:
        assert "score_return_blend_unavailable_for_complete_snapshot" in str(exc)
        assert "skipped_insufficient_calibration_samples" in str(exc)
    else:
        raise AssertionError("complete formal snapshots must fail when score-return blend is unavailable")

    for payload in by_trader.values():
        assert payload["scores"] == [0.9, 0.1]
        assert payload.get("score_schema_version") is None
        assert "score_return_blend" not in _as_dict(payload["diagnostics"])


def test_score_return_blend_fail_fast_persist_error_is_not_swallowed() -> None:
    task = DataUpdateTask(
        task_id="task-stock-selection-fail-fast",
        task_type=DataUpdateTaskType.STOCK_SELECTION,
        priority=TaskPriority.NORMAL,
        metadata={},
    )
    logger = _DummyLogger()
    exc = RuntimeError(f"{SCORE_RETURN_BLEND_FAIL_FAST_PREFIX}: applied=3/4")

    try:
        _handle_stock_selection_snapshot_persist_error(
            task=task,
            trace_id="trace-fail-fast",
            logger=logger,
            exc=exc,
        )
    except RuntimeError as raised:
        assert raised is exc
    else:
        raise AssertionError("score-return blend fail-fast errors must not be swallowed")

    blend = _require_mapping(task.metadata["stock_selection_score_return_blend"])
    assert blend["status"] == "failed"
    assert blend["fail_fast"] is True
    assert blend["formal_snapshot_write_blocked"] is True
    assert task.error_message and SCORE_RETURN_BLEND_FAIL_FAST_PREFIX in task.error_message
    assert logger.errors
    assert not logger.warnings


def test_persist_stock_selection_snapshots_refreshes_style_fit_shadow_for_canonical_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    _stub_score_return_blend_applied(monkeypatch)
    runtime_dir = tmp_path / "runtime_data"
    score_by_symbol = {
        "600001.SH": 0.81,
        "300001.SZ": 0.72,
        "300002.SZ": 0.31,
        "300003.SZ": 0.44,
    }
    monkeypatch.setattr(
        "zservices.preflight.style_fit_shadow_report_service._load_supervised_shadow_models",
        lambda *, input_root, registry_meta: {
            "status": "ok",
            "manifest_path": "runtime_data/style_fit_shadow_supervised/selector_v20260417.json",
            "models": {"stable": object(), "trend": object(), "opportunistic": object(), "explorer": object()},
            "errors": {},
        },
    )
    monkeypatch.setattr(
        "zservices.preflight.style_fit_shadow_report_service._predict_supervised_style_fit_score",
        lambda **kwargs: {
            "score": score_by_symbol[str(kwargs["symbol"])],
            "raw_score": score_by_symbol[str(kwargs["symbol"])],
            "raw_percentile": score_by_symbol[str(kwargs["symbol"])],
            "score_calibration_mode": "empirical_quantile_v1",
            "score_source": "supervised_shadow_model",
            "model_path": f"models/style_fit_shadow_supervised/{kwargs['trader_type']}.pkl",
            "label_version": "style_fit_shadow_label_trader_aligned_v1",
        },
    )
    monkeypatch.setattr(
        "zservices.preflight.structure_intent_phase1a_probe_service.generate_structure_intent_phase1a_probe_report",
        lambda **kwargs: {
            "status": "ready",
            "mode": "phase1b_scores",
            "research_only": True,
            "formal_use_allowed": False,
            "producer_task_type": kwargs.get("producer_task_type"),
            "producer_trace_id": kwargs.get("producer_trace_id"),
            "inputs": {"symbol_scope": kwargs.get("symbol_scope")},
            "results": {
                "window_count_ready": 6,
                "score_acceptance_read": {"status": "passed", "phase1c_allowed": True},
            },
            "artifacts": {
                "report_last": (Path("runtime_data") / FULLSCOPE_RELATIVE_PATH).as_posix(),
                "manifest_last": OUT_MANIFEST_LAST.as_posix(),
            },
        },
    )
    _write_json(
        runtime_dir / "stock_selector_registry__global.json",
        {
            "current": {
                "version_id": "selector_v20260417",
                "updated_at": "2026-04-17T08:00:00+08:00",
                "metadata": {
                    "manifest_path": "runtime_data/stock_selection_lgbm_ranker/demo_manifest.json",
                    "feature_scope_by_trader": {
                        "stable": "shared_scope_all_traders",
                        "trend": "trend_scope_v2",
                        "opportunistic": "shared_scope_all_traders",
                        "explorer": "shared_scope_all_traders",
                    },
                    "style_fit_source_mode": "supervised",
                    "style_fit_shadow_version_id": "supervised_shadow::selector_v20260417",
                    "style_fit_shadow_label_version": "style_fit_shadow_label_trader_aligned_v1",
                    "style_fit_shadow_artifact_path": (Path("runtime_data") / STYLE_FIT_OUT_LAST_RELATIVE_PATH).as_posix(),
                    "style_fit_shadow_trained_at": "2026-04-17T07:59:00+08:00",
                    "style_fit_shadow_status": "supervised_shadow_trained",
                    "style_fit_shadow_refreshed_at": "2026-04-17T07:59:00+08:00",
                },
            }
        },
    )
    _write_json(
        runtime_dir / "stock_selection_quality_last.json",
        {"as_of_date": "2026-04-17", "generated_at": "2026-04-17T08:01:00+08:00", "status": "ok"},
    )

    task = DataUpdateTask(
        task_id="task-stock-selection",
        task_type=DataUpdateTaskType.STOCK_SELECTION,
        priority=TaskPriority.NORMAL,
        metadata={
            "stock_selector_config": {
                "feature_set_version": "mixed_by_trader",
                "feature_set_version_by_trader": {
                    "stable": "features_adjusted",
                    "trend": "features_raw",
                    "opportunistic": "features_raw",
                    "explorer": "features_raw",
                },
                "price_adjustment_semantics_by_trader": {
                    "stable": "raw_ohlc_times_same_day_adj_factor_v1",
                    "trend": "raw_ohlcv_v1",
                },
                "price_input_identity_by_trader": {
                    "stable": {"metadata_sha256": "stable-adjusted"},
                    "trend": {"metadata_sha256": "trend-raw"},
                },
            }
        },
    )

    _persist_stock_selection_snapshots(
        _dummy_scheduler(),
        task=task,
        trace_id="trace-stock-selection-1",
        as_of_date="2026-04-17",
        universe_source="stock_pool",
        candidate_generation_version_id="cg_v1",
        selector_version_id="selector_v20260417",
        selector=_DummySelector(),
        by_trader=_build_full_by_trader(),
        shadow_by_trader={},
        challenger_candidate_generation_version_id=None,
        requested_trader_types=["stable", "trend", "opportunistic", "explorer"],
    )

    refresh = _require_mapping(task.metadata.get("style_fit_shadow_refresh"))
    structure_refresh = _require_mapping(task.metadata.get("structure_intent_refresh"))
    assert refresh.get("status") == "ok"
    assert refresh.get("producer_task_type") == "stock_selection"
    assert refresh.get("producer_trace_id") == "trace-stock-selection-1"
    assert refresh.get("fit_trader_count") == 2
    assert refresh.get("mismatch_trader_count") == 2
    assert structure_refresh.get("status") == "ready"
    assert structure_refresh.get("producer_task_type") == "stock_selection"
    assert structure_refresh.get("producer_trace_id") == "trace-stock-selection-1"
    assert structure_refresh.get("phase1c_allowed") is True
    assert structure_refresh.get("symbol_scope") == "stock_daily_symbols"
    assert structure_refresh.get("legacy_snapshot_candidates_refresh_retired") is True
    assert (runtime_dir / STYLE_FIT_OUT_LAST_RELATIVE_PATH).exists()
    snapshot = json.loads(
        (runtime_dir / "stock_selection_history" / "2026-04-17_stock_selection_by_trader.json").read_text(
            encoding="utf-8"
        )
    )
    assert snapshot.get("snapshot_schema_version") == "v2"
    assert snapshot.get("score_policy_version") == SCORE_RETURN_BLEND_VERSION
    stable_payload = (snapshot.get("stock_selection_by_trader") or {}).get("stable") or {}
    trend_payload = (snapshot.get("stock_selection_by_trader") or {}).get("trend") or {}
    assert snapshot.get("feature_set_version") == "mixed_by_trader"
    assert snapshot.get("feature_set_version_by_trader", {}).get("stable") == "features_adjusted"
    assert snapshot.get("price_adjustment_semantics_by_trader", {}).get("opportunistic") == "raw_ohlcv_v1"
    assert snapshot.get("price_adjustment_semantics_by_trader", {}).get("explorer") == "raw_ohlcv_v1"
    assert stable_payload.get("feature_set_version") == "features_adjusted"
    assert trend_payload.get("feature_set_version") == "features_raw"
    assert stable_payload.get("price_adjustment_semantics") == (
        "raw_ohlc_times_same_day_adj_factor_v1"
    )
    assert trend_payload.get("price_adjustment_semantics") == "raw_ohlcv_v1"
    assert stable_payload.get("price_input_identity") == {
        "metadata_sha256": "stable-adjusted"
    }
    assert stable_payload.get("scores") == [0.81]
    assert stable_payload.get("score_schema_version") == SCORE_RETURN_BLEND_VERSION
    assert (stable_payload.get("diagnostics") or {}).get("score_return_blend", {}).get("status") == "applied"
    status_snapshot = json.loads(
        (runtime_dir / "stock_selector_status.json").read_text(encoding="utf-8")
    )
    runtime_summary = status_snapshot.get("selector_runtime_path_summary") or {}
    assert runtime_summary.get("last_runtime_path") == "formal_lgbm_ranker_primary"
    assert runtime_summary.get("formal_lgbm_primary_count") == 7
    assert "legacy_fallback_count" not in runtime_summary
    assert "legacy_fallback_reason_counts" not in runtime_summary


def test_persist_stock_selection_snapshots_skips_style_fit_shadow_refresh_for_partial_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)

    task = DataUpdateTask(
        task_id="task-stock-selection-partial",
        task_type=DataUpdateTaskType.STOCK_SELECTION,
        priority=TaskPriority.NORMAL,
        metadata={},
    )

    _persist_stock_selection_snapshots(
        _dummy_scheduler(),
        task=task,
        trace_id="trace-stock-selection-partial",
        as_of_date="2026-04-17",
        universe_source="stock_pool",
        candidate_generation_version_id="cg_v1",
        selector_version_id="selector_v20260417",
        selector=_DummySelector(),
        by_trader={"stable": _build_full_by_trader()["stable"]},
        shadow_by_trader={},
        challenger_candidate_generation_version_id=None,
        requested_trader_types=["stable"],
    )

    refresh = _require_mapping(task.metadata.get("style_fit_shadow_refresh"))
    structure_refresh = _require_mapping(task.metadata.get("structure_intent_refresh"))
    assert refresh.get("status") == "skipped_partial_stock_selection_snapshot"
    assert refresh.get("latest_update_allowed") is False
    assert structure_refresh.get("status") == "skipped_partial_stock_selection_snapshot"
    assert structure_refresh.get("latest_update_allowed") is False
    assert not (tmp_path / "runtime_data" / STYLE_FIT_OUT_LAST_RELATIVE_PATH).exists()


def test_persist_stock_selection_snapshots_refreshes_supervised_style_fit_shadow_metadata(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    _stub_score_return_blend_applied(monkeypatch)
    runtime_dir = tmp_path / "runtime_data"
    monkeypatch.setattr(
        "zservices.preflight.style_fit_shadow_report_service._load_supervised_shadow_models",
        lambda *, input_root, registry_meta: {
            "status": "ok",
            "manifest_path": "runtime_data/style_fit_shadow_supervised/selector_v20260417_supervised.json",
            "models": {"stable": object(), "trend": object(), "opportunistic": object(), "explorer": object()},
            "errors": {},
        },
    )
    monkeypatch.setattr(
        "zservices.preflight.style_fit_shadow_report_service._predict_supervised_style_fit_score",
        lambda **kwargs: {
            "score": 0.6,
            "raw_score": 0.6,
            "raw_percentile": 0.6,
            "score_calibration_mode": "empirical_quantile_v1",
            "score_source": "supervised_shadow_model",
            "model_path": f"models/style_fit_shadow_supervised/{kwargs['trader_type']}.pkl",
            "label_version": "style_fit_shadow_label_trader_aligned_v1",
        },
    )
    _write_json(
        runtime_dir / "stock_selector_registry__global.json",
        {
            "current": {
                "version_id": "selector_v20260417_supervised",
                "updated_at": "2026-04-17T23:47:13+08:00",
                "metadata": {
                    "manifest_path": "runtime_data/stock_selection_lgbm_ranker/2026-04-17_lgbm_ranker_manifest__job_supervised.json",
                    "feature_scope_by_trader": {
                        "stable": "shared_scope_all_traders",
                        "trend": "shared_scope_all_traders",
                        "opportunistic": "shared_scope_all_traders",
                        "explorer": "shared_scope_all_traders",
                    },
                    "style_fit_source_mode": "supervised",
                    "style_fit_shadow_version_id": "supervised_shadow::selector_v20260417_supervised",
                    "style_fit_shadow_label_version": "style_fit_shadow_label_trader_aligned_v1",
                    "style_fit_shadow_artifact_path": "runtime_data/style_fit_shadow_supervised/2026-04-17_style_fit_shadow_manifest__shadow_only_smoke_30d.json",
                    "style_fit_shadow_trained_at": "2026-04-17T23:47:13+08:00",
                    "style_fit_shadow_status": "supervised_shadow_trained",
                    "style_fit_shadow_refreshed_at": "2026-04-17T23:47:13+08:00",
                },
            }
        },
    )
    _write_json(
        runtime_dir / "stock_selection_quality_last.json",
        {"as_of_date": "2026-04-17", "generated_at": "2026-04-17T23:48:00+08:00", "status": "ok"},
    )

    task = DataUpdateTask(
        task_id="task-stock-selection-supervised",
        task_type=DataUpdateTaskType.STOCK_SELECTION,
        priority=TaskPriority.NORMAL,
        metadata={},
    )

    _persist_stock_selection_snapshots(
        _dummy_scheduler(),
        task=task,
        trace_id="trace-stock-selection-supervised-1",
        as_of_date="2026-04-17",
        universe_source="stock_pool",
        candidate_generation_version_id="cg_v1",
        selector_version_id="selector_v20260417_supervised",
        selector=_DummySelector(),
        by_trader=_build_full_by_trader(),
        shadow_by_trader={},
        challenger_candidate_generation_version_id=None,
        requested_trader_types=["stable", "trend", "opportunistic", "explorer"],
    )

    refresh = _require_mapping(task.metadata.get("style_fit_shadow_refresh"))
    assert refresh.get("status") == "ok"
    assert refresh.get("style_fit_source_mode") == "supervised"
    assert refresh.get("style_fit_shadow_version_id") == "supervised_shadow::selector_v20260417_supervised"
    assert refresh.get("style_fit_shadow_status") == "supervised_shadow_trained"
    assert refresh.get("producer_task_type") == "stock_selection"
    assert refresh.get("producer_trace_id") == "trace-stock-selection-supervised-1"
    assert (runtime_dir / STYLE_FIT_OUT_LAST_RELATIVE_PATH).exists()


def test_persist_stock_selection_snapshots_backfills_missing_selection_kind_for_explorer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    _stub_score_return_blend_applied(monkeypatch)

    task = DataUpdateTask(
        task_id="task-stock-selection-explorer-diag",
        task_type=DataUpdateTaskType.STOCK_SELECTION,
        priority=TaskPriority.NORMAL,
        metadata={},
    )

    _persist_stock_selection_snapshots(
        _dummy_scheduler(),
        task=task,
        trace_id="trace-stock-selection-explorer-diag",
        as_of_date="2026-04-18",
        universe_source="stock_pool",
        candidate_generation_version_id="cg_v1",
        selector_version_id="selector_v20260418",
        selector=_DummySelector(),
        by_trader={
            "stable": _build_full_by_trader()["stable"],
            "trend": _build_full_by_trader()["trend"],
            "opportunistic": _build_full_by_trader()["opportunistic"],
            "explorer": {
                "selected_symbols": ["300003.SZ"],
                "scores": [0.44],
                "selection_mode": "unknown",
                "diagnostics": {},
            },
        },
        shadow_by_trader={},
        challenger_candidate_generation_version_id=None,
        requested_trader_types=["stable", "trend", "opportunistic", "explorer"],
    )

    snapshot = json.loads(
        (
            tmp_path
            / "runtime_data"
            / "stock_selection_history"
            / "2026-04-18_stock_selection_by_trader.json"
        ).read_text(encoding="utf-8")
    )
    explorer_payload = (snapshot.get("stock_selection_by_trader") or {}).get("explorer") or {}
    explorer_diag = explorer_payload.get("diagnostics") or {}
    assert explorer_diag.get("mode") == "explorer"
    assert explorer_diag.get("selection_kind") == "unknown"


def test_persist_stock_selection_snapshots_backfills_missing_selection_kind_for_traditional_trader(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    _stub_score_return_blend_applied(monkeypatch)

    task = DataUpdateTask(
        task_id="task-stock-selection-stable-diag",
        task_type=DataUpdateTaskType.STOCK_SELECTION,
        priority=TaskPriority.NORMAL,
        metadata={},
    )

    _persist_stock_selection_snapshots(
        _dummy_scheduler(),
        task=task,
        trace_id="trace-stock-selection-stable-diag",
        as_of_date="2026-04-19",
        universe_source="stock_pool",
        candidate_generation_version_id="cg_v1",
        selector_version_id="selector_v20260419",
        selector=_DummySelector(),
        by_trader={
            "stable": {
                "selected_symbols": ["600001.SH"],
                "scores": [0.81],
                "selection_mode": "stable",
            },
            "trend": _build_full_by_trader()["trend"],
            "opportunistic": _build_full_by_trader()["opportunistic"],
            "explorer": _build_full_by_trader()["explorer"],
        },
        shadow_by_trader={},
        challenger_candidate_generation_version_id=None,
        requested_trader_types=["stable", "trend", "opportunistic", "explorer"],
    )

    snapshot = json.loads(
        (
            tmp_path
            / "runtime_data"
            / "stock_selection_history"
            / "2026-04-19_stock_selection_by_trader.json"
        ).read_text(encoding="utf-8")
    )
    stable_payload = (snapshot.get("stock_selection_by_trader") or {}).get("stable") or {}
    stable_diag = stable_payload.get("diagnostics") or {}
    assert stable_diag.get("mode") == "traditional"
    assert stable_diag.get("selection_kind") == "stable"
