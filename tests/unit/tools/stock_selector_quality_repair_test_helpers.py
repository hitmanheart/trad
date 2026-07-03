"""
文件路径：tests/unit/tools/stock_selector_quality_repair_test_helpers.py
文件名：stock_selector_quality_repair_test_helpers.py
文件职责：提供 test_run_stock_selector_quality_repair.py 复用的测试 fixture/helper，保持测试主文件聚焦断言。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _write_priority_rootcause(
    runtime_dir: Path,
    *,
    trader_type: str,
    weighted_top10_avg_return: float,
    reason: str,
    blocking_horizons: list[str] | None = None,
) -> dict:
    payload = {
        "quality_section": {
            "upstream_selection_repair_priority": {
                "status": "ready",
                "priority_rows": [
                    {
                        "trader_type": trader_type,
                        "priority_tier": "high",
                        "blocking_horizons": list(blocking_horizons or ["20d", "60d"]),
                        "weighted_top10_avg_return": float(weighted_top10_avg_return),
                        "reason": reason,
                    }
                ],
            }
        }
    }
    _write_json(runtime_dir / "review" / "fix_jiaqiang_stage1_rootcause_last.json", payload)
    return payload


def _write_priority_rootcause_rows(runtime_dir: Path, rows: list[dict[str, Any]]) -> dict[str, Any]:
    payload = {
        "quality_section": {
            "upstream_selection_repair_priority": {
                "status": "ready",
                "summary_line": "先修=explorer/opportunistic/trend",
                "priority_rows": rows,
            }
        }
    }
    _write_json(runtime_dir / "review" / "fix_jiaqiang_stage1_rootcause_last.json", payload)
    return payload


def _quality_by_horizon(trader_type: str, returns: dict[str, float]) -> dict:
    return {
        "by_trader": {
            trader_type: {
                "topk_quality_by_horizon": {
                    horizon: {"avg_return": float(value)}
                    for horizon, value in returns.items()
                }
            }
        }
    }


def _write_quality_history(
    runtime_dir: Path,
    name: str,
    *,
    trader_type: str,
    returns: dict[str, float],
) -> str:
    rel_path = f"runtime_data/stock_selection_quality_history/{name}"
    _write_json(
        runtime_dir / "stock_selection_quality_history" / name,
        _quality_by_horizon(trader_type, returns),
    )
    return rel_path


def _paired_quality_record(
    *,
    run_id: str,
    paired_control_run_id: str,
    paired_control_role: str,
    quality_history_path: str,
    trader_type: str | None = None,
    feature_scope_experiment: str = "",
    label_domain_experiment: str = "",
    generated_at: str = "",
    weighted_total_score: float | None = None,
    weighted_top10_avg_return: float | None = None,
    record_status: str = "",
    reference_kind: str = "",
    research_only_label_domain_experiment: str = "",
    can_support_formal_adopt: bool | None = None,
) -> dict[str, Any]:
    record: dict[str, Any] = {
        "run_id": run_id,
        "paired_control_run_id": paired_control_run_id,
        "paired_control_role": paired_control_role,
        "stock_selection_quality_history_path": quality_history_path,
    }
    if generated_at:
        record["generated_at"] = generated_at
    if record_status:
        record["record_status"] = record_status
    if reference_kind:
        record["reference_kind"] = reference_kind
    if can_support_formal_adopt is not None:
        record["can_support_formal_adopt"] = bool(can_support_formal_adopt)
    if trader_type and paired_control_role != "baseline_shared":
        record["target_traders"] = [trader_type]
    if feature_scope_experiment:
        record["feature_scope_experiment"] = feature_scope_experiment
    if label_domain_experiment:
        record["label_domain_experiment"] = label_domain_experiment
        record["trader_label_domain_experiment"] = label_domain_experiment
    if research_only_label_domain_experiment:
        record["research_only_label_domain_experiment"] = research_only_label_domain_experiment
    if trader_type and (weighted_total_score is not None or weighted_top10_avg_return is not None):
        score_row: dict[str, Any] = {"trader_type": trader_type}
        if weighted_total_score is not None:
            score_row["weighted_total_score"] = float(weighted_total_score)
        if weighted_top10_avg_return is not None:
            score_row["weighted_top10_avg_return"] = float(weighted_top10_avg_return)
        record["final_score_layer"] = {"by_trader": [score_row]}
    return record


def _priority_repair_matrix(
    *,
    trader_type: str,
    pending: list[dict[str, Any]],
    records: list[dict[str, Any]],
    current_scope: str = "shared_scope_all_traders",
) -> dict[str, Any]:
    return {
        "current_production": {"feature_scope_by_trader": {trader_type: current_scope}},
        "pending_review_experiments": pending,
        "experiment_records": records,
    }


def _build_priority_repair_scope_delta_plan(
    repair_tool,
    *,
    runtime_dir: Path,
    trader_type: str,
    as_of_date: str,
    rootcause_weighted_top10_avg_return: float,
    rootcause_reason: str,
    baseline_returns: dict[str, float],
    candidate_returns: dict[str, float],
    candidate_run_id: str,
    baseline_run_id: str,
    paired_control_run_id: str,
    feature_scope_experiment: str,
    paired_control_role: str,
) -> dict[str, Any]:
    rootcause_payload = _write_priority_rootcause(
        runtime_dir,
        trader_type=trader_type,
        weighted_top10_avg_return=rootcause_weighted_top10_avg_return,
        reason=rootcause_reason,
    )
    baseline_quality_path = _write_quality_history(
        runtime_dir,
        f"{baseline_run_id}.json",
        trader_type=trader_type,
        returns=baseline_returns,
    )
    candidate_quality_path = _write_quality_history(
        runtime_dir,
        f"{candidate_run_id}.json",
        trader_type=trader_type,
        returns=candidate_returns,
    )
    candidate_record = _paired_quality_record(
        run_id=candidate_run_id,
        feature_scope_experiment=feature_scope_experiment,
        paired_control_run_id=paired_control_run_id,
        paired_control_role=paired_control_role,
        trader_type=trader_type,
        quality_history_path=candidate_quality_path,
    )
    matrix = _priority_repair_matrix(
        trader_type=trader_type,
        pending=[candidate_record],
        records=[
            _paired_quality_record(
                run_id=baseline_run_id,
                paired_control_run_id=paired_control_run_id,
                paired_control_role="baseline_shared",
                quality_history_path=baseline_quality_path,
            ),
            candidate_record,
        ],
    )
    return repair_tool._build_priority_repair_plan(
        runtime_dir=runtime_dir,
        as_of_date=as_of_date,
        rootcause_payload=rootcause_payload,
        factor_matrix_payload=matrix,
    )


def _build_positive_research_only_label_delta_plan(
    repair_tool,
    *,
    runtime_dir: Path,
    trader_type: str,
    as_of_date: str,
    label_domain_experiment: str,
    paired_control_role: str,
    paired_control_run_id: str,
    rootcause_weighted_top10_avg_return: float,
    rootcause_reason: str,
    baseline_returns: dict[str, float],
    candidate_returns: dict[str, float],
    baseline_weighted_total_score: float,
    baseline_weighted_top10_avg_return: float,
    candidate_weighted_total_score: float,
    candidate_weighted_top10_avg_return: float,
    baseline_run_id: str | None = None,
    candidate_run_id: str | None = None,
) -> dict[str, Any]:
    rootcause_payload = _write_priority_rootcause(
        runtime_dir,
        trader_type=trader_type,
        weighted_top10_avg_return=rootcause_weighted_top10_avg_return,
        reason=rootcause_reason,
    )
    baseline_run_id = str(baseline_run_id or f"baseline_run_{trader_type}_pos")
    candidate_run_id = str(candidate_run_id or f"candidate_run_{trader_type}_pos")
    baseline_quality_path = _write_quality_history(
        runtime_dir,
        f"baseline_{trader_type}_pos.json",
        trader_type=trader_type,
        returns=baseline_returns,
    )
    candidate_quality_path = _write_quality_history(
        runtime_dir,
        f"candidate_{trader_type}_pos.json",
        trader_type=trader_type,
        returns=candidate_returns,
    )
    candidate_record = _paired_quality_record(
        run_id=candidate_run_id,
        label_domain_experiment=label_domain_experiment,
        research_only_label_domain_experiment=label_domain_experiment,
        record_status="research_only_tested_pending_review",
        reference_kind="paired_control_research_only_reference",
        can_support_formal_adopt=False,
        paired_control_run_id=paired_control_run_id,
        paired_control_role=paired_control_role,
        trader_type=trader_type,
        quality_history_path=candidate_quality_path,
        weighted_total_score=candidate_weighted_total_score,
        weighted_top10_avg_return=candidate_weighted_top10_avg_return,
    )
    matrix = _priority_repair_matrix(
        trader_type=trader_type,
        pending=[candidate_record],
        records=[
            _paired_quality_record(
                run_id=baseline_run_id,
                record_status="retrained_reference",
                paired_control_run_id=paired_control_run_id,
                paired_control_role="baseline_shared",
                trader_type=trader_type,
                quality_history_path=baseline_quality_path,
                weighted_total_score=baseline_weighted_total_score,
                weighted_top10_avg_return=baseline_weighted_top10_avg_return,
            ),
            candidate_record,
        ],
    )
    return repair_tool._build_priority_repair_plan(
        runtime_dir=runtime_dir,
        as_of_date=as_of_date,
        rootcause_payload=rootcause_payload,
        factor_matrix_payload=matrix,
    )


def _prepare_selector_repair_runtime(
    tmp_path: Path,
    *,
    quality_payload: dict | None = None,
    factor_governance_payload: dict | None = None,
    promotion_gate: dict | None = None,
) -> tuple[Path, Path]:
    runtime_dir = tmp_path / "runtime_data"
    model_dir = tmp_path / "models"
    model_dir.mkdir(parents=True, exist_ok=True)
    _write_json(runtime_dir / "stock_selection_quality_last.json", quality_payload or {"by_trader": {}})
    _write_json(runtime_dir / "stock_selection_quality_weekly_rollup_last.json", {"status": "ok"})
    _write_json(
        runtime_dir / "stock_selection_factor_governance_last.json",
        factor_governance_payload or {"status": "ok", "group_rollups": []},
    )
    _write_json(
        runtime_dir / "promotion_evidence_last.json",
        {"profitability_gate": promotion_gate or {"status": "pass", "reason": "ok"}},
    )
    return runtime_dir, model_dir


def _run_selector_repair(repair_tool, *, runtime_dir: Path, model_dir: Path, **overrides: Any) -> dict:
    params: dict[str, Any] = {
        "runtime_dir": runtime_dir,
        "model_dir": model_dir,
        "as_of_date": "2026-04-23",
        "trader_types": ["stable", "trend", "opportunistic", "explorer"],
        "refresh_training_manifest_snapshot": False,
        "manifest_path": None,
        "run_retrain": False,
        "auto_adopt": False,
        "env_tag": "global",
        "note": "demo",
        "write": False,
    }
    params.update(overrides)
    return repair_tool.run_stock_selector_quality_repair(**params)


def _successful_retrain_result(
    *,
    training_profile_id: str = "profile_demo",
    paired_control_run_id: str = "",
    paired_control_role: str = "",
    **extra: object,
) -> dict:
    payload = {
        "success": True,
        "manifest_path": "runtime_data/stock_selection_lgbm_ranker/demo.json",
        "training_profile_id": training_profile_id,
        "stock_selection_quality_snapshot_path": "runtime_data/stock_selection_quality_last.json",
        "stock_selection_quality_frozen_snapshot_path": "runtime_data/stock_selection_quality_history/demo.json",
        "stock_selection_quality_history_path": "runtime_data/stock_selection_quality_history/demo.json",
        "stock_selection_quality_summary_by_trader": {},
        "models": [],
    }
    if paired_control_run_id:
        payload["paired_control_run_id"] = paired_control_run_id
    if paired_control_role:
        payload["paired_control_role"] = paired_control_role
    payload.update(extra)
    return payload


def _run_paired_control_retrain_case(
    repair_tool,
    tmp_path: Path,
    monkeypatch,
    *,
    paired_control_run_id: str,
    paired_control_role: str,
    baseline_trader_types: tuple[str, ...],
    training_profile_id: str,
    label_spec_overrides_by_trader: dict[str, Any] | None = None,
    feature_scope_spec_by_trader: dict[str, Any] | None = None,
) -> tuple[dict, dict[str, object]]:
    runtime_dir, model_dir = _prepare_selector_repair_runtime(tmp_path)
    _write_paired_control_baseline_record(
        runtime_dir,
        paired_control_run_id=paired_control_run_id,
        trader_types=baseline_trader_types,
    )
    captured: dict[str, object] = {}

    def _fake_retrain(**kwargs):  # noqa: ANN003
        captured.update(kwargs)
        return _successful_retrain_result(
            training_profile_id=training_profile_id,
            paired_control_run_id=paired_control_run_id,
            paired_control_role=paired_control_role,
        )

    monkeypatch.setattr(repair_tool, "_run_lgbm_retrain", _fake_retrain)

    overrides: dict[str, Any] = {
        "as_of_date": "2026-04-15",
        "trader_types": ["stable", "trend", "opportunistic", "explorer"],
        "run_retrain": True,
        "retrain_paired_control_run_id": paired_control_run_id,
        "retrain_paired_control_role": paired_control_role,
    }
    if label_spec_overrides_by_trader is not None:
        overrides["retrain_label_spec_overrides_by_trader"] = label_spec_overrides_by_trader
    if feature_scope_spec_by_trader is not None:
        overrides["retrain_feature_scope_spec_by_trader"] = feature_scope_spec_by_trader

    out = _run_selector_repair(
        repair_tool,
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        **overrides,
    )
    return out, captured


def _run_label_domain_experiment_retrain(
    tmp_path: Path,
    monkeypatch,
    *,
    experiment_code: str,
    paired_control_run_id: str,
    training_profile_id: str,
) -> tuple[dict, dict[str, object]]:
    import tools.run_stock_selector_quality_repair as repair_tool

    runtime_dir, model_dir = _prepare_selector_repair_runtime(tmp_path)
    _write_paired_control_baseline_record(runtime_dir, paired_control_run_id=paired_control_run_id)
    captured: dict[str, object] = {}

    def _fake_retrain(**kwargs):  # noqa: ANN003
        captured.update(kwargs)
        return _successful_retrain_result(
            training_profile_id=training_profile_id,
            paired_control_run_id=paired_control_run_id,
            paired_control_role="stable_label_only_delta",
            training_parameter_snapshot={
                "label_spec_overrides_by_trader": dict(kwargs.get("label_spec_overrides_by_trader") or {}),
            },
        )

    monkeypatch.setattr(repair_tool, "_run_lgbm_retrain", _fake_retrain)

    out = _run_selector_repair(
        repair_tool,
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        run_retrain=True,
        retrain_trader_label_domain_experiment=experiment_code,
        retrain_paired_control_run_id=paired_control_run_id,
    )
    return out, captured


def _run_label_domain_preset_retrain_case(
    repair_tool,
    tmp_path: Path,
    monkeypatch,
    *,
    preset_argument: str,
    experiment_code: str,
    paired_control_run_id: str,
    baseline_trader_types: tuple[str, ...],
    training_profile_id: str,
    as_of_date: str = "2026-04-21",
    retrain_extra: dict[str, object] | None = None,
) -> tuple[dict, dict[str, object]]:
    runtime_dir, model_dir = _prepare_selector_repair_runtime(tmp_path)
    _write_paired_control_baseline_record(
        runtime_dir,
        paired_control_run_id=paired_control_run_id,
        trader_types=baseline_trader_types,
    )
    captured: dict[str, object] = {}

    def _fake_retrain(**kwargs):  # noqa: ANN003
        captured.update(kwargs)
        overrides = dict(kwargs.get("label_spec_overrides_by_trader") or {})
        return _successful_retrain_result(
            training_profile_id=training_profile_id,
            paired_control_run_id=str(kwargs.get("paired_control_run_id") or paired_control_run_id),
            paired_control_role=str(kwargs.get("paired_control_role") or ""),
            label_spec_overrides_by_trader=overrides,
            training_parameter_snapshot={
                "sample_time_decay_half_life_days": kwargs.get("sample_time_decay_half_life_days"),
                "label_spec_overrides_by_trader": overrides,
            },
            **dict(retrain_extra or {}),
        )

    monkeypatch.setattr(repair_tool, "_run_lgbm_retrain", _fake_retrain)

    out = _run_selector_repair(
        repair_tool,
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date=as_of_date,
        trader_types=["stable", "trend", "opportunistic", "explorer"],
        run_retrain=True,
        retrain_paired_control_run_id=paired_control_run_id,
        **{preset_argument: experiment_code},
    )
    return out, captured


def _run_research_only_label_domain_preset_case(
    repair_tool,
    tmp_path: Path,
    monkeypatch,
    *,
    experiment_code: str,
    paired_control_run_id: str,
    baseline_trader_types: tuple[str, ...],
    training_profile_id: str,
    as_of_date: str = "2026-04-23",
) -> tuple[dict, dict[str, object]]:
    runtime_dir, model_dir = _prepare_selector_repair_runtime(tmp_path)
    _write_paired_control_baseline_record(
        runtime_dir,
        paired_control_run_id=paired_control_run_id,
        trader_types=baseline_trader_types,
    )
    captured: dict[str, object] = {}

    def _fake_retrain(**kwargs):  # noqa: ANN003
        captured.update(kwargs)
        overrides = dict(kwargs.get("label_spec_overrides_by_trader") or {})
        return _successful_retrain_result(
            training_profile_id=training_profile_id,
            paired_control_run_id=paired_control_run_id,
            paired_control_role=str(kwargs.get("paired_control_role") or ""),
            training_parameter_snapshot={
                "allow_experimental_research_label_families": kwargs.get(
                    "allow_experimental_research_label_families"
                ),
                "label_spec_overrides_by_trader": overrides,
            },
        )

    monkeypatch.setattr(repair_tool, "_run_lgbm_retrain", _fake_retrain)

    out = _run_selector_repair(
        repair_tool,
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date=as_of_date,
        trader_types=["stable", "trend", "opportunistic", "explorer"],
        run_retrain=True,
        retrain_research_trader_label_domain_experiment=experiment_code,
        retrain_paired_control_run_id=paired_control_run_id,
    )
    return out, captured


def _assert_research_only_label_domain_blocks_auto_adopt(
    repair_tool,
    tmp_path: Path,
    *,
    experiment_code: str,
    paired_control_run_id: str,
) -> None:
    import pytest

    runtime_dir, model_dir = _prepare_selector_repair_runtime(tmp_path)

    with pytest.raises(ValueError, match="research_only_label_domain_experiment_cannot_auto_adopt"):
        _run_selector_repair(
            repair_tool,
            runtime_dir=runtime_dir,
            model_dir=model_dir,
            as_of_date="2026-04-23",
            trader_types=["stable", "trend", "opportunistic", "explorer"],
            auto_adopt=True,
            retrain_research_trader_label_domain_experiment=experiment_code,
            retrain_paired_control_run_id=paired_control_run_id,
        )


def _assert_stable_label_domain_delta(
    *,
    out: dict,
    captured: dict[str, object],
    experiment_code: str,
    expected_label_family: str,
) -> None:
    raw_overrides = captured.get("label_spec_overrides_by_trader")
    overrides = dict(raw_overrides) if isinstance(raw_overrides, dict) else {}
    assert list(overrides.keys()) == ["stable"]
    assert overrides["stable"]["label_family"] == expected_label_family
    assert out["inputs"]["retrain_paired_control_role"] == "stable_label_only_delta"
    assert out["experiment_accounting"]["trader_label_domain_experiment"] == experiment_code
    assert out["paired_control_plan"]["target_traders"] == ["stable"]


def _write_paired_control_baseline_record(
    runtime_dir: Path,
    *,
    paired_control_run_id: str,
    trader_types: tuple[str, ...] = ("stable",),
) -> None:
    baseline_manifest_path = (
        runtime_dir / "stock_selection_lgbm_ranker" / f"2026-04-13_lgbm_ranker_manifest__{paired_control_run_id}.json"
    )
    baseline_quality_path = runtime_dir / "stock_selection_quality_history" / f"{paired_control_run_id}__baseline.json"
    _write_json(baseline_manifest_path, {"as_of_date": "2026-04-13", "models": []})
    _write_json(
        baseline_quality_path,
        {
            "by_trader": {
                trader_type: {"topk_quality_by_horizon": {"20d": {"avg_return": 0.01}}}
                for trader_type in trader_types
            }
        },
    )
    matrix_path = runtime_dir / "stock_selector_factor_matrix.json"
    matrix_payload = json.loads(matrix_path.read_text(encoding="utf-8")) if matrix_path.exists() else {}
    records = list(matrix_payload.get("experiment_records") or []) if isinstance(matrix_payload, dict) else []
    records = [
        record
        for record in records
        if not (
            isinstance(record, dict)
            and str(record.get("paired_control_run_id") or "") == paired_control_run_id
            and str(record.get("paired_control_role") or "") == "baseline_shared"
        )
    ]
    records.append(
        {
            "run_id": f"{paired_control_run_id}__baseline",
            "paired_control_run_id": paired_control_run_id,
            "paired_control_role": "baseline_shared",
            "record_status": "retrained_reference",
            "manifest_path": baseline_manifest_path.as_posix(),
            "stock_selection_quality_history_path": baseline_quality_path.as_posix(),
            "final_score_layer": {"ranking": list(trader_types)},
        }
    )
    _write_json(
        matrix_path,
        {
            **(matrix_payload if isinstance(matrix_payload, dict) else {}),
            "experiment_records": records,
        },
    )


def _assert_stable_label_domain_preset(
    *,
    tmp_path: Path,
    monkeypatch,
    experiment_code: str,
    paired_control_run_id: str,
    training_profile_id: str,
    expected_label_family: str,
) -> None:
    from tools.stock_selector_quality_repair_presets import _TRADER_LABEL_DOMAIN_PRIORITY_PRESETS

    out, captured = _run_label_domain_experiment_retrain(
        tmp_path,
        monkeypatch,
        experiment_code=experiment_code,
        paired_control_run_id=paired_control_run_id,
        training_profile_id=training_profile_id,
    )
    _assert_stable_label_domain_delta(
        out=out,
        captured=captured,
        experiment_code=experiment_code,
        expected_label_family=expected_label_family,
    )
    assert "stable" not in _TRADER_LABEL_DOMAIN_PRIORITY_PRESETS


