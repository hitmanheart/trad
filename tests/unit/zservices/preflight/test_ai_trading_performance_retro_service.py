"""
文件路径：tests/unit/zservices/preflight/test_ai_trading_performance_retro_service.py
文件名：test_ai_trading_performance_retro_service.py
文件职责：验证周/月 retro 周期、证据冻结、幂等和 AI review 发布边界。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from zservices.preflight import ai_trading_performance_retro_service as service


def _write_calendar(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "cal_date,is_open\n"
        "20260730,1\n"
        "20260731,1\n"
        "20260824,1\n"
        "20260825,1\n"
        "20260826,1\n"
        "20260827,1\n"
        "20260828,1\n",
        encoding="utf-8",
    )


def _evaluation(*, outcome_count: int = 20) -> dict[str, object]:
    comparisons = {
        "A-F": {
            "team": {
                "total_return_after_fee": 0.01,
                "max_drawdown": -0.02,
                "turnover_ratio": 0.03,
            }
        },
        "A-R": {"status": "unavailable_f_raw_diagnostic_only"},
        "F-R": {"status": "unavailable_f_raw_diagnostic_only"},
    }
    return {
        "schema_version": "ai_trading_decision_forward_evaluation_v1",
        "status": "ready",
        "outcome_day_count": outcome_count,
        "technical_coverage_ratio": 1.0,
        "fallback_day_count": 0,
        "comparisons": comparisons,
        "metrics_by_lane": {},
        "modification_attribution_by_trader": {},
        "selection_evidence": [],
        "checkpoints": {},
    }


def test_period_resolution_uses_completed_week_and_previous_month(tmp_path: Path) -> None:
    calendar = tmp_path / "calendar.csv"
    _write_calendar(calendar)

    weekly = service.resolve_retro_period(
        period_kind="weekly",
        reference_date="2026-08-29",
        calendar_path=calendar,
    )
    monthly = service.resolve_retro_period(
        period_kind="monthly",
        reference_date="2026-08-01",
        calendar_path=calendar,
    )

    assert weekly == {
        "kind": "weekly",
        "key": "2026-W35",
        "trading_date_start": "2026-08-24",
        "trading_date_end": "2026-08-28",
        "trading_day_count": 5,
    }
    assert monthly["key"] == "2026-07"
    assert monthly["trading_date_end"] == "2026-07-31"


def test_comparison_line_keeps_legacy_turnover_field() -> None:
    evaluation = {
        "comparisons": {
            "A-F": {
                "team": {
                    "total_return_after_fee": 0.1,
                    "max_drawdown": -0.2,
                    "turnover": 0.3,
                }
            }
        }
    }

    assert service._comparison_line(evaluation, "A-F", "team") == (
        "total_return_after_fee=0.1, max_drawdown=-0.2, turnover=0.3"
    )


def test_prepare_is_idempotent_and_rejects_same_period_evidence_drift(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = tmp_path / "project"
    calendar = project / "trad_data/unified/trading_calendar.csv"
    _write_calendar(calendar)
    research = project / "ai_trading/test/retro"
    formal = project / "formal"
    monkeypatch.setattr(
        service,
        "build_ai_trading_decision_forward_evaluation",
        lambda **_: _evaluation(),
    )

    first = service.prepare_ai_trading_performance_retro(
        period_kind="weekly",
        reference_date="2026-08-29",
        project_root=project,
        research_root=research,
        formal_account_root=formal,
        calendar_path=calendar,
    )
    second = service.prepare_ai_trading_performance_retro(
        period_kind="weekly",
        reference_date="2026-08-29",
        project_root=project,
        research_root=research,
        formal_account_root=formal,
        calendar_path=calendar,
    )

    assert first["evidence_sha256"] == second["evidence_sha256"]
    period_root = Path(str(first["period_root"]))
    assert (period_root / "deterministic_report.md").is_file()
    report = (period_root / "deterministic_report.md").read_text(encoding="utf-8")
    assert "- team A-F: total_return_after_fee=0.01, max_drawdown=-0.02, turnover_ratio=0.03" in report
    assert "- team A-R: unavailable_f_raw_diagnostic_only" in report
    assert "- stable A-F:" not in report
    assert json.loads((period_root / "manifest.json").read_text(encoding="utf-8"))[
        "status"
    ] == "partial"

    monkeypatch.setattr(
        service,
        "build_ai_trading_decision_forward_evaluation",
        lambda **_: _evaluation(outcome_count=21),
    )
    drift = service.prepare_ai_trading_performance_retro(
        period_kind="weekly",
        reference_date="2026-08-29",
        project_root=project,
        research_root=research,
        formal_account_root=formal,
        calendar_path=calendar,
    )
    assert drift["status"] == "drift"
    assert drift["reason"] == "ai_performance_retro_period_evidence_drift"
    assert drift["write_performed"] is False
    assert drift["existing_evidence_sha256"] != drift["candidate_evidence_sha256"]


def test_validate_updates_deterministic_report_status(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = tmp_path / "project"
    calendar = project / "trad_data/unified/trading_calendar.csv"
    _write_calendar(calendar)
    research = project / "ai_trading/test/retro"
    schema_path = project / "config/schemas/ai_trading_performance_retro_v1.schema.json"
    schema_path.parent.mkdir(parents=True, exist_ok=True)
    schema_path.write_text(
        json.dumps({
            "type": "object",
            "required": ["schema_version", "evidence_sha256", "period_kind", "period_key", "status", "summary", "findings", "proposals"],
            "properties": {
                "schema_version": {"const": "ai_trading_performance_retro_v1"},
                "evidence_sha256": {"type": "string"},
                "period_kind": {"type": "string"},
                "period_key": {"type": "string"},
                "status": {"type": "string"},
                "summary": {"type": "string"},
                "findings": {"type": "array"},
                "proposals": {"type": "array"},
            },
        }),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        service,
        "build_ai_trading_decision_forward_evaluation",
        lambda **_: _evaluation(),
    )
    prepared = service.prepare_ai_trading_performance_retro(
        period_kind="weekly",
        reference_date="2026-08-29",
        project_root=project,
        research_root=research,
        formal_account_root=project / "formal",
        calendar_path=calendar,
    )
    root = Path(str(prepared["period_root"]))
    report = root / "deterministic_report.md"
    assert "- ai_review_status: pending" in report.read_text(encoding="utf-8")
    review = {
        "schema_version": "ai_trading_performance_retro_v1",
        "evidence_sha256": prepared["evidence_sha256"],
        "period_kind": "weekly",
        "period_key": "2026-W35",
        "status": "insufficient_evidence",
        "summary": "Evidence is not mature enough for a rule proposal.",
        "findings": [],
        "proposals": [],
    }
    raw_review = root / "review.raw.json"
    raw_review.write_text(json.dumps(review), encoding="utf-8")
    service.validate_ai_trading_performance_retro(
        period_root=root,
        raw_review_path=raw_review,
        project_root=project,
        review_schema_path=Path("config/schemas/ai_trading_performance_retro_v1.schema.json"),
    )
    text = report.read_text(encoding="utf-8")
    assert "- status: ready" in text
    assert "- ai_review_status: validated" in text
    assert "AI review is not validated" not in text


def test_prepare_skips_drift_for_period_before_current_a_epoch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = tmp_path / "project"
    calendar = project / "trad_data/unified/trading_calendar.csv"
    _write_calendar(calendar)
    research = project / "ai_trading/test/retro"
    epoch = research / "accounts/A/account_epoch.json"
    epoch.parent.mkdir(parents=True, exist_ok=True)
    epoch.write_text(json.dumps({"seed_as_of_date": "2026-08-29"}), encoding="utf-8")
    formal = project / "formal"
    monkeypatch.setattr(
        service,
        "build_ai_trading_decision_forward_evaluation",
        lambda **_: _evaluation(outcome_count=20),
    )
    first = service.prepare_ai_trading_performance_retro(
        period_kind="weekly",
        reference_date="2026-08-29",
        project_root=project,
        research_root=research,
        formal_account_root=formal,
        calendar_path=calendar,
    )
    assert first["status"] == "partial"
    evidence_path = Path(str(first["evidence_path"]))
    before = evidence_path.read_text(encoding="utf-8")
    report_path = Path(str(first["period_root"])) / "deterministic_report.md"
    report_path.write_text(
        report_path.read_text(encoding="utf-8").replace(
            "- ai_review_status: pending", "- ai_review_status: validated"
        ).replace(
            "AI review is not validated. This deterministic evidence report does not complete the performance-retro loop and cannot publish rules.",
            "AI review is validated. This deterministic evidence report is read-only; proposals remain subject to separate human review.",
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(
        service,
        "build_ai_trading_decision_forward_evaluation",
        lambda **_: _evaluation(outcome_count=21),
    )
    skipped = service.prepare_ai_trading_performance_retro(
        period_kind="weekly",
        reference_date="2026-08-29",
        project_root=project,
        research_root=research,
        formal_account_root=formal,
        calendar_path=calendar,
    )
    assert skipped["status"] == "skipped"
    assert skipped["reason"] == "period_before_current_a_epoch"
    assert skipped["write_performed"] is False
    assert evidence_path.read_text(encoding="utf-8") == before
    repaired = report_path.read_text(encoding="utf-8")
    assert "- ai_review_status: pending" in repaired
    assert "AI review is not validated" in repaired


def test_prepare_preserves_forward_unavailable_reason_in_evidence_and_report(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = tmp_path / "project"
    calendar = project / "trad_data/unified/trading_calendar.csv"
    _write_calendar(calendar)
    research = project / "ai_trading/test/retro"
    evaluation = _evaluation(outcome_count=2)
    evaluation.update(
        {
            "status": "unavailable",
            "reasons": ["ai_forward_evaluation_same_policy_identity_drift"],
        }
    )
    evaluation.pop("comparisons")
    evaluation.pop("metrics_by_lane")
    evaluation.pop("checkpoints")
    monkeypatch.setattr(
        service,
        "build_ai_trading_decision_forward_evaluation",
        lambda **_: evaluation,
    )

    prepared = service.prepare_ai_trading_performance_retro(
        period_kind="weekly",
        reference_date="2026-08-29",
        project_root=project,
        research_root=research,
        formal_account_root=project / "formal",
        calendar_path=calendar,
    )

    period_root = Path(str(prepared["period_root"]))
    evidence = json.loads((period_root / "evidence.json").read_text(encoding="utf-8"))
    report = (period_root / "deterministic_report.md").read_text(encoding="utf-8")
    assert evidence["forward_evaluation"]["reasons"] == [
        "ai_forward_evaluation_same_policy_identity_drift"
    ]
    assert (
        "- forward_reasons: ai_forward_evaluation_same_policy_identity_drift" in report
    )


def test_validate_publishes_only_matching_schema_and_identity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = tmp_path / "project"
    calendar = project / "trad_data/unified/trading_calendar.csv"
    _write_calendar(calendar)
    research = project / "ai_trading/test/retro"
    monkeypatch.setattr(
        service,
        "build_ai_trading_decision_forward_evaluation",
        lambda **_: _evaluation(),
    )
    prepared = service.prepare_ai_trading_performance_retro(
        period_kind="weekly",
        reference_date="2026-08-29",
        project_root=project,
        research_root=research,
        formal_account_root=project / "formal",
        calendar_path=calendar,
    )
    root = Path(str(prepared["period_root"]))
    review = {
        "schema_version": "ai_trading_performance_retro_v1",
        "evidence_sha256": prepared["evidence_sha256"],
        "period_kind": "weekly",
        "period_key": "2026-W35",
        "status": "insufficient_evidence",
        "summary": "Evidence is not mature enough for a rule proposal.",
        "findings": [],
        "proposals": [],
    }
    raw = root / "review.raw.json"
    raw.write_text(json.dumps(review), encoding="utf-8")
    schema = Path(__file__).resolve().parents[4] / "config/schemas/ai_trading_performance_retro_v1.schema.json"

    result = service.validate_ai_trading_performance_retro(
        period_root=root,
        raw_review_path=raw,
        project_root=project,
        review_schema_path=schema,
    )

    assert result["status"] == "ready"
    assert (root / "review.validated.json").is_file()
    assert "review_status: insufficient_evidence" in (root / "report.md").read_text(
        encoding="utf-8"
    )
    assert json.loads((root / "manifest.json").read_text(encoding="utf-8"))[
        "automatic_rule_publication"
    ] is False

    review["period_key"] = "2026-W34"
    raw.write_text(json.dumps(review), encoding="utf-8")
    with pytest.raises(ValueError, match="identity_mismatch"):
        service.validate_ai_trading_performance_retro(
            period_root=root,
            raw_review_path=raw,
            project_root=project,
            review_schema_path=schema,
        )


def test_review_schema_accepts_stock_discovery_improvement_target() -> None:
    schema_path = (
        Path(__file__).resolve().parents[4]
        / "config/schemas/ai_trading_performance_retro_v1.schema.json"
    )
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    review = {
        "schema_version": "ai_trading_performance_retro_v1",
        "evidence_sha256": "a" * 64,
        "period_kind": "weekly",
        "period_key": "2026-W35",
        "status": "ready",
        "summary": "Executed discovery evidence supports a bounded review.",
        "findings": [],
        "proposals": [
            {
                "proposal_id": "discovery-window-review-v1",
                "target": "stock-discovery",
                "proposal_status": "candidate",
                "traders": ["trend"],
                "market_regimes": ["trend"],
                "observed_trigger": "Executed discovery changes reached a mature window.",
                "allowed_action": "Review the existing candidate boundary.",
                "prohibited_action": "Do not expand from nominations alone.",
                "evidence_refs": ["/forward_evaluation/selection_evidence"],
                "trade_off": "A wider boundary may increase turnover.",
                "counterexamples": ["No improvement outside the trend regime."],
                "invalidation": "A-R drawdown worsens beyond the accepted trade-off.",
                "rollback": "Restore the prior discovery boundary.",
                "smallest_change": "Adjust only the existing discovery method.",
                "acceptance_test": "Require a new paired forward window.",
            }
        ],
    }

    assert list(Draft202012Validator(schema).iter_errors(review)) == []
