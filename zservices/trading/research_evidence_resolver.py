"""
文件路径：zservices/trading/research_evidence_resolver.py
文件名：research_evidence_resolver.py
文件职责：为研究 compare 解析隔离 calibration/posterior 身份，并构造只限 compare 的内存证据视图。

本模块只读文件，不写 runtime、不修改正式配置，也不读取已退役的全局 latest。
它不决定正式 governed enforce；paper bridge 只生成内存副本，是否可用于具体 compare 仍由调用方门槛判断。
"""

from __future__ import annotations

import copy
import hashlib
import json
from collections.abc import Mapping
from datetime import date
from pathlib import Path

JsonDict = dict[str, object]


def research_evidence_file_sha256(path: str | Path | None) -> str | None:
    if not str(path or "").strip():
        return None
    try:
        return hashlib.sha256(Path(str(path)).read_bytes()).hexdigest()
    except OSError:
        return None


def _read_json(path: Path) -> JsonDict | None:
    try:
        raw = path.read_text(encoding="utf-8").strip()
        value = json.loads(raw) if raw else None
    except (OSError, UnicodeError, json.JSONDecodeError):
        return None
    return dict(value) if isinstance(value, Mapping) else None


def _as_dict(value: object) -> JsonDict:
    return dict(value) if isinstance(value, Mapping) else {}


def _int_or_none(value: object) -> int | None:
    try:
        return (
            int(value)
            if isinstance(value, (int, float, str, bytes, bytearray))
            and not isinstance(value, bool)
            else None
        )
    except (TypeError, ValueError, OverflowError):
        return None


def calibration_evidence_for_offline_compare(path: str | Path | None = None) -> JsonDict | None:
    """Return governed-ready or in-memory paper calibration for compare only."""
    source = _read_json(Path(str(path))) if str(path or "").strip() else None
    if source is None:
        return None
    diagnostics = _as_dict(source.get("diagnostics"))
    if bool(diagnostics.get("ready_for_governed_enforce")):
        return source
    if not bool(diagnostics.get("ready_for_paper_enforce")):
        return source
    output = copy.deepcopy(source)
    output_diagnostics = _as_dict(output.get("diagnostics"))
    output["diagnostics"] = output_diagnostics
    output_diagnostics["offline_compare_paper_evidence_bridge"] = {
        "status": "enabled",
        "source": "ready_for_paper_enforce",
        "original_ready_for_governed_enforce": bool(
            diagnostics.get("ready_for_governed_enforce")
        ),
        "original_reason": str(diagnostics.get("reason") or ""),
        "claim_boundary": "offline_compare_only_not_governed_enforce",
        "facts_only": True,
    }
    output_diagnostics["ready_for_governed_enforce"] = True
    output_diagnostics["status"] = "success"
    output_diagnostics["reason"] = "offline_compare_paper_evidence_bridge"
    paper_samples = diagnostics.get("paper_samples_by_horizon")
    if isinstance(paper_samples, Mapping):
        output_diagnostics["samples_by_horizon"] = dict(paper_samples)
    paper_horizons = diagnostics.get("paper_ready_horizons")
    output_diagnostics["ready_horizons"] = (
        list(paper_horizons) if isinstance(paper_horizons, list) else []
    )
    return output


def posterior_evidence_for_offline_compare(path: str | Path | None = None) -> JsonDict | None:
    """Return governed-ready or in-memory paper posterior for compare only."""
    source = _read_json(Path(str(path))) if str(path or "").strip() else None
    if source is None:
        return None
    diagnostics = _as_dict(source.get("diagnostics"))
    if bool(diagnostics.get("ready_for_governed_enforce")):
        return source
    paper = _as_dict(source.get("paper"))
    paper_diagnostics = _as_dict(paper.get("diagnostics"))
    if not bool(diagnostics.get("ready_for_paper_enforce")) or not bool(
        paper_diagnostics.get("ready")
    ):
        return source
    output = copy.deepcopy(source)
    output["governed"] = copy.deepcopy(paper)
    output_diagnostics = _as_dict(output.get("diagnostics"))
    output["diagnostics"] = output_diagnostics
    output_diagnostics["offline_compare_paper_evidence_bridge"] = {
        "status": "enabled",
        "source": "paper",
        "original_ready_for_governed_enforce": bool(
            diagnostics.get("ready_for_governed_enforce")
        ),
        "claim_boundary": "offline_compare_only_not_governed_enforce",
        "facts_only": True,
    }
    output_diagnostics["ready_for_governed_enforce"] = True
    output_diagnostics["status"] = "success"
    output_diagnostics["reason"] = "offline_compare_paper_evidence_bridge"
    return output


