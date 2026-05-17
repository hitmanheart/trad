"""
文件路径：tests/unit/zservices/jobs/test_scheduler_stock_selection_style_fit_refresh.py
文件名：test_scheduler_stock_selection_style_fit_refresh.py
文件职责：
- 验证正式 stock_selection 快照写盘后会自动刷新 style_fit shadow 报告；
- 验证部分 trader 快照不会误刷新 style_fit shadow last，避免把半成品影子证据当正式结论。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from zservices.jobs.data_update_scheduler.scheduler_stock_selection import _persist_stock_selection_snapshots
from zservices.jobs.data_update_scheduler.state_store import DataUpdateTask
from zservices.jobs.data_update_scheduler.task_defs import DataUpdateTaskType, TaskPriority


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


@dataclass
class _DummyConfig:
    history_dir: str = "data_cache/data_update_history"


class _DummyScheduler:
    def __init__(self) -> None:
        self.config = _DummyConfig()

    def _persist_stock_selection_snapshot(
        self,
        *,
        runtime_dir: Path,
        as_of_date: str,
        payload: dict,
        update_latest: bool,
        history_suffix: str | None,
    ) -> dict[str, str]:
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
    def get_performance_report(self) -> dict:
        return {"performance_stats": {"win_rate": 0.6}}


def _build_full_by_trader() -> dict[str, dict]:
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
            "diagnostics": {"top_candidate_diagnostics": [{"symbol": "300002.SZ", "score_style_fit": 0.31, "score_composite": 0.99}]},
        },
        "explorer": {
            "selected_symbols": ["300003.SZ"],
            "scores": [0.44],
            "diagnostics": {"top_candidate_diagnostics": [{"symbol": "300003.SZ", "score_style_fit": 0.44, "score_composite": 0.76}]},
        },
    }


def test_persist_stock_selection_snapshots_refreshes_style_fit_shadow_for_canonical_snapshot(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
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
                "report_last": (
                    "runtime_data/tmp/structure_intent_fullscope/structure_intent_report_last.json"
                    if kwargs.get("symbol_scope") == "stock_daily_symbols"
                    else "runtime_data/tmp/structure_intent_report_last.json"
                ),
                "manifest_last": (
                    "runtime_data/tmp/structure_intent_fullscope/structure_intent_manifest_last.json"
                    if kwargs.get("symbol_scope") == "stock_daily_symbols"
                    else "runtime_data/tmp/structure_intent_manifest_last.json"
                ),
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
                    "style_fit_shadow_artifact_path": "runtime_data/tmp/style_fit_shadow_report_last.json",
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
        metadata={},
    )

    _persist_stock_selection_snapshots(
        _DummyScheduler(),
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

    refresh = task.metadata.get("style_fit_shadow_refresh") or {}
    structure_refresh = task.metadata.get("structure_intent_refresh") or {}
    assert refresh.get("status") == "ok"
    assert refresh.get("producer_task_type") == "stock_selection"
    assert refresh.get("producer_trace_id") == "trace-stock-selection-1"
    assert refresh.get("fit_trader_count") == 2
    assert refresh.get("mismatch_trader_count") == 2
    assert structure_refresh.get("status") == "ready"
    assert structure_refresh.get("producer_task_type") == "stock_selection"
    assert structure_refresh.get("producer_trace_id") == "trace-stock-selection-1"
    assert structure_refresh.get("phase1c_allowed") is True
    assert (structure_refresh.get("fullscope") or {}).get("phase1c_allowed") is True
    assert (structure_refresh.get("fullscope") or {}).get("symbol_scope") == "stock_daily_symbols"
    assert (runtime_dir / "tmp" / "style_fit_shadow_report_last.json").exists()
    snapshot = json.loads(
        (runtime_dir / "stock_selection_history" / "2026-04-17_stock_selection_by_trader.json").read_text(
            encoding="utf-8"
        )
    )
    assert snapshot.get("snapshot_schema_version") == "v2"
    stable_payload = (snapshot.get("stock_selection_by_trader") or {}).get("stable") or {}
    assert stable_payload.get("scores") == [0.81]
    assert stable_payload.get("score_schema_version") == "v2_float_aligned"


def test_persist_stock_selection_snapshots_skips_style_fit_shadow_refresh_for_partial_snapshot(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)

    task = DataUpdateTask(
        task_id="task-stock-selection-partial",
        task_type=DataUpdateTaskType.STOCK_SELECTION,
        priority=TaskPriority.NORMAL,
        metadata={},
    )

    _persist_stock_selection_snapshots(
        _DummyScheduler(),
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

    refresh = task.metadata.get("style_fit_shadow_refresh") or {}
    structure_refresh = task.metadata.get("structure_intent_refresh") or {}
    assert refresh.get("status") == "skipped_partial_stock_selection_snapshot"
    assert refresh.get("latest_update_allowed") is False
    assert structure_refresh.get("status") == "skipped_partial_stock_selection_snapshot"
    assert structure_refresh.get("latest_update_allowed") is False
    assert not (tmp_path / "runtime_data" / "tmp" / "style_fit_shadow_report_last.json").exists()


def test_persist_stock_selection_snapshots_refreshes_supervised_style_fit_shadow_metadata(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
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
        _DummyScheduler(),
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

    refresh = task.metadata.get("style_fit_shadow_refresh") or {}
    assert refresh.get("status") == "ok"
    assert refresh.get("style_fit_source_mode") == "supervised"
    assert refresh.get("style_fit_shadow_version_id") == "supervised_shadow::selector_v20260417_supervised"
    assert refresh.get("style_fit_shadow_status") == "supervised_shadow_trained"
    assert refresh.get("producer_task_type") == "stock_selection"
    assert refresh.get("producer_trace_id") == "trace-stock-selection-supervised-1"
    assert (runtime_dir / "tmp" / "style_fit_shadow_report_last.json").exists()
