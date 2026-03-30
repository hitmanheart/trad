"""
文件路径：zservices/review/cloud_review_reasoning_service.py
文件名：cloud_review_reasoning_service.py
文件职责：
- 校验外部系统返回的云端只读复盘结果，防止不完整/越权结果直接混入项目；
- 仅做本地 schema 验证与安全落盘，不触网、不调用任何外部 AI；
- 默认输出 `runtime_data/test/review/cloud_review_last.json`（+ history），避免污染正式 latest。
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


SCHEMA_VERSION = "cloud_review_v1"
DEFAULT_PAYLOAD_PATH = Path("runtime_data") / "test" / "review" / "cloud_review_payload_last.json"
DEFAULT_OUTPUT_ROOT = Path("runtime_data") / "test"
_ALLOWED_GUARD_GRADES = {"A", "B", "C"}


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _safe_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _try_read_json(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        obj = json.loads(path.read_text(encoding="utf-8"))
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def _coerce_breakdown_rows(raw: Any) -> list[dict[str, Any]]:
    if isinstance(raw, list):
        rows = [item for item in raw if isinstance(item, dict)]
        if rows:
            return rows
    if isinstance(raw, dict):
        rows: list[dict[str, Any]] = []
        for key, value in raw.items():
            if isinstance(value, dict):
                row = {"code": str(value.get("code") or key), **value}
            else:
                row = {"code": str(key), "weight": value}
            rows.append(row)
        return rows
    return []


def _normalize_breakdown(raw: Any) -> tuple[list[dict[str, Any]], list[str]]:
    issues: list[str] = []
    rows = _coerce_breakdown_rows(raw)
    normalized: list[dict[str, Any]] = []
    total = 0.0
    for item in rows:
        code = str(item.get("code") or "").strip()
        if not code:
            issues.append("attribution_breakdown_missing_code")
            continue
        try:
            weight = float(item.get("weight"))
        except Exception:
            issues.append(f"attribution_breakdown_invalid_weight:{code}")
            continue
        total += weight
        normalized.append(
            {
                "code": code,
                "weight": weight,
                "summary": str(item.get("summary") or ""),
            }
        )
    if not normalized:
        issues.append("attribution_breakdown_empty")
    if normalized and abs(total - 1.0) > 1e-6:
        issues.append(f"attribution_breakdown_sum_not_1:{total:.6f}")
    return normalized, issues


def _validate_primary_cause(raw: Any) -> tuple[dict[str, Any], list[str]]:
    issues: list[str] = []
    if not isinstance(raw, dict):
        return {}, ["primary_cause_missing"]
    code = str(raw.get("code") or "").strip()
    summary = str(raw.get("summary") or "").strip()
    if not code:
        issues.append("primary_cause_missing_code")
    if not summary:
        issues.append("primary_cause_missing_summary")
    normalized = {
        "code": code,
        "summary": summary,
        "evidence_refs": [str(x) for x in (raw.get("evidence_refs") or []) if str(x)],
    }
    return normalized, issues


def materialize_cloud_review_reasoning(
    *,
    response_json_path: str | Path,
    payload_json_path: str | Path = DEFAULT_PAYLOAD_PATH,
    output_root: str | Path = DEFAULT_OUTPUT_ROOT,
    write: bool = False,
) -> dict[str, Any]:
    response_path = Path(response_json_path)
    payload_path = Path(payload_json_path)
    output_root_path = Path(output_root)
    out_last = output_root_path / "review" / "cloud_review_last.json"
    out_hist_dir = output_root_path / "review" / "cloud_review_history"

    response = _try_read_json(response_path)
    if not isinstance(response, dict):
        raise FileNotFoundError(f"cloud_review_response_missing:{response_path.as_posix()}")
    payload = _try_read_json(payload_path)
    if not isinstance(payload, dict):
        raise FileNotFoundError(f"cloud_review_payload_missing:{payload_path.as_posix()}")

    validation_issues: list[str] = []
    primary_cause, primary_issues = _validate_primary_cause(response.get("primary_cause"))
    validation_issues.extend(primary_issues)
    attribution_breakdown, breakdown_issues = _normalize_breakdown(response.get("attribution_breakdown"))
    validation_issues.extend(breakdown_issues)

    guard_grade = str(response.get("guard_grade") or "").strip().upper()
    if guard_grade not in _ALLOWED_GUARD_GRADES:
        validation_issues.append(f"guard_grade_invalid:{guard_grade or 'missing'}")

    read_only = bool(response.get("read_only"))
    if read_only is not True:
        validation_issues.append("read_only_must_be_true")

    as_of_date = str(response.get("as_of_date") or payload.get("as_of_date") or "")
    out = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _utc_now_iso(),
        "status": "ok" if not validation_issues else "invalid_cloud_review_response",
        "read_only": True,
        "as_of_date": as_of_date,
        "input_sources": {
            "cloud_review_response_json": response_path.as_posix(),
            "cloud_review_payload_json": payload_path.as_posix(),
        },
        "primary_cause": primary_cause,
        "attribution_breakdown": attribution_breakdown,
        "guard_grade": guard_grade,
        "recommendations": [str(x) for x in (response.get("recommendations") or []) if str(x)],
        "missing_facts": [str(x) for x in (response.get("missing_facts") or []) if str(x)],
        "validation": {
            "issue_count": len(validation_issues),
            "issues": validation_issues,
        },
    }
    if write:
        _safe_write_json(out_last, out)
        stamp = datetime.now(tz=timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        _safe_write_json(out_hist_dir / f"{as_of_date or 'unknown'}__{stamp}.json", out)
    return out


__all__ = ["DEFAULT_OUTPUT_ROOT", "DEFAULT_PAYLOAD_PATH", "materialize_cloud_review_reasoning"]
