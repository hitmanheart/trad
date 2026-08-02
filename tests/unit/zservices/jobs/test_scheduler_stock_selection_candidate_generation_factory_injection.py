"""
文件路径：tests/unit/zservices/jobs/test_scheduler_stock_selection_candidate_generation_factory_injection.py
文件名：test_scheduler_stock_selection_candidate_generation_factory_injection.py
文件职责：验证 scheduler 候选生成路径可通过注入 factory 避免直接依赖全局 StockPoolManagerFactory。
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import Mock, patch

import pandas as pd

from zservices.jobs.data_update_scheduler.scheduler_stock_selection import (
    _try_run_candidate_generation,
)
from zservices.jobs.data_update_scheduler.state_store import DataUpdateTask
from zservices.jobs.data_update_scheduler.task_defs import DataUpdateTaskType


class _CandidateGenerationResult:
    candidate_symbols_by_trader = {"stable": ["000001.SZ"]}

    def to_dict(self) -> dict[str, object]:
        return {"candidate_symbols_by_trader": self.candidate_symbols_by_trader}


class _CandidateGenerationConfigRegistry:
    def ensure_bootstrap_defaults(self, *, env_tag: str) -> None:
        assert env_tag == "global"

    def get_challenger(self, env_tag: str) -> dict[str, object]:
        assert env_tag == "global"
        return {}


def test_candidate_generation_uses_injected_stock_pool_factory_without_global_lookup(
    tmp_path,
) -> None:
    stock_pool = pd.DataFrame({"symbol": ["000001.SZ", "600000.SH"]})
    stock_pool_manager = Mock()
    stock_pool_manager.is_initialized = False
    stock_pool_manager.build_stock_pool.return_value = stock_pool
    stock_pool_factory = Mock()
    stock_pool_factory.get_stock_pool_manager.return_value = stock_pool_manager
    scheduler = SimpleNamespace(
        stock_pool_factory=stock_pool_factory,
        config=SimpleNamespace(history_dir=str(tmp_path / "runtime_data")),
    )
    task = DataUpdateTask(
        task_id="stock-selection-candidate-generation-unit",
        task_type=DataUpdateTaskType.STOCK_SELECTION,
        metadata={"trader_type": "stable"},
    )
    captured: dict[str, object] = {}
    snapshots: list[tuple[object, str]] = []

    def _generate_candidates(request: object, *, stock_pool: object, config: object) -> object:
        captured["request"] = request
        captured["stock_pool"] = stock_pool
        captured["config"] = config
        return _CandidateGenerationResult()

    def _write_snapshot(payload: object, output_path: str) -> None:
        snapshots.append((payload, output_path))

    with patch("trad_data.stock_pool_factory.get_stock_pool_manager_factory") as global_getter:
        outputs = _try_run_candidate_generation(
            scheduler=scheduler,
            task=task,
            trace_id="unit-trace",
            logger=Mock(),
            as_of_date="2026-07-08",
            universe=["000001.SZ"],
            normalized_trader_types=["stable"],
            generate_candidates_by_trader=_generate_candidates,
            write_candidate_generation_snapshot=_write_snapshot,
            get_candidate_generation_config_registry=lambda *, bootstrap: _CandidateGenerationConfigRegistry(),
            load_effective_candidate_generation_config=lambda base_config, *, env_tag: ({}, "cg_v1"),
            stock_selector_version_id="selector_demo",
            stock_selector_manifest_path="runtime_data/stock_selection_lgbm_ranker/demo.json",
            feature_set_id="features_demo",
        )

    assert outputs.universe_by_trader == {"stable": ["000001.SZ"]}
    assert captured["stock_pool"] is stock_pool
    stock_pool_factory.get_stock_pool_manager.assert_called_once_with(config_manager=None)
    stock_pool_manager.initialize.assert_called_once_with()
    stock_pool_manager.build_stock_pool.assert_called_once_with(as_of_date="2026-07-08")
    stock_pool_manager.get_stock_pool.assert_not_called()
    global_getter.assert_not_called()
    request = captured["request"]
    assert request.stock_selector_version_id == "selector_demo"
    assert request.prediction_run_id == "unit-trace"


def test_candidate_generation_reports_point_in_time_stock_pool_not_ready(tmp_path) -> None:
    stock_pool_manager = Mock()
    stock_pool_manager.is_initialized = True
    stock_pool_manager.build_stock_pool.return_value = pd.DataFrame()
    stock_pool_factory = Mock()
    stock_pool_factory.get_stock_pool_manager.return_value = stock_pool_manager
    scheduler = SimpleNamespace(
        stock_pool_factory=stock_pool_factory,
        config=SimpleNamespace(history_dir=str(tmp_path / "runtime_data")),
    )
    task = DataUpdateTask(
        task_id="stock-selection-candidate-generation-not-ready",
        task_type=DataUpdateTaskType.STOCK_SELECTION,
        metadata={"trader_type": "stable"},
    )
    generate_candidates = Mock()

    outputs = _try_run_candidate_generation(
        scheduler=scheduler,
        task=task,
        trace_id="unit-not-ready",
        logger=Mock(),
        as_of_date="2026-07-08",
        universe=["000001.SZ"],
        normalized_trader_types=["stable"],
        generate_candidates_by_trader=generate_candidates,
        write_candidate_generation_snapshot=Mock(),
        get_candidate_generation_config_registry=lambda *, bootstrap: _CandidateGenerationConfigRegistry(),
        load_effective_candidate_generation_config=lambda base_config, *, env_tag: ({}, "cg_v1"),
    )

    assert outputs.universe_by_trader is None
    assert outputs.error == "RuntimeError:candidate_generation_stock_pool_not_ready:2026-07-08"
    generate_candidates.assert_not_called()
