import ast
from pathlib import Path

import zui.pages.system_overview_page as page
from tests.fixtures.common import JsonFileWriter


def test_system_overview_redis_readout_cache_import_stays_top_level() -> None:
    path = Path("zui/pages/system_overview_page.py")
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))

    parents: dict[ast.AST, ast.AST] = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            parents[child] = node

    violations: list[int] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom):
            continue
        if node.module != "zservices.preflight":
            continue
        imported = {alias.name for alias in node.names}
        if "redis_readout_cache_service" not in imported:
            continue

        parent = parents.get(node)
        while parent is not None:
            if isinstance(parent, (ast.FunctionDef, ast.AsyncFunctionDef)):
                violations.append(node.lineno)
                break
            parent = parents.get(parent)

    assert violations == []


def test_system_overview_retired_zero_consumer_helpers_stay_removed() -> None:
    path = Path("zui/pages/system_overview_page.py")
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    retired_names = {
        "_estimate_started_at_from_finish",
        "_extract_turnover_cost_ratio_from_report",
        "_find_active_training_task",
        "_format_uptime",
    }

    found = {
        node.name
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in retired_names
    }

    assert found == set()


class _DummyBlock:
    def __enter__(self):  # noqa: ANN204
        return self

    def __exit__(self, exc_type, exc, tb):  # noqa: ANN001, ANN204
        return False


class _DummyStreamlit:
    def subheader(self, *args, **kwargs) -> None:  # noqa: ANN002, ANN003
        return None

    def caption(self, *args, **kwargs) -> None:  # noqa: ANN002, ANN003
        return None

    def info(self, *args, **kwargs) -> None:  # noqa: ANN002, ANN003
        return None

    def markdown(self, *args, **kwargs) -> None:  # noqa: ANN002, ANN003
        return None

    def dataframe(self, *args, **kwargs) -> None:  # noqa: ANN002, ANN003
        return None

    def metric(self, *args, **kwargs) -> None:  # noqa: ANN002, ANN003
        return None

    def columns(self, count: int):  # noqa: ANN201
        return [_DummyBlock() for _ in range(count)]


def test_load_latest_rl_high_budget_training_report_prefers_non_dry_run(tmp_path, monkeypatch) -> None:
    runtime_root = tmp_path / "runtime_data" / "tmp"
    history_dir = runtime_root / "rl_high_budget_training"
    history_dir.mkdir(parents=True)
    (history_dir / "formal.json").write_text(
        '{"status":"success","dry_run":false,"batch_id":"formal_1","finished_at_utc":"2026-03-20T08:00:00Z"}\n',
        encoding="utf-8",
    )
    (history_dir / "dry.json").write_text(
        '{"status":"success","dry_run":true,"batch_id":"dry_1","finished_at_utc":"2026-03-20T09:00:00Z"}\n',
        encoding="utf-8",
    )
    (runtime_root / "rl_high_budget_training_last.json").write_text(
        '{"status":"success","dry_run":true,"batch_id":"last_pointer","finished_at_utc":"2026-03-20T10:00:00Z"}\n',
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)

    out = page._load_latest_rl_manual_compat_training_report()

    assert out is not None
    assert out["batch_id"] == "formal_1"
    assert out["_report_path"].endswith("runtime_data/tmp/rl_high_budget_training/formal.json")


def test_load_latest_trader_rl_training_entries_marks_history_only_schema(
    tmp_path,
    monkeypatch,
    json_file_writer: JsonFileWriter,
) -> None:
    runtime_root = tmp_path / "runtime_data"
    json_file_writer(
        runtime_root / "training_history.json",
        [
            {
                "trainer": "trader_rl_runtime",
                "trader_type": "stable",
                "timestamp": "2026-04-06T10:00:00Z",
                "status": "success",
                "run_id": "run_v5",
                "metadata": {"observation_schema_version": "d1_observation_v5"},
            }
        ],
    )
    monkeypatch.chdir(tmp_path)

    out = page._load_latest_trader_rl_training_entries()

    assert out["stable"]["metadata"]["observation_schema_version"] == "d1_observation_v5"
    assert out["stable"]["metadata"]["observation_schema_lifecycle"] == "history_only"
    assert out["stable"]["metadata"]["observation_schema_history_only"] is True


