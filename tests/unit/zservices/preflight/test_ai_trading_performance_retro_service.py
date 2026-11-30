"""
文件路径：tests/unit/zservices/preflight/test_ai_trading_performance_retro_service.py
文件名：test_ai_trading_performance_retro_service.py
文件职责：验证周/月 retro 周期、证据冻结、幂等和 AI review 发布边界。
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from zservices.preflight import ai_trading_performance_retro_service as service


def _write_method_sources(project: Path) -> None:
    schema_source = Path(__file__).resolve().parents[4] / service.DEFAULT_REVIEW_SCHEMA_PATH
    for name, relative in service._METHOD_PATHS.items():
        target = project / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            schema_source.read_text(encoding="utf-8") if name == "output_schema" else f"Frozen {name}\n",
            encoding="utf-8",
        )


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


def _rebind_fixture_method(root: Path, evidence_sha256: str) -> None:
    path = root / "method_bundle.json"
    bundle = json.loads(path.read_text(encoding="utf-8"))
    bundle["evidence_sha256"] = evidence_sha256
    bundle["bundle_sha256"] = service._digest(
        {key: value for key, value in bundle.items() if key != "bundle_sha256"}
    )
    path.write_text(json.dumps(bundle), encoding="utf-8")


def test_prepare_is_idempotent_and_rejects_same_period_evidence_drift(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = tmp_path / "project"
    _write_method_sources(project)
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
    _write_method_sources(project)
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


def test_prepare_skips_unsealed_period_before_current_a_epoch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calendar = tmp_path / "calendar.csv"
    _write_calendar(calendar)
    research = tmp_path / "ai_trading/test/retro"
    epoch = research / "accounts/A/account_epoch.json"
    epoch.parent.mkdir(parents=True)
    epoch.write_text(json.dumps({"seed_as_of_date": "2026-08-29"}), encoding="utf-8")

    def reject_evaluation(**_: object) -> dict[str, object]:
        pytest.fail("A historical period should not request current-account evaluation")

    monkeypatch.setattr(service, "build_ai_trading_decision_forward_evaluation", reject_evaluation)
    skipped = service.prepare_ai_trading_performance_retro(
        period_kind="weekly",
        reference_date="2026-08-29",
        project_root=tmp_path,
        research_root=research,
        calendar_path=calendar,
    )

    assert skipped["status"] == "skipped"
    assert skipped["reason"] == "period_before_current_a_epoch"
    assert skipped["write_performed"] is False
    assert not (research / "retro").exists()


def test_prepare_skips_sealed_period_before_current_a_epoch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = tmp_path / "project"
    _write_method_sources(project)
    calendar = project / "trad_data/unified/trading_calendar.csv"
    _write_calendar(calendar)
    research = project / "ai_trading/test/retro"
    epoch = research / "accounts/A/account_epoch.json"
    epoch.parent.mkdir(parents=True, exist_ok=True)
    epoch.write_text(json.dumps({"seed_as_of_date": "2026-08-28"}), encoding="utf-8")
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

    epoch.write_text(json.dumps({"seed_as_of_date": "2026-08-29"}), encoding="utf-8")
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
    _write_method_sources(project)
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
    _write_method_sources(project)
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


@pytest.fixture
def sealed_retro(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[Path, Path, Path, dict[str, object]]:
    project = tmp_path / "project"
    _write_method_sources(project)
    calendar = project / "trad_data/unified/trading_calendar.csv"
    _write_calendar(calendar)
    monkeypatch.setattr(
        service, "build_ai_trading_decision_forward_evaluation", lambda **_: _evaluation()
    )
    prepared = service.prepare_ai_trading_performance_retro(
        period_kind="weekly",
        reference_date="2026-08-29",
        project_root=project,
        research_root="ai_trading/test/retro",
        calendar_path=calendar,
    )
    root = Path(str(prepared["period_root"]))
    review: dict[str, object] = {
        "schema_version": "ai_trading_performance_retro_v1",
        "evidence_sha256": prepared["evidence_sha256"],
        "period_kind": "weekly",
        "period_key": "2026-W35",
        "status": "ready",
        "summary": "只读成熟证据复核，规则仍须另行人工审核。",
        "findings": [{
            "scope": "账户事实",
            "conclusion": "仅描述已冻结的费后收益差。",
            "evidence_refs": ["/forward_evaluation/comparisons/A-F/team/total_return_after_fee"],
            "caveats": [],
        }],
        "proposals": [],
    }
    schema = Path(__file__).resolve().parents[4] / "config/schemas/ai_trading_performance_retro_v1.schema.json"
    return project, root, schema, review


@pytest.mark.parametrize(
    ("fault", "expected"),
    [
        ("tampered_evidence", "evidence_digest_mismatch"),
        ("immature_ready", "evidence_not_mature"),
        ("missing_reference", "evidence_ref_missing"),
        ("missing_array_item", "evidence_ref_missing"),
        ("insufficient_with_proposal", "insufficient_evidence_has_proposals"),
    ],
)
def test_validate_rejects_invalid_evidence_before_any_publication(
    sealed_retro: tuple[Path, Path, Path, dict[str, object]], fault: str, expected: str
) -> None:
    project, root, schema, review = sealed_retro
    evidence_path = root / "evidence.json"
    evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
    if fault == "tampered_evidence":
        evidence["forward_evaluation"]["outcome_day_count"] = 999
    elif fault == "immature_ready":
        evidence["forward_evaluation"]["status"] = "collecting"
        evidence["evidence_sha256"] = service._digest(
            {key: value for key, value in evidence.items() if key != "evidence_sha256"}
        )
        review["evidence_sha256"] = evidence["evidence_sha256"]
        _rebind_fixture_method(root, evidence["evidence_sha256"])
    elif fault in {"missing_reference", "missing_array_item"}:
        reference = (
            "/forward_evaluation/absent"
            if fault == "missing_reference"
            else "/forward_evaluation/selection_evidence/0"
        )
        review["findings"] = [{
            "scope": "无来源的结论", "conclusion": "不可发布。",
            "evidence_refs": [reference], "caveats": [],
        }]
    else:
        review["status"] = "insufficient_evidence"
        review["proposals"] = [{
            "proposal_id": "unsupported-rule-v1",
            "target": "trading-system-rule",
            "proposal_status": "candidate",
            "traders": ["stable"], "market_regimes": ["neutral"],
            "observed_trigger": "未获证据支持。", "allowed_action": "仅观察。",
            "prohibited_action": "不得使用。",
            "evidence_refs": ["/forward_evaluation/status"],
            "trade_off": "未知。", "counterexamples": ["证据不足。"],
            "invalidation": "证据不足。", "rollback": "保持原规则。",
            "smallest_change": "不修改。", "acceptance_test": "等待成熟证据。",
        }]
    evidence_path.write_text(json.dumps(evidence), encoding="utf-8")
    raw = root / "review.raw.json"
    raw.write_text(json.dumps(review), encoding="utf-8")
    before = {p.relative_to(project): p.read_bytes() for p in project.rglob("*") if p.is_file()}

    with pytest.raises(ValueError, match=expected):
        service.validate_ai_trading_performance_retro(
            period_root=root, raw_review_path=raw, project_root=project, review_schema_path=schema
        )

    assert {p.relative_to(project): p.read_bytes() for p in project.rglob("*") if p.is_file()} == before


def test_validate_rejects_formal_output_root_before_reading_or_writing(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="research_root_invalid"):
        service.validate_ai_trading_performance_retro(
            project_root=tmp_path,
            period_root=tmp_path / "runtime_data/accounting",
            raw_review_path=tmp_path / "missing.raw.json",
        )
    assert list(tmp_path.iterdir()) == []


def test_validate_accepts_real_references_and_mature_read_only_review(
    sealed_retro: tuple[Path, Path, Path, dict[str, object]],
) -> None:
    project, root, schema, review = sealed_retro
    raw = root / "review.raw.json"
    raw.write_text(json.dumps(review), encoding="utf-8")
    result = service.validate_ai_trading_performance_retro(
        period_root=root, raw_review_path=raw, project_root=project, review_schema_path=schema
    )
    assert result["status"] == "ready"
    assert json.loads((root / "review.validated.json").read_text(encoding="utf-8")) == review
    assert json.loads((root / "manifest.json").read_text(encoding="utf-8"))["automatic_rule_publication"] is False


def test_validate_preserves_collecting_capability_report_without_claiming_maturity(
    sealed_retro: tuple[Path, Path, Path, dict[str, object]],
) -> None:
    project, root, schema, review = sealed_retro
    evidence_path = root / "evidence.json"
    evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
    evidence["forward_evaluation"]["status"] = "collecting"
    evidence["forward_evaluation"]["outcome_day_count"] = 3
    evidence["evidence_sha256"] = service._digest(
        {key: value for key, value in evidence.items() if key != "evidence_sha256"}
    )
    evidence_path.write_text(json.dumps(evidence), encoding="utf-8")
    review["evidence_sha256"] = evidence["evidence_sha256"]
    _rebind_fixture_method(root, evidence["evidence_sha256"])
    review["status"] = "insufficient_evidence"
    raw = root / "review.raw.json"
    raw.write_text(json.dumps(review), encoding="utf-8")

    result = service.validate_ai_trading_performance_retro(
        period_root=root, raw_review_path=raw, project_root=project, review_schema_path=schema
    )

    assert result["status"] == "ready"
    assert "review_status: insufficient_evidence" in (root / "report.md").read_text(encoding="utf-8")
    assert evidence_path.read_text(encoding="utf-8") == json.dumps(evidence)
    assert json.loads((root / "manifest.json").read_text(encoding="utf-8"))["automatic_rule_publication"] is False


def test_retry_and_validation_use_frozen_method_after_all_sources_change(
    sealed_retro: tuple[Path, Path, Path, dict[str, object]], monkeypatch: pytest.MonkeyPatch
) -> None:
    project, root, _, review = sealed_retro
    method_path = root / "method_bundle.json"
    before = method_path.read_bytes()
    for relative in service._METHOD_PATHS.values():
        (project / relative).write_text("changed source, including invalid current schema", encoding="utf-8")
    monkeypatch.setattr(service, "build_ai_trading_decision_forward_evaluation", lambda **_: _evaluation())

    prepared = service.prepare_ai_trading_performance_retro(
        period_kind="weekly", reference_date="2026-08-29", project_root=project,
        research_root="ai_trading/test/retro",
    )
    raw = root / "review.raw.json"
    raw.write_text(json.dumps(review), encoding="utf-8")
    result = service.validate_ai_trading_performance_retro(
        period_root=root, raw_review_path=raw, project_root=project,
    )

    assert method_path.read_bytes() == before
    assert prepared["method_bundle_sha256"] == json.loads(before)["bundle_sha256"]
    assert result["status"] == "ready"


def test_tampered_method_cannot_publish_review(
    sealed_retro: tuple[Path, Path, Path, dict[str, object]],
) -> None:
    project, root, schema, review = sealed_retro
    path = root / "method_bundle.json"
    bundle = json.loads(path.read_text(encoding="utf-8"))
    bundle["documents"]["trading_system"]["content"] = "altered rules"
    path.write_text(json.dumps(bundle), encoding="utf-8")
    raw = root / "review.raw.json"
    raw.write_text(json.dumps(review), encoding="utf-8")
    before = {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}
    with pytest.raises(ValueError, match="method_identity_mismatch"):
        service.validate_ai_trading_performance_retro(
            period_root=root, raw_review_path=raw, project_root=project, review_schema_path=schema
        )
    assert {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()} == before


def test_completed_legacy_review_does_not_acquire_todays_method_identity(
    sealed_retro: tuple[Path, Path, Path, dict[str, object]], monkeypatch: pytest.MonkeyPatch
) -> None:
    project, root, schema, review = sealed_retro
    raw = root / "review.raw.json"
    raw.write_text(json.dumps(review), encoding="utf-8")
    service.validate_ai_trading_performance_retro(
        period_root=root, raw_review_path=raw, project_root=project, review_schema_path=schema
    )
    (root / "method_bundle.json").unlink()
    service.validate_ai_trading_performance_retro(
        period_root=root, raw_review_path=raw, project_root=project, review_schema_path=schema
    )
    for relative in service._METHOD_PATHS.values():
        (project / relative).unlink()
    monkeypatch.setattr(service, "build_ai_trading_decision_forward_evaluation", lambda **_: _evaluation())

    prepared = service.prepare_ai_trading_performance_retro(
        period_kind="weekly", reference_date="2026-08-29", project_root=project,
        research_root="ai_trading/test/retro",
    )

    assert prepared["validated_review_present"] is True
    assert "method_bundle_sha256" not in prepared
    assert not (root / "method_bundle.json").exists()


def test_unsealed_review_without_method_cannot_publish(
    sealed_retro: tuple[Path, Path, Path, dict[str, object]],
) -> None:
    project, root, schema, review = sealed_retro
    (root / "method_bundle.json").unlink()
    raw = root / "review.raw.json"
    raw.write_text(json.dumps(review), encoding="utf-8")
    before = {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}

    with pytest.raises(ValueError, match="ai_performance_retro_method_bundle_missing"):
        service.validate_ai_trading_performance_retro(
            period_root=root, raw_review_path=raw, project_root=project, review_schema_path=schema
        )

    assert {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()} == before


def test_sealed_legacy_review_without_method_rejects_changed_raw(
    sealed_retro: tuple[Path, Path, Path, dict[str, object]],
) -> None:
    project, root, schema, review = sealed_retro
    raw = root / "review.raw.json"
    raw.write_text(json.dumps(review), encoding="utf-8")
    service.validate_ai_trading_performance_retro(
        period_root=root, raw_review_path=raw, project_root=project, review_schema_path=schema
    )
    (root / "method_bundle.json").unlink()
    raw.write_text(json.dumps({**review, "summary": "修改后的结论"}), encoding="utf-8")
    before = {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}

    with pytest.raises(ValueError, match="ai_performance_retro_validated_review_drift"):
        service.validate_ai_trading_performance_retro(
            period_root=root, raw_review_path=raw, project_root=project, review_schema_path=schema
        )

    assert {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()} == before


def test_cli_prepare_validate_with_real_evaluator_and_isolated_missing_outcomes(tmp_path: Path) -> None:
    project = tmp_path / "project"
    _write_method_sources(project)
    _write_calendar(project / "trad_data/unified/trading_calendar.csv")
    epoch = project / "ai_trading/test/retro/accounts/A/account_epoch.json"
    epoch.parent.mkdir(parents=True, exist_ok=True)
    epoch.write_text(json.dumps({
        "lane_id": "A", "research_only": True,
        "seed_as_of_date": "2026-08-28", "seed_state_digest": "isolated-test-seed",
    }), encoding="utf-8")
    script = Path(__file__).resolve().parents[4] / "tools/run_ai_trading_performance_retro.py"
    prepared_process = subprocess.run(
        [sys.executable, "-P", str(script), "prepare", "--period-kind", "weekly",
         "--reference-date", "2026-08-29", "--project-root", str(project),
         "--research-root", "ai_trading/test/retro"],
        capture_output=True, text=True, timeout=60, check=True,
    )
    prepared = json.loads(prepared_process.stdout.splitlines()[-1])
    root = Path(prepared["period_root"])
    evidence = json.loads((root / "evidence.json").read_text(encoding="utf-8"))
    assert evidence["forward_evaluation"]["status"] == "unavailable"
    assert evidence["forward_evaluation"]["reasons"] == ["a_epoch_seed_snapshot_missing"]
    raw = root / "review.raw.json"
    raw.write_text(json.dumps({
        "schema_version": "ai_trading_performance_retro_v1",
        "evidence_sha256": prepared["evidence_sha256"],
        "period_kind": "weekly", "period_key": "2026-W35",
        "status": "insufficient_evidence", "summary": "缺少结果，不形成交易规则。",
        "findings": [{"scope": "数据覆盖", "conclusion": "结果快照缺失。",
                      "evidence_refs": ["/forward_evaluation/reasons/0"], "caveats": []}],
        "proposals": [],
    }), encoding="utf-8")
    validated_process = subprocess.run(
        [sys.executable, "-P", str(script), "validate", "--project-root", str(project),
         "--period-root", str(root), "--raw-review-path", str(raw)],
        capture_output=True, text=True, timeout=60, check=True,
    )
    assert json.loads(validated_process.stdout.splitlines()[-1])["status"] == "ready"
    assert (root / "method_bundle.json").is_file()
    assert "review_status: insufficient_evidence" in (root / "report.md").read_text(encoding="utf-8")
    assert not (project / "runtime_data/accounting").exists()
