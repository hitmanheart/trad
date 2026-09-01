"""
文件路径：tests/unit/zservices/test_promotion_evidence_service.py
文件名：test_promotion_evidence_service.py
主要功能/职责：回归保护：PromotionEvidence 证据生成应基于本地 SSOT，可回放且不依赖 Web/DI。
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path


def _dict_from(value: object) -> dict[object, object]:
    return value if isinstance(value, dict) else {}


def _dict_get(src: object, key: object) -> dict[object, object]:
    value = _dict_from(src).get(key)
    return value if isinstance(value, dict) else {}


def _list_get(src: object, key: object) -> list[object]:
    value = _dict_from(src).get(key)
    return value if isinstance(value, list) else []


def _dict_rows_get(src: object, key: object) -> list[dict[object, object]]:
    return [row for row in _list_get(src, key) if isinstance(row, dict)]


def _num_or_zero(value: object) -> float:
    return float(value) if isinstance(value, int | float | str) else 0.0


def _int_or_zero(value: object) -> int:
    return int(value) if isinstance(value, int | float | str) else 0


def _string_list(value: object) -> list[str]:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        return []
    return [str(item) for item in value]


def test_humanize_rejection_reason_category_labels_are_business_readable() -> None:
    from zservices.trading.promotion_evidence_service import humanize_rejection_reason_category

    assert humanize_rejection_reason_category("price_limit") == "涨跌停价格限制"
    assert humanize_rejection_reason_category("t_plus_1") == "T+1 锁仓不可卖"
    assert humanize_rejection_reason_category("cash") == "资金不足/现金受限"



def test_describe_execution_sanity_scope_caption_distinguishes_window_execution_from_daily_plan() -> None:
    from zservices.trading.promotion_evidence_service import describe_execution_sanity_scope_caption

    text = describe_execution_sanity_scope_caption()
    assert "离线评估窗口" in text
    assert "交易计划事实" in text

import pytest


def _write_json(path: Path, obj: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _mk_offline_eval_report(
    *,
    window_end: str,
    cand: float,
    eq: float,
    gov: float,
    evidence_mode: str | None = None,
    plan_root: str | None = None,
) -> dict:
    # Minimal shape required by PromotionEvidence (results + window_end).
    def _row() -> dict:
        return {
            "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": eq}}},
            "candidate": {"metrics": {"success": True, "total_return": cand}},
            "candidate_governed": {"metrics": {"success": True, "total_return": gov}},
        }

    out: dict = {
        "run_id": f"offline_eval_{window_end}",
        "generated_at": "2026-01-11T00:00:00+00:00",
        "window_end": window_end,
        "results": {},
    }
    if evidence_mode is not None or plan_root is not None:
        out["inputs"] = {}
        if evidence_mode is not None:
            out["inputs"]["evidence_mode"] = str(evidence_mode)
        if plan_root is not None:
            out["inputs"]["plan_root"] = str(plan_root)
        if plan_root == "reports/trader_plans" or (plan_root is None and evidence_mode != "backfill"):
            out["inputs"]["artifact_identity"] = "formal_official_historical"
        elif plan_root and "held_action_replay_sandboxes" in str(plan_root):
            out["inputs"]["artifact_identity"] = "research_sandbox"
        elif evidence_mode == "backfill":
            out["inputs"]["artifact_identity"] = "research_scoped"
    elif evidence_mode is None and plan_root is None:
        out["inputs"] = {"artifact_identity": "formal_official_historical"}
    for h in (20, 60):
        out["results"][f"stable__{h}"] = _row()
        out["results"][f"trend__{h}"] = _row()
    return out


def test_promotion_evidence_ignores_research_replay_for_formal_profitability_gate(
    tmp_path: Path,
    monkeypatch,
) -> None:
    from zservices.trading.promotion_evidence_service import generate_promotion_evidence_report

    monkeypatch.chdir(tmp_path)
    runtime_dir = tmp_path / "runtime_data"
    runtime_dir.mkdir(parents=True, exist_ok=True)

    offline_eval_last = runtime_dir / "trading_plan_offline_eval_last.json"
    _write_json(
        offline_eval_last,
        _mk_offline_eval_report(
            window_end="2026-01-26",
            cand=0.12,
            eq=0.10,
            gov=0.13,
            evidence_mode="replay_weekly",
            plan_root="reports/trader_plans",
        ),
    )

    hist_dir = runtime_dir / "trading_plan_offline_eval_history"
    for day in ["2026-01-05", "2026-01-12", "2026-01-19", "2026-01-26"]:
        official = _mk_offline_eval_report(
            window_end=day,
            cand=0.12,
            eq=0.10,
            gov=0.13,
            evidence_mode="replay_weekly",
            plan_root="reports/trader_plans",
        )
        official["generated_at"] = f"{day}T01:00:00+00:00"
        _write_json(hist_dir / f"{day}_official_trading_plan_offline_eval.json", official)

        research = _mk_offline_eval_report(
            window_end=day,
            cand=-0.20,
            eq=0.10,
            gov=0.13,
            evidence_mode="replay_weekly",
            plan_root="runtime_data/held_action_replay_sandboxes/demo/round2/generated_plans/abc",
        )
        research["generated_at"] = f"{day}T02:00:00+00:00"
        _write_json(hist_dir / f"{day}_research_trading_plan_offline_eval.json", research)

    out = generate_promotion_evidence_report(offline_eval_last_path=offline_eval_last, write=False)
    gate = _dict_get(out, "profitability_gate")
    source_policy = _dict_get(_dict_get(gate, "inputs"), "source_policy")
    formal_summary = _dict_get(source_policy, "formal_reports_used")
    all_summary = _dict_get(source_policy, "all_reports")

    assert gate.get("status") == "pass"
    assert _int_or_zero(formal_summary.get("formal_artifact_reports_total")) >= 4
    assert _int_or_zero(all_summary.get("research_artifact_reports_total")) == 4
    assert "research_sandbox" in _dict_get(all_summary, "artifact_identity_counts")
    assert _dict_get(_dict_get(out, "inputs"), "offline_eval_history_source_policy").get(
        "formal_artifact_identities_only_for_formal_gate"
    ) is True


def test_promotion_evidence_profitability_gate_surfaces_tail_weakest_traders_for_60d(
    tmp_path: Path,
    monkeypatch,
) -> None:
    from zservices.trading.promotion_evidence_service import generate_promotion_evidence_report

    monkeypatch.chdir(tmp_path)
    runtime_dir = tmp_path / "runtime_data"
    runtime_dir.mkdir(parents=True, exist_ok=True)

    offline_eval_last = runtime_dir / "trading_plan_offline_eval_last.json"
    _write_json(
        offline_eval_last,
        _mk_offline_eval_report(
            window_end="2026-01-26",
            cand=0.12,
            eq=0.10,
            gov=0.13,
            evidence_mode="replay_weekly",
            plan_root="reports/trader_plans",
        ),
    )

    hist_dir = runtime_dir / "trading_plan_offline_eval_history"
    for idx, day in enumerate(["2026-01-05", "2026-01-12", "2026-01-19", "2026-01-26"], start=1):
        rep = _mk_offline_eval_report(
            window_end=day,
            cand=0.12,
            eq=0.10,
            gov=0.13,
            evidence_mode="replay_weekly",
            plan_root="reports/trader_plans",
        )
        rep["generated_at"] = f"{day}T0{idx}:00:00+00:00"
        for trader_type, diff_60 in {"stable": -0.09, "trend": -0.03}.items():
            rep["results"][f"{trader_type}__60"]["candidate"]["metrics"]["total_return"] = 0.10 + diff_60
            rep["results"][f"{trader_type}__20"]["candidate"]["metrics"]["total_return"] = 0.12
        _write_json(hist_dir / f"{day}_official_trading_plan_offline_eval.json", rep)

    out = generate_promotion_evidence_report(offline_eval_last_path=offline_eval_last, write=False)
    gate = _dict_get(out, "profitability_gate")
    by_horizon = _dict_get(gate, "by_horizon")
    sixty = _dict_get(by_horizon, "60")
    tail_diag = _dict_get(sixty, "tail_diagnostics")
    weakest = _dict_rows_get(tail_diag, "weakest_traders")

    assert gate.get("status") == "fail"
    assert gate.get("reason") == "candidate_worse_than_equal_weight: horizons=[60]"
    assert tail_diag.get("tail_window_ends") == ["2026-01-05", "2026-01-12", "2026-01-19", "2026-01-26"]
    assert abs(_num_or_zero(tail_diag.get("tail_mean_cand_minus_eq_ret")) - (-0.06)) < 1e-12
    assert [row.get("trader_type") for row in weakest[:2]] == ["stable", "trend"]
    assert abs(_num_or_zero(weakest[0].get("mean_cand_minus_eq_ret")) - (-0.09)) < 1e-12
    assert _int_or_zero(weakest[0].get("negative_weeks")) == 4


def _mk_opportunistic_held_add_compare_report(
    *,
    window_end: str,
    cand: float,
    eq: float,
    exp: float,
    horizon: int = 60,
    current_drawdown: float = -0.06,
    current_turnover: float = 0.18,
    exp_drawdown: float = -0.07,
    exp_turnover: float = 0.22,
) -> dict:
    out = _mk_offline_eval_report(window_end=window_end, cand=0.12, eq=0.10, gov=0.15)
    out["results"][f"opportunistic__{int(horizon)}"] = {
        "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": float(eq)}}},
        "candidate": {
            "metrics": {"success": True, "total_return": float(cand), "max_drawdown": float(current_drawdown)},
            "execution_diagnostics": {
                "orders": {"total": 12, "rejected": 0, "cash_constrained_partial_fill": 0, "rejection_reasons": {}},
                "cost": {"turnover": float(current_turnover), "fees_total": 1.0, "slippage_cost_abs": 0.2},
            },
        },
        "candidate_held_add_experiment": {
            "metrics": {"success": True, "total_return": float(exp), "max_drawdown": float(exp_drawdown)},
            "execution_diagnostics": {
                "orders": {"total": 14, "rejected": 0, "cash_constrained_partial_fill": 0, "rejection_reasons": {}},
                "cost": {"turnover": float(exp_turnover), "fees_total": 1.2, "slippage_cost_abs": 0.25},
            },
        },
    }
    return out


def _mk_execution_diag(*, total: int, rejected: int, cash_partial: int = 0) -> dict:
    return {
        "facts_only": True,
        "orders": {
            "total": int(total),
            "rejected": int(rejected),
            "cash_constrained_partial_fill": int(cash_partial),
            "rejection_reasons": {"Insufficient cash": int(rejected)} if int(rejected) else {},
        },
        "cost": {"turnover": 0.5, "fees_total": 1.23, "slippage_cost_abs": 0.45},
    }


def test_generate_promotion_evidence_smoke(tmp_path: Path, monkeypatch) -> None:
    from zservices.trading.promotion_evidence_service import (
        OUT_LAST,
        generate_promotion_evidence_report,
    )
    from zui.services.manual_review_data_service import list_pending_manual_reviews

    monkeypatch.chdir(tmp_path)
    (tmp_path / "runtime_data").mkdir(parents=True, exist_ok=True)

    offline_eval_last = tmp_path / "runtime_data" / "trading_plan_offline_eval_last.json"
    _write_json(
        offline_eval_last,
        {
            "run_id": "abc",
            "generated_at": "2026-01-11T00:00:00+00:00",
            "window_end": "2026-01-10",
            "results": {
                "stable__60": {
                    "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.10}}},
                    "candidate": {"metrics": {"success": True, "total_return": 0.12}},
                    "candidate_governed": {"metrics": {"success": True, "total_return": 0.15}},
                },
                "trend__60": {
                    "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.05}}},
                    "candidate": {"metrics": {"success": True, "total_return": 0.06}},
                    "candidate_governed": {"metrics": {"success": True, "total_return": 0.09}},
                },
            },
        },
    )

    # Provide offline-eval history to satisfy profitability gate (D0-2).
    hist_dir = tmp_path / "runtime_data" / "trading_plan_offline_eval_history"
    for d in ["2026-01-06", "2026-01-05", "2026-01-04", "2026-01-03"]:
        _write_json(hist_dir / f"{d}_offline_eval.json", _mk_offline_eval_report(window_end=d, cand=0.12, eq=0.10, gov=0.15))

    out = generate_promotion_evidence_report(
        offline_eval_last_path=offline_eval_last,
        preferred_horizon=60,
        min_traders_with_governed=2,
        write=True,
    )

    assert Path(OUT_LAST).exists()
    profitability_gate = _dict_get(out, "profitability_gate")
    assert profitability_gate.get("status") == "pass"
    rec = _dict_get(out, "recommendation")
    assert rec.get("status") == "pending_review"
    assert rec.get("decision") == "propose_enforce_governed"
    assert rec.get("profitability_gate_status") == "pass"

    # ManualReview should surface this as a pending item (no auto switch).
    pending = list_pending_manual_reviews()
    assert any(getattr(it, "page_key", "") == "promotion_review" for it in pending)


def test_promotion_evidence_pauses_when_offline_eval_reads_stale_plan_inputs(tmp_path: Path, monkeypatch) -> None:
    from zservices.trading.promotion_evidence_service import generate_promotion_evidence_report

    monkeypatch.chdir(tmp_path)
    (tmp_path / "runtime_data").mkdir(parents=True, exist_ok=True)

    offline_eval_last = tmp_path / "runtime_data" / "trading_plan_offline_eval_last.json"
    payload = _mk_offline_eval_report(window_end="2026-01-10", cand=0.12, eq=0.10, gov=0.15)
    payload["inputs"] = {
        "plan_input_consistency_window_end": {
            "status": "stale",
            "stale_plan_inputs": True,
            "stale_traders": ["default"],
        }
    }
    _write_json(offline_eval_last, payload)

    hist_dir = tmp_path / "runtime_data" / "trading_plan_offline_eval_history"
    for d in ["2026-01-06", "2026-01-05", "2026-01-04", "2026-01-03"]:
        _write_json(hist_dir / f"{d}_offline_eval.json", _mk_offline_eval_report(window_end=d, cand=0.12, eq=0.10, gov=0.15))

    out = generate_promotion_evidence_report(offline_eval_last_path=offline_eval_last, write=False)
    rec = _dict_get(out, "recommendation")

    assert rec.get("decision") == "propose_pause_and_investigate"
    assert "stale_plan_inputs_detected" in _list_get(rec, "blockers")
    assert rec.get("stale_plan_input_traders") == ["default"]


def test_backfill_evidence_is_not_sufficient_for_publish_recommendation(tmp_path: Path, monkeypatch) -> None:
    """回填证据可用于加速积累，但不应单独触发 `建议生产发布级纳入/enforce`。"""

    from zservices.trading.promotion_evidence_service import generate_promotion_evidence_report

    monkeypatch.chdir(tmp_path)
    (tmp_path / "runtime_data").mkdir(parents=True, exist_ok=True)

    offline_eval_last = tmp_path / "runtime_data" / "trading_plan_offline_eval_last.json"
    _write_json(
        offline_eval_last,
        _mk_offline_eval_report(
            window_end="2026-01-10",
            cand=0.12,
            eq=0.10,
            gov=0.15,
            evidence_mode="backfill",
        ),
    )

    # Provide ONLY backfill history to satisfy profitability gate, but publish readiness must remain false.
    hist_dir = tmp_path / "runtime_data" / "trading_plan_offline_eval_history"
    for d in ["2026-01-06", "2026-01-05", "2026-01-04", "2026-01-03"]:
        _write_json(
            hist_dir / f"{d}_offline_eval.json",
            _mk_offline_eval_report(window_end=d, cand=0.12, eq=0.10, gov=0.15, evidence_mode="backfill"),
        )

    out = generate_promotion_evidence_report(offline_eval_last_path=offline_eval_last, write=False)
    rec = _dict_get(out, "recommendation")
    assert rec.get("status") == "pending_review"
    assert rec.get("publish_ready_real_weekly") is False
    assert rec.get("decision") == "propose_keep_default"
    assert rec.get("reason") == "insufficient_real_weekly_weeks_for_publish"


@pytest.mark.parametrize("decision", ["propose_keep_default", "propose_governed"])
def test_manual_review_ack_roundtrip(tmp_path: Path, monkeypatch, decision: str) -> None:
    from zui.services.manual_review_data_service import acknowledge, is_acknowledged

    monkeypatch.chdir(tmp_path)
    (tmp_path / "runtime_data").mkdir(parents=True, exist_ok=True)

    _write_json(
        tmp_path / "runtime_data" / "promotion_evidence_last.json",
        {
            "run_id": "promotion_evidence_demo",
            "generated_at": "2026-01-11T00:00:00+00:00",
            "recommendation": {"status": "pending_review", "decision": decision, "reason": "x"},
        },
    )

    item_id = "promotion_evidence:promotion_evidence_demo"
    assert is_acknowledged(item_id=item_id) is False
    assert acknowledge(item_id=item_id, note="ok") is True
    assert is_acknowledged(item_id=item_id) is True


def test_profitability_gate_failure_is_soft_advisory(tmp_path: Path, monkeypatch) -> None:
    from zservices.trading.promotion_evidence_service import generate_promotion_evidence_report

    monkeypatch.chdir(tmp_path)
    (tmp_path / "runtime_data").mkdir(parents=True, exist_ok=True)

    offline_eval_last = tmp_path / "runtime_data" / "trading_plan_offline_eval_last.json"
    _write_json(offline_eval_last, _mk_offline_eval_report(window_end="2026-01-10", cand=0.12, eq=0.10, gov=0.15))

    hist_dir = tmp_path / "runtime_data" / "trading_plan_offline_eval_history"
    _write_json(hist_dir / "2026-01-06_offline_eval.json", _mk_offline_eval_report(window_end="2026-01-06", cand=0.12, eq=0.10, gov=0.15))
    _write_json(hist_dir / "2026-01-05_offline_eval.json", _mk_offline_eval_report(window_end="2026-01-05", cand=0.06, eq=0.10, gov=0.15))
    # Two material failing weeks: enough for a soft advisory, not a hard blocker.
    _write_json(hist_dir / "2026-01-04_offline_eval.json", _mk_offline_eval_report(window_end="2026-01-04", cand=0.06, eq=0.10, gov=0.15))
    _write_json(hist_dir / "2026-01-03_offline_eval.json", _mk_offline_eval_report(window_end="2026-01-03", cand=0.12, eq=0.10, gov=0.15))

    out = generate_promotion_evidence_report(offline_eval_last_path=offline_eval_last, write=False)
    profitability_gate = _dict_get(out, "profitability_gate")
    rec = _dict_get(out, "recommendation")
    assert profitability_gate.get("status") == "fail"
    assert profitability_gate.get("decision_level") == "advisory"
    assert profitability_gate.get("blocks_formal_capital_action") is False
    assert rec.get("decision") != "propose_pause_and_investigate"
    assert "profitability_gate_failed" not in _string_list(rec.get("blockers"))
    assert "profitability_gate_advisory:" in ",".join(_string_list(rec.get("warnings")))
    assert rec.get("formal_capital_action_allowed") is True


def test_profitability_gate_failure_without_exposure_only_warns(
    tmp_path: Path,
    monkeypatch,
) -> None:
    from zservices.trading.promotion_evidence_service import generate_promotion_evidence_report

    def _zero_exposure(rep: dict) -> dict:
        for item in (rep.get("results") or {}).values():
            if not isinstance(item, dict):
                continue
            metrics = _dict_get(_dict_get(item, "candidate"), "metrics")
            if isinstance(metrics, dict):
                metrics["trade_count"] = 0
                metrics["avg_invested_ratio"] = 0.0
        return rep

    monkeypatch.chdir(tmp_path)
    (tmp_path / "runtime_data").mkdir(parents=True, exist_ok=True)

    offline_eval_last = tmp_path / "runtime_data" / "trading_plan_offline_eval_last.json"
    _write_json(
        offline_eval_last,
        _zero_exposure(_mk_offline_eval_report(window_end="2026-01-10", cand=0.12, eq=0.10, gov=0.15)),
    )

    hist_dir = tmp_path / "runtime_data" / "trading_plan_offline_eval_history"
    _write_json(
        hist_dir / "2026-01-06_offline_eval.json",
        _zero_exposure(_mk_offline_eval_report(window_end="2026-01-06", cand=0.12, eq=0.10, gov=0.15)),
    )
    _write_json(
        hist_dir / "2026-01-05_offline_eval.json",
            _zero_exposure(_mk_offline_eval_report(window_end="2026-01-05", cand=0.06, eq=0.10, gov=0.15)),
    )
    _write_json(
        hist_dir / "2026-01-04_offline_eval.json",
            _zero_exposure(_mk_offline_eval_report(window_end="2026-01-04", cand=0.06, eq=0.10, gov=0.15)),
    )
    _write_json(
        hist_dir / "2026-01-03_offline_eval.json",
        _zero_exposure(_mk_offline_eval_report(window_end="2026-01-03", cand=0.12, eq=0.10, gov=0.15)),
    )

    out = generate_promotion_evidence_report(offline_eval_last_path=offline_eval_last, write=False)

    gate = _dict_get(out, "profitability_gate")
    rec = _dict_get(out, "recommendation")
    assert gate.get("status") == "fail"
    assert gate.get("decision_level") == "advisory"
    assert gate.get("attribution_status") == "insufficient_exposure"
    assert gate.get("advisory_level") == "watch"
    assert gate.get("blocks_formal_capital_action") is False
    assert gate.get("blocks_readonly_diagnostics") is False
    assert rec.get("decision") != "propose_pause_and_investigate"
    assert "profitability_gate_failed" not in _string_list(rec.get("blockers"))
    assert "profitability_gate_capital_block" not in _string_list(rec.get("capital_action_blockers"))
    assert rec.get("formal_capital_action_allowed") is True
    assert rec.get("readonly_diagnostics_allowed") is True


def test_profitability_gate_dedup_window_end(tmp_path: Path, monkeypatch) -> None:
    """回归保护：同一 window_end 的重复离线评估不应 `伪造周数`，从而错误触发 gate。"""

    from zservices.trading.promotion_evidence_service import generate_promotion_evidence_report

    monkeypatch.chdir(tmp_path)
    (tmp_path / "runtime_data").mkdir(parents=True, exist_ok=True)

    offline_eval_last = tmp_path / "runtime_data" / "trading_plan_offline_eval_last.json"
    _write_json(
        offline_eval_last,
        _mk_offline_eval_report(window_end="2026-01-10", cand=0.12, eq=0.10, gov=0.15),
    )

    # Only 2 unique weeks total: 2026-01-10 + 2026-01-06
    # But create multiple reruns of the same week in history.
    hist_dir = tmp_path / "runtime_data" / "trading_plan_offline_eval_history"
    for i in range(4):
        cand = 0.08 if i == 0 else 0.12
        _write_json(
            hist_dir / f"2026-01-06_dup{i}.json",
            _mk_offline_eval_report(window_end="2026-01-06", cand=cand, eq=0.10, gov=0.15),
        )

    out = generate_promotion_evidence_report(offline_eval_last_path=offline_eval_last, write=False)
    profitability_gate = _dict_get(out, "profitability_gate")
    assert profitability_gate.get("status") == "insufficient_data"
    assert "missing_required_weeks_or_data" in str(profitability_gate.get("reason") or "")


def test_execution_sanity_failure_overrides_recommendation(tmp_path: Path, monkeypatch) -> None:
    from zservices.trading.promotion_evidence_service import generate_promotion_evidence_report

    monkeypatch.chdir(tmp_path)
    (tmp_path / "runtime_data").mkdir(parents=True, exist_ok=True)

    offline_eval_last = tmp_path / "runtime_data" / "trading_plan_offline_eval_last.json"
    rep = _mk_offline_eval_report(window_end="2026-01-10", cand=0.12, eq=0.10, gov=0.15)
    # Inject execution diagnostics into candidate blocks to trigger execution sanity FAIL.
    stable_60 = rep["results"]["stable__60"]
    stable_60["candidate"]["execution_diagnostics"] = _mk_execution_diag(total=10, rejected=10, cash_partial=0)
    trend_60 = rep["results"]["trend__60"]
    trend_60["candidate"]["execution_diagnostics"] = _mk_execution_diag(total=10, rejected=10, cash_partial=0)
    _write_json(offline_eval_last, rep)

    # Provide offline-eval history to satisfy profitability gate (PASS), so the pause is attributable to execution_sanity.
    hist_dir = tmp_path / "runtime_data" / "trading_plan_offline_eval_history"
    for d in ["2026-01-06", "2026-01-05", "2026-01-04", "2026-01-03"]:
        _write_json(hist_dir / f"{d}_offline_eval.json", _mk_offline_eval_report(window_end=d, cand=0.12, eq=0.10, gov=0.15))

    out = generate_promotion_evidence_report(offline_eval_last_path=offline_eval_last, write=False)
    profitability_gate = _dict_get(out, "profitability_gate")
    execution_sanity = _dict_get(out, "execution_sanity")
    execution_sanity_calibration = _dict_get(out, "execution_sanity_calibration")
    rec = _dict_get(out, "recommendation")
    assert profitability_gate.get("status") == "pass"
    assert execution_sanity.get("status") == "fail"
    assert execution_sanity_calibration.get("facts_only") is True
    assert rec.get("decision") == "propose_pause_and_investigate"
    assert rec.get("reason") == "execution_sanity_failed"
    assert rec.get("execution_sanity_status") == "fail"


def test_backtest_validity_manual_review_blocks_auto_promotion_evidence(
    tmp_path: Path,
    monkeypatch,
) -> None:
    from zservices.trading.promotion_evidence_service import generate_promotion_evidence_report

    monkeypatch.chdir(tmp_path)
    (tmp_path / "runtime_data").mkdir(parents=True, exist_ok=True)

    offline_eval_last = tmp_path / "runtime_data" / "trading_plan_offline_eval_last.json"
    rep = _mk_offline_eval_report(window_end="2026-01-10", cand=0.12, eq=0.10, gov=0.15)
    stable_60 = rep["results"]["stable__60"]
    stable_60["candidate"]["execution_diagnostics"] = {
        **_mk_execution_diag(total=10, rejected=0, cash_partial=0),
        "backtest_validity": {
            "is_qualified": False,
            "review_status": "requires_manual_review",
            "manual_review_required": True,
            "reasons": ["delisting_or_inactive_symbol_present"],
            "delisting_affected_count": 1,
            "delisting_affected_symbols_sample": ["000003.SZ"],
            "facts_only": True,
        },
    }
    _write_json(offline_eval_last, rep)

    hist_dir = tmp_path / "runtime_data" / "trading_plan_offline_eval_history"
    for d in ["2026-01-06", "2026-01-05", "2026-01-04", "2026-01-03"]:
        _write_json(hist_dir / f"{d}_offline_eval.json", _mk_offline_eval_report(window_end=d, cand=0.12, eq=0.10, gov=0.15))

    out = generate_promotion_evidence_report(offline_eval_last_path=offline_eval_last, write=False)

    profitability_gate = _dict_get(out, "profitability_gate")
    execution_sanity = _dict_get(out, "execution_sanity")
    by_trader = _dict_get(execution_sanity, "by_trader")
    stable = _dict_get(by_trader, "stable")
    backtest_validity = _dict_get(stable, "backtest_validity")
    rec = _dict_get(out, "recommendation")
    assert profitability_gate.get("status") == "pass"
    assert execution_sanity.get("status") == "fail"
    assert stable.get("reason") == "backtest_validity_requires_manual_review"
    assert backtest_validity.get("manual_review_required") is True
    assert backtest_validity.get("delisting_affected_symbols_sample") == ["000003.SZ"]
    assert rec.get("decision") == "propose_pause_and_investigate"
    assert rec.get("reason") == "execution_sanity_failed"

    _write_json(Path("runtime_data") / "promotion_evidence_last.json", out)
    from zui.services.manual_review_data_service import list_pending_manual_reviews

    pending = list_pending_manual_reviews()
    item = next(it for it in pending if getattr(it, "page_key", "") == "promotion_review")
    assert "000003.SZ" in item.summary
    assert "回测有效性" in item.summary
    assert "退市/非上市标的样例" in str(item.action_hint)


def test_execution_sanity_rejected_count_rule_only_applies_to_small_samples(tmp_path: Path, monkeypatch) -> None:
    """回归保护：当订单数已达到 ratio 判定阈值时，不应再用 rejected_count>=2 直接判 FAIL。"""

    from zservices.trading.promotion_evidence_service import generate_promotion_evidence_report

    monkeypatch.chdir(tmp_path)
    (tmp_path / "runtime_data").mkdir(parents=True, exist_ok=True)

    offline_eval_last = tmp_path / "runtime_data" / "trading_plan_offline_eval_last.json"
    rep = _mk_offline_eval_report(window_end="2026-01-10", cand=0.12, eq=0.10, gov=0.15)

    stable_60 = rep["results"]["stable__60"]
    stable_60["candidate"]["execution_diagnostics"] = _mk_execution_diag(total=20, rejected=2, cash_partial=0)
    _write_json(offline_eval_last, rep)

    hist_dir = tmp_path / "runtime_data" / "trading_plan_offline_eval_history"
    for d in ["2026-01-06", "2026-01-05", "2026-01-04", "2026-01-03"]:
        _write_json(
            hist_dir / f"{d}_offline_eval.json",
            _mk_offline_eval_report(window_end=d, cand=0.12, eq=0.10, gov=0.15),
        )

    out = generate_promotion_evidence_report(offline_eval_last_path=offline_eval_last, write=False)
    profitability_gate = _dict_get(out, "profitability_gate")
    execution_sanity = _dict_get(out, "execution_sanity")
    by_trader = _dict_get(execution_sanity, "by_trader")
    stable = _dict_get(by_trader, "stable")
    assert profitability_gate.get("status") == "pass"
    assert execution_sanity.get("status") in {"pass", "warn", "insufficient_data"}
    assert execution_sanity.get("status") != "fail"
    assert stable.get("reason") != "rejected_count_too_high"


def test_paper_trading_feedback_plan_chain_gap_overrides_recommendation(tmp_path: Path, monkeypatch) -> None:
    """回归保护：当 paper 自反馈显示计划链路覆盖不足时，应暂停晋升建议（避免不可回放证据驱动进化）。"""

    from zservices.trading.promotion_evidence_service import generate_promotion_evidence_report

    monkeypatch.chdir(tmp_path)
    (tmp_path / "runtime_data").mkdir(parents=True, exist_ok=True)

    offline_eval_last = tmp_path / "runtime_data" / "trading_plan_offline_eval_last.json"
    _write_json(offline_eval_last, _mk_offline_eval_report(window_end="2026-01-10", cand=0.12, eq=0.10, gov=0.15))

    # Provide offline-eval history to satisfy profitability gate (PASS).
    hist_dir = tmp_path / "runtime_data" / "trading_plan_offline_eval_history"
    for d in ["2026-01-06", "2026-01-05", "2026-01-04", "2026-01-03"]:
        _write_json(hist_dir / f"{d}_offline_eval.json", _mk_offline_eval_report(window_end=d, cand=0.12, eq=0.10, gov=0.15))

    # Inject paper feedback with low plan coverage ratio.
    _write_json(
        tmp_path / "runtime_data" / "paper_trading_feedback_last.json",
        {
            "generated_at": "2026-01-11T00:00:00+00:00",
            "facts_only": True,
            "status": "ok",
            "paper": {"window_end": "2026-01-10", "paper_status": "ok", "reasons": []},
            "summary": {"plan_coverage_ratio": 0.5, "portfolio_days": 60},
            "metrics_basic": {"success": True, "total_return": 0.01, "max_drawdown": -0.20},
        },
    )

    out = generate_promotion_evidence_report(offline_eval_last_path=offline_eval_last, write=False)
    profitability_gate = _dict_get(out, "profitability_gate")
    rec = _dict_get(out, "recommendation")
    assert profitability_gate.get("status") == "pass"
    assert rec.get("decision") == "propose_pause_and_investigate"
    assert rec.get("reason") == "paper_plan_chain_gap"


def test_promotion_evidence_prefers_recent_60d_plan_coverage_for_paper_gate(tmp_path: Path, monkeypatch) -> None:
    from zservices.trading.promotion_evidence_service import generate_promotion_evidence_report

    monkeypatch.chdir(tmp_path)
    (tmp_path / "runtime_data").mkdir(parents=True, exist_ok=True)

    offline_eval_last = tmp_path / "runtime_data" / "trading_plan_offline_eval_last.json"
    _write_json(offline_eval_last, _mk_offline_eval_report(window_end="2026-01-10", cand=0.12, eq=0.10, gov=0.15))

    hist_dir = tmp_path / "runtime_data" / "trading_plan_offline_eval_history"
    for d in ["2026-01-06", "2026-01-05", "2026-01-04", "2026-01-03"]:
        _write_json(hist_dir / f"{d}_offline_eval.json", _mk_offline_eval_report(window_end=d, cand=0.12, eq=0.10, gov=0.15))

    _write_json(
        tmp_path / "runtime_data" / "paper_trading_feedback_last.json",
        {
            "generated_at": "2026-01-11T00:00:00+00:00",
            "facts_only": True,
            "status": "ok",
            "paper": {"window_end": "2026-01-10", "paper_status": "ok", "reasons": []},
            "summary": {
                "plan_coverage_ratio": 0.5,
                "plan_coverage_ratio_recent_60d": 1.0,
                "portfolio_days": 60,
                "min_portfolio_days": 20,
                "portfolio_days_remaining": 0,
                "portfolio_days_ready": True,
                "blocker_source": "paper_trading_window",
            },
            "metrics_basic": {"success": True, "total_return": 0.01, "max_drawdown": -0.20},
        },
    )

    out = generate_promotion_evidence_report(offline_eval_last_path=offline_eval_last, write=False)
    rec = _dict_get(out, "recommendation")
    paper_gate = _dict_get(_dict_get(out, "inputs"), "paper_trading_feedback")
    assert rec.get("decision") != "propose_pause_and_investigate"
    assert paper_gate.get("plan_coverage_ratio_source") == "recent_60d"
    assert paper_gate.get("plan_coverage_ratio_used") == 1.0
    assert paper_gate.get("min_portfolio_days_reported") == 20
    assert paper_gate.get("portfolio_days_remaining") == 0
    assert paper_gate.get("portfolio_days_ready") is True
    assert paper_gate.get("blocker_source") == "paper_trading_window"


def test_paper_equivalent_release_evidence_clears_insufficient_paper_days(tmp_path: Path, monkeypatch) -> None:
    from zservices.trading.promotion_evidence_service import generate_promotion_evidence_report

    monkeypatch.chdir(tmp_path)
    (tmp_path / "runtime_data").mkdir(parents=True, exist_ok=True)

    offline_eval_last = tmp_path / "runtime_data" / "trading_plan_offline_eval_last.json"
    _write_json(offline_eval_last, _mk_offline_eval_report(window_end="2026-01-10", cand=0.12, eq=0.10, gov=0.15))

    hist_dir = tmp_path / "runtime_data" / "trading_plan_offline_eval_history"
    for d in ["2026-01-06", "2026-01-05", "2026-01-04", "2026-01-03"]:
        _write_json(hist_dir / f"{d}_offline_eval.json", _mk_offline_eval_report(window_end=d, cand=0.12, eq=0.10, gov=0.15))

    _write_json(
        tmp_path / "runtime_data" / "paper_trading_feedback_last.json",
        {
            "generated_at": "2026-01-11T00:00:00+00:00",
            "facts_only": True,
            "status": "ok",
            "paper": {"window_end": "2026-01-10", "paper_status": "ok", "reasons": []},
            "summary": {
                "plan_coverage_ratio": 1.0,
                "portfolio_days": 4,
                "min_portfolio_days": 20,
                "portfolio_days_remaining": 16,
                "portfolio_days_ready": False,
                "blocker_source": "paper_trading_window",
            },
            "metrics_basic": {"success": True, "total_return": 0.01, "max_drawdown": -0.02},
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "paper_equivalent_release_evidence_last.json",
        {
            "status": "ready_for_release_gate",
            "facts_only": True,
            "source": "production_aligned_replay_reset_archive_paper_equivalent",
            "window_end": "2026-01-10",
            "formal_latest_not_overwritten": True,
            "same_formal_plan_generation_logic": True,
            "same_cost_seat_execution_constraints": True,
            "candidate_lane_blame_supported": False,
            "summary": {"portfolio_days": 29, "plan_coverage_ratio": 1.0},
        },
    )

    out = generate_promotion_evidence_report(offline_eval_last_path=offline_eval_last, write=False)
    rec = _dict_get(out, "recommendation")
    paper_gate = _dict_get(_dict_get(out, "inputs"), "paper_trading_feedback")
    equivalent_release_evidence = _dict_get(paper_gate, "equivalent_release_evidence")

    assert "paper_trading_feedback_insufficient_days" not in _string_list(rec.get("blockers"))
    assert rec.get("paper_trading_feedback_insufficient_days_cleared_by") == "paper_equivalent_release_evidence"
    assert rec.get("formal_capital_action_allowed") is True
    assert paper_gate.get("insufficient_days_cleared_by_equivalent_evidence") is True
    assert equivalent_release_evidence.get("usable_for_paper_gate") is True
    assert equivalent_release_evidence.get("portfolio_days") == 29


def test_promotion_evidence_does_not_block_on_historical_raw_snapshot_gaps_when_current_window_end_gap_repair_is_clean(
    tmp_path: Path, monkeypatch
) -> None:
    from zservices.trading.promotion_evidence_service import generate_promotion_evidence_report

    monkeypatch.chdir(tmp_path)
    (tmp_path / "runtime_data").mkdir(parents=True, exist_ok=True)

    offline_eval_last = tmp_path / "runtime_data" / "trading_plan_offline_eval_last.json"
    _write_json(offline_eval_last, _mk_offline_eval_report(window_end="2026-01-10", cand=0.12, eq=0.10, gov=0.15))

    hist_dir = tmp_path / "runtime_data" / "trading_plan_offline_eval_history"
    for d in ["2026-01-06", "2026-01-05", "2026-01-04", "2026-01-03"]:
        _write_json(hist_dir / f"{d}_offline_eval.json", _mk_offline_eval_report(window_end=d, cand=0.12, eq=0.10, gov=0.15))

    _write_json(
        tmp_path / "runtime_data" / "raw_snapshot_coverage_last.json",
        {
            "status": "success",
            "generated_at": "2026-01-11T00:00:00+00:00",
            "summary": {"missing_required_total": 794},
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "required_open_day_snapshot_gap_repair_last.json",
        {
            "status": "success",
            "generated_at": "2026-01-11T00:00:01+00:00",
            "end_date": "2026-01-10",
            "end_day": "20260110",
            "missing_required_end_day_keys": [],
            "missing_required_total_before": 0,
            "missing_required_total_after": 0,
        },
    )

    out = generate_promotion_evidence_report(offline_eval_last_path=offline_eval_last, write=False)
    rec = _dict_get(out, "recommendation")
    assert "raw_snapshot_coverage_missing_required" not in _string_list(rec.get("blockers"))
    raw_gate = _dict_get(_dict_get(out, "inputs"), "raw_snapshot_coverage_audit")
    tail_gate = _dict_get(raw_gate, "required_open_day_gap_repair")
    assert tail_gate.get("window_end_matches") is True
    assert tail_gate.get("current_window_end_missing_required") is False


def test_promotion_evidence_marks_current_window_evidence_stale_without_using_historical_gap_total(
    tmp_path: Path, monkeypatch
) -> None:
    from zservices.trading.promotion_evidence_service import generate_promotion_evidence_report

    monkeypatch.chdir(tmp_path)
    (tmp_path / "runtime_data").mkdir(parents=True, exist_ok=True)
    offline_eval_last = tmp_path / "runtime_data" / "trading_plan_offline_eval_last.json"
    _write_json(
        offline_eval_last,
        _mk_offline_eval_report(window_end="2026-01-10", cand=0.12, eq=0.10, gov=0.15),
    )
    _write_json(
        tmp_path / "runtime_data" / "raw_snapshot_coverage_last.json",
        {"status": "success", "summary": {"missing_required_total": 794}},
    )
    _write_json(
        tmp_path / "runtime_data" / "required_open_day_snapshot_gap_repair_last.json",
        {
            "status": "success",
            "end_day": "20260109",
            "missing_required_end_day_keys": ["ths_industry_moneyflow_snapshot"],
        },
    )

    out = generate_promotion_evidence_report(
        offline_eval_last_path=offline_eval_last,
        write=False,
    )

    blockers = _string_list(_dict_get(out, "recommendation").get("blockers"))
    assert "raw_snapshot_coverage_missing_required" not in blockers
    assert "raw_snapshot_coverage_error" not in blockers
    assert "raw_snapshot_current_window_evidence_stale" in blockers


def test_paper_trading_feedback_missing_does_not_block_by_default(tmp_path: Path, monkeypatch) -> None:
    """回归保护：默认情况下 paper_trading_feedback 缺失不应阻断晋升建议（避免业务被卡住）。"""

    from zservices.trading.promotion_evidence_service import generate_promotion_evidence_report

    monkeypatch.chdir(tmp_path)
    (tmp_path / "runtime_data").mkdir(parents=True, exist_ok=True)

    offline_eval_last = tmp_path / "runtime_data" / "trading_plan_offline_eval_last.json"
    _write_json(offline_eval_last, _mk_offline_eval_report(window_end="2026-01-10", cand=0.12, eq=0.10, gov=0.15))

    hist_dir = tmp_path / "runtime_data" / "trading_plan_offline_eval_history"
    for d in ["2026-01-06", "2026-01-05", "2026-01-04", "2026-01-03"]:
        _write_json(hist_dir / f"{d}_offline_eval.json", _mk_offline_eval_report(window_end=d, cand=0.12, eq=0.10, gov=0.15))

    out = generate_promotion_evidence_report(offline_eval_last_path=offline_eval_last, write=False)
    rec = _dict_get(out, "recommendation")
    assert rec.get("decision") != "propose_pause_and_investigate"


def test_paper_trading_feedback_missing_blocks_when_enforced(tmp_path: Path, monkeypatch) -> None:
    """当配置 enforce_missing_feedback=true 时，paper feedback 缺失应暂停晋升建议。"""

    from zservices.trading.promotion_evidence_service import generate_promotion_evidence_report

    monkeypatch.chdir(tmp_path)
    (tmp_path / "runtime_data").mkdir(parents=True, exist_ok=True)

    # Enable enforcement in git-tracked-like config path (temp in test).
    (tmp_path / "config" / "system").mkdir(parents=True, exist_ok=True)
    _write_json(tmp_path / "config" / "system" / "paper_feedback_gate_config.json", {"enforce_missing_feedback": True})

    offline_eval_last = tmp_path / "runtime_data" / "trading_plan_offline_eval_last.json"
    _write_json(offline_eval_last, _mk_offline_eval_report(window_end="2026-01-10", cand=0.12, eq=0.10, gov=0.15))

    hist_dir = tmp_path / "runtime_data" / "trading_plan_offline_eval_history"
    for d in ["2026-01-06", "2026-01-05", "2026-01-04", "2026-01-03"]:
        _write_json(hist_dir / f"{d}_offline_eval.json", _mk_offline_eval_report(window_end=d, cand=0.12, eq=0.10, gov=0.15))

    out = generate_promotion_evidence_report(offline_eval_last_path=offline_eval_last, write=False)
    rec = _dict_get(out, "recommendation")
    assert rec.get("decision") == "propose_pause_and_investigate"
    assert rec.get("reason") == "paper_trading_feedback_missing"


def test_promotion_evidence_does_not_recompute_metrics_from_portfolio_history(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """回归保护：PromotionEvidence 必须只读 offline_eval SSOT 的 metrics 字段。

    即使 results 中包含 portfolio_history，也不应在此处 `兜底重算 metrics`，否则会造成：
    - 指标口径漂移（与 UnifiedTrainingEvaluator / PerformanceMetrics 不一致）
    - 晋升建议被 `隐式重算` 污染（难以审计/复现）
    """

    from zservices.trading.promotion_evidence_service import generate_promotion_evidence_report

    monkeypatch.chdir(tmp_path)
    (tmp_path / "runtime_data").mkdir(parents=True, exist_ok=True)

    # offline_eval_last：stable/trend 的 candidate metrics 故意缺失，但塞入 `看起来很赚钱` 的 portfolio_history。
    # 如果未来有人在 PromotionEvidence 里从 portfolio_history 兜底重算 total_return，
    # 这里就可能错误地把 governed 评为 `显著优于 candidate`，从而给出 propose_enforce_governed。
    offline_eval_last = tmp_path / "runtime_data" / "trading_plan_offline_eval_last.json"
    _write_json(
        offline_eval_last,
        {
            "run_id": "abc",
            "generated_at": "2026-01-11T00:00:00+00:00",
            "window_end": "2026-01-10",
            "results": {
                "stable__60": {
                    "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.10}}},
                    "candidate": {
                        # Intentionally missing: "metrics"
                        "portfolio_history": [100.0, 110.0, 130.0],
                    },
                    "candidate_governed": {"metrics": {"success": True, "total_return": 0.40}},
                },
                "trend__60": {
                    "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.05}}},
                    "candidate": {
                        # Intentionally missing: "metrics"
                        "portfolio_history": [100.0, 120.0, 160.0],
                    },
                    "candidate_governed": {"metrics": {"success": True, "total_return": 0.30}},
                },
            },
        },
    )

    # Provide minimal offline-eval history so "publish_ready_real_weekly" can be true if needed.
    # (Gate must not be the reason we don't propose enforce.)
    hist_dir = tmp_path / "runtime_data" / "trading_plan_offline_eval_history"
    _write_json(
        hist_dir / "2026-01-03_offline_eval.json",
        _mk_offline_eval_report(window_end="2026-01-03", cand=0.12, eq=0.10, gov=0.15),
    )

    out = generate_promotion_evidence_report(
        offline_eval_last_path=offline_eval_last,
        preferred_horizon=60,
        min_traders_with_governed=2,
        profit_gate_min_weeks=1,
        paper_feedback_enforce_missing=False,
        write=False,
    )
    rec = _dict_get(out, "recommendation")
    assert rec.get("status") == "insufficient_data"
    assert rec.get("decision") == "no_action"
    assert rec.get("reason") == "insufficient_governed_metrics"

def test_promotion_evidence_emits_explorer_held_add_gate_defer_until_risk_baseline_ready(tmp_path: Path, monkeypatch) -> None:
    from zservices.trading.promotion_evidence_service import generate_promotion_evidence_report

    monkeypatch.chdir(tmp_path)
    (tmp_path / "runtime_data").mkdir(parents=True, exist_ok=True)

    offline_eval_last = tmp_path / "runtime_data" / "trading_plan_offline_eval_last.json"
    _write_json(
        offline_eval_last,
        {
            "run_id": "abc",
            "generated_at": "2026-01-11T00:00:00+00:00",
            "window_end": "2026-01-10",
            "inputs": {
                "artifact_identity": "formal_official_historical",
                "trader_evidence_window_end": {
                    "explorer": {"plan_summary": {"status": "success", "order_count": 3}}
                }
            },
            "results": {
                "explorer__60": {
                    "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.03}}},
                    "candidate": {
                        "metrics": {"success": True, "total_return": 0.08, "max_drawdown": -0.06},
                        "execution_diagnostics": {
                            "orders": {"total": 12, "rejected": 0, "cash_constrained_partial_fill": 0, "rejection_reasons": {}},
                            "cost": {"turnover": 0.18, "fees_total": 1.0, "slippage_cost_abs": 0.2}
                        }
                    },
                },
                "stable__60": {
                    "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.10}}},
                    "candidate": {"metrics": {"success": True, "total_return": 0.12}},
                    "candidate_governed": {"metrics": {"success": True, "total_return": 0.15}},
                },
                "trend__60": {
                    "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.05}}},
                    "candidate": {"metrics": {"success": True, "total_return": 0.06}},
                    "candidate_governed": {"metrics": {"success": True, "total_return": 0.09}},
                },
            },
        },
    )

    hist_dir = tmp_path / "runtime_data" / "trading_plan_offline_eval_history"
    for d in ["2026-01-06", "2026-01-05", "2026-01-04", "2026-01-03"]:
        _write_json(hist_dir / f"{d}_offline_eval.json", _mk_offline_eval_report(window_end=d, cand=0.12, eq=0.10, gov=0.15))

    out = generate_promotion_evidence_report(offline_eval_last_path=offline_eval_last, preferred_horizon=60, write=False)
    gate = _dict_get(out, "explorer_held_add_gate")
    assert gate.get("scope") == "explorer_held_add_c2"
    assert gate.get("sample_gate_status") == "project_level_ready"
    assert gate.get("risk_gate_status") == "baseline_compare_missing"
    assert gate.get("gate_decision") == "defer"
    assert gate.get("gate_headline") == "探索席位 当前可继续观察，不建议立即补 held_add"
    assert gate.get("compare_summary") == "实验对照缺失：还没有 held_add 基线风险对照"
    assert abs(_num_or_zero(gate.get("delta_vs_equal_weight")) - 0.05) < 1e-12
    assert abs(_num_or_zero(gate.get("current_window_max_drawdown")) - (-0.06)) < 1e-12
    assert abs(_num_or_zero(gate.get("current_window_turnover")) - 0.18) < 1e-12



def test_promotion_evidence_emits_explorer_held_add_gate_defer_when_compare_incomplete(tmp_path: Path, monkeypatch) -> None:
    from zservices.trading.promotion_evidence_service import generate_promotion_evidence_report

    monkeypatch.chdir(tmp_path)
    (tmp_path / "runtime_data").mkdir(parents=True, exist_ok=True)

    offline_eval_last = tmp_path / "runtime_data" / "trading_plan_offline_eval_last.json"
    _write_json(
        offline_eval_last,
        {
            "run_id": "abc",
            "generated_at": "2026-01-11T00:00:00+00:00",
            "window_end": "2026-01-10",
            "inputs": {
                "artifact_identity": "formal_official_historical",
                "trader_evidence_window_end": {
                    "explorer": {"plan_summary": {"status": "success", "order_count": 4}}
                }
            },
            "results": {
                "explorer__60": {
                    "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.03}}},
                    "candidate": {
                        "metrics": {"success": True, "total_return": 0.08, "max_drawdown": -0.06},
                        "execution_diagnostics": {
                            "orders": {"total": 12, "rejected": 0, "cash_constrained_partial_fill": 0, "rejection_reasons": {}},
                            "cost": {"turnover": 0.18, "fees_total": 1.0, "slippage_cost_abs": 0.2}
                        }
                    },
                    "candidate_held_add_experiment": {
                        "metrics": {"success": True, "total_return": 0.09},
                        "execution_diagnostics": {
                            "orders": {"total": 14, "rejected": 0, "cash_constrained_partial_fill": 0, "rejection_reasons": {}},
                            "cost": {"fees_total": 1.2, "slippage_cost_abs": 0.25}
                        }
                    },
                },
                "stable__60": {
                    "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.10}}},
                    "candidate": {"metrics": {"success": True, "total_return": 0.12}},
                    "candidate_governed": {"metrics": {"success": True, "total_return": 0.15}},
                },
                "trend__60": {
                    "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.05}}},
                    "candidate": {"metrics": {"success": True, "total_return": 0.06}},
                    "candidate_governed": {"metrics": {"success": True, "total_return": 0.09}},
                },
            },
        },
    )

    hist_dir = tmp_path / "runtime_data" / "trading_plan_offline_eval_history"
    for d in ["2026-01-06", "2026-01-05", "2026-01-04", "2026-01-03"]:
        _write_json(hist_dir / f"{d}_offline_eval.json", _mk_offline_eval_report(window_end=d, cand=0.12, eq=0.10, gov=0.15))

    out = generate_promotion_evidence_report(offline_eval_last_path=offline_eval_last, preferred_horizon=60, write=False)
    gate = _dict_get(out, "explorer_held_add_gate")
    assert gate.get("scope") == "explorer_held_add_c2"
    assert gate.get("sample_gate_status") == "project_level_ready"
    assert gate.get("risk_gate_status") == "baseline_compare_incomplete"
    assert gate.get("business_compare_status") == "compare_metrics_missing"
    assert gate.get("experiment_metrics_status") == "incomplete"
    assert gate.get("gate_decision") == "defer"
    assert gate.get("gate_headline") == "探索席位 当前可继续观察，不建议立即补 held_add"
    assert gate.get("compare_summary") == "实验对照未齐：缺收益/回撤/换手完整对照"
    assert "对照指标还不完整" in str(gate.get("gate_claim_boundary") or "")
    assert "收益/回撤/换手对照" in str(gate.get("gate_next_focus") or "")


def test_promotion_evidence_emits_explorer_held_add_gate_pass_when_compare_ready(tmp_path: Path, monkeypatch) -> None:
    from zservices.trading.promotion_evidence_service import generate_promotion_evidence_report

    monkeypatch.chdir(tmp_path)
    (tmp_path / "runtime_data").mkdir(parents=True, exist_ok=True)

    offline_eval_last = tmp_path / "runtime_data" / "trading_plan_offline_eval_last.json"
    _write_json(
        offline_eval_last,
        {
            "run_id": "abc",
            "generated_at": "2026-01-11T00:00:00+00:00",
            "window_end": "2026-01-10",
            "inputs": {
                "artifact_identity": "formal_official_historical",
                "trader_evidence_window_end": {
                    "explorer": {"plan_summary": {"status": "success", "order_count": 4}}
                }
            },
            "results": {
                "explorer__60": {
                    "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.03}}},
                    "candidate": {
                        "metrics": {"success": True, "total_return": 0.08, "max_drawdown": -0.06},
                        "execution_diagnostics": {
                            "orders": {"total": 12, "rejected": 0, "cash_constrained_partial_fill": 0, "rejection_reasons": {}},
                            "cost": {"turnover": 0.18, "fees_total": 1.0, "slippage_cost_abs": 0.2}
                        }
                    },
                    "candidate_held_add_experiment": {
                        "metrics": {"success": True, "total_return": 0.09, "max_drawdown": -0.07},
                        "execution_diagnostics": {
                            "orders": {"total": 14, "rejected": 0, "cash_constrained_partial_fill": 0, "rejection_reasons": {}},
                            "cost": {"turnover": 0.22, "fees_total": 1.2, "slippage_cost_abs": 0.25}
                        }
                    },
                },
                "stable__60": {
                    "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.10}}},
                    "candidate": {"metrics": {"success": True, "total_return": 0.12}},
                    "candidate_governed": {"metrics": {"success": True, "total_return": 0.15}},
                },
                "trend__60": {
                    "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.05}}},
                    "candidate": {"metrics": {"success": True, "total_return": 0.06}},
                    "candidate_governed": {"metrics": {"success": True, "total_return": 0.09}},
                },
            },
        },
    )

    hist_dir = tmp_path / "runtime_data" / "trading_plan_offline_eval_history"
    for d in ["2026-01-06", "2026-01-05", "2026-01-04", "2026-01-03"]:
        _write_json(hist_dir / f"{d}_offline_eval.json", _mk_offline_eval_report(window_end=d, cand=0.12, eq=0.10, gov=0.15))

    out = generate_promotion_evidence_report(offline_eval_last_path=offline_eval_last, preferred_horizon=60, write=False)
    gate = _dict_get(out, "explorer_held_add_gate")
    assert gate.get("scope") == "explorer_held_add_c2"
    assert gate.get("risk_gate_status") == "risk_within_limits"
    assert gate.get("business_compare_status") == "better_or_equal"
    assert gate.get("gate_decision") == "pass"
    assert gate.get("gate_headline") == "探索席位 可进入最小 held_add 实验"
    assert gate.get("compare_summary") == "实验收益=9.0% | 当前收益=8.0% | 回撤多1.0% | 换手多4.0%"
    assert abs(_num_or_zero(gate.get("delta_vs_current_explorer")) - 0.01) < 1e-12
    assert abs(_num_or_zero(gate.get("max_drawdown_worsen")) - 0.01) < 1e-12
    assert abs(_num_or_zero(gate.get("turnover_worsen")) - 0.04) < 1e-12




def test_promotion_evidence_emits_opportunistic_held_add_gate_defer_when_project_windows_insufficient(tmp_path: Path, monkeypatch) -> None:
    from zservices.trading.promotion_evidence_service import generate_promotion_evidence_report

    monkeypatch.chdir(tmp_path)
    (tmp_path / "runtime_data").mkdir(parents=True, exist_ok=True)

    offline_eval_last = tmp_path / "runtime_data" / "trading_plan_offline_eval_last.json"
    _write_json(
        offline_eval_last,
        {
            "run_id": "abc",
            "generated_at": "2026-01-11T00:00:00+00:00",
            "window_end": "2026-01-10",
            "inputs": {
                "artifact_identity": "formal_official_historical",
                "trader_evidence_window_end": {
                    "opportunistic": {"plan_summary": {"status": "success", "order_count": 4}}
                }
            },
            "results": {
                "opportunistic__60": {
                    "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.03}}},
                    "candidate": {
                        "metrics": {"success": True, "total_return": 0.08, "max_drawdown": -0.06},
                        "execution_diagnostics": {
                            "orders": {"total": 12, "rejected": 0, "cash_constrained_partial_fill": 0, "rejection_reasons": {}},
                            "cost": {"turnover": 0.18, "fees_total": 1.0, "slippage_cost_abs": 0.2}
                        }
                    },
                    "candidate_held_add_experiment": {
                        "metrics": {"success": True, "total_return": 0.09, "max_drawdown": -0.07},
                        "execution_diagnostics": {
                            "orders": {"total": 14, "rejected": 0, "cash_constrained_partial_fill": 0, "rejection_reasons": {}},
                            "cost": {"turnover": 0.22, "fees_total": 1.2, "slippage_cost_abs": 0.25}
                        }
                    },
                },
                "stable__60": {
                    "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.10}}},
                    "candidate": {"metrics": {"success": True, "total_return": 0.12}},
                    "candidate_governed": {"metrics": {"success": True, "total_return": 0.15}},
                },
                "explorer__60": {
                    "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.05}}},
                    "candidate": {"metrics": {"success": True, "total_return": 0.06}},
                    "candidate_governed": {"metrics": {"success": True, "total_return": 0.09}},
                },
            },
        },
    )

    hist_dir = tmp_path / "runtime_data" / "trading_plan_offline_eval_history"
    _write_json(hist_dir / "2026-01-06_offline_eval.json", _mk_offline_eval_report(window_end="2026-01-06", cand=0.12, eq=0.10, gov=0.15))

    out = generate_promotion_evidence_report(offline_eval_last_path=offline_eval_last, preferred_horizon=60, write=False)
    gate = _dict_get(out, "opportunistic_held_add_gate")
    assert gate.get("scope") == "opportunistic_held_add_c2"
    assert gate.get("sample_gate_status") == "insufficient_project_windows"
    assert gate.get("observed_project_real_weekly_windows") == 2
    assert gate.get("required_windows") == 3
    assert gate.get("gate_decision") == "defer"
    assert gate.get("gate_reason") == "sample_gate_not_ready"


def test_promotion_evidence_emits_opportunistic_held_add_gate_defer_when_project_horizon_insufficient(tmp_path: Path, monkeypatch) -> None:
    from zservices.trading.promotion_evidence_service import generate_promotion_evidence_report

    monkeypatch.chdir(tmp_path)
    (tmp_path / "runtime_data").mkdir(parents=True, exist_ok=True)

    offline_eval_last = tmp_path / "runtime_data" / "trading_plan_offline_eval_last.json"
    _write_json(
        offline_eval_last,
        {
            "run_id": "abc",
            "generated_at": "2026-01-11T00:00:00+00:00",
            "window_end": "2026-01-10",
            "inputs": {
                "artifact_identity": "formal_official_historical",
                "trader_evidence_window_end": {
                    "opportunistic": {"plan_summary": {"status": "success", "order_count": 4}}
                }
            },
            "results": {
                "opportunistic__20": {
                    "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.02}}},
                    "candidate": {
                        "metrics": {"success": True, "total_return": 0.06, "max_drawdown": -0.05},
                        "execution_diagnostics": {
                            "orders": {"total": 10, "rejected": 0, "cash_constrained_partial_fill": 0, "rejection_reasons": {}},
                            "cost": {"turnover": 0.16, "fees_total": 1.0, "slippage_cost_abs": 0.2}
                        }
                    },
                    "candidate_held_add_experiment": {
                        "metrics": {"success": True, "total_return": 0.07, "max_drawdown": -0.055},
                        "execution_diagnostics": {
                            "orders": {"total": 11, "rejected": 0, "cash_constrained_partial_fill": 0, "rejection_reasons": {}},
                            "cost": {"turnover": 0.19, "fees_total": 1.1, "slippage_cost_abs": 0.22}
                        }
                    },
                },
                "stable__20": {
                    "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.08}}},
                    "candidate": {"metrics": {"success": True, "total_return": 0.10}},
                    "candidate_governed": {"metrics": {"success": True, "total_return": 0.12}},
                },
                "explorer__20": {
                    "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.04}}},
                    "candidate": {"metrics": {"success": True, "total_return": 0.05}},
                    "candidate_governed": {"metrics": {"success": True, "total_return": 0.06}},
                },
            },
        },
    )

    hist_dir = tmp_path / "runtime_data" / "trading_plan_offline_eval_history"
    for d in ["2026-01-06", "2026-01-05"]:
        _write_json(hist_dir / f"{d}_offline_eval.json", _mk_offline_eval_report(window_end=d, cand=0.12, eq=0.10, gov=0.15))

    out = generate_promotion_evidence_report(offline_eval_last_path=offline_eval_last, preferred_horizon=20, write=False)
    gate = _dict_get(out, "opportunistic_held_add_gate")
    assert gate.get("scope") == "opportunistic_held_add_c2"
    assert gate.get("sample_gate_status") == "insufficient_project_horizon"
    assert gate.get("observed_project_real_weekly_windows") == 3
    assert gate.get("preferred_horizon") == 20
    assert gate.get("required_trading_days") == 60
    assert gate.get("gate_decision") == "defer"
    assert gate.get("gate_reason") == "sample_gate_not_ready"


def test_promotion_evidence_emits_opportunistic_held_add_gate_defer_when_project_compare_windows_insufficient(tmp_path: Path, monkeypatch) -> None:
    from zservices.trading.promotion_evidence_service import generate_promotion_evidence_report

    monkeypatch.chdir(tmp_path)
    (tmp_path / "runtime_data").mkdir(parents=True, exist_ok=True)

    offline_eval_last = tmp_path / "runtime_data" / "trading_plan_offline_eval_last.json"
    _write_json(
        offline_eval_last,
        {
            "run_id": "abc",
            "generated_at": "2026-01-11T00:00:00+00:00",
            "window_end": "2026-01-10",
            "inputs": {
                "artifact_identity": "formal_official_historical",
                "trader_evidence_window_end": {
                    "opportunistic": {"plan_summary": {"status": "success", "order_count": 4}}
                }
            },
            "results": {
                "opportunistic__60": {
                    "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.03}}},
                    "candidate": {
                        "metrics": {"success": True, "total_return": 0.08, "max_drawdown": -0.06},
                        "execution_diagnostics": {
                            "orders": {"total": 12, "rejected": 0, "cash_constrained_partial_fill": 0, "rejection_reasons": {}},
                            "cost": {"turnover": 0.18, "fees_total": 1.0, "slippage_cost_abs": 0.2}
                        }
                    },
                    "candidate_held_add_experiment": {
                        "metrics": {"success": True, "total_return": 0.09, "max_drawdown": -0.07},
                        "execution_diagnostics": {
                            "orders": {"total": 14, "rejected": 0, "cash_constrained_partial_fill": 0, "rejection_reasons": {}},
                            "cost": {"turnover": 0.22, "fees_total": 1.2, "slippage_cost_abs": 0.25}
                        }
                    },
                },
                "stable__60": {
                    "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.10}}},
                    "candidate": {"metrics": {"success": True, "total_return": 0.12}},
                    "candidate_governed": {"metrics": {"success": True, "total_return": 0.15}},
                },
                "explorer__60": {
                    "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.05}}},
                    "candidate": {"metrics": {"success": True, "total_return": 0.06}},
                    "candidate_governed": {"metrics": {"success": True, "total_return": 0.09}},
                },
            },
        },
    )

    hist_dir = tmp_path / "runtime_data" / "trading_plan_offline_eval_history"
    _write_json(hist_dir / "2026-01-06_offline_eval.json", _mk_offline_eval_report(window_end="2026-01-06", cand=0.12, eq=0.10, gov=0.15))
    _write_json(hist_dir / "2026-01-05_offline_eval.json", _mk_offline_eval_report(window_end="2026-01-05", cand=0.12, eq=0.10, gov=0.15))

    out = generate_promotion_evidence_report(offline_eval_last_path=offline_eval_last, preferred_horizon=60, write=False)
    gate = _dict_get(out, "opportunistic_held_add_gate")
    assert gate.get("sample_gate_status") == "project_level_ready"
    assert gate.get("project_compare_status") == "insufficient_compare_windows"
    assert gate.get("project_compare_ready_windows") == 1
    assert gate.get("project_compare_positive_delta_windows") == 1
    assert gate.get("gate_decision") == "defer"
    assert gate.get("gate_reason") == "project_compare_not_ready"


def test_promotion_evidence_emits_opportunistic_held_add_gate_defer_when_project_compare_positive_windows_insufficient(tmp_path: Path, monkeypatch) -> None:
    from zservices.trading.promotion_evidence_service import generate_promotion_evidence_report

    monkeypatch.chdir(tmp_path)
    (tmp_path / "runtime_data").mkdir(parents=True, exist_ok=True)

    offline_eval_last = tmp_path / "runtime_data" / "trading_plan_offline_eval_last.json"
    _write_json(
        offline_eval_last,
        {
            "run_id": "abc",
            "generated_at": "2026-01-11T00:00:00+00:00",
            "window_end": "2026-01-10",
            "inputs": {
                "artifact_identity": "formal_official_historical",
                "trader_evidence_window_end": {
                    "opportunistic": {"plan_summary": {"status": "success", "order_count": 4}}
                }
            },
            "results": {
                "opportunistic__60": {
                    "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.03}}},
                    "candidate": {
                        "metrics": {"success": True, "total_return": 0.08, "max_drawdown": -0.06},
                        "execution_diagnostics": {
                            "orders": {"total": 12, "rejected": 0, "cash_constrained_partial_fill": 0, "rejection_reasons": {}},
                            "cost": {"turnover": 0.18, "fees_total": 1.0, "slippage_cost_abs": 0.2}
                        }
                    },
                    "candidate_held_add_experiment": {
                        "metrics": {"success": True, "total_return": 0.09, "max_drawdown": -0.07},
                        "execution_diagnostics": {
                            "orders": {"total": 14, "rejected": 0, "cash_constrained_partial_fill": 0, "rejection_reasons": {}},
                            "cost": {"turnover": 0.22, "fees_total": 1.2, "slippage_cost_abs": 0.25}
                        }
                    },
                },
                "stable__60": {
                    "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.10}}},
                    "candidate": {"metrics": {"success": True, "total_return": 0.12}},
                    "candidate_governed": {"metrics": {"success": True, "total_return": 0.15}},
                },
                "explorer__60": {
                    "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.05}}},
                    "candidate": {"metrics": {"success": True, "total_return": 0.06}},
                    "candidate_governed": {"metrics": {"success": True, "total_return": 0.09}},
                },
            },
        },
    )

    hist_dir = tmp_path / "runtime_data" / "trading_plan_offline_eval_history"
    _write_json(
        hist_dir / "2026-01-06_offline_eval.json",
        _mk_opportunistic_held_add_compare_report(window_end="2026-01-06", cand=0.01, eq=0.03, exp=0.02),
    )
    _write_json(
        hist_dir / "2026-01-05_offline_eval.json",
        _mk_opportunistic_held_add_compare_report(window_end="2026-01-05", cand=0.02, eq=0.02, exp=0.03),
    )

    out = generate_promotion_evidence_report(offline_eval_last_path=offline_eval_last, preferred_horizon=60, write=False)
    gate = _dict_get(out, "opportunistic_held_add_gate")
    assert gate.get("sample_gate_status") == "project_level_ready"
    assert gate.get("project_compare_status") == "insufficient_positive_windows"
    assert gate.get("project_compare_ready_windows") == 3
    assert gate.get("project_compare_positive_delta_windows") == 1
    assert gate.get("gate_decision") == "defer"
    assert gate.get("gate_reason") == "project_compare_not_ready"


def test_promotion_evidence_emits_opportunistic_held_add_gate_pass_when_compare_ready(tmp_path: Path, monkeypatch) -> None:
    from zservices.trading.promotion_evidence_service import generate_promotion_evidence_report

    monkeypatch.chdir(tmp_path)
    (tmp_path / "runtime_data").mkdir(parents=True, exist_ok=True)

    offline_eval_last = tmp_path / "runtime_data" / "trading_plan_offline_eval_last.json"
    _write_json(
        offline_eval_last,
        {
            "run_id": "abc",
            "generated_at": "2026-01-11T00:00:00+00:00",
            "window_end": "2026-01-10",
            "inputs": {
                "artifact_identity": "formal_official_historical",
                "trader_evidence_window_end": {
                    "opportunistic": {"plan_summary": {"status": "success", "order_count": 4}}
                }
            },
            "results": {
                "opportunistic__60": {
                    "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.03}}},
                    "candidate": {
                        "metrics": {"success": True, "total_return": 0.08, "max_drawdown": -0.06},
                        "execution_diagnostics": {
                            "orders": {"total": 12, "rejected": 0, "cash_constrained_partial_fill": 0, "rejection_reasons": {}},
                            "cost": {"turnover": 0.18, "fees_total": 1.0, "slippage_cost_abs": 0.2}
                        }
                    },
                    "candidate_held_add_experiment": {
                        "metrics": {"success": True, "total_return": 0.09, "max_drawdown": -0.07},
                        "execution_diagnostics": {
                            "orders": {"total": 14, "rejected": 0, "cash_constrained_partial_fill": 0, "rejection_reasons": {}},
                            "cost": {"turnover": 0.22, "fees_total": 1.2, "slippage_cost_abs": 0.25}
                        }
                    },
                },
                "stable__60": {
                    "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.10}}},
                    "candidate": {"metrics": {"success": True, "total_return": 0.12}},
                    "candidate_governed": {"metrics": {"success": True, "total_return": 0.15}},
                },
                "explorer__60": {
                    "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.05}}},
                    "candidate": {"metrics": {"success": True, "total_return": 0.06}},
                    "candidate_governed": {"metrics": {"success": True, "total_return": 0.09}},
                },
            },
        },
    )

    hist_dir = tmp_path / "runtime_data" / "trading_plan_offline_eval_history"
    _write_json(
        hist_dir / "2026-01-06_offline_eval.json",
        _mk_opportunistic_held_add_compare_report(window_end="2026-01-06", cand=0.07, eq=0.03, exp=0.08),
    )
    _write_json(
        hist_dir / "2026-01-05_offline_eval.json",
        _mk_opportunistic_held_add_compare_report(window_end="2026-01-05", cand=0.06, eq=0.02, exp=0.07),
    )

    out = generate_promotion_evidence_report(offline_eval_last_path=offline_eval_last, preferred_horizon=60, write=False)
    gate = _dict_get(out, "opportunistic_held_add_gate")
    assert gate.get("scope") == "opportunistic_held_add_c2"
    assert gate.get("sample_gate_status") == "project_level_ready"
    assert gate.get("project_compare_status") == "ready"
    assert gate.get("project_compare_ready_windows") == 3
    assert gate.get("project_compare_positive_delta_windows") == 3
    assert gate.get("risk_gate_status") == "risk_within_limits"
    assert gate.get("business_compare_status") == "better_or_equal"
    assert gate.get("gate_decision") == "pass"
    assert gate.get("gate_headline") == "机会席位 可进入最小 held_add 实验"
    assert gate.get("compare_summary") == "实验收益=9.0% | 当前收益=8.0% | 回撤多1.0% | 换手多4.0%"
    assert abs(_num_or_zero(gate.get("delta_vs_current_trader")) - 0.01) < 1e-12
    assert abs(_num_or_zero(gate.get("max_drawdown_worsen")) - 0.01) < 1e-12
    assert abs(_num_or_zero(gate.get("turnover_worsen")) - 0.04) < 1e-12

def test_promotion_evidence_emits_trend_held_add_gate_pass_when_compare_ready(tmp_path: Path, monkeypatch) -> None:
    from zservices.trading.promotion_evidence_service import generate_promotion_evidence_report

    monkeypatch.chdir(tmp_path)
    (tmp_path / "runtime_data").mkdir(parents=True, exist_ok=True)

    offline_eval_last = tmp_path / "runtime_data" / "trading_plan_offline_eval_last.json"
    _write_json(
        offline_eval_last,
        {
            "run_id": "abc",
            "generated_at": "2026-01-11T00:00:00+00:00",
            "window_end": "2026-01-10",
            "inputs": {
                "artifact_identity": "formal_official_historical",
                "trader_evidence_window_end": {
                    "trend": {"plan_summary": {"status": "success", "order_count": 4}}
                }
            },
            "results": {
                "trend__60": {
                    "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.03}}},
                    "candidate": {
                        "metrics": {"success": True, "total_return": 0.08, "max_drawdown": -0.06},
                        "execution_diagnostics": {
                            "orders": {"total": 12, "rejected": 0, "cash_constrained_partial_fill": 0, "rejection_reasons": {}},
                            "cost": {"turnover": 0.18, "fees_total": 1.0, "slippage_cost_abs": 0.2}
                        }
                    },
                    "candidate_held_add_experiment": {
                        "metrics": {"success": True, "total_return": 0.09, "max_drawdown": -0.07},
                        "execution_diagnostics": {
                            "orders": {"total": 14, "rejected": 0, "cash_constrained_partial_fill": 0, "rejection_reasons": {}},
                            "cost": {"turnover": 0.22, "fees_total": 1.2, "slippage_cost_abs": 0.25}
                        }
                    },
                },
                "stable__60": {
                    "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.10}}},
                    "candidate": {"metrics": {"success": True, "total_return": 0.12}},
                    "candidate_governed": {"metrics": {"success": True, "total_return": 0.15}},
                },
                "explorer__60": {
                    "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.05}}},
                    "candidate": {"metrics": {"success": True, "total_return": 0.06}},
                    "candidate_governed": {"metrics": {"success": True, "total_return": 0.09}},
                },
            },
        },
    )

    hist_dir = tmp_path / "runtime_data" / "trading_plan_offline_eval_history"
    for d in ["2026-01-06", "2026-01-05", "2026-01-04", "2026-01-03"]:
        _write_json(hist_dir / f"{d}_offline_eval.json", _mk_offline_eval_report(window_end=d, cand=0.12, eq=0.10, gov=0.15))

    out = generate_promotion_evidence_report(offline_eval_last_path=offline_eval_last, preferred_horizon=60, write=False)
    gate = _dict_get(out, "trend_held_add_gate")
    assert gate.get("scope") == "trend_held_add_c2"
    assert gate.get("risk_gate_status") == "risk_within_limits"
    assert gate.get("business_compare_status") == "better_or_equal"
    assert gate.get("gate_decision") == "pass"
    assert gate.get("gate_headline") == "趋势席位 可进入最小 held_add 实验"
    assert gate.get("compare_summary") == "实验收益=9.0% | 当前收益=8.0% | 回撤多1.0% | 换手多4.0%"
    assert abs(_num_or_zero(gate.get("delta_vs_current_trader")) - 0.01) < 1e-12
    assert abs(_num_or_zero(gate.get("max_drawdown_worsen")) - 0.01) < 1e-12
    assert abs(_num_or_zero(gate.get("turnover_worsen")) - 0.04) < 1e-12


def test_promotion_evidence_surfaces_rl_registry_gate_summary_from_latest_batch(tmp_path: Path, monkeypatch) -> None:
    from zservices.trading.promotion_evidence_service import generate_promotion_evidence_report

    monkeypatch.chdir(tmp_path)
    (tmp_path / "runtime_data").mkdir(parents=True, exist_ok=True)

    offline_eval_last = tmp_path / "runtime_data" / "trading_plan_offline_eval_last.json"
    _write_json(
        offline_eval_last,
        _mk_offline_eval_report(window_end="2026-01-10", cand=0.12, eq=0.10, gov=0.15),
    )

    hist_dir = tmp_path / "runtime_data" / "trading_plan_offline_eval_history"
    for d in ["2026-01-06", "2026-01-05", "2026-01-04", "2026-01-03"]:
        _write_json(hist_dir / f"{d}_offline_eval.json", _mk_offline_eval_report(window_end=d, cand=0.12, eq=0.10, gov=0.15))

    manifest_path = tmp_path / "runtime_data" / "training_runs" / "rl_stable_demo" / "manifest.json"
    _write_json(
        manifest_path,
        {
            "metadata": {
                "registry_write_gate": {
                    "allowed": False,
                    "reason": "compare_summary_not_ready",
                    "compare_summary_status": "degraded",
                },
                "promotion_decision": {
                    "promoted": False,
                    "reason": "challenger_compare_summary_not_ready",
                },
            }
        },
    )

    _write_json(
        tmp_path / "runtime_data" / "tmp" / "rl_training_batch_last.json",
        {
            "batch_id": "batch_demo",
            "as_of_date": "2026-01-10",
            "results_by_trader_type": {
                "stable": {
                    "result": {
                        "manifest_path": str(manifest_path),
                    }
                }
            },
        },
    )

    out = generate_promotion_evidence_report(offline_eval_last_path=offline_eval_last, write=False)
    rl_gate = _dict_get(out, "rl_registry_gate")
    recommendation = _dict_get(out, "recommendation")

    assert rl_gate.get("status") == "ready"
    assert rl_gate.get("blocked_traders") == ["stable"]
    assert "训练对比摘要未就绪" in str(rl_gate.get("summary_line") or "")
    assert recommendation.get("rl_registry_gate_status") == "ready"
    assert recommendation.get("rl_registry_gate_blocked_traders") == ["stable"]
    assert "训练对比摘要未就绪" in str(recommendation.get("rl_registry_gate_summary") or "")


def test_promotion_evidence_reports_stale_baseline_window_registry_gate(tmp_path: Path, monkeypatch) -> None:
    from zservices.trading.promotion_evidence_service import generate_promotion_evidence_report

    monkeypatch.chdir(tmp_path)
    (tmp_path / "runtime_data").mkdir(parents=True, exist_ok=True)

    offline_eval_last = tmp_path / "runtime_data" / "trading_plan_offline_eval_last.json"
    _write_json(
        offline_eval_last,
        _mk_offline_eval_report(window_end="2026-06-16", cand=0.12, eq=0.10, gov=0.15),
    )

    manifest_path = tmp_path / "runtime_data" / "training_runs" / "rl_stable_demo" / "manifest.json"
    _write_json(
        manifest_path,
        {
            "metadata": {
                "registry_write_gate": {
                    "allowed": False,
                    "reason": "compare_baseline_as_of_date_mismatch",
                    "compare_summary_status": "ready",
                    "compare_baseline_as_of_date": "2026-06-05",
                    "current_as_of_date": "2026-06-16",
                },
                "promotion_decision": {
                    "promoted": True,
                    "reason": "model_gate_passed",
                },
            }
        },
    )

    _write_json(
        tmp_path / "runtime_data" / "tmp" / "rl_training_batch_last.json",
        {
            "batch_id": "batch_demo",
            "as_of_date": "2026-06-16",
            "results_by_trader_type": {
                "stable": {
                    "result": {
                        "manifest_path": str(manifest_path),
                    }
                }
            },
        },
    )

    out = generate_promotion_evidence_report(offline_eval_last_path=offline_eval_last, write=False)
    rl_gate = _dict_get(out, "rl_registry_gate")
    recommendation = _dict_get(out, "recommendation")

    assert rl_gate.get("status") == "ready"
    assert rl_gate.get("blocked_traders") == ["stable"]
    assert "冠军对照窗口不是当前交易日" in str(rl_gate.get("summary_line") or "")
    assert recommendation.get("rl_registry_gate_status") == "ready"
    assert recommendation.get("rl_registry_gate_blocked_traders") == ["stable"]
    assert "冠军对照窗口不是当前交易日" in str(recommendation.get("rl_registry_gate_summary") or "")


def test_promotion_evidence_prefers_mainline_batch_over_evidence_latest(tmp_path: Path, monkeypatch) -> None:
    from zservices.trading.promotion_evidence_service import generate_promotion_evidence_report

    monkeypatch.chdir(tmp_path)
    runtime_dir = tmp_path / "runtime_data"
    runtime_dir.mkdir(parents=True, exist_ok=True)

    offline_eval_last = runtime_dir / "trading_plan_offline_eval_last.json"
    _write_json(
        offline_eval_last,
        _mk_offline_eval_report(window_end="2026-06-16", cand=0.12, eq=0.10, gov=0.15),
    )

    mainline_manifest_path = runtime_dir / "training_runs" / "rl_stable_mainline" / "manifest.json"
    _write_json(
        mainline_manifest_path,
        {
            "metadata": {
                "registry_write_gate": {
                    "allowed": False,
                    "reason": "compare_summary_not_ready",
                    "compare_summary_status": "degraded",
                },
                "promotion_decision": {
                    "promoted": False,
                    "reason": "challenger_compare_summary_not_ready",
                },
            }
        },
    )

    tmp_dir = runtime_dir / "tmp"
    batch_dir = tmp_dir / "rl_training_batch"
    batch_dir.mkdir(parents=True, exist_ok=True)
    _write_json(
        tmp_dir / "rl_training_batch_last.json",
        {
            "batch_id": "evidence_batch",
            "as_of_date": "2026-06-16",
            "mode": "formal",
            "results_by_trader_type": {
                "explorer": {
                    "planned": {"meta": {"request_purpose": "explorer_same_day_current_formal_baseline_evidence"}},
                    "result": {},
                }
            },
        },
    )
    _write_json(
        batch_dir / "mainline_batch.json",
        {
            "batch_id": "mainline_batch",
            "as_of_date": "2026-06-16",
            "mode": "formal",
            "results_by_trader_type": {
                "stable": {
                    "planned": {"meta": {"request_purpose": "periodic_scratch_challenger"}},
                    "result": {"manifest_path": str(mainline_manifest_path)},
                }
            },
        },
    )

    out = generate_promotion_evidence_report(offline_eval_last_path=offline_eval_last, write=False)
    rl_gate = _dict_get(out, "rl_registry_gate")
    recommendation = _dict_get(out, "recommendation")

    assert rl_gate.get("status") == "ready"
    assert rl_gate.get("blocked_traders") == ["stable"]
    assert "训练对比摘要未就绪" in str(rl_gate.get("summary_line") or "")
    assert recommendation.get("rl_registry_gate_status") == "ready"
    assert recommendation.get("rl_registry_gate_blocked_traders") == ["stable"]


def test_promotion_evidence_reads_stock_selection_quality_reference_without_recomputing(tmp_path: Path, monkeypatch) -> None:
    from zservices.trading.promotion_evidence_service import generate_promotion_evidence_report

    monkeypatch.chdir(tmp_path)
    runtime_dir = tmp_path / "runtime_data"
    runtime_dir.mkdir(parents=True, exist_ok=True)

    offline_eval_last = runtime_dir / "trading_plan_offline_eval_last.json"
    _write_json(
        offline_eval_last,
        _mk_offline_eval_report(window_end="2026-01-10", cand=0.12, eq=0.10, gov=0.15),
    )

    hist_dir = runtime_dir / "trading_plan_offline_eval_history"
    for d in ["2026-01-06", "2026-01-05", "2026-01-04", "2026-01-03"]:
        _write_json(hist_dir / f"{d}_offline_eval.json", _mk_offline_eval_report(window_end=d, cand=0.12, eq=0.10, gov=0.15))

    _write_json(
        runtime_dir / "stock_selection_quality_last.json",
        {
            "generated_at": "2026-01-10T10:00:00+00:00",
            "as_of_date": "2026-01-10",
            "execution_mode": "training_manifest_replay",
            "source": "training_manifest_full_features",
            "canonical_horizons_days": [5, 10, 20, 60],
            "by_trader": {
                "stable": {
                    "rank_ic_by_horizon": {
                        "60d": {
                            "rank_ic_mean": 0.11,
                            "ic_ir": 1.3,
                            "positive_rate": 0.66,
                            "coverage": 0.9,
                            "sample_days": 18,
                        }
                    },
                    "decile_spread_by_horizon": {"60d": {"spread": 0.07}},
                    "topk_quality_by_horizon": {
                        "60d": {"avg_return": 0.08, "q10_return": -0.03, "max_loss": -0.12}
                    },
                }
            },
        },
    )
    _write_json(
        runtime_dir / "stock_selection_quality_weekly_rollup_last.json",
        {
            "generated_at": "2026-01-10T11:00:00+00:00",
            "status": "ok",
            "as_of_date": "2026-01-10",
            "weekly_windows": [4, 12, 24],
            "summary": {
                "lane_snapshot_counts": {"real_weekly": 2, "replay_weekly": 3},
                "lane_week_counts": {"real_weekly": 1, "replay_weekly": 2},
            },
        },
    )
    _write_json(
        runtime_dir / "stock_selector_quality_repair_last.json",
        {
            "acceptance_protocol": {
                "version": "selector_money_first_v2",
                "window_weights_by_trader": {
                    "stable": {"5d": 0.05, "10d": 0.15, "20d": 0.40, "60d": 0.40},
                    "trend": {"5d": 0.10, "10d": 0.25, "20d": 0.40, "60d": 0.25},
                    "opportunistic": {"5d": 0.40, "10d": 0.35, "20d": 0.20, "60d": 0.05},
                    "explorer": {"5d": 0.25, "10d": 0.35, "20d": 0.30, "60d": 0.10},
                },
                "core_horizons_by_trader": {
                    "stable": ["20d", "60d"],
                    "trend": ["10d", "20d", "60d"],
                    "opportunistic": ["5d", "10d"],
                    "explorer": ["10d", "20d"],
                },
            },
            "acceptance_summary": {
                "status": "candidate_only",
                "summary_line": "先按 trader 风格权重看真钱层，再把整体 gate 当健康提示。",
            },
        },
    )

    out = generate_promotion_evidence_report(offline_eval_last_path=offline_eval_last, preferred_horizon=60, write=False)
    ref = _dict_get(out, "stock_selection_quality_reference")
    adopt_priority = _dict_get(out, "stock_selection_adopt_priority")
    ref_inputs = _dict_get(_dict_get(out, "inputs"), "stock_selection_quality_reference")
    recommendation = _dict_get(out, "recommendation")
    ref_snapshot = _dict_get(ref, "snapshot")
    lane_snapshot_counts = _dict_get(_dict_get(ref, "weekly_rollup"), "lane_snapshot_counts")
    stable_horizon = _dict_get(_dict_get(ref, "preferred_horizon_by_trader"), "stable")
    stable_weights = _dict_get(_dict_get(adopt_priority, "window_weights_by_trader"), "stable")
    core_horizons = _list_get(_dict_get(adopt_priority, "core_horizons_by_trader"), "opportunistic")
    priority_rows = _dict_rows_get(adopt_priority, "by_trader")

    assert ref.get("status") == "ready"
    assert ref_snapshot.get("window_match") is True
    assert lane_snapshot_counts.get("replay_weekly") == 3
    assert stable_horizon.get("rank_ic_mean") == pytest.approx(0.11)
    assert stable_horizon.get("selected_horizon_key") == "60d"
    assert adopt_priority.get("policy_version") == "selector_money_first_v2"
    assert adopt_priority.get("status") == "positive_or_flat"
    assert stable_weights.get("60d") == pytest.approx(0.40)
    assert core_horizons == ["5d", "10d"]
    assert adopt_priority.get("observation_only_horizons") == [1, 3]
    assert adopt_priority.get("profitability_gate_status") == "pass"
    assert "按 trader 风格权重看 5d/10d/20d/60d 真钱层" in str(adopt_priority.get("summary_line") or "")
    assert adopt_priority.get("repair_acceptance_status") == "candidate_only"
    stable_priority = next(row for row in priority_rows if row.get("trader_type") == "stable")
    assert stable_priority.get("weighted_top10_avg_return") == pytest.approx(0.08)
    assert stable_priority.get("weighted_rank_ic_mean") == pytest.approx(0.11)
    assert _dict_get(stable_priority, "top10_avg_return_by_horizon").get("60d") == pytest.approx(0.08)
    assert adopt_priority.get("ranking_by_weighted_top10") == ["stable"]
    assert ref_inputs.get("status") == "ready"
    assert str(ref_inputs.get("snapshot_path") or "").endswith("runtime_data/stock_selection_quality_last.json")
    assert str(ref_inputs.get("selector_repair_path") or "").endswith("runtime_data/stock_selector_quality_repair_last.json")
    assert recommendation.get("decision") == "propose_enforce_governed"