def test_load_latest_rl_high_budget_training_report_prefers_successful_formal_over_failed_formal(tmp_path, monkeypatch) -> None:
    runtime_root = tmp_path / "runtime_data" / "tmp"
    history_dir = runtime_root / "rl_high_budget_training"
    history_dir.mkdir(parents=True)
    (history_dir / "formal_success.json").write_text(
        '{"status":"success","dry_run":false,"batch_id":"formal_success","finished_at_utc":"2026-03-20T08:00:00Z"}\n',
        encoding="utf-8",
    )
    (history_dir / "formal_failed.json").write_text(
        '{"status":"failed","dry_run":false,"batch_id":"formal_failed","finished_at_utc":"2026-03-20T09:00:00Z"}\n',
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)

    out = page._load_latest_rl_manual_compat_training_report()

    assert out is not None
    assert out["batch_id"] == "formal_success"


def test_load_latest_rl_manual_compat_training_report_prefers_mainline_batch_over_evidence_latest(
    tmp_path,
    monkeypatch,
    json_file_writer: JsonFileWriter,
) -> None:
    runtime_root = tmp_path / "runtime_data" / "tmp"
    batch_dir = runtime_root / "rl_training_batch"
    json_file_writer(
        runtime_root / "rl_training_batch_last.json",
        {
            "status": "finished",
            "batch_id": "evidence_batch",
            "mode": "formal",
            "results_by_trader_type": {
                "explorer": {
                    "planned": {"meta": {"request_purpose": "explorer_same_day_current_formal_baseline_evidence"}}
                }
            },
        },
    )
    json_file_writer(
        batch_dir / "mainline.json",
        {
            "status": "finished",
            "batch_id": "mainline_batch",
            "mode": "formal",
            "results_by_trader_type": {
                "stable": {
                    "planned": {"meta": {"request_purpose": "periodic_scratch_challenger"}}
                }
            },
        },
    )
    monkeypatch.chdir(tmp_path)

    out = page._load_latest_rl_manual_compat_training_report()

    assert out is not None
    assert out["batch_id"] == "mainline_batch"
    assert str(out.get("_report_path") or "").endswith("runtime_data/tmp/rl_training_batch/mainline.json")


def test_build_periodic_workbench_rows_includes_manual_compat_progress(monkeypatch) -> None:
    monkeypatch.setattr(page, "_load_latest_trader_rl_training_entries", lambda: {})
    monkeypatch.setattr(
        page,
        "_load_latest_rl_manual_compat_training_report",
        lambda: {
            "status": "success",
            "_report_path": "runtime_data/tmp/rl_high_budget_training_last.json",
            "acceptance_summary": {
                "completed_traders": ["stable", "trend"],
                "quality_gate_passed_traders": ["stable", "trend"],
                "promoted_traders": ["stable"],
                "turnover_cost_ratio_mean": 0.00091,
            },
        },
    )
    monkeypatch.setattr(
        page,
        "_load_latest_rl_manual_compat_training_progress",
        lambda: {
            "status": "running",
            "progress_pct": 75.0,
            "eta_seconds": 5400,
            "started_at_utc": "2026-03-20T00:00:00Z",
            "_progress_path": "runtime_data/tmp/rl_high_budget_training_progress_last.json",
        },
    )
    monkeypatch.setattr(page, "_load_active_training_tasks", lambda: [])
    monkeypatch.setattr(page, "_load_latest_market_env_training_history_entry", lambda: {})
    monkeypatch.setattr(page, "_load_latest_sector_env_training_history_entry", lambda: {})
    monkeypatch.setattr(page, "_load_market_env_daily_facts_pointer", lambda: {})
    monkeypatch.setattr(page, "_load_sector_env_calibration_snapshot", lambda: {})
    monkeypatch.setattr(page, "_try_read_json_dict", lambda _path: {})

    rows = page._build_periodic_workbench_rows(
        schedule={
            "market_env_training": "40 3 * * sun",
            "sector_env_training": "55 3 * * sun",
            "training_schedule_runner": "0 4 * * *",
            "trading_plan_offline_eval": "10 4 * * sun",
            "weekly_governance_review": "40 5 * * sun",
        },
        history_entries=[],
    )

    manual_compat = next(row for row in rows if row["job_key"] == "rl_manual_compat_training")
    assert manual_compat["last_status"] == "running"
    assert manual_compat["progress_pct"] == "75.0%"
    assert manual_compat["eta"] == "1h 30m"
    assert "stable" in manual_compat["last_result_summary"]
    assert "0.000910" in manual_compat["last_result_summary"]


