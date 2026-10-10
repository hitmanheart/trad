"""
文件路径：zservices/preflight/ai_trading_performance_retro_service.py
文件名：ai_trading_performance_retro_service.py
文件职责：冻结周/月 F/R/A 证据包并验证 AI performance-retro 研究报告。
"""

from __future__ import annotations

import csv
import hashlib
import json
from collections.abc import Mapping
from datetime import date, timedelta
from pathlib import Path

from jsonschema import Draft202012Validator

from zservices.preflight.ai_trading_decision_forward_evaluation_service import (
    build_ai_trading_decision_forward_evaluation,
)
from zservices.trading.ai_trading_decision_plan_compiler import _json_pointer_exists

JsonDict = dict[str, object]

RETRO_EVIDENCE_SCHEMA_VERSION = "ai_trading_performance_retro_evidence_v1"
RETRO_REVIEW_SCHEMA_VERSION = "ai_trading_performance_retro_v1"
DEFAULT_RESEARCH_ROOT = Path("ai_trading/runtime")
DEFAULT_FORMAL_ACCOUNT_ROOT = Path("runtime_data/accounting")
DEFAULT_CALENDAR_PATH = Path("trad_data/unified/trading_calendar.csv")
DEFAULT_REVIEW_SCHEMA_PATH = Path("config/schemas/ai_trading_performance_retro_v1.schema.json")
_METHOD_PATHS = {
    "skill": "ai_trading/skills/performance-retro/SKILL.md",
    "trading_system": "ai_trading/system/trading_system.md",
    "output_schema": DEFAULT_REVIEW_SCHEMA_PATH.as_posix(),
}


def _canonical_json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _digest(value: object) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _read_json(path: Path) -> JsonDict:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"retro_json_object_required:{path.as_posix()}")
    return {str(key): item for key, item in value.items()}


def _write_text_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_text(text, encoding="utf-8")
    temporary.replace(path)


