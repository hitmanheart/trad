#!/usr/bin/env python3
"""
文件路径：tools/run_stock_selector_quality_repair.py
文件名：run_stock_selector_quality_repair.py
文件职责：
- 复用现有 `promotion_evidence / stock_selection_quality / factor_governance / lgbm_training_runtime / registry adopt`；
- 生成统一的选股修复编排报告，回答“现在是否该人工介入修 selector，以及下一步该补诊断 / 重训 / adopt 哪一步”；
- 可选串起 `发现弱 -> 定位弱组 -> 重训 selector -> adopt 新版本` 的最小闭环。
"""

from __future__ import annotations

import argparse
import json
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any


SCHEMA_VERSION = "stock_selector_quality_repair_v1"
DEFAULT_TRADERS: tuple[str, ...] = ("stable", "trend", "opportunistic", "explorer")


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _safe_read_json(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        obj = json.loads(path.read_text(encoding="utf-8"))
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def _safe_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _split_csv(text: str, *, default: tuple[str, ...] = DEFAULT_TRADERS) -> list[str]:
    items = [str(item).strip().lower() for item in str(text or "").split(",") if str(item).strip()]
    return items or list(default)


def _resolve_paths(runtime_dir: Path) -> dict[str, Path]:
    return {
        "quality": runtime_dir / "stock_selection_quality_last.json",
        "weekly_rollup": runtime_dir / "stock_selection_quality_weekly_rollup_last.json",
        "factor_governance": runtime_dir / "stock_selection_factor_governance_last.json",
        "promotion_evidence": runtime_dir / "promotion_evidence_last.json",
        "repair_last": runtime_dir / "stock_selector_quality_repair_last.json",
        "repair_history": runtime_dir / "stock_selector_quality_repair_history",
    }


def _resolve_latest_manifest_path(runtime_dir: Path) -> Path | None:
    manifest_dir = runtime_dir / "stock_selection_lgbm_ranker"
    if not manifest_dir.exists():
        return None
    candidates = sorted(manifest_dir.glob("*_lgbm_ranker_manifest__*.json"), key=lambda item: item.stat().st_mtime, reverse=True)
    return candidates[0] if candidates else None


def _pick_horizon_payload(trader_payload: dict[str, Any]) -> tuple[str, dict[str, Any], dict[str, Any], dict[str, Any]]:
    rank_map = trader_payload.get("rank_ic_by_horizon") if isinstance(trader_payload.get("rank_ic_by_horizon"), dict) else {}
    topk_map = trader_payload.get("topk_quality_by_horizon") if isinstance(trader_payload.get("topk_quality_by_horizon"), dict) else {}
    decile_map = trader_payload.get("decile_spread_by_horizon") if isinstance(trader_payload.get("decile_spread_by_horizon"), dict) else {}
    for horizon in ("20d", "10d", "5d", "60d"):
        rank_payload = rank_map.get(horizon) if isinstance(rank_map.get(horizon), dict) else {}
        if int(rank_payload.get("sample_days") or 0) > 0:
            return (
                str(horizon),
                rank_payload,
                topk_map.get(horizon) if isinstance(topk_map.get(horizon), dict) else {},
                decile_map.get(horizon) if isinstance(decile_map.get(horizon), dict) else {},
            )
    return "", {}, {}, {}


def _collect_weak_traders(quality_payload: dict[str, Any] | None) -> list[dict[str, Any]]:
    payload = quality_payload if isinstance(quality_payload, dict) else {}
    by_trader = payload.get("by_trader") if isinstance(payload.get("by_trader"), dict) else {}
    out: list[dict[str, Any]] = []
    for trader_type, trader_payload in by_trader.items():
        if not isinstance(trader_payload, dict):
            continue
        horizon, rank_payload, topk_payload, decile_payload = _pick_horizon_payload(trader_payload)
        if not horizon:
            continue
        rank_ic_mean = float(rank_payload.get("rank_ic_mean") or 0.0)
        ic_ir = float(rank_payload.get("ic_ir") or 0.0)
        topk_avg_return = float(topk_payload.get("avg_return") or 0.0)
        decile_spread = float(decile_payload.get("spread") or 0.0)
        negative_signals: list[str] = []
        if rank_ic_mean < 0.0:
            negative_signals.append("rank_ic_mean<0")
        if ic_ir < 0.0:
            negative_signals.append("ic_ir<0")
        if topk_avg_return < 0.0:
            negative_signals.append("topk_avg_return<0")
        if decile_spread < 0.0:
            negative_signals.append("decile_spread<0")
        status = "weak" if len(negative_signals) >= 2 else ("watch" if negative_signals else "ok")
        out.append(
            {
                "trader_type": str(trader_type),
                "horizon": horizon,
                "status": status,
                "sample_days": int(rank_payload.get("sample_days") or 0),
                "rank_ic_mean": rank_ic_mean,
                "ic_ir": ic_ir,
                "topk_avg_return": topk_avg_return,
                "decile_spread": decile_spread,
                "negative_signals": negative_signals,
            }
        )
    order = {"weak": 0, "watch": 1, "ok": 2}
    out.sort(key=lambda item: (order.get(str(item.get("status") or "ok"), 9), str(item.get("trader_type") or "")))
    return out


def _collect_group_candidates(factor_governance_payload: dict[str, Any] | None) -> dict[str, list[dict[str, Any]]]:
    payload = factor_governance_payload if isinstance(factor_governance_payload, dict) else {}
    groups = [dict(item) for item in (payload.get("group_rollups") or []) if isinstance(item, dict)]

    def _pick(code: str, *, reverse: bool) -> list[dict[str, Any]]:
        matched = [item for item in groups if str(item.get("readonly_governance_code") or "") == code]
        matched.sort(key=lambda item: float(item.get("avg_rank_ic_mean") or 0.0), reverse=reverse)
        return [
            {
                "group_name": str(item.get("group_name") or ""),
                "readonly_governance_code": str(item.get("readonly_governance_code") or ""),
                "avg_rank_ic_mean": float(item.get("avg_rank_ic_mean") or 0.0),
                "avg_ic_ir": float(item.get("avg_ic_ir") or 0.0),
                "latest_as_of_date": str(item.get("latest_as_of_date") or ""),
                "detail_row_count": int(item.get("detail_row_count") or 0),
            }
            for item in matched[:5]
        ]

    return {
        "risk_groups": _pick("degrade_watch", reverse=False),
        "data_attention_groups": _pick("data_readiness_attention", reverse=True),
        "keep_observe_groups": _pick("keep_observe", reverse=True),
    }


def _find_reusable_training_snapshot(
    *,
    runtime_dir: Path,
    manifest_path: Path | None,
) -> tuple[Path | None, dict[str, Any] | None]:
    history_dir = runtime_dir / "stock_selection_quality_history"
    if not history_dir.exists():
        return None, None
    manifest = manifest_path if isinstance(manifest_path, Path) else _resolve_latest_manifest_path(runtime_dir)
    manifest_name = str(manifest.name) if isinstance(manifest, Path) else ""
    manifest_as_of_date = str(manifest.name[:10]) if isinstance(manifest, Path) else ""
    candidates = sorted(history_dir.glob("*.json"), key=lambda item: item.stat().st_mtime, reverse=True)
    ranked: list[tuple[tuple[int, int, int, float], Path, dict[str, Any]]] = []
    for path in candidates:
        payload = _safe_read_json(path)
        if not isinstance(payload, dict):
            continue
        source = str(payload.get("source") or "")
        if source not in {"training_manifest_full_features", "ssot_cross_section_ranker_groups"}:
            continue
        by_trader = payload.get("by_trader") if isinstance(payload.get("by_trader"), dict) else {}
        has_feature_groups = any(
            isinstance(trader_payload, dict)
            and any(
                isinstance(group_payload, dict) and bool(group_payload)
                for group_payload in list((trader_payload.get("feature_group_ic_by_horizon") or {}).values())
            )
            for trader_payload in by_trader.values()
        )
        if not has_feature_groups:
            continue
        meta = payload.get("metadata") if isinstance(payload.get("metadata"), dict) else {}
        source_manifest_name = str(meta.get("source_manifest_name") or "")
        group_names: set[str] = set()
        non_ungrouped_names: set[str] = set()
        for trader_payload in by_trader.values():
            if not isinstance(trader_payload, dict):
                continue
            feature_group_map = (
                trader_payload.get("feature_group_ic_by_horizon")
                if isinstance(trader_payload.get("feature_group_ic_by_horizon"), dict)
                else {}
            )
            for group_payload in feature_group_map.values():
                if not isinstance(group_payload, dict):
                    continue
                for group_name in group_payload.keys():
                    text = str(group_name or "").strip()
                    if not text:
                        continue
                    group_names.add(text)
                    if text != "ungrouped":
                        non_ungrouped_names.add(text)
        manifest_match = int(bool(manifest_name and source_manifest_name == manifest_name))
        as_of_match = int(bool(manifest_as_of_date and str(payload.get("as_of_date") or "") == manifest_as_of_date))
        ranked.append(
            (
                (
                    manifest_match,
                    int(len(non_ungrouped_names)),
                    int(len(group_names)),
                    float(path.stat().st_mtime),
                ),
                path,
                payload,
            )
        )
        if not manifest_match and not as_of_match:
            continue
    if not ranked:
        return None, None
    ranked.sort(key=lambda item: item[0], reverse=True)
    best = ranked[0]
    return best[1], best[2]


def _collect_group_candidates_from_training_snapshot(
    training_snapshot_payload: dict[str, Any] | None,
    *,
    trader_types: list[str],
) -> dict[str, list[dict[str, Any]]]:
    payload = training_snapshot_payload if isinstance(training_snapshot_payload, dict) else {}
    by_trader = payload.get("by_trader") if isinstance(payload.get("by_trader"), dict) else {}
    trader_filter = {str(item).strip().lower() for item in list(trader_types or []) if str(item).strip()}
    bucket: dict[str, dict[str, Any]] = {}
    for trader_type, trader_payload in by_trader.items():
        trader_key = str(trader_type or "").strip().lower()
        if trader_filter and trader_key not in trader_filter:
            continue
        if not isinstance(trader_payload, dict):
            continue
        feature_group_map = (
            trader_payload.get("feature_group_ic_by_horizon")
            if isinstance(trader_payload.get("feature_group_ic_by_horizon"), dict)
            else {}
        )
        for horizon_key, group_payload in feature_group_map.items():
            if not isinstance(group_payload, dict):
                continue
            for group_name, summary in group_payload.items():
                if not isinstance(summary, dict):
                    continue
                ent = bucket.setdefault(
                    str(group_name),
                    {
                        "group_name": str(group_name),
                        "readonly_governance_code": "training_snapshot_watch",
                        "avg_rank_ic_mean_values": [],
                        "avg_ic_ir_values": [],
                        "observed_pairs": [],
                    },
                )
                ent["avg_rank_ic_mean_values"].append(float(summary.get("rank_ic_mean") or 0.0))
                ent["avg_ic_ir_values"].append(float(summary.get("ic_ir") or 0.0))
                ent["observed_pairs"].append(f"{trader_key}:{str(horizon_key)}")

    risk_groups: list[dict[str, Any]] = []
    keep_groups: list[dict[str, Any]] = []
    for item in bucket.values():
        rank_values = list(item.get("avg_rank_ic_mean_values") or [])
        icir_values = list(item.get("avg_ic_ir_values") or [])
        avg_rank_ic_mean = float(sum(rank_values) / len(rank_values)) if rank_values else 0.0
        avg_ic_ir = float(sum(icir_values) / len(icir_values)) if icir_values else 0.0
        row = {
            "group_name": str(item.get("group_name") or ""),
            "readonly_governance_code": "training_snapshot_risk" if avg_rank_ic_mean < 0.0 and avg_ic_ir < 0.0 else "training_snapshot_keep",
            "avg_rank_ic_mean": avg_rank_ic_mean,
            "avg_ic_ir": avg_ic_ir,
            "detail_row_count": int(len(rank_values)),
            "observed_pairs": list(item.get("observed_pairs") or []),
        }
        if avg_rank_ic_mean < -0.02 and avg_ic_ir < 0.0:
            risk_groups.append(row)
        elif avg_rank_ic_mean > 0.02 and avg_ic_ir > 0.0:
            keep_groups.append(row)

    risk_groups.sort(key=lambda item: (float(item.get("avg_rank_ic_mean") or 0.0), float(item.get("avg_ic_ir") or 0.0)))
    keep_groups.sort(key=lambda item: (float(item.get("avg_rank_ic_mean") or 0.0), float(item.get("avg_ic_ir") or 0.0)), reverse=True)
    return {
        "risk_groups": risk_groups[:5],
        "data_attention_groups": [],
        "keep_observe_groups": keep_groups[:5],
    }


def _build_intervention_summary(
    *,
    profitability_gate: dict[str, Any] | None,
    weak_traders: list[dict[str, Any]],
    group_candidates: dict[str, list[dict[str, Any]]],
    refresh_result: dict[str, Any] | None,
    retrain_result: dict[str, Any] | None,
    adopt_result: dict[str, Any] | None,
) -> dict[str, Any]:
    gate = profitability_gate if isinstance(profitability_gate, dict) else {}
    gate_status = str(gate.get("status") or "missing")
    weak_trader_rows = [item for item in weak_traders if str(item.get("status") or "") == "weak"]
    watch_trader_rows = [item for item in weak_traders if str(item.get("status") or "") == "watch"]
    risk_groups = list((group_candidates or {}).get("risk_groups") or [])
    data_groups = list((group_candidates or {}).get("data_attention_groups") or [])
    severity = "success"
    status = "healthy"
    title = "当前没有看到必须立刻人工介入的 selector 风险。"
    reasons: list[str] = []
    next_actions: list[str] = []

    if isinstance(adopt_result, dict) and bool(adopt_result.get("success")):
        severity = "success"
        status = "adopted"
        title = "新 selector 已 adopt，下一步重点看真钱证据是否跟着改善。"
        next_actions.extend(
            [
                "继续观察 `promotion_evidence_last.json::profitability_gate` 是否回升。",
                "继续观察 `stock_selection_quality_last.json` 的 20d / 60d 排序质量是否同步改善。",
            ]
        )
    elif isinstance(retrain_result, dict) and bool(retrain_result.get("success")):
        severity = "warning"
        status = "retrained_pending_adopt"
        title = "新 selector 已重训完成，但还需要看结果并决定是否 adopt。"
        reasons.append("已经拿到新 manifest，下一步应先看新旧质量证据，再决定是否采用。")
        next_actions.extend(
            [
                "检查新 manifest 的 `stock_selection_quality_snapshot_path` 与按 trader 质量摘要。",
                "若新证据改善，再执行 adopt；不要因为训练成功就直接默认切换。",
            ]
        )
    elif gate_status == "fail":
        severity = "error"
        status = "review_required"
        title = "现在建议人工介入修 selector，不建议继续把 RL 训练当主修法。"
        reasons.append("正式赚钱门禁显示候选组合相对等权偏弱，说明上游题库本身已经拖累真钱结果。")
    elif weak_trader_rows or risk_groups or data_groups:
        severity = "warning"
        status = "watch"
        title = "当前选股质量已经出现偏弱迹象，建议尽快补做 selector 诊断。"

    if weak_trader_rows:
        trader_names = "、".join(str(item.get("trader_type") or "") for item in weak_trader_rows[:4])
        reasons.append(f"这些 trader 最近排序和 TopK 收益同时偏弱：{trader_names}。")
    elif watch_trader_rows:
        trader_names = "、".join(str(item.get("trader_type") or "") for item in watch_trader_rows[:4])
        reasons.append(f"这些 trader 已进入观察态：{trader_names}。")

    if risk_groups:
        group_names = "、".join(str(item.get("group_name") or "") for item in risk_groups[:4])
        reasons.append(f"因子治理只读层把这些组标成 `degrade_watch`（人话：更像拖后腿候选）：{group_names}。")
    if data_groups:
        group_names = "、".join(str(item.get("group_name") or "") for item in data_groups[:4])
        reasons.append(f"这些组更像“数据还不够完整”，应先补样本后再判断：{group_names}。")
    if isinstance(refresh_result, dict) and bool(refresh_result.get("success")):
        mode = str(refresh_result.get("mode") or "")
        if mode == "reuse_existing_training_snapshot":
            reasons.append("已复用现成训练域全特征快照，可直接据此定位弱组，不必每次重跑大诊断。")
        else:
            reasons.append("已补跑训练域全特征诊断，可直接据此定位弱组，不必凭感觉改 selector。")

    if status in {"review_required", "watch"}:
        if not (isinstance(refresh_result, dict) and bool(refresh_result.get("success"))):
            next_actions.append("先补跑 `--refresh-training-manifest-snapshot`，把“弱在哪组”定位清楚。")
        next_actions.extend(
            [
                "优先排查 `degrade_watch` 组，再决定做降级、收口或退出默认启用候选。",
                "确认修法后，复用现有 `lgbm_training_runtime` 重训 selector。",
                "只有当新 selector 证据改善时，才 adopt 新版本并恢复 RL 正常节奏。",
            ]
        )
    if not next_actions:
        next_actions.append("保持自动监控，只有当门禁转弱或弱组持续放大时再人工介入。")

    return {
        "status": status,
        "severity": severity,
        "title": title,
        "summary": " ".join(reasons[:2]) if reasons else title,
        "reasons": reasons,
        "next_actions": next_actions,
        "manual_review_required": bool(status in {"review_required", "retrained_pending_adopt"}),
    }


def _refresh_training_manifest_snapshot(
    *,
    runtime_dir: Path,
    manifest_path: Path | None,
    trader_types: list[str],
    job_id: str,
) -> dict[str, Any]:
    from zservices.training.stock_selection_quality_service import (
        build_stock_selection_quality_snapshot_from_training_manifest,
        build_trader_quality_manifest_summary,
        persist_stock_selection_quality_snapshot,
    )

    reusable_path, reusable_payload = _find_reusable_training_snapshot(
        runtime_dir=runtime_dir,
        manifest_path=manifest_path,
    )
    if isinstance(reusable_path, Path) and isinstance(reusable_payload, dict):
        return {
            "success": True,
            "mode": "reuse_existing_training_snapshot",
            "source_manifest_path": str((manifest_path or _resolve_latest_manifest_path(runtime_dir) or Path("")).as_posix()),
            "stock_selection_quality_snapshot_path": str(reusable_path.as_posix()),
            "stock_selection_quality_history_path": str(reusable_path.as_posix()),
            "summary_by_trader": {
                str(trader_key): build_trader_quality_manifest_summary(
                    reusable_payload,
                    trader_type=str(trader_key),
                    source_path=str(reusable_path.as_posix()),
                )
                for trader_key in sorted((reusable_payload.get("by_trader") or {}).keys())
            },
            "training_group_candidates": _collect_group_candidates_from_training_snapshot(
                reusable_payload,
                trader_types=list(trader_types),
            ),
        }

    snapshot = build_stock_selection_quality_snapshot_from_training_manifest(
        runtime_dir=runtime_dir,
        manifest_path=manifest_path,
        trader_types=list(trader_types),
        quality_run_id=f"selector_quality_repair__{job_id}",
    )
    artifact_paths = persist_stock_selection_quality_snapshot(runtime_dir=runtime_dir, snapshot=snapshot, update_last=False)
    payload = snapshot.to_dict()
    summary_by_trader = {
        str(trader_key): build_trader_quality_manifest_summary(
            payload,
            trader_type=str(trader_key),
            source_path=str(artifact_paths.get("history_path") or ""),
        )
        for trader_key in sorted((payload.get("by_trader") or {}).keys())
    }
    return {
        "success": True,
        "mode": "recomputed_history_only_training_snapshot",
        "source_manifest_path": str(manifest_path.as_posix()) if isinstance(manifest_path, Path) else "",
        "stock_selection_quality_snapshot_path": str(artifact_paths.get("history_path") or ""),
        "stock_selection_quality_history_path": str(artifact_paths.get("history_path") or ""),
        "summary_by_trader": summary_by_trader,
        "training_group_candidates": _collect_group_candidates_from_training_snapshot(
            payload,
            trader_types=list(trader_types),
        ),
    }


def _reuse_existing_training_snapshot_only(
    *,
    runtime_dir: Path,
    manifest_path: Path | None,
    trader_types: list[str],
) -> dict[str, Any] | None:
    from zservices.training.stock_selection_quality_service import build_trader_quality_manifest_summary

    reusable_path, reusable_payload = _find_reusable_training_snapshot(
        runtime_dir=runtime_dir,
        manifest_path=manifest_path,
    )
    if not (isinstance(reusable_path, Path) and isinstance(reusable_payload, dict)):
        return None
    return {
        "success": True,
        "mode": "reuse_existing_training_snapshot",
        "source_manifest_path": str((manifest_path or _resolve_latest_manifest_path(runtime_dir) or Path("")).as_posix()),
        "stock_selection_quality_snapshot_path": str(reusable_path.as_posix()),
        "stock_selection_quality_history_path": str(reusable_path.as_posix()),
        "summary_by_trader": {
            str(trader_key): build_trader_quality_manifest_summary(
                reusable_payload,
                trader_type=str(trader_key),
                source_path=str(reusable_path.as_posix()),
            )
            for trader_key in sorted((reusable_payload.get("by_trader") or {}).keys())
        },
        "training_group_candidates": _collect_group_candidates_from_training_snapshot(
            reusable_payload,
            trader_types=list(trader_types),
        ),
    }


def _run_lgbm_retrain(
    *,
    runtime_dir: Path,
    model_dir: Path,
    as_of_date: str,
    trader_types: list[str],
    excluded_feature_groups: list[str] | None = None,
    excluded_features: list[str] | None = None,
    new_feature_coverage_gate_mode: str = "repair_soft_drop",
) -> dict[str, Any]:
    from zservices.training.lgbm_training_runtime import _new_job_id, _train_lgbm_ranker_models_from_ssot_daily_snapshots

    job_id = f"selector_quality_repair__{_new_job_id()}"
    out = _train_lgbm_ranker_models_from_ssot_daily_snapshots(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date=str(as_of_date),
        job_id=job_id,
        trader_types=list(trader_types),
        excluded_feature_groups=list(excluded_feature_groups or []),
        excluded_features=list(excluded_features or []),
        new_feature_coverage_gate_mode=str(new_feature_coverage_gate_mode or "repair_soft_drop"),
    )
    return {
        "success": bool(out.get("success")),
        "error": str(out.get("error") or ""),
        "job_id": job_id,
        "manifest_path": str(out.get("manifest_path") or ""),
        "training_profile_id": str(out.get("training_profile_id") or ""),
        "training_parameter_snapshot": dict(out.get("training_parameter_snapshot") or {}),
        "stock_selection_quality_snapshot_path": str(out.get("stock_selection_quality_snapshot_path") or ""),
        "stock_selection_quality_summary_by_trader": dict(out.get("stock_selection_quality_summary_by_trader") or {}),
        "models": [
            {
                "trader_type": str(item.get("trader_type") or ""),
                "success": bool(item.get("success")),
                "model_path": str(item.get("model_path") or ""),
                "label_version": str(item.get("label_version") or ""),
            }
            for item in list(out.get("models") or [])
            if isinstance(item, dict)
        ],
    }


def _adopt_manifest(*, manifest_path: Path, env_tag: str, note: str) -> dict[str, Any]:
    from zservices.trading.stock_selector_config_registry import get_stock_selector_config_registry

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    registry = get_stock_selector_config_registry(bootstrap=True)
    current = registry.adopt_lgbm_ranker_manifest(
        env_tag=str(env_tag or "global"),
        manifest=manifest,
        manifest_path=manifest_path.as_posix(),
        note=(str(note or "").strip() or "selector_quality_repair"),
    )
    return {
        "success": True,
        "manifest_path": manifest_path.as_posix(),
        "version_id_after": str(current.get("version_id") or ""),
        "current": current,
    }


def run_stock_selector_quality_repair(
    *,
    runtime_dir: Path,
    model_dir: Path,
    as_of_date: str,
    trader_types: list[str],
    refresh_training_manifest_snapshot: bool,
    manifest_path: Path | None,
    run_retrain: bool,
    auto_adopt: bool,
    env_tag: str,
    note: str,
    write: bool,
    retrain_exclude_feature_groups: list[str] | None = None,
    retrain_exclude_features: list[str] | None = None,
    retrain_new_feature_coverage_gate_mode: str = "repair_soft_drop",
) -> dict[str, Any]:
    paths = _resolve_paths(runtime_dir)
    run_id = f"selector_quality_repair__{datetime.now(tz=timezone.utc).strftime('%Y%m%dT%H%M%SZ')}"
    refresh_result: dict[str, Any] | None = None
    retrain_result: dict[str, Any] | None = None
    adopt_result: dict[str, Any] | None = None

    if bool(refresh_training_manifest_snapshot):
        try:
            refresh_result = _refresh_training_manifest_snapshot(
                runtime_dir=runtime_dir,
                manifest_path=manifest_path,
                trader_types=list(trader_types),
                job_id=run_id,
            )
        except Exception as exc:
            refresh_result = {"success": False, "error": str(exc)}
    else:
        refresh_result = _reuse_existing_training_snapshot_only(
            runtime_dir=runtime_dir,
            manifest_path=manifest_path,
            trader_types=list(trader_types),
        )

    quality_payload = _safe_read_json(paths["quality"])
    weekly_rollup_payload = _safe_read_json(paths["weekly_rollup"])
    factor_governance_payload = _safe_read_json(paths["factor_governance"])
    promotion_evidence_payload = _safe_read_json(paths["promotion_evidence"])

    weak_traders = _collect_weak_traders(quality_payload)
    global_group_candidates = _collect_group_candidates(factor_governance_payload)
    training_group_candidates = (
        dict((refresh_result or {}).get("training_group_candidates") or {})
        if isinstance(refresh_result, dict)
        else {}
    )
    group_candidates = (
        training_group_candidates
        if list(training_group_candidates.get("risk_groups") or []) or list(training_group_candidates.get("keep_observe_groups") or [])
        else global_group_candidates
    )
    profitability_gate = (
        promotion_evidence_payload.get("profitability_gate")
        if isinstance(promotion_evidence_payload, dict) and isinstance(promotion_evidence_payload.get("profitability_gate"), dict)
        else {}
    )

    if bool(run_retrain):
        retrain_result = _run_lgbm_retrain(
            runtime_dir=runtime_dir,
            model_dir=model_dir,
            as_of_date=str(as_of_date),
            trader_types=list(trader_types),
            excluded_feature_groups=list(retrain_exclude_feature_groups or []),
            excluded_features=list(retrain_exclude_features or []),
            new_feature_coverage_gate_mode=str(retrain_new_feature_coverage_gate_mode or "repair_soft_drop"),
        )

    if bool(auto_adopt):
        manifest_for_adopt = Path(str((retrain_result or {}).get("manifest_path") or "")) if retrain_result else manifest_path
        if manifest_for_adopt is None or not str(manifest_for_adopt).strip():
            raise ValueError("auto_adopt_requires_run_retrain_or_manifest_path")
        adopt_result = _adopt_manifest(
            manifest_path=Path(str(manifest_for_adopt)),
            env_tag=str(env_tag or "global"),
            note=str(note or "selector_quality_repair"),
        )

    intervention_summary = _build_intervention_summary(
        profitability_gate=profitability_gate,
        weak_traders=weak_traders,
        group_candidates=group_candidates,
        refresh_result=refresh_result,
        retrain_result=retrain_result,
        adopt_result=adopt_result,
    )
    decision = {
        "status": str(intervention_summary.get("status") or "unknown"),
        "manual_review_required": bool(intervention_summary.get("manual_review_required")),
        "should_refresh_training_manifest_snapshot": not bool(isinstance(refresh_result, dict) and refresh_result.get("success")),
        "should_retrain_selector": bool(
            str((profitability_gate or {}).get("status") or "") == "fail"
            or any(str(item.get("status") or "") == "weak" for item in weak_traders)
        ),
        "should_adopt_new_version": bool(str(intervention_summary.get("status") or "") == "retrained_pending_adopt"),
    }

    report = {
        "schema_version": SCHEMA_VERSION,
        "run_id": run_id,
        "generated_at": _utc_now_iso(),
        "facts_only": not bool(run_retrain or auto_adopt),
        "status": str(intervention_summary.get("status") or "unknown"),
        "inputs": {
            "runtime_dir": runtime_dir.as_posix(),
            "model_dir": model_dir.as_posix(),
            "as_of_date": str(as_of_date),
            "trader_types": list(trader_types),
            "quality_path": paths["quality"].as_posix(),
            "weekly_rollup_path": paths["weekly_rollup"].as_posix(),
            "factor_governance_path": paths["factor_governance"].as_posix(),
            "promotion_evidence_path": paths["promotion_evidence"].as_posix(),
            "manifest_path": manifest_path.as_posix() if isinstance(manifest_path, Path) else "",
            "retrain_exclude_feature_groups": list(retrain_exclude_feature_groups or []),
            "retrain_exclude_features": list(retrain_exclude_features or []),
            "retrain_new_feature_coverage_gate_mode": str(retrain_new_feature_coverage_gate_mode or "repair_soft_drop"),
        },
        "decision": decision,
        "profitability_gate": profitability_gate,
        "weekly_rollup_status": str((weekly_rollup_payload or {}).get("status") or "missing"),
        "factor_governance_status": str((factor_governance_payload or {}).get("status") or "missing"),
        "weak_traders": weak_traders,
        "global_group_candidates": global_group_candidates,
        "training_group_candidates": training_group_candidates,
        "group_candidates": group_candidates,
        "intervention_summary": intervention_summary,
        "refresh_training_manifest_snapshot_result": refresh_result,
        "retrain_result": retrain_result,
        "adopt_result": adopt_result,
    }

    if bool(write):
        _safe_write_json(paths["repair_last"], report)
        hist_name = f"{str(as_of_date or 'unknown')}__{run_id}.json"
        _safe_write_json(paths["repair_history"] / hist_name, report)
    return report


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="运行选股质量修复编排入口。")
    parser.add_argument("--runtime-dir", default="", help="可选：runtime_data 根目录")
    parser.add_argument("--model-dir", default="", help="可选：models 根目录")
    parser.add_argument("--as-of-date", default="", help="可选：重训日期（YYYY-MM-DD）")
    parser.add_argument("--trader-types", default="stable,trend,opportunistic,explorer", help="逗号分隔 trader 列表")
    parser.add_argument("--refresh-training-manifest-snapshot", action="store_true", help="先补跑 training_manifest 质量快照")
    parser.add_argument("--manifest-path", default="", help="可选：指定 manifest 文件")
    parser.add_argument("--run-retrain", action="store_true", help="基于当前主链重训 selector")
    parser.add_argument("--auto-adopt", action="store_true", help="在重训成功后 adopt 新 manifest")
    parser.add_argument("--env-tag", default="global", help="adopt 使用的 env_tag")
    parser.add_argument("--note", default="selector_quality_repair", help="adopt 备注")
    parser.add_argument("--retrain-exclude-feature-groups", default="", help="可选：重训时排除的 source_provider 组名，逗号分隔")
    parser.add_argument("--retrain-exclude-features", default="", help="可选：重训时排除的 feature_name，逗号分隔")
    parser.add_argument(
        "--retrain-new-feature-coverage-gate-mode",
        default="repair_soft_drop",
        help="重训新增特征覆盖率门模式：repair_soft_drop=实验链路自动剔除空覆盖因子；strict=沿用正式硬门",
    )
    parser.add_argument("--history-only", action="store_true", help="只打印结果，不落盘 last/history")
    return parser