def test_build_periodic_workbench_rows_overlays_active_formal_training(monkeypatch) -> None:
    monkeypatch.setattr(page, "_load_latest_trader_rl_training_entries", lambda: {})
    monkeypatch.setattr(page, "_load_latest_rl_manual_compat_training_report", lambda: {})
    monkeypatch.setattr(page, "_load_latest_rl_manual_compat_training_progress", lambda: {})
    monkeypatch.setattr(
        page,
        "_load_active_training_tasks",
        lambda: [
            {
                "job_key": "rl_formal_training",
                "status": "running",
                "targets": ["stable", "trend"],
                "active_traders": ["trend"],
                "started_at_utc": "2026-03-22T01:00:00Z",
                "progress_pct": 50.0,
                "eta_seconds": 3600,
                "last_event": "trader_started",
                "requested_max_parallel_traders": 2,
                "profile_by_trader": {
                    "stable": {"stage1_timesteps": 50000, "stage2_timesteps": 20000},
                },
                "result_path": "runtime_data/tmp/active_training_tasks.json",
            }
        ],
    )
    monkeypatch.setattr(page, "_load_latest_market_env_training_history_entry", lambda: {})
    monkeypatch.setattr(page, "_load_latest_sector_env_training_history_entry", lambda: {})
    monkeypatch.setattr(page, "_load_market_env_daily_facts_pointer", lambda: {})
    monkeypatch.setattr(page, "_load_sector_env_calibration_snapshot", lambda: {})
    monkeypatch.setattr(page, "_try_read_json_dict", lambda _path: {})

    rows = page._build_periodic_workbench_rows(
        schedule={"training_schedule_runner": "0 4 * * *"},
        history_entries=[],
    )

    formal = next(row for row in rows if row["job_key"] == "rl_formal_training")
    assert formal["last_status"] == "running"
    assert formal["last_started_at"] == "2026-03-22T01:00:00Z"
    assert formal["progress_pct"] == "50.0%"
    assert formal["eta"] == "1h 0m"
    assert "对象=stable,trend" in formal["last_result_summary"]
    assert formal["artifact_path"] == "runtime_data/tmp/active_training_tasks.json"


def test_build_periodic_workbench_rows_maps_legacy_high_budget_active_task_to_manual_compat(monkeypatch) -> None:
    monkeypatch.setattr(page, "_load_latest_trader_rl_training_entries", lambda: {})
    monkeypatch.setattr(page, "_load_latest_rl_manual_compat_training_report", lambda: {})
    monkeypatch.setattr(page, "_load_latest_rl_manual_compat_training_progress", lambda: {})
    monkeypatch.setattr(
        page,
        "_load_active_training_tasks",
        lambda: [
            {
                "job_key": "rl_high_budget_training",
                "status": "running",
                "targets": ["explorer"],
                "active_traders": ["explorer"],
                "progress_pct": 33.3,
                "eta_seconds": 900,
                "last_event": "child_batch_progress",
                "result_path": "runtime_data/tmp/rl_high_budget_training_progress_last.json",
            }
        ],
    )
    monkeypatch.setattr(page, "_load_latest_market_env_training_history_entry", lambda: {})
    monkeypatch.setattr(page, "_load_latest_sector_env_training_history_entry", lambda: {})
    monkeypatch.setattr(page, "_load_market_env_daily_facts_pointer", lambda: {})
    monkeypatch.setattr(page, "_load_sector_env_calibration_snapshot", lambda: {})
    monkeypatch.setattr(page, "_try_read_json_dict", lambda _path: {})

    rows = page._build_periodic_workbench_rows(
        schedule={"training_schedule_runner": "0 4 * * *"},
        history_entries=[],
    )

    manual_compat = next(row for row in rows if row["job_key"] == "rl_manual_compat_training")
    assert manual_compat["last_status"] == "running"
    assert manual_compat["progress_pct"] == "33.3%"
    assert manual_compat["eta"] == "15m"
    assert "对象=explorer" in manual_compat["last_result_summary"]
    assert manual_compat["artifact_path"] == "runtime_data/tmp/rl_high_budget_training_progress_last.json"


