"""
文件路径：zservices/trading/stock_selector_auto_promotion_service.py
文件名：stock_selector_auto_promotion_service.py
文件职责：
- 在 LGBM 正式周训成功后，自动把 manifest 绑定进 stock selector registry；
- 落盘“已生效、待人工知悉”的通知快照；
- 只做最小旧模型清理，避免正式链路长期堆满历史残留。
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from zservices.trading.stock_selector_config_registry import get_stock_selector_config_registry

REQUIRED_TRADERS: tuple[str, ...] = ("stable", "trend", "opportunistic", "explorer")
OUT_LAST = Path("runtime_data/stock_selector_auto_promotion_last.json")
OUT_HISTORY_DIR = Path("runtime_data/stock_selector_auto_promotion_history")

JsonDict = dict[str, object]
JsonMap = dict[str, JsonDict]


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _write_json(path: Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _as_dict(value: object) -> JsonDict:
    return dict(value) if isinstance(value, dict) else {}


def _dict_at(row: Mapping[str, object], key: str) -> JsonDict:
    value = row.get(key)
    return _as_dict(value)


def _list_of_str(value: object) -> list[str]:
    return [str(item) for item in value] if isinstance(value, list) else []


def _safe_date(value: str | None) -> date | None:
    raw = str(value or "").strip()
    if not raw:
        return None
    try:
        return datetime.strptime(raw, "%Y-%m-%d").date()
    except ValueError:
        return None


def _successful_models(manifest: Mapping[str, object]) -> JsonMap:
    out: JsonMap = {}
    raw_models = manifest.get("models")
    if not isinstance(raw_models, list):
        return out
    for item in raw_models:
        if not isinstance(item, dict):
            continue
        if not bool(item.get("success")):
            continue
        trader_type = str(item.get("trader_type") or "").strip().lower()
        model_path = str(item.get("model_path") or "").strip()
        if not trader_type or not model_path:
            continue
        out[trader_type] = dict(item)
    return out


def _extract_model_basenames(entry: Mapping[str, object] | None) -> set[str]:
    if entry is None:
        return set()
    cfg = _dict_at(entry, "config")
    raw_paths = _dict_at(cfg, "lgbm_ranker_model_paths")
    keep: set[str] = set()
    for path in raw_paths.values():
        name = Path(str(path or "")).name
        if name:
            keep.add(name)
    return keep


def _summarize_recent_window(*, runtime_dir: Path, end_date: str, recent_weeks: int) -> JsonDict:
    hist_dir = runtime_dir / "stock_selection_history"
    end_dt = _safe_date(end_date)
    if not hist_dir.exists() or end_dt is None:
        return {
            "recent_weeks_requested": int(recent_weeks),
            "history_files_found": 0,
            "history_days_found": 0,
            "status": "unavailable",
        }

    start_dt = end_dt - timedelta(days=max(int(recent_weeks), 1) * 7 - 1)
    matched_dates: list[str] = []
    for path in sorted(hist_dir.glob("*_stock_selection_by_trader*.json")):
        name = path.name
        if "__partial_" in name:
            continue
        as_of = name[:10]
        dt = _safe_date(as_of)
        if dt is None:
            continue
        if start_dt <= dt <= end_dt:
            matched_dates.append(as_of)

    matched_dates = sorted(set(matched_dates))
    latest = matched_dates[-1] if matched_dates else ""
    return {
        "recent_weeks_requested": int(recent_weeks),
        "history_files_found": int(len(matched_dates)),
        "history_days_found": int(len(matched_dates)),
        "window_start": start_dt.isoformat(),
        "window_end": end_dt.isoformat(),
        "latest_history_as_of_date": latest,
        "status": "ready" if latest == end_dt.isoformat() else ("stale" if matched_dates else "empty"),
    }


def _cleanup_model_artifacts(*, model_dir: Path, keep_basenames: set[str]) -> JsonDict:
    target_dir = model_dir / "stock_selection_lgbm_ranker"
    if not target_dir.exists():
        return {
            "status": "skipped",
            "reason": "model_dir_missing",
            "kept_model_basenames": sorted(keep_basenames),
            "deleted_model_files": [],
        }

    deleted: list[str] = []
    kept: list[str] = []
    failed: list[JsonDict] = []
    for path in sorted(target_dir.glob("*.pkl")):
        if path.name in keep_basenames:
            kept.append(path.as_posix())
            continue
        try:
            path.unlink()
            deleted.append(path.as_posix())
        except (OSError, PermissionError, FileNotFoundError, TypeError, AttributeError) as exc:
            failed.append({"path": path.as_posix(), "error": str(exc)})
    return {
        "status": "success" if not failed else "partial",
        "kept_model_basenames": sorted(keep_basenames),
        "kept_model_files": kept,
        "deleted_model_files": deleted,
        "failed_deletions": failed,
    }


def auto_promote_stock_selector_manifest(
    *,
    manifest: Mapping[str, object],
    manifest_path: str,
    runtime_dir: str | Path,
    model_dir: str | Path,
    env_tag: str = "global",
    recent_weeks: int = 8,
) -> JsonDict:
    runtime_root = Path(runtime_dir)
    model_root = Path(model_dir)
    generated_at = _utc_now_iso()
    manifest_payload: JsonDict = dict(manifest)
    registry = get_stock_selector_config_registry(bootstrap=True)
    registry.ensure_bootstrap_defaults(env_tag=env_tag)

    current_before = _as_dict(registry.get_current(env_tag))
    successful = _successful_models(manifest_payload)
    successful_traders = sorted(successful.keys())
    missing_traders = [x for x in REQUIRED_TRADERS if x not in successful]
    gate = {
        "structural_ready": not missing_traders,
        "required_traders": list(REQUIRED_TRADERS),
        "successful_traders": successful_traders,
        "missing_traders": missing_traders,
        "manifest_path_exists": bool(str(manifest_path).strip()),
    }

    recent_window = _summarize_recent_window(
        runtime_dir=runtime_root,
        end_date=str(manifest.get("as_of_date") or ""),
        recent_weeks=recent_weeks,
    )
    current_after: JsonDict | None = None
    cleanup: JsonDict = {
        "status": "skipped",
        "reason": "not_adopted",
        "deleted_model_files": [],
    }

    if not gate["structural_ready"]:
        decision = {
            "status": "blocked",
            "reason": "missing_successful_traders",
            "recent_weeks": int(recent_weeks),
            "compare_window_policy": "recent_8w_primary",
            "long_window_compare_policy": "research_only_12m",
            "auto_adopted": False,
            "version_id_before": str(current_before.get("version_id") or ""),
            "version_id_after": str(current_before.get("version_id") or ""),
            "notice_ack_required": False,
            "notice_ack_blocks_effective": False,
        }
    else:
        current_after = registry.adopt_lgbm_ranker_manifest(
            env_tag=env_tag,
            manifest=dict(manifest_payload),
            manifest_path=str(manifest_path or ""),
            note="weekly_auto_promotion",
        )
        current_after = dict(current_after)
        before_meta = _dict_at(current_before, "metadata")
        after_meta = _dict_at(current_after, "metadata")
        tracked_fields = (
            "design_version",
            "feature_set_version",
            "label_family_version",
            "training_profile_id",
        )
        changed_fields = [field for field in tracked_fields if before_meta.get(field) != after_meta.get(field)]

        keep_basenames = _extract_model_basenames(current_after)
        history = [_as_dict(item) for item in registry.get_history(env_tag)]
        previous_entry = history[-1] if history else current_before
        keep_basenames |= _extract_model_basenames(previous_entry)
        cleanup = _cleanup_model_artifacts(model_dir=model_root, keep_basenames=keep_basenames)

        decision = {
            "status": "success",
            "reason": "auto_promoted_after_weekly_training",
            "recent_weeks": int(recent_weeks),
            "compare_window_policy": "recent_8w_primary",
            "long_window_compare_policy": "research_only_12m",
            "auto_adopted": True,
            "version_id_before": str(current_before.get("version_id") or ""),
            "version_id_after": str(current_after.get("version_id") or ""),
            "notice_ack_required": True,
            "notice_ack_blocks_effective": False,
            "changed_fields": changed_fields,
        }

    after_effective = current_after or current_before
    after_meta = _dict_at(after_effective, "metadata")
    changed_fields = _list_of_str(decision.get("changed_fields"))
    version_change = {
        "version_id_before": str(current_before.get("version_id") or ""),
        "version_id_after": str(after_effective.get("version_id") or ""),
        "changed_fields": changed_fields,
        "label_version_changed": "label_family_version" in set(changed_fields),
    }
    notice = {
        "page_key": "promotion_review",
        "title": "LGBM 自动晋级通知",
        "summary": (
            f"LGBM 已自动晋级到 {str(after_effective.get('version_id') or 'unknown')}；"
            f"当前训练 profile={str(after_meta.get('training_profile_id') or '') or 'unknown'}；"
            "本通知仅要求人工已知悉，不阻塞已生效版本。"
        ),
        "ack_semantics": "已阅/已知悉，不阻塞生效",
    }
    report: JsonDict = {
        "generated_at": generated_at,
        "status": str(decision.get("status") or "unknown"),
        "manifest_path": str(manifest_path or ""),
        "manifest_as_of_date": str(manifest.get("as_of_date") or ""),
        "decision": decision,
        "gate": gate,
        "recent_window": recent_window,
        "version_change": version_change,
        "current_before": current_before,
        "current_after": after_effective,
        "artifact_cleanup": cleanup,
        "notice": notice,
    }

    _write_json(OUT_LAST, report)
    hist_name = f"{str(manifest.get('as_of_date') or 'unknown')}_stock_selector_auto_promotion.json"
    _write_json(OUT_HISTORY_DIR / hist_name, report)
    return report


__all__ = [
    "OUT_HISTORY_DIR",
    "OUT_LAST",
    "REQUIRED_TRADERS",
    "auto_promote_stock_selector_manifest",
]
