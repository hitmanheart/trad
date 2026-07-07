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
import re
from datetime import datetime, timezone
from pathlib import Path

SCHEMA_VERSION = "cloud_review_v1"
DEFAULT_PAYLOAD_PATH = Path("runtime_data") / "test" / "review" / "cloud_review_payload_last.json"
DEFAULT_OUTPUT_ROOT = Path("runtime_data") / "test"
_ALLOWED_GUARD_GRADES = {"A", "B", "C"}
JsonDict = dict[str, object]
JsonRows = list[JsonDict]


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _dict_value(value: object) -> JsonDict:
    return {str(key): item for key, item in value.items()} if isinstance(value, dict) else {}


def _list_value(value: object) -> list[object]:
    return value if isinstance(value, list) else []


def _float_or_none(value: object) -> float | None:
    try:
        if isinstance(value, (str, bytes, int, float)):
            return float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return None


def _safe_write_json(path: Path, payload: JsonDict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _try_read_json(path: Path) -> JsonDict | None:
    try:
        if not path.exists():
            return None
        obj = json.loads(path.read_text(encoding="utf-8"))
        return _dict_value(obj) if isinstance(obj, dict) else None
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _slugify_code(raw: object, *, fallback: str) -> str:
    text = str(raw or "").strip().lower()
    text = re.sub(r"[^a-z0-9]+", "_", text)
    text = text.strip("_")
    return text or fallback


def _first_non_empty(raw: JsonDict, *keys: str) -> str:
    for key in keys:
        value = raw.get(key)
        text = str(value or "").strip()
        if text:
            return text
    return ""


def _coerce_breakdown_rows(raw: object) -> JsonRows:
    if isinstance(raw, list):
        list_rows = [_dict_value(item) for item in raw if isinstance(item, dict)]
        if list_rows:
            return list_rows
    if isinstance(raw, dict):
        dict_rows: JsonRows = []
        for key, value in raw.items():
            if isinstance(value, dict):
                row = {"code": str(value.get("code") or key), **_dict_value(value)}
            else:
                row = {"code": str(key), "weight": value}
            dict_rows.append(row)
        return dict_rows
    return []


def _normalize_breakdown(raw: object) -> tuple[JsonRows, list[str]]:
    issues: list[str] = []
    rows = _coerce_breakdown_rows(raw)
    normalized: JsonRows = []
    total = 0.0
    for idx, item in enumerate(rows, start=1):
        summary = _first_non_empty(item, "summary", "factor", "title", "detail", "point")
        code = _first_non_empty(item, "code")
        if not code and summary:
            code = _slugify_code(summary, fallback=f"factor_{idx}")
        if not code:
            issues.append("attribution_breakdown_missing_code")
            continue
        weight_raw = item.get("weight")
        if weight_raw is None:
            issues.append(f"attribution_breakdown_invalid_weight:{code}")
            continue
        weight = _float_or_none(weight_raw)
        if weight is None:
            issues.append(f"attribution_breakdown_invalid_weight:{code}")
            continue
        total += weight
        normalized.append(
            {
                "code": code,
                "weight": weight,
                "summary": summary,
            }
        )
    if not normalized:
        issues.append("attribution_breakdown_empty")
    if normalized and abs(total - 1.0) > 1e-6:
        issues.append(f"attribution_breakdown_sum_not_1:{total:.6f}")
    return normalized, issues


def _validate_primary_cause(raw: object) -> tuple[JsonDict, list[str]]:
    issues: list[str] = []
    if not isinstance(raw, dict):
        return {}, ["primary_cause_missing"]
    payload = _dict_value(raw)
    summary = _first_non_empty(payload, "summary", "detail", "title")
    code = _first_non_empty(payload, "code")
    if not code and summary:
        code = _slugify_code(summary, fallback="primary_cause")
    if not code:
        issues.append("primary_cause_missing_code")
    if not summary:
        issues.append("primary_cause_missing_summary")
    normalized: JsonDict = {
        "code": code,
        "summary": summary,
        "evidence_refs": [str(x) for x in _list_value(payload.get("evidence_refs")) if str(x)],
    }
    return normalized, issues


def _normalize_string_list(raw: object) -> list[str]:
    if isinstance(raw, list):
        list_out: list[str] = []
        for item in raw:
            if isinstance(item, dict):
                text = _first_non_empty(
                    _dict_value(item),
                    "point",
                    "recommended",
                    "alternative",
                    "lesson",
                    "title",
                    "detail",
                    "summary",
                )
                if text:
                    list_out.append(text)
                continue
            text = str(item or "").strip()
            if text:
                list_out.append(text)
        return list_out
    if isinstance(raw, dict):
        dict_out: list[str] = []
        for key, value in raw.items():
            if isinstance(value, list):
                section_items = _normalize_string_list(value)
                dict_out.extend(section_items)
                continue
            if isinstance(value, dict):
                text = _first_non_empty(
                    _dict_value(value),
                    "point",
                    "recommended",
                    "alternative",
                    "lesson",
                    "title",
                    "detail",
                    "summary",
                )
                if text:
                    dict_out.append(text)
                continue
            text = str(value or "").strip()
            if text:
                dict_out.append(f"{key}: {text}")
        return dict_out
    text = str(raw or "").strip()
    return [text] if text else []


def _scene_last_pointer_path(*, output_root: Path, review_scene: str) -> Path | None:
    scene = str(review_scene or "").strip()
    if not scene:
        return None
    return output_root / "review" / "cloud_review_scene_last" / f"{scene}.json"


def _scene_history_dir_path(*, output_root: Path, review_scene: str) -> Path | None:
    scene = str(review_scene or "").strip()
    if not scene:
        return None
    return output_root / "review" / "cloud_review_scene_history" / scene


def materialize_cloud_review_reasoning(
    *,
    response_json_path: str | Path,
    payload_json_path: str | Path = DEFAULT_PAYLOAD_PATH,
    output_root: str | Path = DEFAULT_OUTPUT_ROOT,
    write: bool = False,
) -> JsonDict:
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
    review_scene = str(payload.get("review_scene") or "")
    out: JsonDict = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _utc_now_iso(),
        "status": "ok" if not validation_issues else "invalid_cloud_review_response",
        "read_only": True,
        "as_of_date": as_of_date,
        "review_scene": review_scene,
        "scene_label": str(payload.get("scene_label") or ""),
        "evidence_level": str(payload.get("evidence_level") or ""),
        "window_type": str(payload.get("window_type") or ""),
        "window_start": str(payload.get("window_start") or ""),
        "window_end": str(payload.get("window_end") or ""),
        "producer_task_type": str(payload.get("producer_task_type") or ""),
        "input_sources": {
            "cloud_review_response_json": response_path.as_posix(),
            "cloud_review_payload_json": payload_path.as_posix(),
        },
        "scene_context": _dict_value(payload.get("scene_context")),
        "model_context": _dict_value(payload.get("model_context")),
        "primary_cause": primary_cause,
        "attribution_breakdown": attribution_breakdown,
        "guard_grade": guard_grade,
        "recommendations": _normalize_string_list(response.get("recommendations")),
        "missing_facts": _normalize_string_list(response.get("missing_facts")),
        "validation": {
            "issue_count": len(validation_issues),
            "issues": validation_issues,
        },
    }
    if write:
        _safe_write_json(out_last, out)
        scene_last_path = _scene_last_pointer_path(output_root=output_root_path, review_scene=review_scene)
        if scene_last_path is not None:
            _safe_write_json(scene_last_path, out)
        stamp = datetime.now(tz=timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        history_file_name = f"{as_of_date or 'unknown'}__{stamp}.json"
        _safe_write_json(out_hist_dir / history_file_name, out)
        scene_hist_dir = _scene_history_dir_path(output_root=output_root_path, review_scene=review_scene)
        if scene_hist_dir is not None:
            _safe_write_json(scene_hist_dir / history_file_name, out)
    return out


__all__ = ["DEFAULT_OUTPUT_ROOT", "DEFAULT_PAYLOAD_PATH", "materialize_cloud_review_reasoning"]