def test_build_periodic_workbench_rows_surfaces_market_and_sector_env_status(monkeypatch) -> None:
    monkeypatch.setattr(page, "_load_latest_trader_rl_training_entries", lambda: {})
    monkeypatch.setattr(page, "_load_latest_rl_manual_compat_training_report", lambda: {})
    monkeypatch.setattr(page, "_load_latest_rl_manual_compat_training_progress", lambda: {})
    monkeypatch.setattr(page, "_load_active_training_tasks", lambda: [])
    monkeypatch.setattr(
        page,
        "_load_latest_market_env_training_history_entry",
        lambda: {"status": "completed", "window_days": 180, "model_version_id": "market_env_train_v1"},
    )
    monkeypatch.setattr(
        page,
        "_load_latest_sector_env_training_history_entry",
        lambda: {"status": "completed", "window_days": 120, "model_version_id": "sector_env_train_v1"},
    )
    monkeypatch.setattr(
        page,
        "_load_market_env_daily_facts_pointer",
        lambda: {
            "model_version_id": "market_env_active_v2",
            "model_feature_profile": "index_core_v2",
            "model_feature_count": 12,
            "files_by_index_symbol": {
                "000001.SH": {"trade_date_max": "2026-03-22"},
            },
            "_pointer_path": "runtime_data/market_env_daily_facts_last.json",
        },
    )
    monkeypatch.setattr(
        page,
        "_load_sector_env_calibration_snapshot",
        lambda: {
            "ready": True,
            "status": "ready",
            "model_version_id": "sector_env_active_v3",
            "_snapshot_path": "runtime_data/sector_env_model_last.json",
        },
    )
    monkeypatch.setattr(page, "_try_read_json_dict", lambda _path: {})

    rows = page._build_periodic_workbench_rows(
        schedule={
            "market_env_training": "40 3 * * sun",
            "sector_env_training": "55 3 * * sun",
            "training_schedule_runner": "0 4 * * *",
        },
        history_entries=[],
    )

    market_env = next(row for row in rows if row["job_key"] == "market_env_training")
    sector_env = next(row for row in rows if row["job_key"] == "sector_env_training")
    assert "active_model=market_env_active_v2" in market_env["last_result_summary"]
    assert "facts_latest=2026-03-22" in market_env["last_result_summary"]
    assert "profile=index_core_v2/12维" in market_env["last_result_summary"]
    assert market_env["artifact_path"] == "runtime_data/market_env_daily_facts_last.json"
    assert "calibration_ready=True" in sector_env["last_result_summary"]
    assert "model=sector_env_active_v3" in sector_env["last_result_summary"]
    assert sector_env["artifact_path"] == "runtime_data/sector_env_model_last.json"


def test_load_active_training_tasks_prunes_finished_batch(tmp_path, monkeypatch) -> None:
    runtime_root = tmp_path / "runtime_data" / "tmp"
    runtime_root.mkdir(parents=True)
    batch_dir = runtime_root / "rl_training_batch"
    batch_dir.mkdir(parents=True)
    (batch_dir / "batch_done.json").write_text(
        '{"status":"finished","finished_at_utc":"2026-03-23T10:00:00Z"}\n',
        encoding="utf-8",
    )
    (runtime_root / "active_training_tasks.json").write_text(
        (
            '{"schema_version":1,"updated_at_utc":"2026-03-23T10:00:00Z","tasks":{'
            '"rl_formal_training:batch_done":{"job_key":"rl_formal_training","task_id":"batch_done",'
            '"status":"running","targets":["stable"],"started_at_utc":"2026-03-23T09:00:00Z",'
            '"result_path":"runtime_data/tmp/rl_training_batch/batch_done.json"}}}\n'
        ),
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)

    rows = page._load_active_training_tasks()

    assert rows == []