def build_offline_compare_evidence_preflight(
    *,
    calibration_path: str | Path | None = None,
    posterior_path: str | Path | None = None,
) -> JsonDict:
    """Build one shared readiness view for position-sizing research compares."""
    calibration_file = (
        Path(str(calibration_path)) if str(calibration_path or "").strip() else None
    )
    posterior_file = Path(str(posterior_path)) if str(posterior_path or "").strip() else None
    calibration = _read_json(calibration_file) if calibration_file is not None else None
    posterior = _read_json(posterior_file) if posterior_file is not None else None
    calibration_payload = calibration or {}
    posterior_payload = posterior or {}
    calibration_diagnostics = _as_dict(calibration_payload.get("diagnostics"))
    posterior_diagnostics = _as_dict(posterior_payload.get("diagnostics"))
    calibration_inputs = _as_dict(calibration_payload.get("inputs"))
    posterior_governed = _as_dict(posterior_payload.get("governed"))
    posterior_paper = _as_dict(posterior_payload.get("paper"))
    posterior_governed_diagnostics = _as_dict(posterior_governed.get("diagnostics"))
    posterior_paper_diagnostics = _as_dict(posterior_paper.get("diagnostics"))
    compare_calibration = calibration_evidence_for_offline_compare(calibration_file)
    compare_posterior = posterior_evidence_for_offline_compare(posterior_file)
    compare_calibration_diagnostics = _as_dict(
        _as_dict(compare_calibration).get("diagnostics")
    )
    compare_posterior_diagnostics = _as_dict(_as_dict(compare_posterior).get("diagnostics"))
    posterior_readout = (
        posterior_governed
        if bool(posterior_diagnostics.get("ready_for_governed_enforce"))
        else posterior_paper
        if bool(posterior_diagnostics.get("ready_for_paper_enforce"))
        else posterior_governed
    )
    posterior_readout_diagnostics = (
        posterior_governed_diagnostics
        if posterior_readout is posterior_governed
        else posterior_paper_diagnostics
    )
    return {
        "calibration": {
            "path": calibration_file.as_posix() if calibration_file is not None else None,
            "exists": bool(calibration_file is not None and calibration_file.exists()),
            "status": str(calibration_diagnostics.get("status") or "missing"),
            "reason": str(calibration_diagnostics.get("reason") or ""),
            "ready_for_governed_enforce": bool(
                calibration_diagnostics.get("ready_for_governed_enforce")
            ),
            "ready_for_offline_compare": bool(
                compare_calibration_diagnostics.get("ready_for_governed_enforce")
            ),
            "window_end_latest": calibration_inputs.get("window_end_latest"),
            "n_windows": _int_or_none(calibration_diagnostics.get("n_windows")),
            "n_samples_total": _int_or_none(
                calibration_diagnostics.get("n_samples_total")
            ),
        },
        "posterior": {
            "path": posterior_file.as_posix() if posterior_file is not None else None,
            "exists": bool(posterior_file is not None and posterior_file.exists()),
            "status": str(posterior_diagnostics.get("status") or "missing"),
            "reason": str(posterior_diagnostics.get("reason") or ""),
            "ready_for_governed_enforce": bool(
                posterior_diagnostics.get("ready_for_governed_enforce")
            ),
            "ready_for_offline_compare": bool(
                compare_posterior_diagnostics.get("ready_for_governed_enforce")
            ),
            "window_end_latest": posterior_readout.get("window_end_latest"),
            "n_windows": _int_or_none(posterior_readout_diagnostics.get("n_windows")),
        },
    }


def _parse_date(value: object) -> date | None:
    text = str(value or "").strip()
    try:
        return date.fromisoformat(text) if text else None
    except ValueError:
        return None


def _declared_dates(value: object) -> tuple[list[date], bool]:
    """Parse a date scalar/list and report malformed non-empty declarations."""

    if value is None:
        return [], True
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return [], True
        parsed = _parse_date(text)
        return ([parsed], True) if parsed is not None else ([], False)
    if isinstance(value, (list, tuple)):
        dates: list[date] = []
        for item in value:
            item_dates, valid = _declared_dates(item)
            if not valid:
                return [], False
            dates.extend(item_dates)
        return dates, True
    text = str(value).strip()
    if not text:
        return [], True
    parsed = _parse_date(text)
    return ([parsed], True) if parsed is not None else ([], False)


def _evidence_dates(
    payload: Mapping[str, object], *, kind: str
) -> tuple[list[date], bool]:
    inputs = _as_dict(payload.get("inputs"))
    fields: list[tuple[Mapping[str, object], str]]
    if kind == "calibration":
        fields = [
            (inputs, "as_of_date"),
            (inputs, "window_end_latest"),
            (inputs, "window_ends_used"),
            (payload, "window_end"),
        ]
    else:
        governed = _as_dict(payload.get("governed"))
        paper = _as_dict(payload.get("paper"))
        diagnostics = _as_dict(payload.get("diagnostics"))
        containers: tuple[JsonDict, ...]
        if bool(diagnostics.get("ready_for_governed_enforce")):
            containers = (governed,)
        elif bool(diagnostics.get("ready_for_paper_enforce")):
            containers = (paper,)
        else:
            containers = (governed, paper)
        fields = [
            (container, field)
            for container in containers
            for field in ("window_end_latest", "window_ends_used")
        ]
    dates: list[date] = []
    for container, field in fields:
        declared, valid = _declared_dates(container.get(field))
        if not valid:
            return [], False
        dates.extend(declared)
    return dates, True