def main() -> int:
    args = _build_parser().parse_args()
    from config.path_manager import get_path_manager

    pm = get_path_manager()
    runtime_dir = Path(str(args.runtime_dir or "").strip() or str(pm.get_runtime_dir()))
    model_dir = Path(str(args.model_dir or "").strip() or str(pm.get_model_dir()))
    as_of_date = str(args.as_of_date or "").strip() or date.today().isoformat()
    manifest_path = Path(str(args.manifest_path).strip()) if str(args.manifest_path or "").strip() else None

    report = run_stock_selector_quality_repair(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date=as_of_date,
        trader_types=_split_csv(args.trader_types),
        refresh_training_manifest_snapshot=bool(args.refresh_training_manifest_snapshot),
        manifest_path=manifest_path,
        run_retrain=bool(args.run_retrain),
        auto_adopt=bool(args.auto_adopt),
        env_tag=str(args.env_tag or "global"),
        note=str(args.note or "selector_quality_repair"),
        write=(not bool(args.history_only)),
        retrain_exclude_feature_groups=_split_csv(args.retrain_exclude_feature_groups, default=()),
        retrain_exclude_features=_split_csv(args.retrain_exclude_features, default=()),
        retrain_new_feature_coverage_gate_mode=str(args.retrain_new_feature_coverage_gate_mode or "repair_soft_drop"),
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