def test_build_periodic_non_training_workbench_rows_uses_history_facts() -> None:
    rows = page._build_periodic_non_training_workbench_rows(
        schedule={
            "daily_workflow": "30 17 * * mon-fri",
            "stock_basic_refresh": "0 10 * * sat",
            "weekly_trading_calendar_update": "50 3 * * sun",
            "weekly_sector_snapshot_update": "20 3 * * sun",
            "candidate_generation_governance": "0 6 * * sat",
            "trading_plan_offline_eval": "10 4 * * sun",
            "trade_gate_offline_compare": "30 4 * * sat",
            "weekly_governance_review": "40 5 * * sun",
        },
        history_entries=[
            {
                "task_type": "stock_price",
                "status": "completed",
                "started_at": "2026-03-19T17:30:03",
                "completed_at": "2026-03-19T18:24:56",
                "task_id": "daily_workflow_20260319_173000_data_collection",
                "_file": "daily_workflow_20260319_173000_data_collection.json",
                "metadata": {
                    "workflow_id": "daily_workflow_20260319_173000",
                    "step_name": "数据采集",
                    "download_mode": "daily",
                    "required_open_day_snapshot_gap_repair": {
                        "missing_required_total_after": 0,
                    },
                },
            },
            {
                "task_type": "trading_plan_offline_eval",
                "status": "completed",
                "started_at": "2026-03-15T04:10:05",
                "completed_at": "2026-03-15T04:54:59",
                "task_id": "offline_eval_1",
                "_file": "offline_eval_1.json",
                "metadata": {
                    "schedule_job_id": "trading_plan_offline_eval",
                },
            },
        ],
    )

    daily = next(row for row in rows if row["job_key"] == "daily_data_collection")
    assert daily["last_status"] == "completed"
    assert daily["cron"] == "30 17 * * mon-fri"
    assert "缺口修复后剩余=0" in daily["last_result_summary"]

    offline_eval = next(row for row in rows if row["job_key"] == "trading_plan_offline_eval")
    assert offline_eval["last_status"] == "completed"
    assert "schedule_job_id=trading_plan_offline_eval" in offline_eval["last_result_summary"]
    assert all(row["job_key"] != "moe_canary_governance" for row in rows)
    assert all(row["job_key"] != "daily_fundamental_analysis" for row in rows)


def test_build_periodic_non_training_workbench_rows_surfaces_offline_eval_downstream_refresh(monkeypatch) -> None:
    monkeypatch.setattr(
        page,
        "_load_context_hub_index_readout",
        lambda: {
            "source": "mongo",
            "status": "ok",
            "asset_count": 61,
            "topic_count": 10,
            "missing_required_count": 0,
        },
    )
    rows = page._build_periodic_non_training_workbench_rows(
        schedule={
            "trading_plan_offline_eval": "10 4 * * sun",
        },
        history_entries=[
            {
                "task_type": "trading_plan_offline_eval",
                "status": "completed",
                "started_at": "2026-04-18T04:10:05",
                "completed_at": "2026-04-18T04:54:59",
                "task_id": "offline_eval_2",
                "_file": "offline_eval_2.json",
                "metadata": {
                    "schedule_job_id": "trading_plan_offline_eval",
                    "fix_jiaqiang_downstream_evidence_refresh": {
                        "generated": True,
                        "refresh_context": "offline_eval_generated",
                        "items": {
                            "profit_path_diagnostics": {"generated": True, "status": "ok"},
                            "fix_jiaqiang_stage1_rootcause": {
                                "generated": True,
                                "status": "ok",
                                "stage2_split_decision": "prefer_3B_supervised",
                                "trader_style_divergence_readiness": "blocked_latest_official_sample_without_symbols",
                            },
                            "context_hub_manifest": {"generated": True, "status": "ok"},
                        },
                    },
                },
            },
        ],
    )

    offline_eval = next(row for row in rows if row["job_key"] == "trading_plan_offline_eval")
    assert "证据刷新=profit:ok/rootcause:ok/context:ok" in offline_eval["last_result_summary"]
    assert "context_mongo=mongo/ok/assets=61/topics=10/missing_required=0" in offline_eval["last_result_summary"]
    assert "split=prefer_3B_supervised" in offline_eval["last_result_summary"]
    assert "homogeneity=blocked_latest_official_sample_without_symbols" in offline_eval["last_result_summary"]


