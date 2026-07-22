"""
文件路径：tests/unit/tools/test_build_selector_pair_top10_symbol_diff.py
文件名：test_build_selector_pair_top10_symbol_diff.py
文件职责：验证 selector paired-control 前排换票诊断工具输出 symbol 级只读差异报告。
"""

from __future__ import annotations

import json
import pickle
from pathlib import Path
from types import SimpleNamespace

import numpy as np


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


class _FakeModel:
    def __init__(self, scores: list[float]) -> None:
        self._scores = list(scores)

    def predict(self, feature_matrix: np.ndarray) -> np.ndarray:
        assert feature_matrix.shape[0] == len(self._scores)
        return np.asarray(self._scores, dtype=float)


class _ShapeCheckingModel(_FakeModel):
    def __init__(self, scores: list[float], *, expected_feature_count: int) -> None:
        super().__init__(scores)
        self._expected_feature_count = int(expected_feature_count)

    def predict(self, feature_matrix: np.ndarray) -> np.ndarray:
        assert feature_matrix.shape[1] == self._expected_feature_count
        return super().predict(feature_matrix)


def test_build_selector_pair_topk_symbol_diff_outputs_symbols_and_readonly_contract(
    tmp_path: Path,
    monkeypatch,
) -> None:
    import tools.diagnostics.build_selector_pair_top10_symbol_diff as diff_tool

    baseline_manifest_path = tmp_path / "runtime_data" / "baseline_manifest.json"
    candidate_manifest_path = tmp_path / "runtime_data" / "candidate_manifest.json"
    baseline_model_path = tmp_path / "models" / "baseline.pkl"
    candidate_model_path = tmp_path / "models" / "candidate.pkl"
    baseline_model_path.parent.mkdir(parents=True, exist_ok=True)
    baseline_model_path.write_bytes(b"baseline")
    candidate_model_path.write_bytes(b"candidate")
    _write_json(baseline_manifest_path, {"version_id": "baseline_v1"})
    _write_json(candidate_manifest_path, {"version_id": "candidate_v1"})

    def _fake_build_request_from_manifest(*, manifest, trader_type: str, split: str):
        model_path = baseline_model_path if manifest.get("version_id") == "baseline_v1" else candidate_model_path
        return (
            SimpleNamespace(cfg=SimpleNamespace(), encode_relevance=lambda values: [0 for _ in values], include_splits=(split,)),
            ["return_5d", "total_mv_log"],
            {"model_path": str(model_path)},
        )

    def _fake_load_model(model_path: Path):
        if Path(model_path) == baseline_model_path:
            return _FakeModel([0.90, 0.80, 0.10])
        if Path(model_path) == candidate_model_path:
            return _FakeModel([0.20, 0.70, 0.95])
        raise AssertionError(f"unexpected_model_path:{model_path}")

    def _fake_iter_ranker_groups(*, request, split: str, max_groups, max_symbols_per_day):
        assert split == "val"
        assert max_groups is None
        assert max_symbols_per_day is None
        group = {
            "as_of_date": "2026-04-23",
            "split": "val",
            "X": np.asarray(
                [
                    [0.11, 10.0],
                    [0.22, 20.0],
                    [0.33, 30.0],
                ],
                dtype=float,
            ),
            "symbols": ["000001.SZ", "000002.SZ", "000003.SZ"],
            "future_returns_by_horizon": {
                "5d": np.asarray([0.01, 0.02, -0.03], dtype=float),
                "10d": np.asarray([0.04, 0.05, -0.06], dtype=float),
            },
            "future_max_drawdowns_by_horizon": {
                "5d": np.asarray([0.08, 0.07, 0.02], dtype=float),
                "10d": np.asarray([0.09, 0.08, 0.03], dtype=float),
            },
        }
        return iter([group]), {"success": True, "source": "fake"}

    monkeypatch.setattr(diff_tool, "_build_request_from_manifest", _fake_build_request_from_manifest)
    monkeypatch.setattr(diff_tool, "_load_model", _fake_load_model)
    monkeypatch.setattr(diff_tool, "_iter_ranker_groups", _fake_iter_ranker_groups)

    payload = diff_tool.build_selector_pair_topk_symbol_diff(
        baseline_manifest_path=baseline_manifest_path,
        candidate_manifest_path=candidate_manifest_path,
        trader_type="stable",
        split="val",
        top_k=2,
        profile_feature_cols=("return_5d", "total_mv_log"),
    )

    assert payload["contract"]["writes_formal_latest_or_history"] is False
    assert payload["contract"]["changes_selector_registry"] is False
    assert payload["contract"]["changes_orders_team_gate_or_held_decision"] is False
    assert payload["summary"]["group_count"] == 1
    assert payload["summary"]["avg_topk_overlap_count"] == 1.0
    assert payload["candidate_added_rows"][0]["symbol"] == "000003.SZ"
    assert payload["candidate_added_rows"][0]["future_returns_by_horizon"]["10d"] == -0.06
    assert payload["candidate_added_rows"][0]["profile_features"]["total_mv_log"] == 30.0
    assert payload["baseline_removed_rows"][0]["symbol"] == "000001.SZ"
    assert payload["baseline_removed_rows"][0]["future_max_drawdowns_by_horizon"]["5d"] == 0.08
    assert payload["summary"]["delta_added_minus_removed"]["avg_return_by_horizon"]["10d"] == -0.10
    assert payload["per_group"][0]["candidate_added_symbols"] == ["000003.SZ"]
    assert payload["per_group"][0]["baseline_removed_symbols"] == ["000001.SZ"]


