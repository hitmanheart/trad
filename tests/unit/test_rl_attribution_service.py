"""
文件路径：tests/unit/test_rl_attribution_service.py
文件名：test_rl_attribution_service.py
文件职责：保护 RL 归因只读摘要的最小契约，避免后续长出第二套重型 RL 报告或重算正式指标。
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any, get_type_hints

from zservices.preflight import rl_attribution_service
from zservices.preflight.rl_attribution_service import generate_rl_attribution


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _require_mapping(value: object) -> Mapping[str, object]:
    assert isinstance(value, Mapping)
    return value


def test_rl_attribution_keeps_typed_payload_boundary() -> None:
    hints = get_type_hints(generate_rl_attribution)
    assert hints["return"] is rl_attribution_service.RlAttributionPayload


def test_formal_evidence_summary_uses_current_resolver_payload_without_reopening(
    tmp_path: Path,
    monkeypatch,
) -> None:
    from zservices.preflight import formal_evidence_summary_service

    monkeypatch.chdir(tmp_path)
    artifact_path = Path("runtime_data/replay/offline_eval_reports/current.json")
    _write_json(artifact_path, {"identity": "changed-after-validation"})
    _write_json(
        Path("runtime_data/trading_plan_offline_eval_last.json"),
        {"identity": "retired_global"},
    )
    validated_payload = {"identity": "validated", "window_end": "2026-02-06"}
    monkeypatch.setattr(
        "zservices.trading.trading_plan_generation_service.resolve_current_research_fair25d_evidence",
        lambda **_kwargs: {
            "status": "ok",
            "offline_eval_report_path": artifact_path.as_posix(),
            "offline_eval_payload": validated_payload,
        },
    )

    for input_root in (Path("runtime_data"), tmp_path / "runtime_data"):
        paths, raw_inputs = formal_evidence_summary_service._load_formal_evidence_summary_inputs(input_root)
        assert paths["trading_plan_offline_eval"] == artifact_path
        assert raw_inputs["offline_eval"] == validated_payload


def test_generate_rl_attribution_builds_minimal_summary_and_writes_history(tmp_path: Path) -> None:
    input_root = tmp_path / "runtime_data"
    output_root = input_root

    _write_json(
        input_root / "trading_plan_offline_eval_last.json",
        {
            "generated_at": "2026-04-03T10:00:00+00:00",
            "window_end": "2026-04-03",
            "results": {
                "stable__60": {
                    "trader_type": "stable",
                    "horizon": 60,
                    "window_start": "2026-01-01",
                    "window_end": "2026-04-03",
                    "plan_coverage_ratio": 0.91,
                    "candidate": {"metrics": {"success": True, "total_return": 0.08, "sharpe_ratio": 1.0, "max_drawdown": -0.09, "win_rate": 0.55, "profit_factor": 1.3, "trade_count": 9}},
                    "candidate_governed": {"metrics": {"success": False, "reason": "governed_missing"}},
                    "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.03, "sharpe_ratio": 0.4, "max_drawdown": -0.12, "win_rate": 0.5, "profit_factor": 1.1, "trade_count": 9}}},
                }
            },
        },
    )
    _write_json(
        input_root / "promotion_evidence_last.json",
        {
            "generated_at": "2026-04-03T10:05:00+00:00",
            "summary": {"traders_total": 4, "traders_with_governed": 1, "avg_gov_minus_cand_ret": 0.01},
            "recommendation": {
                "status": "pending_review",
                "decision": "continue_observe",
                "reason": "needs_more_real_windows",
                "blockers": ["real_windows_not_enough"],
            },
            "profitability_gate": {"status": "pass", "reason": "candidate_beats_equal_weight"},
            "execution_sanity": {
                "status": "warn",
                "summary": {"orders_total": 10, "orders_rejected": 1, "cash_constrained_partial_fill": 0},
                "by_trader": {
                    "stable": {
                        "status": "warn",
                        "reason": "cash_constrained",
                        "orders": {"total": 10, "rejected": 1, "cash_constrained_partial_fill": 0, "rejected_ratio": 0.1},
                    }
                },
            },
            "rows": [
                {
                    "trader_type": "stable",
                    "horizon_used": 60,
                    "cand_ret": 0.08,
                    "eq_ret": 0.03,
                    "cand_minus_eq_ret": 0.05,
                    "reason": "candidate_beats_equal_weight",
                }
            ],
        },
    )
    _write_json(
        input_root / "stock_selection_quality_last.json",
        {
            "as_of_date": "2026-04-03",
            "source": "candidate_history_live_scores",
            "by_trader": {
                "stable": {
                    "rank_ic_by_horizon": {
                        "20d": {"ic_ir": 0.31, "rank_ic_mean": 0.05},
                        "10d": {"ic_ir": 0.28, "rank_ic_mean": 0.04},
                    },
                    "ic_decay_summary": "20d=0.05 | 10d=0.04",
                }
            },
        },
    )
    _write_json(
        input_root / "stock_selection_quality_regime_slice_last.json",
        {
            "as_of_date": "2026-04-03",
            "slice_rows": [
                {"trader_type": "stable", "horizon": "20d", "slice_kind": "market_env_probability_top1", "slice_value": "trend_up", "ic_ir": 0.52, "rank_ic_mean": 0.07},
                {"trader_type": "stable", "horizon": "20d", "slice_kind": "market_env_probability_top1", "slice_value": "trend_down", "ic_ir": -0.12, "rank_ic_mean": -0.01},
            ],
        },
    )
    _write_json(
        input_root / "review" / "review_case_pack_last.json",
        {"case_meta": {"as_of_date": "2026-04-03", "source_lane": "real"}},
    )

    payload = generate_rl_attribution(input_root=input_root, output_root=output_root, write=True)

    assert payload["status"] == "ok"
    assert payload["read_only"] is True
    assert payload["window_end"] == "2026-04-03"
    assert payload["evidence_channels"]["formal_current"]["status"] == "unavailable"
    assert payload["evidence_channels"]["policy_raw_seat_local"]["status"] == "unavailable"
    offline_eval = _require_mapping(payload["formal_evidence_summary"].get("offline_eval"))
    offline_eval_by_trader = _require_mapping(offline_eval.get("by_trader"))
    stable_offline_eval = _require_mapping(offline_eval_by_trader.get("stable"))
    stable_candidate = _require_mapping(stable_offline_eval.get("candidate"))
    assert stable_candidate.get("total_return") == 0.08
    assert payload["by_trader"]["stable"]["selection_quality_summary"]["status"] == "supportive"
    assert payload["by_trader"]["stable"]["execution_quality_summary"]["status"] == "insufficient_data"
    assert payload["by_trader"]["stable"]["regime_slice_summary"]["best_slice"]["slice_value"] == "trend_up"
    assert payload["root_cause_priority"][0]["code"] == "evidence_still_incomplete"
    assert (output_root / "rl_attribution_last.json").exists()
    assert len(list((output_root / "rl_attribution_history").glob("*.json"))) == 1


def test_generate_rl_attribution_marks_partial_when_core_inputs_missing(tmp_path: Path) -> None:
    input_root = tmp_path / "runtime_data"
    output_root = input_root

    _write_json(
        input_root / "stock_selection_quality_last.json",
        {"as_of_date": "2026-04-03", "source": "candidate_history_live_scores", "by_trader": {}},
    )

    payload = generate_rl_attribution(input_root=input_root, output_root=output_root, write=True)

    assert payload["status"] == "partial_missing_inputs"
    assert payload["missing_inputs"] == ["offline_eval", "promotion_evidence"]
    assert set(payload["evidence_channels"]) == {"formal_current", "policy_raw_seat_local"}
    assert payload["by_trader"]["stable"]["selection_quality_summary"]["status"] in {"missing", "mixed"}
    assert (output_root / "rl_attribution_last.json").exists()