def test_format_context_hub_index_readout_file_fallback_summary() -> None:
    out = page._format_context_hub_index_readout(
        {
            "source": "file",
            "status": "missing_required_assets",
            "asset_count": 51,
            "topic_count": 10,
            "missing_required_count": 2,
        }
    )

    assert out == "file/missing_required_assets/assets=51/topics=10/missing_required=2"


def test_load_context_hub_index_readout_uses_redis_cache(monkeypatch) -> None:
    from zservices.preflight import (
        redis_readout_cache_service,
    )
    from zservices.preflight.context_hub_mongo import index_service as context_hub_mongo_index_service

    monkeypatch.setattr(
        redis_readout_cache_service,
        "readout_cache_get_json",
        lambda key: {
            "source": "mongo",
            "status": "ok",
            "asset_count": 3,
            "topic_count": 2,
            "missing_required_count": 0,
        },
    )
    monkeypatch.setattr(
        context_hub_mongo_index_service,
        "get_context_hub_mongo_collection",
        lambda: (_ for _ in ()).throw(AssertionError("should not query mongo on redis hit")),
    )

    assert page._load_context_hub_index_readout()["asset_count"] == 3


def test_load_context_hub_index_readout_sets_redis_cache_after_file_fallback(monkeypatch) -> None:
    from zservices.preflight import redis_readout_cache_service
    from zservices.preflight.asset_manifest import index_service as asset_manifest_index_service
    from zservices.preflight.context_hub_mongo import index_service as context_hub_mongo_index_service

    writes = []
    monkeypatch.setattr(redis_readout_cache_service, "readout_cache_get_json", lambda key: None)
    monkeypatch.setattr(
        redis_readout_cache_service,
        "readout_cache_set_json",
        lambda key, payload: writes.append((key, payload)) or True,
    )
    monkeypatch.setattr(
        context_hub_mongo_index_service,
        "get_context_hub_mongo_collection",
        lambda: (_ for _ in ()).throw(RuntimeError("mongo unavailable")),
    )
    monkeypatch.setattr(
        asset_manifest_index_service,
        "generate_context_hub_manifest",
        lambda write=False: {
            "status": "ok",
            "topic_order": ["review"],
            "missing_required_assets": [],
            "assets": [{"name": "review"}],
        },
    )

    out = page._load_context_hub_index_readout()

    assert out["source"] == "file"
    assert writes[0][1]["asset_count"] == 1


def test_format_trad_data_asset_index_readout_summary() -> None:
    out = page._format_trad_data_asset_index_readout(
        {
            "source": "mongo",
            "status": "ok",
            "asset_count": 1694,
            "dataset_count": 2,
            "latest_trade_date": "20260519",
        }
    )

    assert out == "mongo/ok/assets=1694/datasets=2/latest=20260519"


def test_load_trad_data_asset_index_readout_uses_redis_cache(monkeypatch) -> None:
    from zservices.data.trad_data_asset_index import index_service as trad_data_asset_index_service
    from zservices.preflight import redis_readout_cache_service

    monkeypatch.setattr(
        redis_readout_cache_service,
        "readout_cache_get_json",
        lambda key: {
            "source": "mongo",
            "status": "ok",
            "asset_count": 5,
            "dataset_count": 2,
            "latest_trade_date": "20260520",
        },
    )
    monkeypatch.setattr(
        trad_data_asset_index_service,
        "get_trad_data_asset_index_collection",
        lambda **kwargs: (_ for _ in ()).throw(AssertionError("should not query mongo on redis hit")),
    )

    assert page._load_trad_data_asset_index_readout()["asset_count"] == 5