def resolve_research_evidence(
    *,
    kind: str,
    as_of_date: str,
    explicit_path: str | Path | None = None,
) -> JsonDict:
    """Resolve one evidence file and return its auditable identity.

    The explicit run-scoped path is honored only when its declared evidence
    date is valid and not later than ``as_of_date``. No global latest/history
    fallback is allowed because those channels are retired.
    """

    if kind not in {"calibration", "posterior"}:
        raise ValueError(f"unsupported_research_evidence_kind:{kind}")
    target = _parse_date(as_of_date)
    if target is None:
        return {"status": "invalid", "reason": "invalid_as_of_date", "kind": kind}

    requested = Path(str(explicit_path)) if str(explicit_path or "").strip() else None
    if requested is None:
        return {
            "status": "missing",
            "reason": "explicit_research_evidence_path_required",
            "kind": kind,
            "as_of_date": target.isoformat(),
            "requested_path": None,
        }
    try:
        resolved = requested.resolve(strict=True)
    except (OSError, RuntimeError):
        return {
            "status": "missing",
            "reason": "explicit_evidence_invalid",
            "kind": kind,
            "as_of_date": target.isoformat(),
            "requested_path": requested.as_posix(),
        }
    normalized_parts = tuple(part.lower() for part in resolved.parts)
    legacy_names = {
        "score_return_calibration_last.json",
        "position_sizing_posterior_last.json",
    }
    if "runtime_data" in normalized_parts and resolved.name.lower() in legacy_names:
        return {
            "status": "missing",
            "reason": "legacy_global_latest_rejected",
            "kind": kind,
            "as_of_date": target.isoformat(),
            "requested_path": requested.as_posix(),
        }
    legacy_history_dirs = {"score_return_calibration_history", "position_sizing_posterior_history"}
    if any(
        parent == "runtime_data" and child in legacy_history_dirs
        for parent, child in zip(normalized_parts[:-1], normalized_parts[1:-1], strict=False)
    ):
        return {
            "status": "missing",
            "reason": "legacy_global_history_rejected",
            "kind": kind,
            "as_of_date": target.isoformat(),
            "requested_path": requested.as_posix(),
        }
    payload = _read_json(resolved)
    if payload is None:
        return {
            "status": "missing",
            "reason": "explicit_evidence_invalid",
            "kind": kind,
            "as_of_date": target.isoformat(),
            "requested_path": requested.as_posix(),
        }
    evidence_dates, dates_valid = _evidence_dates(payload, kind=kind)
    if not dates_valid or not evidence_dates:
        return {
            "status": "missing",
            "reason": "explicit_evidence_invalid",
            "kind": kind,
            "as_of_date": target.isoformat(),
            "requested_path": requested.as_posix(),
        }
    candidate_date = max(evidence_dates)
    if candidate_date > target:
        return {
            "status": "missing",
            "reason": "explicit_evidence_future",
            "kind": kind,
            "as_of_date": target.isoformat(),
            "requested_path": requested.as_posix(),
            "evidence_as_of_date": candidate_date.isoformat(),
        }
    return {
        "status": "ok",
        "reason": "resolved_not_later_than_window_end",
        "kind": kind,
        "as_of_date": target.isoformat(),
        "evidence_as_of_date": candidate_date.isoformat(),
        "path": resolved.as_posix(),
        "generated_at": str(payload.get("generated_at") or ""),
        "sha256": research_evidence_file_sha256(resolved),
        "requested_path": requested.as_posix(),
    }


def resolve_calibration_for_window(*, window_end: str, explicit_path: str | Path | None = None) -> JsonDict:
    return resolve_research_evidence(
        kind="calibration", as_of_date=window_end, explicit_path=explicit_path
    )


def resolve_posterior_for_window(*, window_end: str, explicit_path: str | Path | None = None) -> JsonDict:
    return resolve_research_evidence(
        kind="posterior", as_of_date=window_end, explicit_path=explicit_path
    )


__all__ = [
    "build_offline_compare_evidence_preflight",
    "calibration_evidence_for_offline_compare",
    "posterior_evidence_for_offline_compare",
    "resolve_research_evidence",
    "resolve_calibration_for_window",
    "resolve_posterior_for_window",
    "research_evidence_file_sha256",
]
