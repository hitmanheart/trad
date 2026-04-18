"""
文件路径：zservices/preflight/style_fit_shadow_report_service.py
文件名：style_fit_shadow_report_service.py
文件职责：
- 只读复用正式 `runtime_data/stock_selection_history/*_stock_selection_by_trader.json` 的 `score_style_fit` 诊断留痕；
- 生成一份给人和 AI 使用的 `style_fit` 影子读板报告；
- 默认只写 `runtime_data/tmp/style_fit_shadow_report_last.json`，不改变正式排序、训练标签或真钱行为。
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from zservices.trading.trader_universe_policy import _role_contract_fields_for_trader


SCHEMA_VERSION = "style_fit_shadow_score_v0"
DEFAULT_INPUT_ROOT = Path("runtime_data")
DEFAULT_OUTPUT_ROOT = Path("runtime_data")
DEFAULT_HISTORY_KEEP = 10
DEFAULT_SCAN_LIMIT = 8
DEFAULT_STYLE_FIT_SOURCE_MODE = "heuristic"
DEFAULT_STYLE_FIT_SHADOW_LABEL_VERSION = "style_fit_shadow_label_heuristic_v0"
DEFAULT_STYLE_FIT_SHADOW_ARTIFACT_PATH = "runtime_data/tmp/style_fit_shadow_report_last.json"
DEFAULT_STYLE_FIT_SHADOW_STATUS = "heuristic_shadow_bound"
DEFAULT_PRODUCER_TASK_TYPE = "style_fit_shadow_report_refresh"


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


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


def _prune_history(history_dir: Path, keep: int) -> None:
    rows = sorted(history_dir.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    for path in rows[int(max(0, keep)) :]:
        try:
            path.unlink()
        except OSError:
            continue


def _bucket_from_score(score: float | None) -> str:
    if score is None:
        return "unknown"
    if score >= 0.67:
        return "fit"
    if score >= 0.45:
        return "neutral"
    return "mismatch"


def _display_runtime_path(path: Path, *, input_root: Path) -> str:
    try:
        relative = path.relative_to(input_root)
        return (Path("runtime_data") / relative).as_posix()
    except Exception:
        return path.as_posix()


def _collect_snapshot_paths(snapshot_root: Path, *, limit: int) -> list[Path]:
    paths = [
        p
        for p in sorted(snapshot_root.glob("*_stock_selection_by_trader.json"), reverse=True)
        if p.is_file() and "__partial_" not in p.name
    ]
    return paths[: int(max(1, limit))]


def _load_registry_metadata(input_root: Path) -> dict[str, Any]:
    payload = _try_read_json(input_root / "stock_selector_registry__global.json") or {}
    current = payload.get("current") if isinstance(payload.get("current"), dict) else {}
    metadata = current.get("metadata") if isinstance(current.get("metadata"), dict) else {}
    out = dict(metadata)
    version_id = str(current.get("version_id") or "")
    updated_at = str(current.get("updated_at") or "")
    source_mode = str(out.get("style_fit_source_mode") or DEFAULT_STYLE_FIT_SOURCE_MODE).strip() or DEFAULT_STYLE_FIT_SOURCE_MODE
    out["version_id"] = version_id
    out["updated_at"] = updated_at
    out["style_fit_source_mode"] = str(source_mode)
    out["style_fit_shadow_version_id"] = str(
        out.get("style_fit_shadow_version_id") or f"{source_mode}_shadow::{version_id or 'unknown_selector'}"
    )
    out["style_fit_shadow_label_version"] = str(
        out.get("style_fit_shadow_label_version") or DEFAULT_STYLE_FIT_SHADOW_LABEL_VERSION
    )
    out["style_fit_shadow_artifact_path"] = str(
        out.get("style_fit_shadow_artifact_path") or DEFAULT_STYLE_FIT_SHADOW_ARTIFACT_PATH
    )
    out["style_fit_shadow_status"] = str(
        out.get("style_fit_shadow_status") or DEFAULT_STYLE_FIT_SHADOW_STATUS
    )
    out["style_fit_shadow_trained_at"] = str(
        out.get("style_fit_shadow_trained_at")
        or out.get("manifest_timestamp")
        or updated_at
        or ""
    )
    out["style_fit_shadow_refreshed_at"] = str(
        out.get("style_fit_shadow_refreshed_at")
        or out.get("style_fit_shadow_trained_at")
        or updated_at
        or ""
    )
    out["source_manifest_path"] = str(out.get("manifest_path") or "")
    return out


def _load_quality_metadata(input_root: Path) -> dict[str, Any]:
    payload = _try_read_json(input_root / "stock_selection_quality_last.json") or {}
    return {
        "as_of_date": str(payload.get("as_of_date") or payload.get("window_end") or ""),
        "generated_at": str(payload.get("generated_at") or ""),
        "status": str(payload.get("status") or ""),
    }


def _mean(values: list[float]) -> float | None:
    if not values:
        return None
    return float(sum(values) / len(values))


def build_style_fit_shadow_refresh_summary(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        return {
            "status": "missing_style_fit_shadow_report",
            "formal_use_allowed": False,
        }
    summary = raw.get("summary") if isinstance(raw.get("summary"), dict) else {}
    return {
        "status": str(raw.get("status") or ""),
        "as_of_date": str(raw.get("as_of_date") or ""),
        "generated_at": str(raw.get("generated_at") or ""),
        "formal_use_allowed": bool(raw.get("formal_use_allowed", False)),
        "style_fit_source_mode": str(raw.get("style_fit_source_mode") or ""),
        "style_fit_shadow_version_id": str(raw.get("style_fit_shadow_version_id") or ""),
        "style_fit_shadow_status": str(raw.get("style_fit_shadow_status") or ""),
        "style_fit_shadow_refreshed_at": str(raw.get("style_fit_shadow_refreshed_at") or ""),
        "stock_selector_version_id": str(raw.get("stock_selector_version_id") or ""),
        "source_manifest_path": str(raw.get("source_manifest_path") or ""),
        "producer_task_type": str(raw.get("producer_task_type") or ""),
        "producer_trace_id": str(raw.get("producer_trace_id") or ""),
        "headline": str(summary.get("headline") or ""),
        "available_trader_count": int(summary.get("available_trader_count") or 0),
        "fit_trader_count": int(summary.get("fit_trader_count") or 0),
        "mismatch_trader_count": int(summary.get("mismatch_trader_count") or 0),
        "latest_snapshot_path": str(summary.get("latest_snapshot_path") or ""),
    }


def _candidate_source_refs(
    *,
    snapshot_display_path: str,
    trader_type: str,
    registry_path: str,
    quality_path: str,
    feature_scope_ref: str,
) -> dict[str, str]:
    return {
        "stock_selection_snapshot": snapshot_display_path,
        "stock_selection_snapshot_pointer": f"{snapshot_display_path}::stock_selection_by_trader.{trader_type}.diagnostics.top_candidate_diagnostics",
        "feature_scope_by_trader_ref": str(feature_scope_ref),
        "stock_selector_registry": registry_path,
        "stock_selection_quality_ref": quality_path,
        "role_contract_helper": "zservices/trading/trader_universe_policy.py",
    }


def _extract_trader_row(
    *,
    trader_type: str,
    trader_payload: dict[str, Any],
    snapshot_display_path: str,
    registry_path: str,
    quality_path: str,
    feature_scope_ref: str,
) -> dict[str, Any]:
    role_contract_version, role_identity, _divergence_seed_fields = _role_contract_fields_for_trader(trader_type)
    diagnostics = trader_payload.get("diagnostics") if isinstance(trader_payload.get("diagnostics"), dict) else {}
    top_rows = diagnostics.get("top_candidate_diagnostics") if isinstance(diagnostics.get("top_candidate_diagnostics"), list) else []
    selected_symbols = trader_payload.get("selected_symbols") if isinstance(trader_payload.get("selected_symbols"), list) else []
    candidate_rows: list[dict[str, Any]] = []
    candidate_scores: list[float] = []
    bucket_counts = {"fit": 0, "neutral": 0, "mismatch": 0, "unknown": 0}
    base_source_refs = _candidate_source_refs(
        snapshot_display_path=snapshot_display_path,
        trader_type=trader_type,
        registry_path=registry_path,
        quality_path=quality_path,
        feature_scope_ref=feature_scope_ref,
    )

    for idx, row in enumerate(top_rows, start=1):
        if not isinstance(row, dict):
            continue
        score_raw = row.get("score_style_fit")
        score = float(score_raw) if isinstance(score_raw, (int, float)) else None
        bucket = _bucket_from_score(score)
        bucket_counts[bucket] += 1
        if score is not None:
            candidate_scores.append(score)
        candidate_rows.append(
            {
                "symbol": str(row.get("symbol") or ""),
                "rank": int(idx),
                "candidate_score": float(row.get("score_composite") or 0.0) if isinstance(row.get("score_composite"), (int, float)) else None,
                "style_fit_score_0_1": score,
                "style_fit_bucket": bucket,
                "reason_codes": [
                    "style_fit_diag_present",
                    f"top_candidate_rank_{idx}",
                    f"bucket_{bucket}",
                ],
                "source_refs": dict(base_source_refs),
                "formal_use_allowed": False,
            }
        )

    mean_score = _mean(candidate_scores)
    trader_bucket = _bucket_from_score(mean_score)
    status = "ok" if candidate_rows else "missing_style_fit_diag"
    reason_codes = [
        "style_fit_diag_present" if candidate_rows else "style_fit_diag_missing",
        f"trader_bucket_{trader_bucket}",
    ]
    if len(candidate_rows) < len(selected_symbols):
        reason_codes.append("top_candidate_diagnostics_truncated")

    return {
        "status": status,
        "trader_type": str(trader_type),
        "role_contract_version": str(role_contract_version),
        "role_identity": str(role_identity),
        "feature_scope_by_trader_ref": str(feature_scope_ref),
        "selected_symbol_count": int(len(selected_symbols)),
        "top_candidate_count": int(len(candidate_rows)),
        "style_fit_score_0_1": mean_score,
        "style_fit_bucket": trader_bucket,
        "bucket_counts": bucket_counts,
        "reason_codes": reason_codes,
        "source_refs": dict(base_source_refs),
        "formal_use_allowed": False,
        "top_candidates": candidate_rows,
    }


def generate_style_fit_shadow_report(
    *,
    input_root: Path = DEFAULT_INPUT_ROOT,
    output_root: Path = DEFAULT_OUTPUT_ROOT,
    write: bool = True,
    history_keep: int = DEFAULT_HISTORY_KEEP,
    scan_limit: int = DEFAULT_SCAN_LIMIT,
    producer_task_type: str | None = None,
    producer_trace_id: str | None = None,
) -> dict[str, Any]:
    snapshot_root = input_root / "stock_selection_history"
    snapshot_paths = _collect_snapshot_paths(snapshot_root, limit=scan_limit)
    registry_path = input_root / "stock_selector_registry__global.json"
    quality_path = input_root / "stock_selection_quality_last.json"
    registry_meta = _load_registry_metadata(input_root)
    quality_meta = _load_quality_metadata(input_root)

    latest_snapshot = snapshot_paths[0] if snapshot_paths else None
    latest_display_path = _display_runtime_path(latest_snapshot, input_root=input_root) if latest_snapshot is not None else ""
    latest_payload = _try_read_json(latest_snapshot) if latest_snapshot is not None else None
    by_trader = (
        latest_payload.get("stock_selection_by_trader")
        if isinstance(latest_payload, dict) and isinstance(latest_payload.get("stock_selection_by_trader"), dict)
        else {}
    )
    feature_scope_by_trader = (
        registry_meta.get("feature_scope_by_trader")
        if isinstance(registry_meta.get("feature_scope_by_trader"), dict)
        else {}
    )

    per_trader: dict[str, Any] = {}
    history_by_trader: dict[str, dict[str, Any]] = {}
    for trader_type in ("stable", "trend", "opportunistic", "explorer"):
        trader_payload = by_trader.get(trader_type) if isinstance(by_trader.get(trader_type), dict) else {}
        feature_scope_ref = str(feature_scope_by_trader.get(trader_type) or "shared_scope_all_traders")
        per_trader[trader_type] = _extract_trader_row(
            trader_type=trader_type,
            trader_payload=trader_payload,
            snapshot_display_path=latest_display_path,
            registry_path="runtime_data/stock_selector_registry__global.json",
            quality_path="runtime_data/stock_selection_quality_last.json",
            feature_scope_ref=feature_scope_ref,
        )
        history_by_trader[trader_type] = {
            "sample_count": 0,
            "style_fit_score_0_1_mean": None,
            "latest_style_fit_score_0_1": per_trader[trader_type].get("style_fit_score_0_1"),
            "bucket_counts": {"fit": 0, "neutral": 0, "mismatch": 0, "unknown": 0},
            "latest_snapshot_path": latest_display_path,
        }

    for snapshot_path in snapshot_paths:
        payload = _try_read_json(snapshot_path)
        rows = (
            payload.get("stock_selection_by_trader")
            if isinstance(payload, dict) and isinstance(payload.get("stock_selection_by_trader"), dict)
            else {}
        )
        snapshot_display = _display_runtime_path(snapshot_path, input_root=input_root)
        for trader_type in history_by_trader.keys():
            trader_payload = rows.get(trader_type) if isinstance(rows.get(trader_type), dict) else {}
            diagnostics = trader_payload.get("diagnostics") if isinstance(trader_payload.get("diagnostics"), dict) else {}
            top_rows = diagnostics.get("top_candidate_diagnostics") if isinstance(diagnostics.get("top_candidate_diagnostics"), list) else []
            scores = [
                float(item.get("score_style_fit"))
                for item in top_rows
                if isinstance(item, dict) and isinstance(item.get("score_style_fit"), (int, float))
            ]
            row_mean = _mean(scores)
            if row_mean is None:
                continue
            hist = history_by_trader[trader_type]
            hist.setdefault("_score_rows", []).append(row_mean)
            hist["sample_count"] = int(hist.get("sample_count") or 0) + 1
            bucket = _bucket_from_score(row_mean)
            bucket_counts = hist.get("bucket_counts") if isinstance(hist.get("bucket_counts"), dict) else {}
            bucket_counts[bucket] = int(bucket_counts.get(bucket) or 0) + 1
            hist["bucket_counts"] = bucket_counts
            if not hist.get("latest_snapshot_path"):
                hist["latest_snapshot_path"] = snapshot_display

    for trader_type, hist in history_by_trader.items():
        hist["style_fit_score_0_1_mean"] = _mean(list(hist.get("_score_rows") or []))
        hist.pop("_score_rows", None)

    available_trader_count = sum(1 for row in per_trader.values() if str(row.get("status") or "") == "ok")
    fit_trader_count = sum(1 for row in per_trader.values() if str(row.get("style_fit_bucket") or "") == "fit")
    mismatch_trader_count = sum(1 for row in per_trader.values() if str(row.get("style_fit_bucket") or "") == "mismatch")

    status = "ok" if latest_snapshot is not None and available_trader_count > 0 else "missing_style_fit_shadow_inputs"
    summary_headline = (
        f"latest {available_trader_count}/4 个 trader 已有 style_fit 影子读板；fit={fit_trader_count} mismatch={mismatch_trader_count}"
        if status == "ok"
        else "缺少正式选股快照或 style_fit 诊断留痕，暂时无法生成影子读板"
    )

    as_of_date = str((latest_payload or {}).get("as_of_date") or (latest_snapshot.name[:10] if latest_snapshot else ""))
    selector_version_id = str(registry_meta.get("version_id") or "")
    resolved_producer_task_type = str(producer_task_type or DEFAULT_PRODUCER_TASK_TYPE).strip() or DEFAULT_PRODUCER_TASK_TYPE
    resolved_producer_trace_id = str(producer_trace_id or "").strip() or (
        f"{resolved_producer_task_type}::{as_of_date or 'unknown'}::{selector_version_id or 'unknown_selector'}"
    )
    report = {
        "schema_version": SCHEMA_VERSION,
        "status": status,
        "generated_at": _utc_now_iso(),
        "as_of_date": as_of_date,
        "evidence_mode": "shadow",
        "formal_use_allowed": False,
        "style_fit_source_mode": str(registry_meta.get("style_fit_source_mode") or DEFAULT_STYLE_FIT_SOURCE_MODE),
        "style_fit_shadow_version_id": str(registry_meta.get("style_fit_shadow_version_id") or ""),
        "style_fit_shadow_label_version": str(registry_meta.get("style_fit_shadow_label_version") or ""),
        "style_fit_shadow_artifact_path": str(registry_meta.get("style_fit_shadow_artifact_path") or ""),
        "style_fit_shadow_status": str(registry_meta.get("style_fit_shadow_status") or ""),
        "style_fit_shadow_trained_at": str(registry_meta.get("style_fit_shadow_trained_at") or ""),
        "style_fit_shadow_refreshed_at": str(registry_meta.get("style_fit_shadow_refreshed_at") or ""),
        "stock_selector_version_id": selector_version_id,
        "source_manifest_path": str(registry_meta.get("source_manifest_path") or ""),
        "producer_task_type": resolved_producer_task_type,
        "producer_trace_id": resolved_producer_trace_id,
        "summary": {
            "headline": summary_headline,
            "available_trader_count": int(available_trader_count),
            "fit_trader_count": int(fit_trader_count),
            "mismatch_trader_count": int(mismatch_trader_count),
            "scanned_snapshot_count": int(len(snapshot_paths)),
            "latest_snapshot_path": latest_display_path,
            "selector_version_id": selector_version_id,
            "selector_updated_at": str(registry_meta.get("updated_at") or ""),
            "stock_selection_quality_as_of_date": str(quality_meta.get("as_of_date") or ""),
            "style_fit_source_mode": str(registry_meta.get("style_fit_source_mode") or DEFAULT_STYLE_FIT_SOURCE_MODE),
            "style_fit_shadow_version_id": str(registry_meta.get("style_fit_shadow_version_id") or ""),
        },
        "per_trader": per_trader,
        "recent_history_summary": {
            "scan_limit": int(max(1, scan_limit)),
            "per_trader": history_by_trader,
        },
        "source_refs": {
            "stock_selection_snapshot": latest_display_path,
            "stock_selector_registry": "runtime_data/stock_selector_registry__global.json",
            "stock_selection_quality": "runtime_data/stock_selection_quality_last.json",
            "selector_manifest": str(registry_meta.get("source_manifest_path") or ""),
            "role_contract_helper": "zservices/trading/trader_universe_policy.py",
        },
        "artifacts": {},
    }

    if write:
        out_last = output_root / "tmp" / "style_fit_shadow_report_last.json"
        out_history = output_root / "tmp" / "style_fit_shadow_report_history"
        _safe_write_json(out_last, report)
        history_name = f"{str(report.get('as_of_date') or 'unknown')}_style_fit_shadow_report.json"
        _safe_write_json(out_history / history_name, report)
        _prune_history(out_history, history_keep)
        report["artifacts"] = {
            "last_path": out_last.as_posix(),
            "history_dir": out_history.as_posix(),
        }

    return report


__all__ = [
    "DEFAULT_HISTORY_KEEP",
    "DEFAULT_INPUT_ROOT",
    "DEFAULT_OUTPUT_ROOT",
    "DEFAULT_SCAN_LIMIT",
    "build_style_fit_shadow_refresh_summary",
    "generate_style_fit_shadow_report",
]