def test_system_overview_trad_data_asset_index_readout_consumes_canonical_entry() -> None:
    tree = ast.parse(Path("zui/pages/system_overview_page.py").read_text(encoding="utf-8"))
    imported_modules = {
        node.module
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module is not None
    }

    assert "zservices.data.trad_data_asset_index.index_service" in imported_modules
    assert "zservices.data.trad_data_asset_index_service" not in imported_modules


def test_build_periodic_non_training_workbench_rows_surfaces_daily_trad_data_index(monkeypatch) -> None:
    monkeypatch.setattr(
        page,
        "_load_trad_data_asset_index_readout",
        lambda: {
            "source": "mongo",
            "status": "ok",
            "asset_count": 1694,
            "dataset_count": 2,
            "latest_trade_date": "20260519",
        },
    )
    rows = page._build_periodic_non_training_workbench_rows(
        schedule={"daily_workflow": "30 17 * * mon-fri"},
        history_entries=[
            {
                "task_type": "stock_price",
                "status": "completed",
                "started_at": "2026-05-19T17:30:00",
                "completed_at": "2026-05-19T17:40:00",
                "task_id": "daily_stock_price_1",
                "_file": "daily_stock_price_1.json",
                "metadata": {
                    "workflow_id": "daily_workflow_20260519",
                    "step_name": "data_collection",
                    "download_mode": "daily",
                    "data_collection": {"date": "2026-05-19", "success": True},
                },
            },
        ],
    )

    daily = next(row for row in rows if row["job_key"] == "daily_data_collection")
    assert "date=2026-05-19" in daily["last_result_summary"]
    assert "trad_data_index=mongo/ok/assets=1694/datasets=2/latest=20260519" in daily["last_result_summary"]


def test_build_periodic_non_training_workbench_rows_surfaces_candidate_governance_and_trade_gate_summary() -> None:
    rows = page._build_periodic_non_training_workbench_rows(
        schedule={
            "candidate_generation_governance": "0 6 * * sat",
            "trade_gate_offline_compare": "30 4 * * sat",
        },
        history_entries=[
            {
                "task_type": "candidate_generation_governance",
                "status": "completed",
                "started_at": "2026-04-18T06:00:00Z",
                "completed_at": "2026-04-18T06:02:00Z",
                "task_id": "candidate_governance_1",
                "_file": "candidate_governance_1.json",
                "metadata": {
                    "candidate_generation_governance": {
                        "env_tag": "global",
                        "dry_run": True,
                        "decision": {
                            "action": "keep_current",
                            "reason": "challenger_not_better",
                        },
                    }
                },
            },
            {
                "task_type": "trade_gate_offline_compare",
                "status": "completed",
                "started_at": "2026-04-18T04:30:00Z",
                "completed_at": "2026-04-18T04:35:00Z",
                "task_id": "trade_gate_compare_1",
                "_file": "trade_gate_compare_1.json",
                "metadata": {
                    "trade_gate_offline_compare": {
                        "window_mode": "calendar_month_last_full",
                        "window_days": 45,
                        "recommendation": "keep_shadow_only",
                        "summary": "governed slightly better but evidence insufficient",
                    }
                },
            },
        ],
    )

    candidate_row = next(row for row in rows if row["job_key"] == "candidate_generation_governance")
    assert "action=keep_current" in candidate_row["last_result_summary"]
    assert "reason=challenger_not_better" in candidate_row["last_result_summary"]

    trade_gate_row = next(row for row in rows if row["job_key"] == "trade_gate_offline_compare")
    assert "window=calendar_month_last_full/45d" in trade_gate_row["last_result_summary"]
    assert "recommendation=keep_shadow_only" in trade_gate_row["last_result_summary"]


