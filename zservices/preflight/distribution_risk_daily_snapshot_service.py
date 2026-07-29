"""
文件路径：zservices/preflight/distribution_risk_daily_snapshot_service.py
文件名：distribution_risk_daily_snapshot_service.py
文件职责：
- 为 `fix-yj-1 -> P0-M4.2` 生成 research-only 的 `distribution_risk_daily_snapshot`；
- 只从 `structure_intent` 同源报告抽取逐票逐日 `distribution_risk_score` 快照；
- 写 latest + history 留痕，但不接正式交易计划、订单、仓位、RL 或 scheduler 主循环。
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path

from share.utils.structure_intent_runtime_resolver import (
    FULLSCOPE_RELATIVE_PATH,
    select_latest_structure_intent_report_per_snapshot_date,
)

SCHEMA_VERSION = "distribution_risk_daily_snapshot_v1"
PRODUCER_VERSION = "distribution_risk_daily_snapshot_service_v1"
JsonDict = dict[str, object]
DEFAULT_INPUT_ROOT = Path("runtime_data")
DEFAULT_OUTPUT_ROOT = Path("runtime_data")
DEFAULT_HISTORY_KEEP = 30
SOURCE_SELECTION_POLICY = "fullscope_only_live_and_history"
FULLSCOPE_SOURCE_MODE = "structure_intent_fullscope"
OUT_LAST_NAME = "distribution_risk_daily_snapshot_last.json"
OUT_HISTORY_DIR_NAME = "distribution_risk_daily_snapshot_history"


def _as_dict(value: object) -> JsonDict:
    return dict(value) if isinstance(value, dict) else {}


def _as_list(value: object) -> list[object]:
    return value if isinstance(value, list) else []


def _dict_at(row: Mapping[str, object], key: str) -> JsonDict:
    return _as_dict(row.get(key))


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _utc_now_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _try_read_json(path: Path) -> JsonDict | None:
    try:
        if not path.exists():
            return None
        payload = json.loads(path.read_text(encoding="utf-8"))
        return payload if isinstance(payload, dict) else None
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _safe_write_json(path: Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _prune_history(history_dir: Path, keep: int) -> None:
    rows = sorted(history_dir.glob("*.json"), key=lambda item: item.stat().st_mtime, reverse=True)
    for path in rows[int(max(0, keep)) :]:
        try:
            path.unlink()
        except OSError:
            continue


def _normalize_iso_date(value: object) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    return text.split(" ")[0].split("T")[0]


def _normalize_score_100(value: object) -> float | None:
    if value is None:
        return None
    try:
        score = float(str(value).strip())
    except (TypeError, ValueError, OverflowError):
        return None
    if score != score:
        return None
    if 0.0 <= score <= 1.0:
        return float(score * 100.0)
    if 0.0 <= score <= 100.0:
        return float(score)
    return None


def _int_or_default(value: object, default: int = 0) -> int:
    try:
        if value is None or (isinstance(value, str) and value == ""):
            return default
        if not isinstance(value, (str, bytes, int, float)):
            return default
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return default


def _risk_level_from_score(score: float | None) -> str:
    if score is None:
        return "low"
    if score < 30.0:
        return "low"
    if score < 60.0:
        return "medium"
    if score < 85.0:
        return "high"
    return "critical"


def _resolve_source_roots(input_root: Path) -> list[tuple[str, Path]]:
    fullscope_root = input_root / FULLSCOPE_RELATIVE_PATH.parent
    roots: list[tuple[str, Path]] = []
    if (fullscope_root / "structure_intent_report_last.json").exists() or (
        fullscope_root / "structure_intent_report_history"
    ).exists():
        roots.append((FULLSCOPE_SOURCE_MODE, fullscope_root))
    return roots


def _iter_report_candidates(root: Path) -> list[Path]:
    paths: list[Path] = []
    history_dir = root / "structure_intent_report_history"
    if history_dir.exists():
        paths.extend(
            reversed(
                select_latest_structure_intent_report_per_snapshot_date(
                    history_dir.glob("*.json")
                )
            )
        )
    last_path = root / "structure_intent_report_last.json"
    if last_path.exists():
        paths.append(last_path)
    return paths


def _extract_symbol_rows(window: Mapping[str, object]) -> dict[str, JsonDict]:
    symbol_map = window.get("symbol_readout_map")
    if not isinstance(symbol_map, dict):
        return {}
    return {
        str(symbol): dict(row)
        for symbol, row in symbol_map.items()
        if str(symbol or "").strip() and isinstance(row, dict)
    }


def _select_best_window(
    *,
    input_root: Path,
    as_of_date: str | None,
) -> JsonDict | None:
    target_date = _normalize_iso_date(as_of_date)
    best: JsonDict | None = None
    for source_rank, (source_mode, root) in enumerate(_resolve_source_roots(input_root)):
        for path in _iter_report_candidates(root):
            payload = _try_read_json(path)
            if not isinstance(payload, dict):
                continue
            if not bool(payload.get("research_only", True)) or bool(payload.get("formal_use_allowed", False)):
                continue
            results = _dict_at(payload, "results")
            windows = _as_list(results.get("windows"))
            for window in windows:
                if not isinstance(window, dict):
                    continue
                trade_date = _normalize_iso_date(window.get("trade_date"))
                if not trade_date:
                    continue
                if target_date and trade_date != target_date:
                    continue
                symbol_rows = _extract_symbol_rows(window)
                if not symbol_rows:
                    continue
                candidate: JsonDict = {
                    "trade_date": trade_date,
                    "source_mode": source_mode,
                    "source_rank": int(source_rank),
                    "report_path": path,
                    "report_generated_at": str(payload.get("generated_at") or ""),
                    "report_run_id": str(payload.get("run_id") or ""),
                    "window": window,
                    "symbol_rows": symbol_rows,
                }
                if best is None:
                    best = candidate
                    continue
                best_trade_date = str(best.get("trade_date") or "")
                cand_trade_date = str(candidate.get("trade_date") or "")
                if cand_trade_date > best_trade_date:
                    best = candidate
                    continue
                if cand_trade_date < best_trade_date:
                    continue
                candidate_rank = _int_or_default(candidate.get("source_rank"), 999)
                best_rank = _int_or_default(best.get("source_rank"), 999)
                if candidate_rank < best_rank:
                    best = candidate
                    continue
                if candidate_rank > best_rank:
                    continue
                if str(candidate.get("report_generated_at") or "") > str(best.get("report_generated_at") or ""):
                    best = candidate
    return best


def _candidate_is_better(candidate: Mapping[str, object], best: Mapping[str, object] | None) -> bool:
    if best is None:
        return True
    best_trade_date = str(best.get("trade_date") or "")
    cand_trade_date = str(candidate.get("trade_date") or "")
    if cand_trade_date > best_trade_date:
        return True
    if cand_trade_date < best_trade_date:
        return False
    candidate_rank = _int_or_default(candidate.get("source_rank"), 999)
    best_rank = _int_or_default(best.get("source_rank"), 999)
    if candidate_rank < best_rank:
        return True
    if candidate_rank > best_rank:
        return False
    return str(candidate.get("report_generated_at") or "") > str(best.get("report_generated_at") or "")


def _load_existing_snapshot_payload(
    *,
    output_root: Path,
    as_of_date: str,
) -> JsonDict | None:
    target_date = _normalize_iso_date(as_of_date)
    if not target_date:
        return None
    hist_dir = output_root / OUT_HISTORY_DIR_NAME
    if hist_dir.exists():
        candidates = sorted(hist_dir.glob(f"{target_date}__*.json"), key=lambda item: item.stat().st_mtime, reverse=True)
        for path in candidates:
            payload = _try_read_json(path)
            if not isinstance(payload, dict):
                continue
            if str(payload.get("status") or "") != "ready":
                continue
            if _normalize_iso_date(payload.get("as_of_date")) != target_date:
                continue
            return payload
    last_path = output_root / OUT_LAST_NAME
    payload = _try_read_json(last_path)
    if isinstance(payload, dict) and str(payload.get("status") or "") == "ready":
        if _normalize_iso_date(payload.get("as_of_date")) == target_date:
            return payload
    return None


def _select_best_windows(
    *,
    input_root: Path,
    as_of_dates: list[str],
) -> dict[str, JsonDict]:
    target_dates = {_normalize_iso_date(item) for item in as_of_dates if _normalize_iso_date(item)}
    if not target_dates:
        return {}
    best_by_date: dict[str, JsonDict] = {}
    for source_rank, (source_mode, root) in enumerate(_resolve_source_roots(input_root)):
        for path in _iter_report_candidates(root):
            payload = _try_read_json(path)
            if not isinstance(payload, dict):
                continue
            if not bool(payload.get("research_only", True)) or bool(payload.get("formal_use_allowed", False)):
                continue
            results = _dict_at(payload, "results")
            windows = _as_list(results.get("windows"))
            for window in windows:
                if not isinstance(window, dict):
                    continue
                trade_date = _normalize_iso_date(window.get("trade_date"))
                if not trade_date or trade_date not in target_dates:
                    continue
                symbol_rows = _extract_symbol_rows(window)
                if not symbol_rows:
                    continue
                candidate: JsonDict = {
                    "trade_date": trade_date,
                    "source_mode": source_mode,
                    "source_rank": int(source_rank),
                    "report_path": path,
                    "report_generated_at": str(payload.get("generated_at") or ""),
                    "report_run_id": str(payload.get("run_id") or ""),
                    "window": window,
                    "symbol_rows": symbol_rows,
                }
                if _candidate_is_better(candidate, best_by_date.get(trade_date)):
                    best_by_date[trade_date] = candidate
    return best_by_date


def _build_symbol_snapshot(
    *,
    as_of_date: str,
    ts_code: str,
    source_trade_date: str,
    source_mode: str,
    row: Mapping[str, object],
) -> JsonDict:
    scores = _dict_at(row, "structure_scores")
    raw_score = scores.get("distribution_risk_score")
    normalized_score = _normalize_score_100(raw_score)
    return {
        "as_of_date": str(as_of_date),
        "ts_code": str(ts_code),
        "structure_distribution_risk_score": normalized_score,
        "structure_distribution_risk_level": _risk_level_from_score(normalized_score),
        "source_trade_date": str(source_trade_date),
        "producer_version": PRODUCER_VERSION,
        "diagnostics": {
            "source_mode": str(source_mode),
            "raw_structure_distribution_risk_score": raw_score,
            "structure_label": str(row.get("structure_label") or ""),
            "risk_flags": [str(item) for item in _as_list(row.get("risk_flags")) if str(item).strip()],
            "context_tags": [str(item) for item in _as_list(row.get("context_tags")) if str(item).strip()],
            "label_confidence": row.get("label_confidence"),
            "score_confidence": row.get("score_confidence"),
            "rule_support_count": row.get("rule_support_count"),
            "rule_conflict_count": row.get("rule_conflict_count"),
            "row_status": str(row.get("row_status") or ""),
            "coverage_ratio": row.get("coverage_ratio"),
            "missing_required_features": [
                str(item) for item in _as_list(row.get("missing_required_features")) if str(item).strip()
            ],
            "freshness_days": row.get("freshness_days"),
        },
    }


def _build_snapshot_payload(
    *,
    selected: Mapping[str, object] | None,
    requested_as_of_date: str | None,
) -> JsonDict:
    normalized_requested_date = _normalize_iso_date(requested_as_of_date)
    if selected is None:
        return {
            "schema_version": SCHEMA_VERSION,
            "producer_version": PRODUCER_VERSION,
            "generated_at": _utc_now_iso(),
            "status": "missing_structure_intent_source_window",
            "as_of_date": normalized_requested_date,
            "research_only": True,
            "formal_use_allowed": False,
            "usage_boundary": "research_only",
            "source_selection_policy": SOURCE_SELECTION_POLICY,
            "source_report": {},
            "summary": {
                "symbol_count": 0,
                "score_ready_count": 0,
                "score_missing_count": 0,
            },
            "symbol_snapshot_map": {},
            "artifacts": {},
        }

    source_trade_date = str(selected.get("trade_date") or "")
    symbol_rows = _dict_at(selected, "symbol_rows")
    symbol_snapshot_map: dict[str, JsonDict] = {
        str(ts_code): _build_symbol_snapshot(
            as_of_date=source_trade_date,
            ts_code=str(ts_code),
            source_trade_date=source_trade_date,
            source_mode=str(selected.get("source_mode") or ""),
            row=_as_dict(row),
        )
        for ts_code, row in symbol_rows.items()
        if isinstance(row, dict)
    }
    score_ready_count = sum(
        1 for row in symbol_snapshot_map.values() if row.get("structure_distribution_risk_score") is not None
    )
    return {
        "schema_version": SCHEMA_VERSION,
        "producer_version": PRODUCER_VERSION,
        "generated_at": _utc_now_iso(),
        "status": "ready" if symbol_snapshot_map else "empty_symbol_snapshot_map",
        "as_of_date": source_trade_date,
        "research_only": True,
        "formal_use_allowed": False,
        "usage_boundary": "research_only",
        "source_selection_policy": SOURCE_SELECTION_POLICY,
        "source_report": {
            "source_mode": str(selected.get("source_mode") or ""),
            "report_path": str(Path(str(selected.get("report_path") or ""))).replace("\\", "/"),
            "report_generated_at": str(selected.get("report_generated_at") or ""),
            "report_run_id": str(selected.get("report_run_id") or ""),
            "source_trade_date": source_trade_date,
        },
        "summary": {
            "symbol_count": int(len(symbol_snapshot_map)),
            "score_ready_count": int(score_ready_count),
            "score_missing_count": int(max(0, len(symbol_snapshot_map) - score_ready_count)),
        },
        "symbol_snapshot_map": symbol_snapshot_map,
        "artifacts": {},
    }


def generate_distribution_risk_daily_snapshot_batch(
    *,
    input_root: str | Path = DEFAULT_INPUT_ROOT,
    output_root: str | Path = DEFAULT_OUTPUT_ROOT,
    as_of_dates: list[str],
    write: bool = True,
    history_keep: int = DEFAULT_HISTORY_KEEP,
) -> JsonDict:
    input_root_path = Path(input_root)
    output_root_path = Path(output_root)
    out_last = output_root_path / OUT_LAST_NAME
    out_hist_dir = output_root_path / OUT_HISTORY_DIR_NAME
    normalized_dates = []
    seen: set[str] = set()
    for raw in as_of_dates:
        date_text = _normalize_iso_date(raw)
        if not date_text or date_text in seen:
            continue
        seen.add(date_text)
        normalized_dates.append(date_text)
    payloads_by_date: dict[str, JsonDict] = {}
    generated_dates: list[str] = []
    missing_dates: list[str] = []
    unresolved_dates: list[str] = []
    for date_text in normalized_dates:
        existing = _load_existing_snapshot_payload(output_root=output_root_path, as_of_date=date_text)
        if isinstance(existing, dict):
            payloads_by_date[date_text] = existing
            generated_dates.append(date_text)
            continue
        unresolved_dates.append(date_text)
    selected_by_date = _select_best_windows(input_root=input_root_path, as_of_dates=unresolved_dates)
    for date_text in unresolved_dates:
        payload = _build_snapshot_payload(
            selected=selected_by_date.get(date_text),
            requested_as_of_date=date_text,
        )
        payloads_by_date[date_text] = payload
        if str(payload.get("status") or "") == "ready":
            generated_dates.append(date_text)
        else:
            missing_dates.append(date_text)
        if write:
            hist_name = f"{str(payload.get('as_of_date') or date_text or 'unknown')}__{_utc_now_stamp()}.json"
            payload["artifacts"] = {
                "last_path": out_last.as_posix(),
                "history_dir": out_hist_dir.as_posix(),
            }
            _safe_write_json(out_last, payload)
            _safe_write_json(out_hist_dir / hist_name, payload)
    if write:
        _prune_history(out_hist_dir, int(history_keep))
    return {
        "schema_version": SCHEMA_VERSION,
        "producer_version": PRODUCER_VERSION,
        "generated_at": _utc_now_iso(),
        "status": "ready" if generated_dates else "missing_structure_intent_source_window",
        "requested_dates": normalized_dates,
        "generated_dates": generated_dates,
        "missing_dates": missing_dates,
        "payloads_by_date": payloads_by_date,
    }


def generate_distribution_risk_daily_snapshot(
    *,
    input_root: str | Path = DEFAULT_INPUT_ROOT,
    output_root: str | Path = DEFAULT_OUTPUT_ROOT,
    as_of_date: str | None = None,
    write: bool = True,
    history_keep: int = DEFAULT_HISTORY_KEEP,
) -> JsonDict:
    input_root_path = Path(input_root)
    output_root_path = Path(output_root)
    selected = _select_best_window(input_root=input_root_path, as_of_date=as_of_date)
    out_last = output_root_path / OUT_LAST_NAME
    out_hist_dir = output_root_path / OUT_HISTORY_DIR_NAME

    payload = _build_snapshot_payload(selected=selected, requested_as_of_date=as_of_date)
    if write:
        hist_name = f"{str(payload.get('as_of_date') or _normalize_iso_date(as_of_date) or 'unknown')}__{_utc_now_stamp()}.json"
        payload["artifacts"] = {
            "last_path": out_last.as_posix(),
            "history_dir": out_hist_dir.as_posix(),
        }
        _safe_write_json(out_last, payload)
        _safe_write_json(out_hist_dir / hist_name, payload)
        _prune_history(out_hist_dir, int(history_keep))
    return payload


__all__ = [
    "DEFAULT_HISTORY_KEEP",
    "DEFAULT_INPUT_ROOT",
    "DEFAULT_OUTPUT_ROOT",
    "FULLSCOPE_SOURCE_MODE",
    "OUT_HISTORY_DIR_NAME",
    "OUT_LAST_NAME",
    "PRODUCER_VERSION",
    "SCHEMA_VERSION",
    "SOURCE_SELECTION_POLICY",
    "generate_distribution_risk_daily_snapshot_batch",
    "generate_distribution_risk_daily_snapshot",
]
