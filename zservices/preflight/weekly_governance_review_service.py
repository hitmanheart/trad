"""
文件路径: zservices/preflight/weekly_governance_review_service.py
文件名: weekly_governance_review_service.py
主要功能/职责:
- 生成"周评审一键治理产物"SSOT（facts-only）：
  - Walk-forward治理统计（基于显式隔离history或current evidence resolver）
  - TradingPolicy tuning（facts-only 网格扫描；不自动写入生产配置）
  - PositionSizing Bayes/Kelly 仅记录默认维护已退役的兼容事实；显式研究由独立 compare 入口承担

重要约束:
- 本服务不修改生产交易语义：不改写 config/system/*.json，不直接改写生产权重，仅产出事实与建议。
- 输入只来自本地 SSOT 与落盘计划（reports/trader_plans / runtime_data/*）。
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path

from zservices.preflight.stable_env_shadow_summary import build_stable_env_shadow_summary

RUNTIME_DIR = Path("runtime_data")

OUT_LAST = RUNTIME_DIR / "weekly_governance_review_last.json"
OUT_HIST_DIR = RUNTIME_DIR / "weekly_governance_review_history"

WEEKLY_REVIEW_BEST_EFFORT_EXCEPTIONS = (
    RuntimeError,
    OSError,
    json.JSONDecodeError,
    KeyError,
    TypeError,
    ValueError,
    AttributeError,
    OverflowError,
)

JsonDict = dict[str, object]


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _safe_write_json(path: Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _try_read_json(path: Path) -> JsonDict | None:
    try:
        if not path.exists():
            return None
        raw = path.read_text(encoding="utf-8").strip()
        if not raw:
            return None
        obj = json.loads(raw)
        return {str(k): v for k, v in obj.items()} if isinstance(obj, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


def _safe_dict(raw: object) -> JsonDict:
    return {str(k): v for k, v in raw.items()} if isinstance(raw, dict) else {}


def _team_arbitration_weight_policy_compare(report: object) -> JsonDict | None:
    inputs = _safe_dict(_safe_dict(report).get("inputs"))
    snapshot = inputs.get("team_arbitration_weight_policy_compare")
    return _safe_dict(snapshot) if isinstance(snapshot, dict) else None


def _safe_list(raw: object) -> list[object]:
    return list(raw) if isinstance(raw, list) else []


def _load_market_breadth_daily_snapshot(*, window_end: str) -> tuple[JsonDict | None, str | None]:
    if str(window_end or "").strip():
        hist_dir = RUNTIME_DIR / "market_breadth_daily_history"
        if hist_dir.exists():
            history_files: list[Path] = []
            for pattern in (f"{str(window_end)}__*.json", f"{str(window_end)}_*.json"):
                history_files.extend(sorted(hist_dir.glob(pattern)))
            if history_files:
                chosen = sorted(history_files)[-1]
                payload = _try_read_json(chosen)
                if isinstance(payload, dict):
                    return payload, str(chosen).replace("\\", "/")

    latest = RUNTIME_DIR / "market_breadth_daily_last.json"
    payload = _try_read_json(latest)
    if isinstance(payload, dict):
        return payload, str(latest).replace("\\", "/")
    return None, None


def _build_market_breadth_crosscheck_summary(
    *,
    market_breadth: Mapping[str, object] | None,
    source_path: str | None,
) -> JsonDict:
    if not isinstance(market_breadth, dict):
        return {
            "status": "missing",
            "reason": "market_breadth_daily_missing",
            "source_path": None,
            "facts_only": True,
            "no_behavior_change": True,
            "usage_boundary": "weekly_governance_review_readonly_display_only",
        }

    crosscheck = _safe_dict(market_breadth.get("market_state_crosscheck"))
    return {
        "status": str(crosscheck.get("status") or market_breadth.get("status") or ""),
        "reason": str(market_breadth.get("reason") or ""),
        "as_of_date": str(market_breadth.get("as_of_date") or ""),
        "source_trade_date": str(market_breadth.get("source_trade_date") or ""),
        "source_path": str(source_path or ""),
        "breadth": market_breadth.get("breadth"),
        "down_breadth": market_breadth.get("down_breadth"),
        "net_breadth": market_breadth.get("net_breadth"),
        "health_state": str(market_breadth.get("health_state") or ""),
        "crosscheck_signal": str(crosscheck.get("signal") or ""),
        "risk_note": str(crosscheck.get("risk_note") or ""),
        "index_direction": str(crosscheck.get("index_direction") or ""),
        "sector_direction": str(crosscheck.get("sector_direction") or ""),
        "stock_direction": str(crosscheck.get("stock_direction") or ""),
        "stock_breadth": crosscheck.get("stock_breadth"),
        "sector_breadth_ratio": crosscheck.get("sector_breadth_ratio"),
        "facts_only": True,
        "no_behavior_change": bool(market_breadth.get("no_behavior_change", True))
        and bool(crosscheck.get("no_behavior_change", True)),
        "usage_boundary": "weekly_governance_review_readonly_display_only",
        "forbidden_uses": [
            "orders",
            "positions",
            "cap_factor",
            "arbitration_weights",
            "selector_registry",
            "rl_reward_observation_action_label_serving",
        ],
    }


def _summarize_exit_policy_offline_compare_batch(*, batch: Mapping[str, object]) -> JsonDict:
    """
    人话：把 ExitPolicy 离线对照 batch_last.json 做成"周评审可读摘要"。
    只读本地文件，facts-only，不改生产。
    """

    fp = _safe_dict(batch.get("inputs_fingerprint"))
    fp_inputs = _safe_dict(fp.get("inputs"))
    hz = fp_inputs.get("eval_horizon_trading_days")
    ep_hz = fp_inputs.get("exit_policy_horizon_days")

    summary = _safe_dict(batch.get("summary"))
    span = _safe_dict(summary.get("window_ends_span"))

    reason_metrics = {
        "eval_horizon_trading_days": hz,
        "exit_policy_horizon_days": ep_hz,
        "window_end_min": span.get("min"),
        "window_end_max": span.get("max"),
        "n_total": summary.get("n_total"),
        "n_ok": summary.get("n_ok"),
        "n_skipped": summary.get("n_skipped"),
        "n_error": summary.get("n_error"),
        "n_valid_delta_total_return": summary.get("n_valid_delta_total_return"),
        "n_valid_delta_max_drawdown": summary.get("n_valid_delta_max_drawdown"),
        "n_valid_delta_trade_count": summary.get("n_valid_delta_trade_count"),
        "mean_delta_total_return": summary.get("mean_delta_total_return"),
        "mean_delta_max_drawdown": summary.get("mean_delta_max_drawdown"),
        "mean_delta_trade_count": summary.get("mean_delta_trade_count"),
        "win_rate_total_return": summary.get("win_rate_total_return"),
        "rate_max_drawdown_not_worse": summary.get("rate_max_drawdown_not_worse"),
        "rate_both_total_return_up_and_drawdown_not_worse": summary.get("rate_both_total_return_up_and_drawdown_not_worse"),
    }

    return {
        "status": str(batch.get("status") or "ok"),
        # reason 已在 batch 里数字化；周评审这里不再二次拼装，避免口径分叉。
        "reason": str(batch.get("reason") or ""),
        "reason_metrics": reason_metrics,
        "facts_only": True,
        "source": {
            "batch_last": "runtime_data/exit_policy_offline_compare_batch_last.json",
            "batch_generated_at": batch.get("generated_at"),
        },
    }


def generate_weekly_governance_review_report(
    *,
    policy_tuning_horizon_trading_days: int = 60,
    walk_forward_max_files: int = 80,
    walk_forward_offline_eval_history_dir: str | None = None,
    write: bool = True,
    context: Mapping[str, object] | None = None,
) -> JsonDict:
    """Generate weekly governance review SSOT (facts-only)."""

    run_id = uuid.uuid4().hex[:12]
    generated_at = _utc_now_iso()
    ctx = _safe_dict(context)
    action_items: list[object] = []
    artifacts: JsonDict = {}
    results: JsonDict = {"action_items": action_items}

    out: JsonDict = {
        "run_id": f"weekly_governance_review_{run_id}",
        "generated_at": generated_at,
        "status": "ok",
        "inputs": {
            "policy_tuning_horizon_trading_days": int(policy_tuning_horizon_trading_days),
            "walk_forward_max_files": int(walk_forward_max_files),
            "walk_forward_offline_eval_history_dir": str(
                walk_forward_offline_eval_history_dir or ""
            ),
            "context": ctx,
        },
        "artifacts": artifacts,
        "results": results,
        "facts_only": True,
    }

    # 2) MarketEnv 验证闭环摘要（facts-only）
    try:
        from zservices.market_env.validation_report_service import (
            MARKET_ENV_VALIDATION_LAST_PATH,
            generate_market_env_validation_report,
        )

        market_env_validation = generate_market_env_validation_report(write=True)
        results["market_env_validation"] = {
            "status": str(market_env_validation.get("status") or ""),
            "summary": _safe_dict(market_env_validation.get("summary")),
            "recommendations": _safe_list(market_env_validation.get("recommendations"))[:3],
            "facts_only": True,
        }
        artifacts["market_env_validation_last"] = str(MARKET_ENV_VALIDATION_LAST_PATH).replace("\\", "/")
        market_env_validation_artifacts = _safe_dict(market_env_validation.get("artifacts"))
        if str(market_env_validation_artifacts.get("history") or "").strip():
            artifacts["market_env_validation_history"] = str(
                market_env_validation_artifacts.get("history")
            ).replace("\\", "/")
    except WEEKLY_REVIEW_BEST_EFFORT_EXCEPTIONS as exc:
        out["status"] = "partial_error"
        results["market_env_validation"] = {"status": "error", "error": str(exc), "facts_only": True}

    try:
        from zservices.sector.sector_validation_service import (
            SECTOR_ENV_VALIDATION_LAST_PATH,
            generate_sector_env_validation_report,
        )

        sector_env_validation = generate_sector_env_validation_report(write=True)
        results["sector_env_validation"] = {
            "status": str(sector_env_validation.get("status") or ""),
            "summary": _safe_dict(sector_env_validation.get("summary")),
            "resonance_shadow_summary": _safe_dict(
                sector_env_validation.get("resonance_shadow_summary")
            ),
            "recommendations": _safe_list(sector_env_validation.get("recommendations"))[:3],
            "facts_only": True,
        }
        artifacts["sector_env_validation_last"] = str(SECTOR_ENV_VALIDATION_LAST_PATH).replace("\\", "/")
        sector_env_validation_artifacts = _safe_dict(sector_env_validation.get("artifacts"))
        if str(sector_env_validation_artifacts.get("history") or "").strip():
            artifacts["sector_env_validation_history"] = str(
                sector_env_validation_artifacts.get("history")
            ).replace("\\", "/")
    except WEEKLY_REVIEW_BEST_EFFORT_EXCEPTIONS as exc:
        out["status"] = "partial_error"
        results["sector_env_validation"] = {"status": "error", "error": str(exc), "facts_only": True}

    # 3) Walk-forward governance requires an explicit isolated replay history.
    if not str(walk_forward_offline_eval_history_dir or "").strip():
        results["walk_forward_governance_report"] = {
            "status": "unavailable",
            "reason": "isolated_offline_eval_history_not_configured",
            "facts_only": True,
        }
    else:
        try:
            from tools.diagnostics.walk_forward_governance_report import (
                OUT_LAST_JSON as WF_LAST_JSON,
                OUT_LAST_MD as WF_LAST_MD,
                generate_walk_forward_governance_report,
            )

            wf = generate_walk_forward_governance_report(
                offline_eval_history_dir=Path(str(walk_forward_offline_eval_history_dir)),
                max_files=int(walk_forward_max_files),
                write=True,
            )
            results["walk_forward_governance_report"] = {
                "status": str(wf.get("status") or ""),
                "windows_used": int(len((wf.get("walk_forward") or {}).get("windows") or []))
                if isinstance(wf, dict)
                else None,
            }
            artifacts["walk_forward_governance_report_last_json"] = str(WF_LAST_JSON).replace(
                "\\", "/"
            )
            artifacts["walk_forward_governance_report_last_md"] = str(WF_LAST_MD).replace(
                "\\", "/"
            )
        except WEEKLY_REVIEW_BEST_EFFORT_EXCEPTIONS as exc:
            out["status"] = "partial_error"
            results["walk_forward_governance_report"] = {
                "status": "error",
                "error": str(exc),
                "facts_only": True,
            }

    # 4) TradingPolicy tuning（facts-only 网格扫描；不自动落地）
    window_end = ""
    try:
        from zservices.trading.trading_plan_offline_evaluation_service import (
            POLICY_TUNING_OUT_LAST as TP_TUNING_LAST,
            generate_trading_policy_tuning_report,
        )

        tp = generate_trading_policy_tuning_report(
            horizon_trading_days=int(policy_tuning_horizon_trading_days),
            write=True,
        )
        window_end = str(tp.get("window_end") or "").strip()
        best = tp.get("best") if isinstance(tp, dict) else None
        results["trading_policy_tuning_report"] = {
            "status": str(tp.get("status") or ""),
            "window_end": window_end,
            "best_candidate": (best.get("candidate") if isinstance(best, dict) else None),
        }
        artifacts["trading_policy_tuning_last"] = str(TP_TUNING_LAST).replace("\\", "/")
    except WEEKLY_REVIEW_BEST_EFFORT_EXCEPTIONS as exc:
        out["status"] = "partial_error"
        results["trading_policy_tuning_report"] = {"status": "error", "error": str(exc)}

    # 4.1) 市场广度三源交叉摘要（facts-only；只读展示，不参与门禁/调仓）
    try:
        market_breadth, market_breadth_path = _load_market_breadth_daily_snapshot(window_end=window_end)
        results["market_breadth_crosscheck"] = _build_market_breadth_crosscheck_summary(
            market_breadth=market_breadth,
            source_path=market_breadth_path,
        )
        if market_breadth_path:
            artifacts["market_breadth_daily"] = str(market_breadth_path).replace("\\", "/")
        sector_env = results.get("sector_env_validation")
        sector_resonance = (
            sector_env.get("resonance_shadow_summary")
            if isinstance(sector_env, dict) and isinstance(sector_env.get("resonance_shadow_summary"), dict)
            else {}
        )
        sector_resonance_source_path = artifacts.get("sector_env_validation_last")
        results["stable_env_shadow_summary"] = build_stable_env_shadow_summary(
            market_breadth_crosscheck=_safe_dict(results.get("market_breadth_crosscheck")),
            sector_resonance_shadow=sector_resonance,
            market_breadth_source_path=market_breadth_path,
            sector_resonance_source_path=(
                str(sector_resonance_source_path)
                if isinstance(sector_resonance_source_path, str)
                else None
            ),
        )
    except WEEKLY_REVIEW_BEST_EFFORT_EXCEPTIONS as exc:
        out["status"] = "partial_error"
        results["market_breadth_crosscheck"] = {
            "status": "error",
            "error": str(exc),
            "facts_only": True,
            "no_behavior_change": True,
        }
        results["stable_env_shadow_summary"] = {
            "status": "error",
            "error": str(exc),
            "facts_only": True,
            "no_behavior_change": True,
        }

    # 5) Team/default 权重策略对照摘要（A4；facts-only）
    #
    # Default production reads current-incumbents fair25d through the canonical
    # resolver. Explicit isolated roots keep their local report filename.
    # 目的：让 UI/人无需再造回测工具，就能看到 off vs shadow/apply 的证据与切换指引。
    try:
        resolved_current_source = False
        snap: JsonDict | None = None
        if RUNTIME_DIR == Path("runtime_data"):
            from zservices.trading.trading_plan_generation_service import (
                resolve_current_research_fair25d_evidence,
            )

            source = resolve_current_research_fair25d_evidence(
                as_of_date="9999-12-31",
                trader_types=["stable", "trend", "opportunistic", "explorer"],
                evaluation_target_source="formal_current",
                horizon=25,
                primary_reason="weekly_governance_review",
            )
            resolved_current_source = True
            candidate = Path(str(source.get("offline_eval_report_path") or ""))
            off_last = (
                candidate
                if str(source.get("status") or "") == "ok" and candidate.is_file()
                else RUNTIME_DIR / "current_fair25d_unavailable.json"
            )
        else:
            off_last = RUNTIME_DIR / "trading_plan_offline_eval_last.json"
        artifacts["current_fair25d_offline_eval"] = str(off_last).replace("\\", "/")
        if resolved_current_source:
            snap = _team_arbitration_weight_policy_compare(source.get("offline_eval_payload"))
        elif off_last.exists():
            obj = json.loads(off_last.read_text(encoding="utf-8"))
            snap = _team_arbitration_weight_policy_compare(obj)
        results["team_arbitration_weight_policy_compare"] = (
            snap
            if isinstance(snap, dict)
            else {"status": "missing", "reason": "current_fair25d_missing_or_no_snapshot", "facts_only": True}
        )
    except (OSError, json.JSONDecodeError, TypeError, ValueError, AttributeError) as exc:
        out["status"] = "partial_error"
        results["team_arbitration_weight_policy_compare"] = {
            "status": "error",
            "error": str(exc),
            "facts_only": True,
        }

    batch_last = RUNTIME_DIR / "position_sizing_mode_offline_compare_batch_last.json"
    artifacts["position_sizing_mode_offline_compare_batch_last"] = str(batch_last).replace("\\", "/")
    results["position_sizing_mode_compare_refresh"] = {
        "status": "skipped",
        "reason": "bayes_kelly_default_maintenance_retired",
        "facts_only": True,
    }
    results["position_sizing_mode_offline_compare_batch"] = {
        "status": "skipped",
        "reason": "bayes_kelly_default_maintenance_retired",
        "facts_only": True,
        "usage_contract": {
            "result_usage_scope": "explicit_research_only",
            "facts_only": True,
        },
    }
    results["position_sizing_mode_policy"] = {
        "status": "skipped",
        "reason": "bayes_kelly_default_maintenance_retired",
        "usage_contract": {
            "result_usage_scope": "explicit_auto_bayes_research_only",
            "current_promote_guidance": "not_general_current_promote_evidence",
            "facts_only": True,
        },
        "facts_only": True,
    }
    results["position_sizing_auto_review"] = {
        "status": "skipped",
        "reason": "bayes_kelly_default_maintenance_retired",
        "facts_only": True,
    }

    # 6.2) ExitPolicy 离线对照 batch 摘要（fix-RL-1 Phase 1 验收证据；facts-only）
    #      Source-of-truth: runtime_data/exit_policy_offline_compare_batch_last.json
    try:
        ep_batch_last = RUNTIME_DIR / "exit_policy_offline_compare_batch_last.json"
        artifacts["exit_policy_offline_compare_batch_last"] = str(ep_batch_last).replace("\\", "/")
        b = _try_read_json(ep_batch_last)
        if isinstance(b, dict):
            results["exit_policy_offline_compare_batch"] = _summarize_exit_policy_offline_compare_batch(batch=b)
        else:
            results["exit_policy_offline_compare_batch"] = {
                "status": "missing",
                "reason": "batch_last_missing_or_invalid_json",
                "facts_only": True,
            }
    except WEEKLY_REVIEW_BEST_EFFORT_EXCEPTIONS as exc:
        out["status"] = "partial_error"
        results["exit_policy_offline_compare_batch"] = {"status": "error", "error": str(exc), "facts_only": True}

    results["trader_style_snapshot"] = {
        "status": "skipped",
        "reason": "retired_human_readboard_only",
        "facts_only": True,
    }

    # Stable top-level window_end for indexing/history file name.
    out["window_end"] = window_end or ""

    if write:
        OUT_HIST_DIR.mkdir(parents=True, exist_ok=True)
        hist_path = OUT_HIST_DIR / f"{(out.get('window_end') or 'unknown')}_{run_id}_weekly_governance_review.json"
        artifacts["weekly_governance_review_last"] = str(OUT_LAST).replace("\\", "/")
        artifacts["weekly_governance_review_history"] = str(hist_path).replace("\\", "/")
        # Ensure the persisted SSOT includes the artifact pointers.
        _safe_write_json(OUT_LAST, out)
        _safe_write_json(hist_path, out)

    return out


__all__ = [
    "OUT_LAST",
    "OUT_HIST_DIR",
    "generate_weekly_governance_review_report",
]