def test_main_writes_report_to_explicit_output(tmp_path: Path, monkeypatch, capsys) -> None:
    import tools.diagnostics.build_selector_pair_top10_symbol_diff as diff_tool

    output_path = tmp_path / "temp" / "selector_diff.json"

    def _fake_build_selector_pair_topk_symbol_diff(**kwargs):
        return {
            "metadata": {
                "diagnostic_version": "selector_pair_top10_symbol_diff_v1",
                "trader_type": kwargs["trader_type"],
                "split": kwargs["split"],
            },
            "summary": {
                "group_count": 1,
                "candidate_added_row_count": 1,
                "baseline_removed_row_count": 1,
                "avg_topk_overlap_count": 1.0,
            },
        }

    monkeypatch.setattr(diff_tool, "build_selector_pair_topk_symbol_diff", _fake_build_selector_pair_topk_symbol_diff)

    exit_code = diff_tool.main(
        [
            "--baseline-manifest",
            str(tmp_path / "baseline.json"),
            "--candidate-manifest",
            str(tmp_path / "candidate.json"),
            "--trader-type",
            "stable",
            "--split",
            "val",
            "--top-k",
            "10",
            "--output",
            str(output_path),
        ]
    )

    assert exit_code == 0
    payload = json.loads(output_path.read_text(encoding="utf-8"))
    assert payload["metadata"]["trader_type"] == "stable"
    stdout = capsys.readouterr().out
    assert "只读诊断" in stdout


def test_build_selector_pair_topk_symbol_diff_reuses_shared_dataset_cache(
    tmp_path: Path,
    monkeypatch,
) -> None:
    import tools.diagnostics.build_selector_pair_top10_symbol_diff as diff_tool

    cache_root = tmp_path / "cache"
    monkeypatch.setenv("STOCK_SELECTION_SHARED_DATASET_CACHE_ROOT", str(cache_root))
    paired_control_run_id = "pair_demo_stable_cache"
    cache_dir = cache_root / diff_tool._safe_path_segment(paired_control_run_id)
    cache_dir.mkdir(parents=True)

    baseline_manifest_path = tmp_path / "runtime_data" / "baseline_manifest.json"
    candidate_manifest_path = tmp_path / "runtime_data" / "candidate_manifest.json"
    baseline_model_path = tmp_path / "models" / "baseline.pkl"
    candidate_model_path = tmp_path / "models" / "candidate.pkl"
    baseline_model_path.parent.mkdir(parents=True, exist_ok=True)
    baseline_model_path.write_bytes(b"baseline")
    candidate_model_path.write_bytes(b"candidate")
    _write_json(
        baseline_manifest_path,
        {"version_id": "baseline_v1", "paired_control_run_id": paired_control_run_id},
    )
    _write_json(
        candidate_manifest_path,
        {"version_id": "candidate_v1", "paired_control_run_id": paired_control_run_id},
    )
    (cache_dir / "demo.pkl").write_bytes(
        pickle.dumps(
            {
                "parts_by_trader": {
                    "stable": {
                        "feature_cols": ["return_5d", "total_mv_log"],
                        "parts_X": {
                            "val": [
                                np.asarray(
                                    [
                                        [0.11, 10.0],
                                        [0.22, 20.0],
                                        [0.33, 30.0],
                                    ],
                                    dtype=float,
                                )
                            ]
                        },
                        "group_symbols": {"val": [["000001.SZ", "000002.SZ", "000003.SZ"]]},
                        "group_as_of_dates": {"val": ["2026-04-23"]},
                        "future_return_parts": {
                            "val": {
                                "5d": [np.asarray([0.01, 0.02, -0.03], dtype=float)],
                                "10d": [np.asarray([0.04, 0.05, -0.06], dtype=float)],
                            }
                        },
                        "future_max_drawdown_parts": {
                            "val": {
                                "5d": [np.asarray([0.08, 0.07, 0.02], dtype=float)],
                                "10d": [np.asarray([0.09, 0.08, 0.03], dtype=float)],
                            }
                        },
                    }
                }
            }
        )
    )

    def _fake_build_request_from_manifest(*, manifest, trader_type: str, split: str):
        model_path = baseline_model_path if manifest.get("version_id") == "baseline_v1" else candidate_model_path
        return (
            SimpleNamespace(cfg=SimpleNamespace(), encode_relevance=lambda values: [0 for _ in values], include_splits=(split,)),
            ["return_5d", "total_mv_log"],
            {"model_path": str(model_path)},
        )

    def _fake_load_model(model_path: Path):
        if Path(model_path) == baseline_model_path:
            return _FakeModel([0.90, 0.80, 0.10])
        if Path(model_path) == candidate_model_path:
            return _FakeModel([0.20, 0.70, 0.95])
        raise AssertionError(f"unexpected_model_path:{model_path}")

    def _fail_iter_ranker_groups(**_kwargs):
        raise AssertionError("cache hit should avoid ssot rebuild")

    monkeypatch.setattr(diff_tool, "_build_request_from_manifest", _fake_build_request_from_manifest)
    monkeypatch.setattr(diff_tool, "_load_model", _fake_load_model)
    monkeypatch.setattr(diff_tool, "_iter_ranker_groups", _fail_iter_ranker_groups)

    payload = diff_tool.build_selector_pair_topk_symbol_diff(
        baseline_manifest_path=baseline_manifest_path,
        candidate_manifest_path=candidate_manifest_path,
        trader_type="stable",
        split="val",
        top_k=2,
        profile_feature_cols=("return_5d", "total_mv_log"),
    )

    assert payload["dataset_stats"]["source"] == "paired_control_shared_dataset_cache"
    assert payload["dataset_stats"]["requires_ssot_rebuild"] is False
    assert payload["candidate_added_rows"][0]["symbol"] == "000003.SZ"
    assert payload["baseline_removed_rows"][0]["symbol"] == "000001.SZ"