def _write_json_atomic(path: Path, value: Mapping[str, object]) -> None:
    _write_text_atomic(path, json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n")


def _read_method_bundle(path: Path, *, evidence_sha256: str) -> JsonDict:
    bundle = _read_json(path)
    base = {key: value for key, value in bundle.items() if key != "bundle_sha256"}
    if (
        bundle.get("schema_version") != "ai_trading_performance_retro_method_v1"
        or bundle.get("evidence_sha256") != evidence_sha256
        or bundle.get("bundle_sha256") != _digest(base)
    ):
        raise ValueError("ai_performance_retro_method_identity_mismatch")
    documents = bundle.get("documents")
    if not isinstance(documents, Mapping) or set(documents) != set(_METHOD_PATHS):
        raise ValueError("ai_performance_retro_method_documents_invalid")
    for name, source_path in _METHOD_PATHS.items():
        document = documents.get(name)
        if not isinstance(document, Mapping):
            raise ValueError("ai_performance_retro_method_document_invalid")
        content = document.get("content")
        if (
            document.get("source_path") != source_path
            or not isinstance(content, str)
            or not content.strip()
            or document.get("sha256") != hashlib.sha256(content.encode("utf-8")).hexdigest()
        ):
            raise ValueError("ai_performance_retro_method_document_invalid")
    return bundle


def _freeze_method_bundle(project: Path, path: Path, *, evidence_sha256: str) -> JsonDict:
    if path.is_file():
        return _read_method_bundle(path, evidence_sha256=evidence_sha256)
    documents: JsonDict = {}
    for name, source_path in _METHOD_PATHS.items():
        content = (project / source_path).read_text(encoding="utf-8")
        if not content.strip() or len(content.encode("utf-8")) > 131072:
            raise ValueError("ai_performance_retro_method_source_invalid")
        documents[name] = {
            "source_path": source_path,
            "content": content,
            "sha256": hashlib.sha256(content.encode("utf-8")).hexdigest(),
        }
    base: JsonDict = {
        "schema_version": "ai_trading_performance_retro_method_v1",
        "evidence_sha256": evidence_sha256,
        "documents": documents,
    }
    bundle: JsonDict = {**base, "bundle_sha256": _digest(base)}
    _write_json_atomic(path, bundle)
    return bundle


def _project_path(project_root: Path, value: str | Path) -> Path:
    candidate = Path(value)
    return candidate.resolve() if candidate.is_absolute() else (project_root / candidate).resolve()


def _ensure_research_root(project_root: Path, research_root: Path) -> None:
    allowed = [
        (project_root / "ai_trading" / "runtime").resolve(),
        (project_root / "ai_trading" / "test").resolve(),
    ]
    if not any(research_root == root or research_root.is_relative_to(root) for root in allowed):
        raise ValueError("ai_performance_retro_research_root_invalid")


def _sync_existing_deterministic_report(
    period_root: Path,
    evidence: Mapping[str, object],
    *,
    ai_status: str,
) -> None:
    """Keep the read-only deterministic report aligned with its manifest.

    The evidence/review/manifest files are immutable identity-bearing artifacts;
    this helper only repairs the derived Markdown readout when a prior run left
    a stale pending/validated label behind.
    """
    manifest_path = period_root / "manifest.json"
    report_path = period_root / "deterministic_report.md"
    if not manifest_path.is_file() or not report_path.is_file():
        return
    manifest = _read_json(manifest_path)
    expected = str(manifest.get("ai_review_status") or ai_status)
    if expected not in {"pending", "validated"}:
        return
    current = report_path.read_text(encoding="utf-8")
    marker = f"- ai_review_status: {expected}"
    status_marker = f"- status: {'ready' if expected == 'validated' else 'partial'}"
    if marker in current and status_marker in current and (
        expected == "pending"
        or "AI review is validated" in current
    ):
        return
    _write_text_atomic(report_path, _deterministic_report(evidence, ai_status=expected))


def _current_a_seed_date(research_root: Path) -> date | None:
    """Return the current A epoch seed date when the epoch is readable.

    A period ending before the current A epoch cannot form a current F/A/R
    comparison. Its sealed evidence is historical and must remain immutable;
    callers may skip re-preparing it. Invalid or missing epoch metadata stays
    unknown so the normal fail-closed drift path remains active.
    """
    epoch_path = research_root / "accounts" / "A" / "account_epoch.json"
    try:
        payload = _read_json(epoch_path)
        raw = str(payload.get("seed_as_of_date") or "").strip()
        return date.fromisoformat(raw) if raw else None
    except (OSError, TypeError, ValueError, json.JSONDecodeError):
        return None


def _open_days(calendar_path: Path) -> list[date]:
    if not calendar_path.is_file():
        raise ValueError("ai_performance_retro_calendar_missing")
    rows: list[date] = []
    with calendar_path.open("r", encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            if str(row.get("is_open") or "") != "1":
                continue
            raw = str(row.get("cal_date") or "")
            try:
                rows.append(date.fromisoformat(f"{raw[:4]}-{raw[4:6]}-{raw[6:8]}"))
            except ValueError as exc:
                raise ValueError("ai_performance_retro_calendar_date_invalid") from exc
    if not rows:
        raise ValueError("ai_performance_retro_calendar_empty")
    return sorted(set(rows))


def resolve_retro_period(
    *,
    period_kind: str,
    reference_date: str,
    calendar_path: str | Path,
) -> JsonDict:
    try:
        reference = date.fromisoformat(reference_date)
    except ValueError as exc:
        raise ValueError("ai_performance_retro_reference_date_invalid") from exc
    days = _open_days(Path(calendar_path))
    if period_kind == "weekly":
        monday = reference - timedelta(days=reference.weekday())
        if reference.weekday() < 5:
            monday -= timedelta(days=7)
        sunday = monday + timedelta(days=6)
        selected = [day for day in days if monday <= day <= sunday]
        iso_year, iso_week, _ = monday.isocalendar()
        period_key = f"{iso_year}-W{iso_week:02d}"
    elif period_kind == "monthly":
        first = reference.replace(day=1)
        end = first - timedelta(days=1)
        start = end.replace(day=1)
        selected = [day for day in days if start <= day <= end]
        period_key = end.strftime("%Y-%m")
    else:
        raise ValueError("ai_performance_retro_period_kind_invalid")
    if not selected:
        raise ValueError("ai_performance_retro_period_has_no_trading_days")
    return {
        "kind": period_kind,
        "key": period_key,
        "trading_date_start": selected[0].isoformat(),
        "trading_date_end": selected[-1].isoformat(),
        "trading_day_count": len(selected),
    }


def _comparison_line(evaluation: Mapping[str, object], label: str, scope: str) -> str:
    comparisons = evaluation.get("comparisons")
    if not isinstance(comparisons, Mapping):
        return "unavailable"
    by_scope = comparisons.get(label)
    if not isinstance(by_scope, Mapping):
        return "unavailable"
    metrics = by_scope.get(scope)
    if not isinstance(metrics, Mapping):
        return str(by_scope.get("status") or "unavailable")
    fields = ["total_return_after_fee", "max_drawdown"]
    turnover_key = "turnover_ratio" if "turnover_ratio" in metrics else "turnover"
    fields.append(turnover_key)
    return ", ".join(
        f"{key}={metrics.get(key)}"
        for key in fields
        if key in metrics
    ) or "unavailable"


def _deterministic_report(evidence: Mapping[str, object], *, ai_status: str) -> str:
    period = evidence["period"]
    evaluation = evidence["forward_evaluation"]
    if not isinstance(period, Mapping):
        raise TypeError("ai_performance_retro_period_payload_invalid")
    if not isinstance(evaluation, Mapping):
        raise TypeError("ai_performance_retro_forward_evaluation_invalid")
    reasons_raw = evaluation.get("reasons")
    reasons = (
        ",".join(str(item) for item in reasons_raw)
        if isinstance(reasons_raw, list) and reasons_raw
        else "none"
    )
    lines = [
        f"# AI Trading {period['kind']} Retro {period['key']}",
        "",
        f"- status: {'ready' if ai_status == 'validated' else 'partial'}",
        f"- ai_review_status: {ai_status}",
        f"- evidence_sha256: {evidence['evidence_sha256']}",
        f"- report_trigger_period: {period['trading_date_start']} to {period['trading_date_end']}",
        "- evaluation_scope: contiguous_policy_segment_through_period_end",
        f"- forward_status: {evaluation.get('status')}",
        f"- forward_reasons: {reasons}",
        f"- outcome_day_count: {evaluation.get('outcome_day_count')}",
        f"- technical_coverage_ratio: {evaluation.get('technical_coverage_ratio')}",
        f"- fallback_day_count: {evaluation.get('fallback_day_count')}",
        "",
        "## Deterministic F/R/A evidence",
        "",
    ]
    comparisons = evaluation.get("comparisons")
    for label in ("A-F", "A-R", "F-R"):
        lines.append(f"- team {label}: {_comparison_line(evaluation, label, 'team')}")
    if isinstance(comparisons, Mapping):
        for trader in ("stable", "trend", "opportunistic", "explorer"):
            for label in ("A-F", "A-R", "F-R"):
                by_scope = comparisons.get(label)
                if isinstance(by_scope, Mapping) and trader in by_scope:
                    lines.append(f"- {trader} {label}: {_comparison_line(evaluation, label, trader)}")
    review_note = (
        "AI review is validated. This deterministic evidence report is read-only; proposals remain subject to separate human review."
        if ai_status == "validated"
        else "AI review is not validated. This deterministic evidence report does not complete the performance-retro loop and cannot publish rules."
    )
    lines.extend(["", review_note, ""])
    return "\n".join(lines)



def prepare_ai_trading_performance_retro(
    *,
    period_kind: str,
    reference_date: str,
    project_root: str | Path = ".",
    research_root: str | Path = DEFAULT_RESEARCH_ROOT,
    formal_account_root: str | Path = DEFAULT_FORMAL_ACCOUNT_ROOT,
    calendar_path: str | Path = DEFAULT_CALENDAR_PATH,
) -> JsonDict:
    project = Path(project_root).resolve()
    research = _project_path(project, research_root)
    formal = _project_path(project, formal_account_root)
    calendar = _project_path(project, calendar_path)
    _ensure_research_root(project, research)
    period = resolve_retro_period(
        period_kind=period_kind,
        reference_date=reference_date,
        calendar_path=calendar,
    )
    evaluation = build_ai_trading_decision_forward_evaluation(
        project_root=project,
        research_root=research,
        formal_account_root=formal,
        outcome_end_date=str(period["trading_date_end"]),
    )
    base: JsonDict = {
        "schema_version": RETRO_EVIDENCE_SCHEMA_VERSION,
        "research_only": True,
        "write_scope": "ai_trading_retro_only",
        "period": period,
        "evaluation_scope": "contiguous_policy_segment_through_period_end",
        "forward_evaluation": evaluation,
    }
    evidence: JsonDict = {**base, "evidence_sha256": _digest(base)}
    period_root = research / "retro" / period_kind / str(period["key"])
    evidence_path = period_root / "evidence.json"
    if evidence_path.is_file():
        existing_evidence = _read_json(evidence_path)
        if _canonical_json(existing_evidence) != _canonical_json(evidence):
            current_a_seed = _current_a_seed_date(research)
            period_end = date.fromisoformat(str(period["trading_date_end"]))
            if current_a_seed is not None and period_end < current_a_seed:
                # An epoch reset can naturally change the unavailable reason
                # or digest for an older period, but it cannot create a valid
                # current F/A/R comparison. Preserve the sealed historical
                # evidence and let unattended callers finish visibly.
                validated_present = (period_root / "review.validated.json").is_file()
                # Evidence and manifest are immutable identity artifacts; only
                # repair the derived markdown status for an intentionally skipped period.
                _sync_existing_deterministic_report(
                    period_root,
                    existing_evidence,
                    ai_status=("validated" if validated_present else "pending"),
                )
                return {
                    "status": "skipped",
                    "reason": "period_before_current_a_epoch",
                    "period": period,
                    "period_root": period_root.as_posix(),
                    "evidence_path": evidence_path.as_posix(),
                    "evidence_sha256": str(existing_evidence.get("evidence_sha256") or ""),
                    "existing_evidence_sha256": str(existing_evidence.get("evidence_sha256") or ""),
                    "candidate_evidence_sha256": str(evidence["evidence_sha256"]),
                    "validated_review_present": validated_present,
                    "write_performed": False,
                }
            return {
                "status": "drift",
                "reason": "ai_performance_retro_period_evidence_drift",
                "period": period,
                "period_root": period_root.as_posix(),
                "evidence_path": evidence_path.as_posix(),
                "existing_evidence_sha256": str(
                    existing_evidence.get("evidence_sha256") or ""
                ),
                "candidate_evidence_sha256": str(evidence["evidence_sha256"]),
                "validated_review_present": (period_root / "review.validated.json").is_file(),
                "write_performed": False,
            }
    else:
        _write_json_atomic(evidence_path, evidence)
    validated_path = period_root / "review.validated.json"
    ready = validated_path.is_file()
    method_fields: JsonDict = {}
    if not ready:
        method_path = period_root / "method_bundle.json"
        method_bundle = _freeze_method_bundle(
            project, method_path, evidence_sha256=str(evidence["evidence_sha256"])
        )
        method_fields = {
            "method_bundle_path": method_path.as_posix(),
            "method_bundle_sha256": method_bundle["bundle_sha256"],
        }
    manifest: JsonDict = {
        "schema_version": "ai_trading_performance_retro_manifest_v1",
        "period": period,
        "evidence_sha256": evidence["evidence_sha256"],
        "status": "ready" if ready else "partial",
        "ai_review_status": "validated" if ready else "pending",
        "research_only": True,
        "automatic_rule_publication": False,
    }
    _write_json_atomic(period_root / "manifest.json", manifest)
    deterministic_path = period_root / "deterministic_report.md"
    report = _deterministic_report(evidence, ai_status=str(manifest["ai_review_status"]))
    if not deterministic_path.is_file() or deterministic_path.read_text(encoding="utf-8") != report:
        _write_text_atomic(deterministic_path, report)
    return {
        "status": manifest["status"],
        "period": period,
        "period_root": period_root.as_posix(),
        "evidence_path": evidence_path.as_posix(),
        "evidence_sha256": evidence["evidence_sha256"],
        "validated_review_present": ready,
        **method_fields,
    }


def _final_report(evidence: Mapping[str, object], review: Mapping[str, object]) -> str:
    period = evidence["period"]
    if not isinstance(period, Mapping):
        raise TypeError("ai_performance_retro_period_payload_invalid")
    lines = [
        f"# AI Trading {period['kind']} Retro {period['key']}",
        "",
        "- status: ready",
        "- ai_review_status: validated",
        f"- evidence_sha256: {evidence['evidence_sha256']}",
        f"- report_trigger_period: {period['trading_date_start']} to {period['trading_date_end']}",
        f"- evaluation_scope: {evidence['evaluation_scope']}",
        f"- review_status: {review['status']}",
        "",
        "## Summary",
        "",
        str(review["summary"]),
        "",
        "## Findings",
        "",
    ]
    findings = review.get("findings")
    if isinstance(findings, list) and findings:
        for item in findings:
            if isinstance(item, Mapping):
                lines.append(f"- {item.get('scope')}: {item.get('conclusion')}")
                for caveat in item.get("caveats", []):
                    lines.append(f"  - caveat: {caveat}")
    else:
        lines.append("- No mature finding.")
    lines.extend(["", "## Improvement proposals", ""])
    proposals = review.get("proposals")
    if isinstance(proposals, list) and proposals:
        for item in proposals:
            if isinstance(item, Mapping):
                lines.append(
                    f"- {item.get('proposal_id')} -> {item.get('target')} "
                    f"[{item.get('proposal_status')}]: {item.get('smallest_change')}"
                )
                lines.append(f"  - acceptance: {item.get('acceptance_test')}")
    else:
        lines.append("- No proposal. Insufficient evidence is an acceptable result.")
    lines.extend(
        [
            "",
            "This report is research-only. Proposals require separate human review and must not modify skills, rules, accounts, plans, or the formal F-track automatically.",
            "",
        ]
    )
    return "\n".join(lines)


def validate_ai_trading_performance_retro(
    *,
    period_root: str | Path,
    raw_review_path: str | Path,
    project_root: str | Path = ".",
    review_schema_path: str | Path = DEFAULT_REVIEW_SCHEMA_PATH,
) -> JsonDict:
    project = Path(project_root).resolve()
    root = _project_path(project, period_root)
    _ensure_research_root(project, root)
    evidence = _read_json(root / "evidence.json")
    evidence_base = {key: value for key, value in evidence.items() if key != "evidence_sha256"}
    if evidence.get("evidence_sha256") != _digest(evidence_base):
        raise ValueError("ai_performance_retro_evidence_digest_mismatch")
    review = _read_json(_project_path(project, raw_review_path))
    validated_path = root / "review.validated.json"
    method_path = root / "method_bundle.json"
    if method_path.is_file():
        method_bundle = _read_method_bundle(
            method_path, evidence_sha256=str(evidence["evidence_sha256"])
        )
        documents = method_bundle["documents"]
        if not isinstance(documents, Mapping):
            raise ValueError("ai_performance_retro_method_documents_invalid")
        schema_document = documents["output_schema"]
        if not isinstance(schema_document, Mapping):
            raise ValueError("ai_performance_retro_method_document_invalid")
        schema_content = schema_document["content"]
        if not isinstance(schema_content, str):
            raise ValueError("ai_performance_retro_method_document_invalid")
        schema = json.loads(schema_content)
    else:
        if not validated_path.is_file():
            raise ValueError("ai_performance_retro_method_bundle_missing")
        if _canonical_json(_read_json(validated_path)) != _canonical_json(review):
            raise ValueError("ai_performance_retro_validated_review_drift")
        # Only an exact-match sealed legacy review may lack a method snapshot.
        # Never publish a new review or invent its method from today's sources.
        schema = _read_json(_project_path(project, review_schema_path))
    errors = sorted(Draft202012Validator(schema).iter_errors(review), key=lambda item: list(item.path))
    if errors:
        raise ValueError(f"ai_performance_retro_review_schema_invalid:{errors[0].message}")
    period = evidence.get("period")
    if not isinstance(period, Mapping):
        raise ValueError("ai_performance_retro_period_invalid")
    if (
        review.get("evidence_sha256") != evidence.get("evidence_sha256")
        or review.get("period_kind") != period.get("kind")
        or review.get("period_key") != period.get("key")
    ):
        raise ValueError("ai_performance_retro_review_identity_mismatch")
    evaluation = evidence.get("forward_evaluation")
    if not isinstance(evaluation, Mapping):
        raise ValueError("ai_performance_retro_forward_evaluation_invalid")
    if evaluation.get("status") != "ready" and review.get("status") != "insufficient_evidence":
        raise ValueError("ai_performance_retro_evidence_not_mature")
    if review.get("status") == "insufficient_evidence" and review.get("proposals"):
        raise ValueError("ai_performance_retro_insufficient_evidence_has_proposals")
    for section in ("findings", "proposals"):
        items = review.get(section)
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, Mapping):
                continue
            references = item.get("evidence_refs")
            if not isinstance(references, list):
                continue
            for reference in references:
                if not isinstance(reference, str) or not _json_pointer_exists(evidence, reference):
                    raise ValueError(f"ai_performance_retro_evidence_ref_missing:{reference}")
    if validated_path.is_file():
        if _canonical_json(_read_json(validated_path)) != _canonical_json(review):
            raise ValueError("ai_performance_retro_validated_review_drift")
    else:
        _write_json_atomic(validated_path, review)
    _write_text_atomic(
        root / "deterministic_report.md",
        _deterministic_report(evidence, ai_status="validated"),
    )
    _write_text_atomic(root / "report.md", _final_report(evidence, review))
    manifest: JsonDict = {
        "schema_version": "ai_trading_performance_retro_manifest_v1",
        "period": dict(period),
        "evidence_sha256": evidence["evidence_sha256"],
        "status": "ready",
        "ai_review_status": "validated",
        "research_only": True,
        "automatic_rule_publication": False,
    }
    _write_json_atomic(root / "manifest.json", manifest)
    return {
        "status": "ready",
        "period": dict(period),
        "validated_review_path": validated_path.as_posix(),
        "report_path": (root / "report.md").as_posix(),
    }


__all__ = [
    "prepare_ai_trading_performance_retro",
    "resolve_retro_period",
    "validate_ai_trading_performance_retro",
]
