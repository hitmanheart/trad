"""
文件路径：tests/unit/zservices/test_promotion_evidence_service.py
文件名：test_promotion_evidence_service.py
主要功能/职责：回归保护：PromotionEvidence 证据生成应基于本地 SSOT，可回放且不依赖 Web/DI。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest


def _write_json(path: Path, obj: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _mk_offline_eval_report(*, window_end: str, cand: float, eq: float, gov: float, ap: float | None = None) -> dict:
    # Minimal shape required by PromotionEvidence (results + window_end).
    def _row() -> dict:
        base = {
            "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": eq}}},
            "candidate": {"metrics": {"success": True, "total_return": cand}},
            "candidate_governed": {"metrics": {"success": True, "total_return": gov}},
        }
        if ap is not None:
            base["candidate_autogen_preview"] = {"metrics": {"success": True, "total_return": float(ap)}}
        return base

    out: dict = {
        "run_id": f"offline_eval_{window_end}",
        "generated_at": "2026-01-11T00:00:00+00:00",
        "window_end": window_end,
        "results": {},
    }
    for h in (20, 60):
        out["results"][f"stable__{h}"] = _row()
        out["results"][f"trend__{h}"] = _row()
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
    assert out["profitability_gate"]["status"] == "pass"
    rec = out.get("recommendation") if isinstance(out.get("recommendation"), dict) else {}
    assert rec.get("status") == "pending_review"
    assert rec.get("decision") == "propose_enforce_governed"
    assert rec.get("profitability_gate_status") == "pass"

    # ManualReview should surface this as a pending item (no auto switch).
    pending = list_pending_manual_reviews()
    assert any(getattr(it, "page_key", "") == "promotion_review" for it in pending)


@pytest.mark.parametrize("decision", ["propose_keep_default", "propose_enforce_governed"])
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


def test_profitability_gate_failure_overrides_recommendation(tmp_path: Path, monkeypatch) -> None:
    from zservices.trading.promotion_evidence_service import generate_promotion_evidence_report

    monkeypatch.chdir(tmp_path)
    (tmp_path / "runtime_data").mkdir(parents=True, exist_ok=True)

    offline_eval_last = tmp_path / "runtime_data" / "trading_plan_offline_eval_last.json"
    _write_json(offline_eval_last, _mk_offline_eval_report(window_end="2026-01-10", cand=0.12, eq=0.10, gov=0.15))

    hist_dir = tmp_path / "runtime_data" / "trading_plan_offline_eval_history"
    _write_json(hist_dir / "2026-01-06_offline_eval.json", _mk_offline_eval_report(window_end="2026-01-06", cand=0.12, eq=0.10, gov=0.15))
    _write_json(hist_dir / "2026-01-05_offline_eval.json", _mk_offline_eval_report(window_end="2026-01-05", cand=0.12, eq=0.10, gov=0.15))
    # One failing week: candidate underperforms equal_weight.
    _write_json(hist_dir / "2026-01-04_offline_eval.json", _mk_offline_eval_report(window_end="2026-01-04", cand=0.08, eq=0.10, gov=0.15))
    _write_json(hist_dir / "2026-01-03_offline_eval.json", _mk_offline_eval_report(window_end="2026-01-03", cand=0.12, eq=0.10, gov=0.15))

    out = generate_promotion_evidence_report(offline_eval_last_path=offline_eval_last, write=False)
    assert out["profitability_gate"]["status"] == "fail"
    rec = out["recommendation"]
    assert rec["decision"] == "propose_pause_and_investigate"
    assert rec["reason"] == "profitability_gate_failed"


def test_profitability_gate_dedup_window_end(tmp_path: Path, monkeypatch) -> None:
    """回归保护：同一 window_end 的重复离线评估不应“伪造周数”，从而错误触发 gate。"""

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
    assert out["profitability_gate"]["status"] == "insufficient_data"
    assert "missing_required_weeks_or_data" in str(out["profitability_gate"]["reason"])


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
    assert out["profitability_gate"]["status"] == "pass"
    assert out["execution_sanity"]["status"] == "fail"
    assert out["execution_sanity_calibration"]["facts_only"] is True
    rec = out["recommendation"]
    assert rec["decision"] == "propose_pause_and_investigate"
    assert rec["reason"] == "execution_sanity_failed"
    assert rec.get("execution_sanity_status") == "fail"


def test_execution_sanity_rejected_count_rule_only_applies_to_small_samples(tmp_path: Path, monkeypatch) -> None:
    """回归保护：当订单数已达到 ratio 判定阈值时，不应再用 rejected_count>=2 直接判 FAIL。"""

    from zservices.trading.promotion_evidence_service import generate_promotion_evidence_report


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
    assert out["profitability_gate"]["status"] == "pass"
    rec = out["recommendation"]
    assert rec["decision"] == "propose_pause_and_investigate"
    assert rec["reason"] == "paper_plan_chain_gap"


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
    rec = out["recommendation"]
    assert rec["decision"] != "propose_pause_and_investigate"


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
    rec = out["recommendation"]
    assert rec["decision"] == "propose_pause_and_investigate"
    assert rec["reason"] == "paper_trading_feedback_missing"

    monkeypatch.chdir(tmp_path)
    (tmp_path / "runtime_data").mkdir(parents=True, exist_ok=True)

    offline_eval_last = tmp_path / "runtime_data" / "trading_plan_offline_eval_last.json"
    rep = _mk_offline_eval_report(window_end="2026-01-10", cand=0.12, eq=0.10, gov=0.15)

    stable_60 = rep["results"]["stable__60"]
    stable_60["candidate"]["execution_diagnostics"] = _mk_execution_diag(total=20, rejected=2, cash_partial=0)
    _write_json(offline_eval_last, rep)

    # Provide offline-eval history to satisfy profitability gate (PASS).
    hist_dir = tmp_path / "runtime_data" / "trading_plan_offline_eval_history"
    for d in ["2026-01-06", "2026-01-05", "2026-01-04", "2026-01-03"]:
        _write_json(hist_dir / f"{d}_offline_eval.json", _mk_offline_eval_report(window_end=d, cand=0.12, eq=0.10, gov=0.15))

    out = generate_promotion_evidence_report(offline_eval_last_path=offline_eval_last, write=False)
    assert out["profitability_gate"]["status"] == "pass"
    assert out["execution_sanity"]["status"] in {"pass", "warn", "insufficient_data"}
    assert out["execution_sanity"]["status"] != "fail"
    assert out["execution_sanity"]["by_trader"]["stable"]["reason"] != "rejected_count_too_high"


def test_autogen_preview_recommendation_smoke(tmp_path: Path, monkeypatch) -> None:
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
            "results": {
                "stable__60": {
                    "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.10}}},
                    "candidate": {"metrics": {"success": True, "total_return": 0.12}},
                    "candidate_governed": {"metrics": {"success": True, "total_return": 0.15}},
                    "candidate_autogen_preview": {"metrics": {"success": True, "total_return": 0.20}},
                },
                "trend__60": {
                    "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.05}}},
                    "candidate": {"metrics": {"success": True, "total_return": 0.06}},
                    "candidate_governed": {"metrics": {"success": True, "total_return": 0.09}},
                    "candidate_autogen_preview": {"metrics": {"success": True, "total_return": 0.12}},
                },
            },
        },
    )

    # Provide offline-eval history to satisfy BOTH:
    # - candidate profitability gate
    # - autogen preview profitability gate
    hist_dir = tmp_path / "runtime_data" / "trading_plan_offline_eval_history"
    for d in ["2026-01-06", "2026-01-05", "2026-01-04", "2026-01-03"]:
        _write_json(
            hist_dir / f"{d}_offline_eval.json",
            _mk_offline_eval_report(window_end=d, cand=0.12, eq=0.10, gov=0.15, ap=0.14),
        )

    out = generate_promotion_evidence_report(
        offline_eval_last_path=offline_eval_last,
        preferred_horizon=60,
        min_traders_with_governed=2,
        min_traders_with_autogen_preview=2,
        write=False,
    )
    rec_ap = out.get("autogen_preview_recommendation") if isinstance(out.get("autogen_preview_recommendation"), dict) else {}
    assert rec_ap.get("status") == "pending_review"
    assert rec_ap.get("decision") == "propose_promote_autogen_preview"