def test_build_selector_pair_topk_symbol_diff_reuses_manifest_recorded_prequential_cache(
    tmp_path: Path,
    monkeypatch,
) -> None:
    import tools.diagnostics.build_selector_pair_top10_symbol_diff as diff_tool

    cache_root = tmp_path / "cache"
    cache_path = cache_root / "__global_content__" / "shared.pkl"
    cache_path.parent.mkdir(parents=True)
    monkeypatch.setenv("STOCK_SELECTION_SHARED_DATASET_CACHE_ROOT", str(cache_root))
    cached_parts = {
        "parts_by_trader": {
            "explorer": {
                "feature_cols": ["return_5d", "total_mv_log"],
                "parts_X": {"test": [np.asarray([[0.11, 10.0], [0.22, 20.0]], dtype=float), np.asarray([[0.31, 30.0], [0.42, 40.0]], dtype=float)]},
                "group_symbols": {"test": [["000001.SZ", "000002.SZ"], ["000003.SZ", "000004.SZ"]]},
                "group_as_of_dates": {"test": ["2026-04-23", "2026-04-30"]},
                "future_return_parts": {"test": {"5d": [np.asarray([0.01, -0.02], dtype=float), np.asarray([0.03, -0.04], dtype=float)]}},
                "future_max_drawdown_parts": {"test": {"5d": [np.asarray([0.08, 0.03], dtype=float), np.asarray([0.05, 0.02], dtype=float)]}},
            }
        }
    }
    cache_path.write_bytes(pickle.dumps(cached_parts))
    reuse = {
        "cache_run_id": "prequential_fold_01",
        "cache_identity_source": "prequential_oos",
        "group_hits": [{"cache_path": cache_path.as_posix()}],
    }
    baseline_manifest_path = tmp_path / "baseline.json"
    candidate_manifest_path = tmp_path / "candidate.json"
    baseline_model_path = tmp_path / "baseline.pkl"
    candidate_model_path = tmp_path / "candidate.pkl"
    baseline_model_path.write_bytes(b"baseline")
    candidate_model_path.write_bytes(b"candidate")
    metadata = {"ic_ir_summary": {"explorer": {"window_start": "2026-04-23", "window_end": "2026-04-23"}}}
    _write_json(baseline_manifest_path, {"version_id": "baseline", "shared_dataset_build_reuse": reuse, "metadata": metadata})
    _write_json(candidate_manifest_path, {"version_id": "candidate", "shared_dataset_build_reuse": reuse, "metadata": metadata})

    def _fake_build_request_from_manifest(*, manifest, trader_type: str, split: str):
        model_path = baseline_model_path if manifest["version_id"] == "baseline" else candidate_model_path
        return SimpleNamespace(cfg=SimpleNamespace(), encode_relevance=lambda values: [0 for _ in values]), ["return_5d", "total_mv_log"], {"model_path": str(model_path)}

    monkeypatch.setattr(diff_tool, "_build_request_from_manifest", _fake_build_request_from_manifest)
    monkeypatch.setattr(diff_tool, "_load_model", lambda path: _FakeModel([0.9, 0.1]) if Path(path) == baseline_model_path else _FakeModel([0.1, 0.9]))
    monkeypatch.setattr(diff_tool, "_iter_ranker_groups", lambda **_kwargs: (_ for _ in ()).throw(AssertionError("cache hit should avoid ssot rebuild")))

    payload = diff_tool.build_selector_pair_topk_symbol_diff(
        baseline_manifest_path=baseline_manifest_path,
        candidate_manifest_path=candidate_manifest_path,
        trader_type="explorer",
        split="test",
        top_k=1,
        profile_feature_cols=(),
    )

    assert payload["dataset_stats"]["source"] == "manifest_recorded_prequential_global_content"
    assert payload["dataset_stats"]["cache_path"] == cache_path.as_posix()
    assert payload["dataset_stats"]["group_count"] == 1
    assert payload["dataset_stats"]["exact_split_window"] == {"start": "2026-04-23", "end": "2026-04-23"}


