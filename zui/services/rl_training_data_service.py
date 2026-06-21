"""
文件路径：zui/services/rl_training_data_service.py
文件名：rl_training_data_service.py
文件职责：
- 为 `RL训练总览` 页面提供只读事实聚合；
- 统一读取 incumbent / training_history / training_batch / offline_eval / promotion_evidence / rl_attribution / training_post_eval cloud review；
- 不重算第二套训练或赚钱指标，只做人话整理。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from share.contracts.model_version_contracts import get_rl_observation_schema_lifecycle
from zservices.training.training_activity_runtime import list_active_training_tasks


def _read_json_dict(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        raw = path.read_text(encoding="utf-8").strip()
        if not raw:
            return None
        obj = json.loads(raw)
        return obj if isinstance(obj, dict) else None
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _read_json_list(path: Path) -> list[dict[str, Any]]:
    try:
        if not path.exists():
            return []
        raw = json.loads(path.read_text(encoding="utf-8"))
        return [item for item in raw if isinstance(item, dict)] if isinstance(raw, list) else []
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return []


def _normalize_iso_text(value: object) -> str:
    text = str(value or "").strip()
    return text or "-"


def _format_pct(value: object) -> str:
    try:
        if value is None:
            return "-"
        return f"{float(value) * 100:.2f}%"
    except (TypeError, ValueError, OverflowError):
        return "-"


def _format_float(value: object, digits: int = 4) -> str:
    try:
        if value is None:
            return "-"
        return f"{float(value):.{digits}f}"
    except (TypeError, ValueError, OverflowError):
        return "-"


def _format_days(value: object, digits: int = 2) -> str:
    try:
        if value is None:
            return "-"
        return f"{float(value):.{digits}f}天"
    except (TypeError, ValueError, OverflowError):
        return "-"


def _format_eta_compact(seconds: object) -> str:
    try:
        if seconds is None:
            return "-"
        total = max(int(float(seconds)), 0)
    except (TypeError, ValueError, OverflowError):
        return "-"
    hours, rem = divmod(total, 3600)
    minutes, _ = divmod(rem, 60)
    if hours > 0:
        return f"{hours}h {minutes}m"
    return f"{minutes}m"


def _path_exists(path: Path) -> bool:
    try:
        return path.exists()
    except OSError:
        return False


def _load_latest_trader_rl_training_entries(runtime_root: Path) -> dict[str, dict[str, Any]]:
    path = runtime_root / "training_history.json"
    items = [item for item in _read_json_list(path) if str(item.get("trainer") or "") == "trader_rl_runtime"]
    latest: dict[str, dict[str, Any]] = {}
    for item in items:
        trader_type = str(item.get("trader_type") or "").strip().lower()
        if not trader_type:
            continue
        enriched = dict(item)
        metadata = enriched.get("metadata") if isinstance(enriched.get("metadata"), dict) else {}
        lifecycle = get_rl_observation_schema_lifecycle(metadata.get("observation_schema_version"))
        if isinstance(metadata, dict):
            metadata = dict(metadata)
            metadata.setdefault("observation_schema_lifecycle", str(lifecycle.get("lifecycle") or "unknown"))
            metadata.setdefault("observation_schema_history_only", bool(lifecycle.get("history_only")))
            enriched["metadata"] = metadata
        prev = latest.get(trader_type)
        if prev is None or str(enriched.get("timestamp") or "") >= str(prev.get("timestamp") or ""):
            latest[trader_type] = enriched
    return latest


def _batch_request_purposes(batch_obj: dict[str, Any] | None) -> set[str]:
    results = (
        batch_obj.get("results_by_trader_type")
        if isinstance(batch_obj, dict) and isinstance(batch_obj.get("results_by_trader_type"), dict)
        else {}
    )
    purposes: set[str] = set()
    for node in results.values():
        if not isinstance(node, dict):
            continue
        planned = node.get("planned") if isinstance(node.get("planned"), dict) else {}
        meta = planned.get("meta") if isinstance(planned.get("meta"), dict) else {}
        purpose = str(meta.get("request_purpose") or "").strip().lower()
        if purpose:
            purposes.add(purpose)
    return purposes


def _formal_batch_priority(batch_obj: dict[str, Any] | None) -> int:
    purposes = _batch_request_purposes(batch_obj)
    if "periodic_scratch_challenger" in purposes:
        return 0
    if "same_pool_paired_control" in purposes:
        return 3
    if any(purpose.endswith("_same_day_current_formal_baseline_evidence") for purpose in purposes):
        return 2
    if purposes:
        return 1
    return 1


def _load_preferred_formal_training_batch(runtime_root: Path) -> dict[str, Any] | None:
    latest_path = runtime_root / "tmp" / "rl_training_batch_last.json"
    latest_payload = _read_json_dict(latest_path)
    batch_dir = runtime_root / "tmp" / "rl_training_batch"
    candidates: list[tuple[int, float, Path, dict[str, Any]]] = []
    if batch_dir.exists():
        for path in batch_dir.glob("*.json"):
            payload = _read_json_dict(path)
            if not isinstance(payload, dict):
                continue
            if str(payload.get("mode") or "").strip().lower() != "formal":
                continue
            try:
                mtime = path.stat().st_mtime
            except OSError:
                mtime = 0.0
            candidates.append((_formal_batch_priority(payload), mtime, path, payload))
    if isinstance(latest_payload, dict):
        selected_path = latest_path
        selected_payload = dict(latest_payload)
        if candidates:
            candidates.sort(key=lambda item: (item[0], -item[1]))
            best_priority, _, best_path, best_payload = candidates[0]
            latest_priority = _formal_batch_priority(latest_payload)
            if best_priority < latest_priority:
                selected_path = best_path
                selected_payload = dict(best_payload)
        selected_payload["_report_path"] = str(selected_path.as_posix())
        return selected_payload
    if candidates:
        candidates.sort(key=lambda item: (item[0], -item[1]))
        _, _, best_path, best_payload = candidates[0]
        payload = dict(best_payload)
        payload["_report_path"] = str(best_path.as_posix())
        return payload
    return None


def _load_latest_rl_training_batch(runtime_root: Path) -> dict[str, Any] | None:
    return _load_preferred_formal_training_batch(runtime_root)


def _build_incumbent_rows(registry_payload: dict[str, Any] | None) -> list[dict[str, Any]]:
    incumbents = (
        registry_payload.get("incumbents")
        if isinstance(registry_payload, dict) and isinstance(registry_payload.get("incumbents"), dict)
        else {}
    )
    rows: list[dict[str, Any]] = []
    for trader_type in ("stable", "trend", "opportunistic", "explorer"):
        node = incumbents.get(trader_type) if isinstance(incumbents, dict) else None
        if not isinstance(node, dict):
            rows.append(
                {
                    "Trader": trader_type,
                    "状态": "缺失",
                    "观察版本": "-",
                    "收益均值": "-",
                    "滚动20日真钱能力（中位）": "-",
                    "滚动20日真钱能力（均值）": "-",
                    "滚动20日样本数": "-",
                    "实际持仓中位数": "-",
                    "实际持仓均值": "-",
                    "最大回撤均值": "-",
                    "训练晋级综合分（仅同trader横向比较）": "-",
                    "最近更新": "-",
                }
            )
            continue
        signature = node.get("signature") if isinstance(node.get("signature"), dict) else {}
        summary = node.get("summary") if isinstance(node.get("summary"), dict) else {}
        rows.append(
            {
                "Trader": trader_type,
                "状态": str(summary.get("status") or "未知"),
                "观察版本": str(signature.get("observation_schema_version") or "-"),
                "收益均值": _format_pct(summary.get("profitability_mean")),
                "滚动20日真钱能力（中位）": _format_pct(summary.get("rolling_20d_profitability_after_fee_p50")),
                "滚动20日真钱能力（均值）": _format_pct(summary.get("rolling_20d_profitability_after_fee_mean")),
                "滚动20日样本数": (
                    int((summary.get("rolling_20d_profitability_after_fee") or {}).get("sample_count") or 0)
                    if isinstance(summary.get("rolling_20d_profitability_after_fee"), dict)
                    else "-"
                ),
                "实际持仓中位数": _format_days(
                    (summary.get("position_holding_days") or {}).get("p50")
                    if isinstance(summary.get("position_holding_days"), dict)
                    else None
                ),
                "实际持仓均值": _format_days(
                    (summary.get("position_holding_days") or {}).get("mean")
                    if isinstance(summary.get("position_holding_days"), dict)
                    else None
                ),
                "最大回撤均值": _format_pct(summary.get("max_drawdown_mean")),
                "训练晋级综合分（仅同trader横向比较）": _format_float(node.get("compare_score"), digits=4),
                "最近更新": _normalize_iso_text(node.get("updated_at_utc")),
                "artifact_id": str(node.get("artifact_id") or ""),
                "manifest_path": str(node.get("manifest_path") or ""),
            }
        )
    return rows


def _build_latest_training_rows(entries: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for trader_type in ("stable", "trend", "opportunistic", "explorer"):
        node = entries.get(trader_type) if isinstance(entries, dict) else None
        metadata = node.get("metadata") if isinstance(node, dict) and isinstance(node.get("metadata"), dict) else {}
        compare_summary = _extract_compare_summary_from_training_entry(node)
        rows.append(
            {
                "Trader": trader_type,
                "状态": str((node or {}).get("status") or "缺失"),
                "时间": _normalize_iso_text((node or {}).get("timestamp")),
                "run_id": str((node or {}).get("run_id") or "-"),
                "观察版本": str(metadata.get("observation_schema_version") or "-"),
                "生命周期": str(metadata.get("observation_schema_lifecycle") or "-"),
                "滚动20日真钱能力（中位）": _format_pct(compare_summary.get("rolling_20d_profitability_after_fee_p50")),
                "滚动20日真钱能力（均值）": _format_pct(compare_summary.get("rolling_20d_profitability_after_fee_mean")),
                "实际持仓中位数": _format_days(
                    (compare_summary.get("position_holding_days") or {}).get("p50")
                    if isinstance(compare_summary.get("position_holding_days"), dict)
                    else None
                ),
                "实际持仓均值": _format_days(
                    (compare_summary.get("position_holding_days") or {}).get("mean")
                    if isinstance(compare_summary.get("position_holding_days"), dict)
                    else None
                ),
            }
        )
    return rows


def _extract_compare_summary_from_training_entry(entry: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(entry, dict):
        return {}
    metrics = entry.get("metrics") if isinstance(entry.get("metrics"), dict) else {}
    compare = metrics.get("compare") if isinstance(metrics.get("compare"), dict) else {}
    if isinstance(compare.get("challenger_summary"), dict):
        summary = dict(compare.get("challenger_summary") or {})
        evalm = metrics.get("eval") if isinstance(metrics.get("eval"), dict) else {}
        rolling = (
            evalm.get("rolling_20d_profitability_after_fee")
            if isinstance(evalm.get("rolling_20d_profitability_after_fee"), dict)
            else {}
        )
        if "rolling_20d_profitability_after_fee" not in summary and isinstance(rolling, dict) and rolling:
            summary["rolling_20d_profitability_after_fee"] = dict(rolling)
        if summary.get("rolling_20d_profitability_after_fee_mean") is None and isinstance(rolling.get("mean"), (int, float)):
            summary["rolling_20d_profitability_after_fee_mean"] = float(rolling.get("mean"))
        if summary.get("rolling_20d_profitability_after_fee_p50") is None and isinstance(rolling.get("p50"), (int, float)):
            summary["rolling_20d_profitability_after_fee_p50"] = float(rolling.get("p50"))
        if not str(summary.get("rolling_20d_profitability_after_fee_source") or "").strip() and isinstance(rolling, dict):
            summary["rolling_20d_profitability_after_fee_source"] = str(rolling.get("source") or "")
        holding = evalm.get("position_holding_days") if isinstance(evalm.get("position_holding_days"), dict) else {}
        if "position_holding_days" not in summary and isinstance(holding, dict) and holding:
            summary["position_holding_days"] = dict(holding)
        return summary
    evalm = metrics.get("eval") if isinstance(metrics.get("eval"), dict) else {}
    profitability_after_fee = (
        evalm.get("profitability_after_fee_estimate")
        if isinstance(evalm.get("profitability_after_fee_estimate"), dict)
        else {}
    )
    rolling = (
        evalm.get("rolling_20d_profitability_after_fee")
        if isinstance(evalm.get("rolling_20d_profitability_after_fee"), dict)
        else {}
    )
    holding = evalm.get("position_holding_days") if isinstance(evalm.get("position_holding_days"), dict) else {}
    return {
        "profitability_mean": evalm.get("profitability_mean"),
        "profitability_after_fee": profitability_after_fee.get("realistic_with_min_commission"),
        "recent_profitability_mean": None,
        "recent_profitability_after_fee": None,
        "rolling_20d_profitability_after_fee": dict(rolling) if isinstance(rolling, dict) else {},
        "rolling_20d_profitability_after_fee_mean": rolling.get("mean") if isinstance(rolling.get("mean"), (int, float)) else None,
        "rolling_20d_profitability_after_fee_p50": rolling.get("p50") if isinstance(rolling.get("p50"), (int, float)) else None,
        "rolling_20d_profitability_after_fee_source": str(rolling.get("source") or "") if isinstance(rolling, dict) else "",
        "position_holding_days": dict(holding) if isinstance(holding, dict) else {},
        # 当前读板统一展示滚动20日真钱能力；旧的近似窗口字段不再进入默认 UI 聚合层。
        "approx_window_profitability_after_fee_20d": None,
        "approx_window_profitability_after_fee_20d_source": "",
        "approx_window_profitability_after_fee_20d_window_min_days": 18,
        "approx_window_profitability_after_fee_20d_window_max_days": 22,
    }


def _extract_20d_training_result(results: dict[str, Any], trader_type: str) -> tuple[int | None, Any]:
    key = f"{trader_type}__20"
    node = results.get(key) if isinstance(results.get(key), dict) else None
    if not isinstance(node, dict):
        return None, None
    candidate = node.get("candidate") if isinstance(node.get("candidate"), dict) else {}
    metrics = candidate.get("metrics") if isinstance(candidate.get("metrics"), dict) else {}
    if bool(metrics.get("success")) and metrics.get("total_return") is not None:
        return 20, metrics.get("total_return")
    return 20, None


def _build_training_window_rows(
    entries: dict[str, dict[str, Any]],
    offline_eval_payload: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    results = (
        offline_eval_payload.get("results")
        if isinstance(offline_eval_payload, dict) and isinstance(offline_eval_payload.get("results"), dict)
        else {}
    )
    rows: list[dict[str, Any]] = []
    for trader_type in ("stable", "trend", "opportunistic", "explorer"):
        entry = entries.get(trader_type) if isinstance(entries, dict) else None
        metadata = entry.get("metadata") if isinstance(entry, dict) and isinstance(entry.get("metadata"), dict) else {}
        compare_summary = _extract_compare_summary_from_training_entry(entry)
        short_window_days, short_return = _extract_20d_training_result(results, trader_type)
        has_training_entry = isinstance(entry, dict) and bool(entry)
        has_long_result = compare_summary.get("profitability_mean") is not None or compare_summary.get("profitability_after_fee") is not None
        has_recent_result = (
            compare_summary.get("recent_profitability_mean") is not None
            or compare_summary.get("recent_profitability_after_fee") is not None
        )
        has_20d_result = short_return is not None
        if not has_training_entry:
            data_status = "缺训练记录"
        elif has_long_result or has_recent_result or has_20d_result:
            data_status = "已评估"
        else:
            data_status = "训练有记录但窗口结果缺失"
        rows.append(
            {
                "Trader": trader_type,
                "数据状态": data_status,
                "run_id": str((entry or {}).get("run_id") or "-"),
                "观察版本": str(metadata.get("observation_schema_version") or "-"),
                "滚动20日真钱能力（中位）": _format_pct(compare_summary.get("rolling_20d_profitability_after_fee_p50")),
                "滚动20日真钱能力（均值）": _format_pct(compare_summary.get("rolling_20d_profitability_after_fee_mean")),
                "滚动20日样本数": (
                    int((compare_summary.get("rolling_20d_profitability_after_fee") or {}).get("sample_count") or 0)
                    if isinstance(compare_summary.get("rolling_20d_profitability_after_fee"), dict)
                    else "-"
                ),
                "实际持仓中位数": _format_days(
                    (compare_summary.get("position_holding_days") or {}).get("p50")
                    if isinstance(compare_summary.get("position_holding_days"), dict)
                    else None
                ),
                "实际持仓均值": _format_days(
                    (compare_summary.get("position_holding_days") or {}).get("mean")
                    if isinstance(compare_summary.get("position_holding_days"), dict)
                    else None
                ),
                "最近20交易日正式离线收益": _format_pct(short_return),
                "离线评估窗口": int(short_window_days) if short_window_days is not None else "-",
            }
        )
    return rows


def _pick_offline_eval_item(results: dict[str, Any], trader_type: str) -> tuple[int | None, dict[str, Any] | None]:
    for horizon in (60, 20, 5):
        key = f"{trader_type}__{horizon}"
        node = results.get(key) if isinstance(results.get(key), dict) else None
        if node:
            return horizon, node
    return None, None


def _build_offline_eval_rows(offline_eval_payload: dict[str, Any] | None) -> list[dict[str, Any]]:
    results = (
        offline_eval_payload.get("results")
        if isinstance(offline_eval_payload, dict) and isinstance(offline_eval_payload.get("results"), dict)
        else {}
    )
    rows: list[dict[str, Any]] = []
    for trader_type in ("stable", "trend", "opportunistic", "explorer"):
        horizon, node = _pick_offline_eval_item(results, trader_type)
        candidate = node.get("candidate") if isinstance(node, dict) and isinstance(node.get("candidate"), dict) else {}
        baseline = node.get("baselines") if isinstance(node, dict) and isinstance(node.get("baselines"), dict) else {}
        cand_metrics = candidate.get("metrics") if isinstance(candidate.get("metrics"), dict) else {}
        eq_metrics = ((baseline.get("equal_weight") or {}).get("metrics") if isinstance(baseline, dict) else {}) or {}
        cand_ret = float(cand_metrics.get("total_return")) if cand_metrics.get("success") and cand_metrics.get("total_return") is not None else None
        eq_ret = float(eq_metrics.get("total_return")) if eq_metrics.get("success") and eq_metrics.get("total_return") is not None else None
        delta = (cand_ret - eq_ret) if cand_ret is not None and eq_ret is not None else None
        rows.append(
            {
                "Trader": trader_type,
                "窗口": horizon if horizon is not None else "-",
                "计划收益": _format_pct(cand_ret),
                "等权收益": _format_pct(eq_ret),
                "超额收益": _format_pct(delta),
                "夏普": _format_float(cand_metrics.get("sharpe_ratio"), digits=3),
                "最大回撤": _format_pct(cand_metrics.get("max_drawdown")),
                "交易次数": (
                    int(cand_metrics.get("trade_count") or 0)
                    if cand_metrics.get("success")
                    else "未评估"
                ),
            }
        )
    return rows


def _build_rl_root_cause_rows(rl_attribution_payload: dict[str, Any] | None) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for item in list((rl_attribution_payload or {}).get("root_cause_priority") or []):
        if not isinstance(item, dict):
            continue
        rows.append(
            {
                "根因代码": str(item.get("code") or ""),
                "权重": _format_pct(item.get("weight")),
                "摘要": str(item.get("summary") or ""),
            }
        )
    return rows


def _build_rl_trader_hint_rows(rl_attribution_payload: dict[str, Any] | None) -> list[dict[str, Any]]:
    by_trader = (
        rl_attribution_payload.get("by_trader")
        if isinstance(rl_attribution_payload, dict) and isinstance(rl_attribution_payload.get("by_trader"), dict)
        else {}
    )
    rows: list[dict[str, Any]] = []
    for trader_type in ("stable", "trend", "opportunistic", "explorer"):
        node = by_trader.get(trader_type) if isinstance(by_trader, dict) and isinstance(by_trader.get(trader_type), dict) else {}
        rows.append(
            {
                "Trader": trader_type,
                "当前根因": str(node.get("root_cause_code") or "-"),
                "下一步": str(node.get("recommended_next_focus") or "-"),
                "结论边界": str(node.get("claim_boundary") or "-"),
            }
        )
    return rows


def _build_active_training_rows(active_tasks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for node in active_tasks:
        if not isinstance(node, dict):
            continue
        rows.append(
            {
                "任务": str(node.get("job_key") or "-"),
                "状态": str(node.get("status") or "-"),
                "对象": ",".join(str(item) for item in list(node.get("targets") or []) if str(item).strip()) or "-",
                "活跃 Trader": ",".join(str(item) for item in list(node.get("active_traders") or []) if str(item).strip()) or "-",
                "进度": f"{float(node.get('progress_pct')):.1f}%" if node.get("progress_pct") is not None else "-",
                "ETA": _format_eta_compact(node.get("eta_seconds")),
                "开始时间": _normalize_iso_text(node.get("started_at_utc")),
            }
        )
    return rows


def _extract_training_post_eval_summary(payload: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(payload, dict):
        return {
            "status": "missing",
            "scene_label": "训练后复盘",
            "primary_cause": "",
            "recommendations": [],
            "generated_at": "-",
            "as_of_date": "-",
            "window_end": "-",
            "path": "runtime_data/review/cloud_review_scene_last/training_post_eval.json",
            "training_source_boundary": "",
            "training_report_path": "",
            "training_trader_types": [],
            "completed_traders": [],
            "latest_research_training_hint": {},
        }
    primary = payload.get("primary_cause") if isinstance(payload.get("primary_cause"), dict) else {}
    scene_context = payload.get("scene_context") if isinstance(payload.get("scene_context"), dict) else {}
    target = (
        scene_context.get("training_review_target")
        if isinstance(scene_context.get("training_review_target"), dict)
        else {}
    )
    research_hint = (
        scene_context.get("latest_research_training_hint")
        if isinstance(scene_context.get("latest_research_training_hint"), dict)
        else {}
    )
    return {
        "status": str(payload.get("status") or "ok"),
        "scene_label": str(payload.get("scene_label") or "训练后复盘"),
        "primary_cause": str(primary.get("summary") or primary.get("code") or ""),
        "recommendations": [str(item) for item in list(payload.get("recommendations") or []) if str(item).strip()][:3],
        "generated_at": _normalize_iso_text(payload.get("generated_at")),
        "as_of_date": _normalize_iso_text(payload.get("as_of_date")),
        "window_end": _normalize_iso_text(payload.get("window_end")),
        "path": str(payload.get("_snapshot_path") or "runtime_data/review/cloud_review_scene_last/training_post_eval.json"),
        "training_source_boundary": str(target.get("source_boundary") or ""),
        "training_source_summary": str(target.get("summary_line") or ""),
        "training_report_path": str(target.get("source_path") or scene_context.get("training_report_path") or ""),
        "training_tool": str(scene_context.get("training_tool") or ""),
        "training_trader_types": [
            str(item) for item in list(scene_context.get("trader_types") or []) if str(item).strip()
        ],
        "completed_traders": [
            str(item) for item in list(scene_context.get("completed_traders") or []) if str(item).strip()
        ],
        "latest_research_training_hint": dict(research_hint),
    }


def _build_workspace_status(
    *,
    runtime_root_path: Path,
    incumbent_registry: dict[str, Any] | None,
    latest_training_entries: dict[str, dict[str, Any]],
    offline_eval_payload: dict[str, Any] | None,
) -> str:
    registry_path = runtime_root_path / "trader_rl_incumbent_registry.json"
    history_path = runtime_root_path / "training_history.json"
    offline_eval_path = runtime_root_path / "trading_plan_offline_eval_last.json"
    has_registry = _path_exists(registry_path) and isinstance(incumbent_registry, dict) and bool(incumbent_registry)
    has_history = _path_exists(history_path) and bool(latest_training_entries)
    has_offline_eval = _path_exists(offline_eval_path) and isinstance(offline_eval_payload, dict) and bool(offline_eval_payload)
    if has_registry and has_history and has_offline_eval:
        return "ready"
    if has_registry or has_history or has_offline_eval:
        return "partial"
    return "missing"


def build_rl_training_workspace_view_model(runtime_root: str | Path = "runtime_data") -> dict[str, Any]:
    runtime_root_path = Path(runtime_root)
    review_root = runtime_root_path / "review"
    incumbent_registry = _read_json_dict(runtime_root_path / "trader_rl_incumbent_registry.json")
    latest_training_entries = _load_latest_trader_rl_training_entries(runtime_root_path)
    latest_batch = _load_latest_rl_training_batch(runtime_root_path) or {}
    active_training_tasks = list_active_training_tasks()
    offline_eval_payload = _read_json_dict(runtime_root_path / "trading_plan_offline_eval_last.json")
    promotion_payload = _read_json_dict(runtime_root_path / "promotion_evidence_last.json")
    rl_attribution_payload = _read_json_dict(runtime_root_path / "rl_attribution_last.json")
    training_post_eval_payload = _read_json_dict(review_root / "cloud_review_scene_last" / "training_post_eval.json")
    if isinstance(training_post_eval_payload, dict):
        training_post_eval_payload["_snapshot_path"] = str((review_root / "cloud_review_scene_last" / "training_post_eval.json").as_posix())

    batch_results = (
        latest_batch.get("results_by_trader_type")
        if isinstance(latest_batch.get("results_by_trader_type"), dict)
        else {}
    )
    completed_traders = sorted(
        str(trader)
        for trader, node in batch_results.items()
        if isinstance(node, dict) and str(node.get("status") or "").strip().lower() == "done"
    )
    quality_gate_passed_traders = sorted(
        str(trader)
        for trader, node in batch_results.items()
        for result in [node.get("result") if isinstance(node.get("result"), dict) else {}]
        for promotion in [result.get("promotion_decision") if isinstance(result.get("promotion_decision"), dict) else {}]
        if isinstance(node, dict)
        and isinstance(result, dict)
        and isinstance(promotion.get("challenger_compare_summary"), dict)
        and promotion.get("challenger_compare_summary", {}).get("quality_gate_passed") is True
    )
    promoted_traders = sorted(
        str(trader)
        for trader, node in batch_results.items()
        for result in [node.get("result") if isinstance(node.get("result"), dict) else {}]
        for promotion in [result.get("promotion_decision") if isinstance(result.get("promotion_decision"), dict) else {}]
        if isinstance(node, dict) and isinstance(result, dict) and promotion.get("promoted") is True
    )
    promotion_recommendation = (
        promotion_payload.get("recommendation")
        if isinstance(promotion_payload, dict) and isinstance(promotion_payload.get("recommendation"), dict)
        else {}
    )
    batch_report_path = runtime_root_path / "tmp" / "rl_training_batch_last.json"

    manual_training_summary = {
        "status": str(latest_batch.get("status") or "missing"),
        "report_path": str(latest_batch.get("_report_path") or "runtime_data/tmp/rl_training_batch_last.json"),
        "report_exists": bool(
            _path_exists(Path(str(latest_batch.get("_report_path") or "")))
            or _path_exists(batch_report_path)
        ),
        "started_at": _normalize_iso_text(latest_batch.get("started_at_utc")),
        "finished_at": _normalize_iso_text(latest_batch.get("finished_at_utc")),
        "progress_pct": "-",
        "eta": "-",
        "completed_traders": completed_traders,
        "quality_gate_passed_traders": quality_gate_passed_traders,
        "promoted_traders": promoted_traders,
        "turnover_cost_ratio_mean": "-",
    }

    return {
        "status": _build_workspace_status(
            runtime_root_path=runtime_root_path,
            incumbent_registry=incumbent_registry,
            latest_training_entries=latest_training_entries,
            offline_eval_payload=offline_eval_payload,
        ),
        "runtime_root": str(runtime_root_path.as_posix()),
        "incumbent_registry_path": str((runtime_root_path / "trader_rl_incumbent_registry.json").as_posix()),
        "incumbent_registry_updated_at": _normalize_iso_text((incumbent_registry or {}).get("updated_at_utc")),
        "incumbent_rows": _build_incumbent_rows(incumbent_registry),
        "latest_training_rows": _build_latest_training_rows(latest_training_entries),
        "training_window_rows": _build_training_window_rows(latest_training_entries, offline_eval_payload),
        "active_training_rows": _build_active_training_rows([item for item in active_training_tasks if isinstance(item, dict)]),
        "manual_training": dict(manual_training_summary),
        "offline_eval_rows": _build_offline_eval_rows(offline_eval_payload),
        "offline_eval_path": str((runtime_root_path / "trading_plan_offline_eval_last.json").as_posix()),
        "promotion_summary": {
            "path": str((runtime_root_path / "promotion_evidence_last.json").as_posix()),
            "status": str(promotion_recommendation.get("status") or "missing"),
            "decision": str(promotion_recommendation.get("decision") or "-"),
            "reason": str(promotion_recommendation.get("reason") or "-"),
            "blockers": [str(item) for item in list(promotion_recommendation.get("blockers") or []) if str(item).strip()],
        },
        "rl_attribution": {
            "path": str((runtime_root_path / "rl_attribution_last.json").as_posix()),
            "status": str((rl_attribution_payload or {}).get("status") or "missing"),
            "headline": str(((rl_attribution_payload or {}).get("global_summary") or {}).get("headline") or ""),
            "claim_boundary": str(
                ((rl_attribution_payload or {}).get("global_summary") or {}).get("claim_boundary") or ""
            ),
            "next_focus": str(((rl_attribution_payload or {}).get("global_summary") or {}).get("next_focus") or ""),
            "root_cause_rows": _build_rl_root_cause_rows(rl_attribution_payload),
            "trader_hint_rows": _build_rl_trader_hint_rows(rl_attribution_payload),
        },
        "training_post_eval_cloud_review": _extract_training_post_eval_summary(training_post_eval_payload),
    }


__all__ = [
    "build_rl_training_workspace_view_model",
    "_build_incumbent_rows",
    "_build_latest_training_rows",
    "_build_offline_eval_rows",
    "_build_rl_root_cause_rows",
    "_build_rl_trader_hint_rows",
]