def test_build_periodic_non_training_workbench_rows_marks_recovered_trader_plan_export(
    monkeypatch,
) -> None:
    monkeypatch.setattr(
        page,
        "_build_formal_plan_status_for_as_of_date",
        lambda **kwargs: {
            "today_formal_plan_status_kind": "recovered_after_failed_daily_workflow",
            "current_formal_exists": True,
        },
    )
    rows = page._build_periodic_non_training_workbench_rows(
        schedule={"daily_workflow": "30 17 * * mon-fri"},
        history_entries=[
            {
                "task_type": "trader_plan_export",
                "status": "failed",
                "started_at": "2026-06-16T17:30:00",
                "completed_at": "2026-06-16T17:35:00",
                "task_id": "daily_workflow_20260616_173000_trader_plan_export",
                "_file": "daily_workflow_20260616_173000_trader_plan_export.json",
                "metadata": {
                    "workflow_id": "daily_workflow_20260616_173000",
                    "step_name": "trader_plan_export",
                    "as_of_date": "2026-06-16",
                },
            },
        ],
    )

    daily = next(row for row in rows if row["job_key"] == "daily_trader_plan_export")
    assert "as_of_date=2026-06-16" in daily["last_result_summary"]
    assert "formal_plan=recovered_after_failed_daily_workflow" in daily["last_result_summary"]
    assert "formal_exists=yes" in daily["last_result_summary"]


def test_build_periodic_workbench_rows_hides_legacy_moe_entries(monkeypatch) -> None:
    monkeypatch.setattr(page, "_load_latest_trader_rl_training_entries", lambda: {})
    monkeypatch.setattr(page, "_load_latest_rl_manual_compat_training_report", lambda: {})
    monkeypatch.setattr(page, "_load_latest_rl_manual_compat_training_progress", lambda: {})
    monkeypatch.setattr(page, "_load_active_training_tasks", lambda: [])
    monkeypatch.setattr(page, "_load_latest_market_env_training_history_entry", lambda: {})
    monkeypatch.setattr(page, "_load_latest_sector_env_training_history_entry", lambda: {})
    monkeypatch.setattr(page, "_load_market_env_daily_facts_pointer", lambda: {})
    monkeypatch.setattr(page, "_load_sector_env_calibration_snapshot", lambda: {})
    monkeypatch.setattr(page, "_try_read_json_dict", lambda _path: {})

    rows = page._build_periodic_workbench_rows(
        schedule={"training_schedule_runner": "0 4 * * *"},
        history_entries=[],
    )

    assert all(row["job_key"] != "moe_training" for row in rows)


def test_render_periodic_workbench_reads_history_before_build(monkeypatch) -> None:
    recorded: dict[str, object] = {}

    monkeypatch.setattr(page, "st", _DummyStreamlit())
    monkeypatch.setattr(page, "get_data_update_schedule_config", lambda: {"training_schedule_runner": "0 4 * * *"})
    monkeypatch.setattr(
        page,
        "get_data_update_history_entries",
        lambda limit=300: [{"task_type": "stock_price", "status": "completed"}],
    )
    monkeypatch.setattr(page, "_load_active_training_tasks", lambda: [])

    def _fake_build_training(*, schedule, history_entries):  # noqa: ANN001, ANN202
        recorded["training_history_entries"] = history_entries
        return []

    def _fake_build_automation(*, schedule, history_entries):  # noqa: ANN001, ANN202
        recorded["automation_history_entries"] = history_entries
        return []

    monkeypatch.setattr(page, "_build_periodic_workbench_rows", _fake_build_training)
    monkeypatch.setattr(page, "_build_periodic_non_training_workbench_rows", _fake_build_automation)

    view = page.SystemOverviewPage.__new__(page.SystemOverviewPage)
    view._render_periodic_workbench()

    assert recorded["training_history_entries"] == [{"task_type": "stock_price", "status": "completed"}]
    assert recorded["automation_history_entries"] == [{"task_type": "stock_price", "status": "completed"}]