def test_build_selector_pair_topk_symbol_diff_projects_candidate_feature_superset(
    tmp_path: Path,
    monkeypatch,
) -> None:
    import tools.diagnostics.build_selector_pair_top10_symbol_diff as diff_tool

    baseline_manifest_path = tmp_path / "runtime_data" / "baseline_manifest.json"
    candidate_manifest_path = tmp_path / "runtime_data" / "candidate_manifest.json"
    baseline_model_path = tmp_path / "models" / "baseline.pkl"
    candidate_model_path = tmp_path / "models" / "candidate.pkl"
    baseline_model_path.parent.mkdir(parents=True, exist_ok=True)
    baseline_model_path.write_bytes(b"baseline")
    candidate_model_path.write_bytes(b"candidate")
    _write_json(baseline_manifest_path, {"version_id": "baseline_v1"})
    _write_json(candidate_manifest_path, {"version_id": "candidate_v7"})

    def _fake_build_request_from_manifest(*, manifest, trader_type: str, split: str):
        if manifest.get("version_id") == "baseline_v1":
            model_path = baseline_model_path
            feature_cols = ["return_5d", "total_mv_log"]
        else:
            model_path = candidate_model_path
            feature_cols = ["return_5d", "total_mv_log", "sector_heat_resonance_score"]
        return (
            SimpleNamespace(cfg=SimpleNamespace(), encode_relevance=lambda values: [0 for _ in values], include_splits=(split,)),
            feature_cols,
            {"model_path": str(model_path)},
        )

    def _fake_load_model(model_path: Path):
        if Path(model_path) == baseline_model_path:
            return _ShapeCheckingModel([0.90, 0.80, 0.10], expected_feature_count=2)
        if Path(model_path) == candidate_model_path:
            return _ShapeCheckingModel([0.20, 0.70, 0.95], expected_feature_count=3)
        raise AssertionError(f"unexpected_model_path:{model_path}")

    def _fake_iter_ranker_groups(*, request, split: str, max_groups, max_symbols_per_day):
        assert split == "val"
        group = {
            "as_of_date": "2026-04-23",
            "split": "val",
            "X": np.asarray(
                [
                    [0.11, 10.0, 0.51],
                    [0.22, 20.0, 0.52],
                    [0.33, 30.0, 0.53],
                ],
                dtype=float,
            ),
            "symbols": ["000001.SZ", "000002.SZ", "000003.SZ"],
            "future_returns_by_horizon": {
                "5d": np.asarray([0.01, 0.02, -0.03], dtype=float),
            },
            "future_max_drawdowns_by_horizon": {},
        }
        return iter([group]), {"success": True, "source": "fake"}

    monkeypatch.setattr(diff_tool, "_build_request_from_manifest", _fake_build_request_from_manifest)
    monkeypatch.setattr(diff_tool, "_load_model", _fake_load_model)
    monkeypatch.setattr(diff_tool, "_iter_ranker_groups", _fake_iter_ranker_groups)

    payload = diff_tool.build_selector_pair_topk_symbol_diff(
        baseline_manifest_path=baseline_manifest_path,
        candidate_manifest_path=candidate_manifest_path,
        trader_type="stable",
        split="val",
        top_k=2,
        profile_feature_cols=("return_5d", "sector_heat_resonance_score"),
    )

    assert payload["metadata"]["feature_matrix_source"] == "candidate_feature_superset"
    assert payload["metadata"]["baseline_feature_count"] == 2
    assert payload["metadata"]["candidate_feature_count"] == 3
    assert payload["candidate_added_rows"][0]["symbol"] == "000003.SZ"
    assert payload["candidate_added_rows"][0]["profile_features"]["sector_heat_resonance_score"] == 0.53
