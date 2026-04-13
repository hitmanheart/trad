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
    from zservices.training.stock_selection_factor_governance_service import generate_stock_selection_factor_governance
    from zservices.training.stock_selection_quality_regime_slice_service import generate_stock_selection_quality_regime_slice
    from zservices.training.stock_selection_quality_weekly_rollup_service import generate_stock_selection_quality_weekly_rollup

    snapshot = build_stock_selection_quality_snapshot_from_training_manifest(
        runtime_dir=runtime_dir,
        manifest_path=manifest_path,
        trader_types=list(trader_types),
        quality_run_id=f"selector_quality_repair__{job_id}",
    )
    artifact_paths = persist_stock_selection_quality_snapshot(runtime_dir=runtime_dir, snapshot=snapshot, update_last=True)
    payload = snapshot.to_dict()
    summary_by_trader = {
        str(trader_key): build_trader_quality_manifest_summary(
            payload,
            trader_type=str(trader_key),
            source_path=str(artifact_paths.get("last_path") or ""),
        )
        for trader_key in sorted((payload.get("by_trader") or {}).keys())
    }
    weekly_rollup = generate_stock_selection_quality_weekly_rollup(runtime_dir=runtime_dir, write=True)
    regime_slice = generate_stock_selection_quality_regime_slice(runtime_dir=runtime_dir, write=True)
    factor_governance = generate_stock_selection_factor_governance(runtime_dir=runtime_dir, write=True)
    return {
        "success": True,
        "source_manifest_path": str(manifest_path.as_posix()) if isinstance(manifest_path, Path) else "",
        "stock_selection_quality_snapshot_path": str(artifact_paths.get("last_path") or ""),
        "stock_selection_quality_history_path": str(artifact_paths.get("history_path") or ""),
        "weekly_rollup_status": str(weekly_rollup.get("status") or ""),
        "regime_slice_status": str(regime_slice.get("status") or ""),
        "factor_governance_status": str(factor_governance.get("status") or ""),
        "summary_by_trader": summary_by_trader,
    }


def _run_lgbm_retrain(
    *,
    runtime_dir: Path,
    model_dir: Path,
    as_of_date: str,
    trader_types: list[str],
) -> dict[str, Any]:
    from zservices.training.lgbm_training_runtime import _new_job_id, _train_lgbm_ranker_models_from_ssot_daily_snapshots

    job_id = f"selector_quality_repair__{_new_job_id()}"
    out = _train_lgbm_ranker_models_from_ssot_daily_snapshots(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date=str(as_of_date),
        job_id=job_id,
        trader_types=list(trader_types),
    )
    return {
        "success": bool(out.get("success")),
        "error": str(out.get("error") or ""),
        "job_id": job_id,
        "manifest_path": str(out.get("manifest_path") or ""),
        "training_profile_id": str(out.get("training_profile_id") or ""),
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

    quality_payload = _safe_read_json(paths["quality"])
    weekly_rollup_payload = _safe_read_json(paths["weekly_rollup"])
    factor_governance_payload = _safe_read_json(paths["factor_governance"])
    promotion_evidence_payload = _safe_read_json(paths["promotion_evidence"])

    weak_traders = _collect_weak_traders(quality_payload)
    group_candidates = _collect_group_candidates(factor_governance_payload)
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
        "should_refresh_training_manifest_snapshot": bool(
            str((profitability_gate or {}).get("status") or "") in {"fail", "insufficient_data"}
            or not bool(group_candidates.get("risk_groups"))
        ),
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
        },
        "decision": decision,
        "profitability_gate": profitability_gate,
        "weekly_rollup_status": str((weekly_rollup_payload or {}).get("status") or "missing"),
        "factor_governance_status": str((factor_governance_payload or {}).get("status") or "missing"),
        "weak_traders": weak_traders,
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
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
