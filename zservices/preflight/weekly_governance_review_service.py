"""
文件路径: zservices/preflight/weekly_governance_review_service.py
文件名: weekly_governance_review_service.py
主要功能/职责:
- 生成"周评审一键治理产物"SSOT（facts-only, monitoring-only）：
  - MarketEnv->Trader 权重影响校准策略（monitoring-only）
  - Walk-forward 治理统计（基于 trading_plan_offline_eval_history）
  - TradingPolicy tuning（facts-only 网格扫描；不自动写入生产配置）
  - PositionSizing Bayes/Kelly 周度自动复评（统一 compare 契约 + policy SSOT + UI 通知事实）

重要约束:
- 不修改生产交易语义：不改写 config/system/*.json，不直接改写生产权重，仅产出事实与建议。
- 输入只来自本地 SSOT 与落盘计划（reports/trader_plans / runtime_data/*）。
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from zservices.governance.alerting.alert_ssot import write_alert_fact
from zservices.preflight.stable_env_shadow_summary import build_stable_env_shadow_summary
from zservices.trading.position_sizing_mode_governance_contract import (
    get_position_sizing_mode_governance_contract,
)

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


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _safe_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _try_read_json(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        raw = path.read_text(encoding="utf-8").strip()
        if not raw:
            return None
        obj = json.loads(raw)
        return obj if isinstance(obj, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


def _load_market_breadth_daily_snapshot(*, window_end: str) -> tuple[dict[str, Any] | None, str | None]:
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
    market_breadth: dict[str, Any] | None,
    source_path: str | None,
) -> dict[str, Any]:
    if not isinstance(market_breadth, dict):
        return {
            "status": "missing",
            "reason": "market_breadth_daily_missing",
            "source_path": None,
            "facts_only": True,
            "no_behavior_change": True,
            "usage_boundary": "weekly_governance_review_readonly_display_only",
        }

    crosscheck = (
        market_breadth.get("market_state_crosscheck")
        if isinstance(market_breadth.get("market_state_crosscheck"), dict)
        else {}
    )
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


def _safe_mean(xs: list[float]) -> float | None:
    try:
        if not xs:
            return None
        return float(sum(xs) / len(xs))
    except TypeError:
        return None


def _read_text_lines(path: Path) -> list[str]:
    try:
        if not path.exists():
            return []
        return [str(line).strip() for line in path.read_text(encoding="utf-8").splitlines() if str(line).strip()]
    except OSError:
        return []


def _write_text_lines(path: Path, lines: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join([str(line).strip() for line in lines if str(line).strip()]) + "\n", encoding="utf-8")


def _roll_position_sizing_window_ends_file(*, current_window_end: str, window_ends_file: Path, max_windows: int) -> dict[str, Any]:
    current = str(current_window_end or "").strip()
    lines = [line for line in _read_text_lines(window_ends_file) if line]
    updated = [line for line in lines if line != current]
    if current:
        updated.insert(0, current)
    updated = updated[: max(int(max_windows), 1)]
    changed = updated != lines
    if changed:
        _write_text_lines(window_ends_file, updated)
    return {
        "status": "ok",
        "window_ends_file": str(window_ends_file).replace("\\", "/"),
        "changed": bool(changed),
        "window_end_added": current if current else None,
        "count": int(len(updated)),
        "window_end_latest": updated[0] if updated else None,
        "window_end_oldest": updated[-1] if updated else None,
    }


def _refresh_position_sizing_mode_compare_for_weekly_review(*, current_window_end: str) -> dict[str, Any]:
    contract = get_position_sizing_mode_governance_contract()
    compare_cfg = contract.get("compare") if isinstance(contract.get("compare"), dict) else {}
    window_ends_file = Path(str(compare_cfg.get("window_ends_file") or "runtime_data/window_ends_position_sizing_52.txt"))
    roll = _roll_position_sizing_window_ends_file(
        current_window_end=str(current_window_end or "").strip(),
        window_ends_file=window_ends_file,
        max_windows=int(compare_cfg.get("max_windows") or 52),
    )
    from zservices.trading.position_sizing_mode_offline_compare_service import (
        OUT_BATCH_LAST,
        generate_position_sizing_mode_offline_compare_report,
    )

    report = generate_position_sizing_mode_offline_compare_report(
        window_ends_file=str(window_ends_file).replace("\\", "/"),
        eval_horizon_trading_days=int(compare_cfg.get("eval_horizon_trading_days") or 60),
        mode_a=str(compare_cfg.get("mode_a") or "kelly_cap_only"),
        mode_b=str(compare_cfg.get("mode_b") or "bayes_kelly"),
        apply_mode=str(compare_cfg.get("apply_mode") or "enforce"),
        overwrite_plans=bool(compare_cfg.get("overwrite_plans", False)),
        resume=bool(compare_cfg.get("resume", True)),
        continue_on_error=bool(compare_cfg.get("continue_on_error", True)),
        max_trade_fraction_per_day=float(compare_cfg.get("max_trade_fraction_per_day", 0.5) or 0.5),
        require_evidence=bool(compare_cfg.get("require_evidence", True)),
        print_json=False,
    )
    batch = _try_read_json(OUT_BATCH_LAST)
    batch_summary = _summarize_position_sizing_mode_compare_batch(batch=batch) if isinstance(batch, dict) else {
        "status": "missing",
        "reason": "batch_last_missing_after_refresh",
        "facts_only": True,
    }
    return {
        "status": str(report.get("status") or batch_summary.get("status") or "unknown"),
        "refresh_mode": "weekly_auto_compare",
        "compare_contract": dict(compare_cfg),
        "window_ends_roll": roll,
        "report_window_end": report.get("window_end") if isinstance(report, dict) else None,
        "report_batch_id": report.get("batch_id") if isinstance(report, dict) else None,
        "report_generated_at": report.get("generated_at") if isinstance(report, dict) else None,
        "batch_last_path": str(OUT_BATCH_LAST).replace("\\", "/"),
        "batch_summary": batch_summary,
        "facts_only": True,
    }


def _build_position_sizing_auto_review_summary(
    *,
    refresh_summary: dict[str, Any] | None,
    policy_summary: dict[str, Any] | None,
    previous_policy: dict[str, Any] | None,
) -> dict[str, Any]:
    pol = policy_summary if isinstance(policy_summary, dict) else {}
    prev = previous_policy if isinstance(previous_policy, dict) else {}
    prev_dec = prev.get("decision") if isinstance(prev.get("decision"), dict) else {}
    prev_mode = str(prev_dec.get("mode_selected") or "").strip() or None
    new_mode = str(pol.get("mode_selected") or "").strip() or None
    changed = bool(prev_mode != new_mode) if new_mode else False
    promotion_status = "unchanged"
    if changed and new_mode == "bayes_kelly":
        promotion_status = "promoted_to_bayes_kelly"
    elif changed and prev_mode == "bayes_kelly" and new_mode == "kelly_cap_only":
        promotion_status = "demoted_to_kelly_cap_only"
    elif changed:
        promotion_status = "changed"

    return {
        "status": str(pol.get("status") or refresh_summary.get("status") or "unknown") if isinstance(refresh_summary, dict) else str(pol.get("status") or "unknown"),
        "compare_refresh": dict(refresh_summary or {}),
        "policy": dict(pol),
        "promotion": {
            "changed": bool(changed),
            "status": promotion_status,
            "from_mode": prev_mode,
            "to_mode": new_mode,
        },
        "facts_only": True,
    }


def _emit_position_sizing_auto_review_alert(*, window_end: str, auto_review: dict[str, Any]) -> dict[str, Any]:
    contract = get_position_sizing_mode_governance_contract()
    ui_cfg = contract.get("ui_notification") if isinstance(contract.get("ui_notification"), dict) else {}
    source = str(ui_cfg.get("source") or "weekly_governance_review.position_sizing_auto_review")
    promotion = auto_review.get("promotion") if isinstance(auto_review.get("promotion"), dict) else {}
    policy = auto_review.get("policy") if isinstance(auto_review.get("policy"), dict) else {}
    to_mode = str(promotion.get("to_mode") or policy.get("mode_selected") or "").strip() or "unknown"
    changed = bool(promotion.get("changed"))
    status = str(promotion.get("status") or "unchanged")
    reason = str(policy.get("reason") or "").strip()
    title = (
        f"Bayes/Kelly 周度自动复评：已切换到 {to_mode}"
        if changed
        else f"Bayes/Kelly 周度自动复评：继续维持 {to_mode}"
    )
    message = (
        f"window_end={window_end or '-'}；status={status}；mode_selected={to_mode}"
        + (f"；reason={reason}" if reason else "")
    )
    alert_path = write_alert_fact(
        level="info",
        source=source,
        title=title,
        message=message,
        dedupe_key=f"{source}:{window_end}:{to_mode}",
        evidence={"auto_review": auto_review},
    )
    return {
        "status": "written" if alert_path is not None else "deduped_or_failed",
        "source": source,
        "path": (str(alert_path).replace("\\", "/") if alert_path is not None else None),
        "facts_only": True,
    }


def _summarize_position_sizing_mode_compare_batch(*, batch: dict[str, Any]) -> dict[str, Any]:
    """
    人话：把仓位模式 A/B 对照的 batch_last.json 做成"周评审可读摘要"。
    只读本地文件，facts-only，不改生产。
    """

    items = batch.get("items") if isinstance(batch.get("items"), list) else []
    ok = [x for x in items if isinstance(x, dict) and x.get("status") in ("ok", "skipped")]
    err = [x for x in items if isinstance(x, dict) and x.get("status") == "error"]

    def _f(x: object) -> float | None:
        try:
            if x is None:
                return None
            return float(x)
        except (TypeError, ValueError, OverflowError):
            return None

    d_ret_f = [x for x in (_f(it.get("delta_total_return")) for it in ok) if x is not None]
    d_dd_f = [x for x in (_f(it.get("delta_max_drawdown")) for it in ok) if x is not None]
    d_tc_f = [x for x in (_f(it.get("delta_trade_count")) for it in ok) if x is not None]

    # DataQuality：把 "delta_* 为 null 的窗口" 的主要原因数字化。
    # 典型原因是计划覆盖不足（plan_coverage_ratio 低），导致 offline_eval success=False。
    invalid_items = [it for it in ok if isinstance(it, dict) and _f(it.get("delta_total_return")) is None]

    def _load_hist_metrics_if_needed(it: dict[str, Any]) -> tuple[float | None, float | None, bool | None, bool | None]:
        """
        人话：兼容旧 batch（items 里没有 plan_coverage_* 字段）：
        - 若 out_hist_path 存在且文件可读，则从 history JSON 里补齐 plan_coverage_ratio/success；
        - 否则返回 None。
        """
        cov_a = _f(it.get("plan_coverage_ratio_a"))
        cov_b = _f(it.get("plan_coverage_ratio_b"))
        suc_a = it.get("success_a")
        suc_b = it.get("success_b")
        if cov_a is not None or cov_b is not None or suc_a is not None or suc_b is not None:
            return cov_a, cov_b, (bool(suc_a) if suc_a is not None else None), (bool(suc_b) if suc_b is not None else None)
        p = it.get("out_hist_path")
        if not isinstance(p, str) or not p.strip():
            return None, None, None, None
        hist = _try_read_json(Path(p))
        if not isinstance(hist, dict):
            return None, None, None, None
        m = hist.get("metrics") if isinstance(hist.get("metrics"), dict) else {}
        a = m.get("a") if isinstance(m.get("a"), dict) else {}
        b = m.get("b") if isinstance(m.get("b"), dict) else {}
        cov_a = _f(a.get("plan_coverage_ratio"))
        cov_b = _f(b.get("plan_coverage_ratio"))
        suc_a = a.get("success")
        suc_b = b.get("success")
        return cov_a, cov_b, (bool(suc_a) if suc_a is not None else None), (bool(suc_b) if suc_b is not None else None)

    cov_buckets = {"lt_30pct": 0, "p30_to_p60": 0, "ge_60pct": 0, "unknown": 0}
    invalid_cov_min: list[float] = []
    invalid_examples: list[dict[str, Any]] = []
    for it in invalid_items:
        cov_a, cov_b, suc_a, suc_b = _load_hist_metrics_if_needed(it)
        cov_min = None
        if cov_a is not None and cov_b is not None:
            cov_min = float(min(cov_a, cov_b))
        elif cov_a is not None:
            cov_min = float(cov_a)
        elif cov_b is not None:
            cov_min = float(cov_b)
        if cov_min is None:
            cov_buckets["unknown"] += 1
        else:
            invalid_cov_min.append(float(cov_min))
            if cov_min < 0.30:
                cov_buckets["lt_30pct"] += 1
            elif cov_min < 0.60:
                cov_buckets["p30_to_p60"] += 1
            else:
                cov_buckets["ge_60pct"] += 1
        if len(invalid_examples) < 5:
            invalid_examples.append(
                {
                    "window_end": it.get("window_end"),
                    "plan_coverage_ratio_min": cov_min,
                    "success_a": suc_a,
                    "success_b": suc_b,
                }
            )

    win_rate = None
    if d_ret_f:
        win_rate = float(sum(1 for x in d_ret_f if x > 0) / len(d_ret_f))

    drawdown_improve_rate = None
    if d_dd_f:
        # 注意：本项目 max_drawdown 通常为负值；delta=b-a。
        # 当 b 的回撤"更小"（更接近 0）时，delta 通常为正数，因此这里 >0 表示"回撤改善"。
        drawdown_improve_rate = float(sum(1 for x in d_dd_f if x > 0) / len(d_dd_f))

    fp = batch.get("inputs_fingerprint") if isinstance(batch.get("inputs_fingerprint"), dict) else {}
    fp_inputs = fp.get("inputs") if isinstance(fp.get("inputs"), dict) else {}
    usage_contract = (
        dict(batch.get("usage_contract"))
        if isinstance(batch.get("usage_contract"), dict)
        else {
            "result_usage_scope": "historical_attribution_only",
            "current_promote_guidance": "not_valid_for_current_promote_without_formal_current_pair",
            "usage_note": (
                "position_sizing_mode_offline_compare_batch 默认只回答历史归因/反事实对照；"
                "若后续要用于当前实施判断，必须附 formal-current 或 current-aligned replay 结果。"
            ),
            "facts_only": True,
        }
    )
    hz = fp_inputs.get("eval_horizon_trading_days")
    mode_a = fp_inputs.get("mode_a")
    mode_b = fp_inputs.get("mode_b")

    window_ends = None
    if isinstance(batch.get("inputs"), dict):
        window_ends = batch["inputs"].get("window_ends")
    if not isinstance(window_ends, list):
        window_ends = []

    reason_metrics = {
        "n_total": int(len(items)),
        "n_ok_or_skipped": int(len(ok)),
        "n_error": int(len(err)),
        # 有些 window_end 由于计划覆盖不足/离线评估失败，会出现 delta_* 为 null；必须把"有效样本数"写清楚。
        "n_valid_delta_total_return": int(len(d_ret_f)),
        "n_valid_delta_max_drawdown": int(len(d_dd_f)),
        "n_valid_delta_trade_count": int(len(d_tc_f)),
        "n_invalid_delta_total_return": int(len(invalid_items)),
        "invalid_reason_guess": {
            "by_plan_coverage_ratio_min_bucket": dict(cov_buckets),
            "invalid_plan_coverage_ratio_min_p50": (
                float(sorted(invalid_cov_min)[len(invalid_cov_min) // 2]) if invalid_cov_min else None
            ),
            "examples_top5": list(invalid_examples),
        },
        "eval_horizon_trading_days": hz,
        "mode_a": mode_a,
        "mode_b": mode_b,
        "window_end_min": (min([str(x) for x in window_ends]) if window_ends else None),
        "window_end_max": (max([str(x) for x in window_ends]) if window_ends else None),
        "mean_delta_total_return": _safe_mean([float(x) for x in d_ret_f]) if d_ret_f else None,
        "mean_delta_max_drawdown": _safe_mean([float(x) for x in d_dd_f]) if d_dd_f else None,
        "mean_delta_trade_count": _safe_mean([float(x) for x in d_tc_f]) if d_tc_f else None,
        "win_rate_by_total_return": win_rate,
        "drawdown_improve_rate": drawdown_improve_rate,
    }

    def _pct(x: float | None) -> str:
        if x is None:
            return "NA"
        return f"{x * 100:.2f}%"

    reason = (
        f"n={reason_metrics['n_ok_or_skipped']}/{reason_metrics['n_total']} windows; "
        f"valid_metrics={reason_metrics['n_valid_delta_total_return']}/{reason_metrics['n_total']}; "
        f"invalid_metrics={reason_metrics['n_invalid_delta_total_return']}/{reason_metrics['n_total']} "
        f"(coverage_min<30%={cov_buckets['lt_30pct']}, 30-60%={cov_buckets['p30_to_p60']}, >=60%={cov_buckets['ge_60pct']}, unknown={cov_buckets['unknown']}); "
        f"window_end={reason_metrics['window_end_min']}→{reason_metrics['window_end_max']}; "
        f"horizon_td={reason_metrics['eval_horizon_trading_days']}; "
        f"modes={reason_metrics['mode_a']}→{reason_metrics['mode_b']}; "
        f"mean_delta_total_return={_pct(reason_metrics['mean_delta_total_return'])}; "
        f"mean_delta_max_drawdown={_pct(reason_metrics['mean_delta_max_drawdown'])} (positive=drawdown_improved); "
        f"win_rate={_pct(reason_metrics['win_rate_by_total_return'])}"
    )

    return {
        "status": str(batch.get("status") or "ok"),
        "reason": reason,
        "reason_metrics": reason_metrics,
        "facts_only": True,
        "source": {
            "batch_last": "runtime_data/position_sizing_mode_offline_compare_batch_last.json",
            "batch_generated_at": batch.get("generated_at"),
        },
        "usage_contract": usage_contract,
    }


def _summarize_exit_policy_offline_compare_batch(*, batch: dict[str, Any]) -> dict[str, Any]:
    """
    人话：把 ExitPolicy 离线对照 batch_last.json 做成"周评审可读摘要"。
    只读本地文件，facts-only，不改生产。
    """

    fp = batch.get("inputs_fingerprint") if isinstance(batch.get("inputs_fingerprint"), dict) else {}
    fp_inputs = fp.get("inputs") if isinstance(fp.get("inputs"), dict) else {}
    hz = fp_inputs.get("eval_horizon_trading_days")
    ep_hz = fp_inputs.get("exit_policy_horizon_days")

    summary = batch.get("summary") if isinstance(batch.get("summary"), dict) else {}
    span = summary.get("window_ends_span") if isinstance(summary.get("window_ends_span"), dict) else {}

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


def _summarize_trader_style_from_offline_eval_last(*, offline_eval_last: dict[str, Any]) -> dict[str, Any]:
    """
    人话：用 offline_eval_last 的"事实指标"做一个最小风格快照，回答：
    - 谁更稳（回撤小/换手少）
    - 谁更激进（交易多/仓位更满）

    这是 Phase 2（风格互补）的最小落点：先把差异数字化，后续再谈"如何让风格更互补"。
    """

    res = offline_eval_last.get("results") if isinstance(offline_eval_last.get("results"), dict) else {}

    def _get_blk(trader: str, hz: int) -> dict[str, Any] | None:
        key = f"{trader}__{int(hz)}"
        blk = res.get(key) if isinstance(res.get(key), dict) else None
        return blk

    def _get_metrics(blk: dict[str, Any] | None) -> dict[str, Any]:
        if not isinstance(blk, dict):
            return {}
        cand = blk.get("candidate") if isinstance(blk.get("candidate"), dict) else {}
        m = cand.get("metrics") if isinstance(cand.get("metrics"), dict) else {}
        ed = cand.get("execution_diagnostics") if isinstance(cand.get("execution_diagnostics"), dict) else {}
        cost = ed.get("cost") if isinstance(ed.get("cost"), dict) else {}
        cash = ed.get("cash_utilization") if isinstance(ed.get("cash_utilization"), dict) else {}
        sigw = ed.get("signals_window") if isinstance(ed.get("signals_window"), dict) else {}
        return {
            "success": bool(m.get("success")),
            "total_return": m.get("total_return"),
            "max_drawdown": m.get("max_drawdown"),
            "volatility": m.get("volatility"),
            "sharpe_ratio": m.get("sharpe_ratio"),
            "trade_count": m.get("trade_count"),
            "portfolio_days": ed.get("portfolio_days"),
            "trade_days": ed.get("trade_days"),
            "idle_days": ed.get("idle_days"),
            "turnover": cost.get("turnover"),
            "fees_total": cost.get("fees_total"),
            "slippage_cost_abs": cost.get("slippage_cost_abs"),
            "avg_cash_ratio": cash.get("avg_cash_ratio"),
            "avg_nonzero_signal_count": sigw.get("avg_nonzero_count"),
            "avg_sum_target_position": sigw.get("avg_sum_target_position"),
        }

    traders = ["stable", "trend", "opportunistic", "explorer"]
    horizons = [5, 20, 60]
    by_trader: dict[str, Any] = {}

    for tr in traders:
        by_trader[tr] = {}
        for hz in horizons:
            blk = _get_blk(tr, hz)
            by_trader[tr][str(hz)] = _get_metrics(blk)

    # 简单数值化 reason：用 60 日窗口的 trade_count / avg_cash_ratio / avg_sum_target_position 看"激进/保守"。
    def _as_f(x: object) -> float | None:
        try:
            if x is None:
                return None
            return float(x)
        except (TypeError, ValueError, OverflowError):
            return None

    tc60 = {tr: _as_f(by_trader.get(tr, {}).get("60", {}).get("trade_count")) for tr in traders}
    cash60 = {tr: _as_f(by_trader.get(tr, {}).get("60", {}).get("avg_cash_ratio")) for tr in traders}
    pos60 = {tr: _as_f(by_trader.get(tr, {}).get("60", {}).get("avg_sum_target_position")) for tr in traders}

    def _rank_min(d: dict[str, float | None]) -> tuple[str, float] | None:
        xs = [(k, v) for (k, v) in d.items() if v is not None]
        if not xs:
            return None
        return min(xs, key=lambda x: x[1])

    def _rank_max(d: dict[str, float | None]) -> tuple[str, float] | None:
        xs = [(k, v) for (k, v) in d.items() if v is not None]
        if not xs:
            return None
        return max(xs, key=lambda x: x[1])

    tc_min = _rank_min(tc60)
    tc_max = _rank_max(tc60)
    cash_min = _rank_min(cash60)
    cash_max = _rank_max(cash60)
    pos_min = _rank_min(pos60)
    pos_max = _rank_max(pos60)

    reason_metrics = {
        "window_end": str(offline_eval_last.get("window_end") or ""),
        "traders": traders,
        "horizons": horizons,
        "trade_count_60": tc60,
        "avg_cash_ratio_60": cash60,
        "avg_sum_target_position_60": pos60,
        "trade_count_60_min": {"trader": tc_min[0], "value": tc_min[1]} if tc_min else None,
        "trade_count_60_max": {"trader": tc_max[0], "value": tc_max[1]} if tc_max else None,
        "avg_cash_ratio_60_min": {"trader": cash_min[0], "value": cash_min[1]} if cash_min else None,
        "avg_cash_ratio_60_max": {"trader": cash_max[0], "value": cash_max[1]} if cash_max else None,
        "avg_sum_target_position_60_min": {"trader": pos_min[0], "value": pos_min[1]} if pos_min else None,
        "avg_sum_target_position_60_max": {"trader": pos_max[0], "value": pos_max[1]} if pos_max else None,
    }

    reason = (
        f"window_end={reason_metrics['window_end']}; "
        f"trade_count_60[min={reason_metrics['trade_count_60_min']}, max={reason_metrics['trade_count_60_max']}]; "
        f"avg_cash_ratio_60[min={reason_metrics['avg_cash_ratio_60_min']}, max={reason_metrics['avg_cash_ratio_60_max']}]; "
        f"avg_sum_target_position_60[min={reason_metrics['avg_sum_target_position_60_min']}, max={reason_metrics['avg_sum_target_position_60_max']}]"
    )

    return {
        "status": "ok" if isinstance(res, dict) and res else "missing",
        "reason": reason,
        "reason_metrics": reason_metrics,
        "by_trader": by_trader,
        "facts_only": True,
        "note": "最小风格快照：用于 Phase 2 评审，不作为生产切换依据。",
    }


def generate_weekly_governance_review_report(
    *,
    policy_tuning_horizon_trading_days: int = 60,
    walk_forward_max_files: int = 80,
    write: bool = True,
    context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Generate weekly governance review SSOT (facts-only, monitoring-only)."""

    run_id = uuid.uuid4().hex[:12]
    generated_at = _utc_now_iso()
    ctx = dict(context or {})

    out: dict[str, Any] = {
        "run_id": f"weekly_governance_review_{run_id}",
        "generated_at": generated_at,
        "status": "ok",
        "inputs": {
            "policy_tuning_horizon_trading_days": int(policy_tuning_horizon_trading_days),
            "walk_forward_max_files": int(walk_forward_max_files),
            "context": ctx,
        },
        "artifacts": {},
        "results": {},
        "facts_only": True,
    }
    out["results"]["action_items"] = []  # structured reminders; monitoring-only

    # 1) MarketEnv->Trader 权重影响校准策略（monitoring-only）
    try:
        from zservices.trading.market_env_trader_weight_calibration_service import (
            OUT_LAST as POLICY_LAST,
            generate_market_env_trader_weight_policy_report,
        )

        pol = generate_market_env_trader_weight_policy_report(write=True)
        out["results"]["market_env_trader_weight_policy"] = {
            "status": str(pol.get("status") or ""),
            "window_end_latest": pol.get("window_end_latest"),
        }
        out["artifacts"]["market_env_trader_weight_policy_last"] = str(POLICY_LAST).replace(
            "\\", "/"
        )

        # Non-interactive reminder: when the system is in shadow mode and the calibrated policy
        # suggests a material weight shift for the latest environment bucket, emit an explicit action item.
        try:
            from config.unified_config_v2 import get_config_value

            mode_raw = get_config_value("trading_plan_generation.market_env_weight_policy_mode", "shadow")
            mode = str(mode_raw or "").lower().strip() or "shadow"
        except (AttributeError, ImportError, KeyError, TypeError, ValueError):
            mode = "shadow"

        try:
            # Re-read the policy SSOT (local only).
            p_obj = json.loads(Path(str(POLICY_LAST)).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            p_obj = None

        try:
            if (
                mode == "shadow"
                and isinstance(p_obj, dict)
                and str(p_obj.get("status") or "").lower() == "ok"
                and isinstance((p_obj.get("policy") or {}), dict)
            ):
                latest_ev = p_obj.get("market_env_latest") if isinstance(p_obj.get("market_env_latest"), dict) else {}
                env = str(latest_ev.get("environment") or "").strip() or "unknown"
                by_env = (p_obj.get("policy") or {}).get("by_environment") or {}
                bucket = by_env.get(env) if isinstance(by_env, dict) else None
                mult = (bucket.get("multipliers") if isinstance(bucket, dict) else None) if bucket else None
                traders = (bucket.get("traders") if isinstance(bucket, dict) else None) if bucket else None
                if isinstance(mult, dict) and mult:
                    # Candidate if at least one multiplier differs from 1.0 materially and has evidence.
                    eff = []
                    for tr, m in mult.items():
                        try:
                            mv = float(m)
                        except (TypeError, ValueError, OverflowError):
                            continue
                        try:
                            sc = int(((traders or {}).get(tr) or {}).get("sample_count") or 0) if isinstance(traders, dict) else 0
                        except (TypeError, ValueError, OverflowError):
                            sc = 0
                        if abs(mv - 1.0) >= 0.05 and sc >= 5:
                            eff.append(str(tr))
                    if eff:
                        item = {
                            "id": "market_env_weight_policy_apply_candidate",
                            "status": "ready_to_try_apply",
                            "mode_current": "shadow",
                            "environment": env,
                            "effective_traders": eff[:10],
                            "recommended_change": {
                                "ssot_key": "trading_plan_generation.market_env_weight_policy_mode",
                                "set_to": "apply",
                                "rollback_to": "off",
                            },
                            "evidence": {
                                "policy_last": str(POLICY_LAST).replace("\\", "/"),
                                "policy_window_end_latest": p_obj.get("window_end_latest"),
                                "policy_generated_at": p_obj.get("generated_at"),
                            },
                            "facts_only": True,
                            "note": "This is a reminder only. Apply affects default/team fused weights; per-trader plans remain unchanged.",
                        }
                        out["results"]["action_items"].append(item)
        except (AttributeError, KeyError, TypeError, ValueError, OverflowError) as exc:
            # Never fail governance report due to reminder logic.
            out["results"]["action_items"].append(
                {"id": "market_env_weight_policy_apply_candidate", "status": "error", "error": str(exc), "facts_only": True}
            )
    except WEEKLY_REVIEW_BEST_EFFORT_EXCEPTIONS as exc:
        out["status"] = "partial_error"
        out["results"]["market_env_trader_weight_policy"] = {"status": "error", "error": str(exc)}

    # 2) MarketEnv 验证闭环摘要（facts-only）
    try:
        from zservices.market_env.validation_report_service import (
            MARKET_ENV_VALIDATION_LAST_PATH,
            generate_market_env_validation_report,
        )

        market_env_validation = generate_market_env_validation_report(write=True)
        out["results"]["market_env_validation"] = {
            "status": str(market_env_validation.get("status") or ""),
            "summary": dict(market_env_validation.get("summary") or {}),
            "recommendations": list(market_env_validation.get("recommendations") or [])[:3],
            "facts_only": True,
        }
        out["artifacts"]["market_env_validation_last"] = str(MARKET_ENV_VALIDATION_LAST_PATH).replace("\\", "/")
        market_env_validation_artifacts = (
            market_env_validation.get("artifacts")
            if isinstance(market_env_validation.get("artifacts"), dict)
            else {}
        )
        if str(market_env_validation_artifacts.get("history") or "").strip():
            out["artifacts"]["market_env_validation_history"] = str(
                market_env_validation_artifacts.get("history")
            ).replace("\\", "/")
    except WEEKLY_REVIEW_BEST_EFFORT_EXCEPTIONS as exc:
        out["status"] = "partial_error"
        out["results"]["market_env_validation"] = {"status": "error", "error": str(exc), "facts_only": True}

    try:
        from zservices.sector.sector_validation_service import (
            SECTOR_ENV_VALIDATION_LAST_PATH,
            generate_sector_env_validation_report,
        )

        sector_env_validation = generate_sector_env_validation_report(write=True)
        out["results"]["sector_env_validation"] = {
            "status": str(sector_env_validation.get("status") or ""),
            "summary": dict(sector_env_validation.get("summary") or {}),
            "resonance_shadow_summary": dict(sector_env_validation.get("resonance_shadow_summary") or {}),
            "recommendations": list(sector_env_validation.get("recommendations") or [])[:3],
            "facts_only": True,
        }
        out["artifacts"]["sector_env_validation_last"] = str(SECTOR_ENV_VALIDATION_LAST_PATH).replace("\\", "/")
        sector_env_validation_artifacts = (
            sector_env_validation.get("artifacts") if isinstance(sector_env_validation.get("artifacts"), dict) else {}
        )
        if str(sector_env_validation_artifacts.get("history") or "").strip():
            out["artifacts"]["sector_env_validation_history"] = str(
                sector_env_validation_artifacts.get("history")
            ).replace("\\", "/")
    except WEEKLY_REVIEW_BEST_EFFORT_EXCEPTIONS as exc:
        out["status"] = "partial_error"
        out["results"]["sector_env_validation"] = {"status": "error", "error": str(exc), "facts_only": True}

    # 3) Walk-forward 治理统计（基于 offline_eval_history）
    try:
        from tools.diagnostics.walk_forward_governance_report import (
            OUT_LAST_JSON as WF_LAST_JSON,
            OUT_LAST_MD as WF_LAST_MD,
            generate_walk_forward_governance_report,
        )

        wf = generate_walk_forward_governance_report(
            max_files=int(walk_forward_max_files),
            write=True,
        )
        out["results"]["walk_forward_governance_report"] = {
            "status": str(wf.get("status") or ""),
            "windows_used": int(len((wf.get("walk_forward") or {}).get("windows") or []))
            if isinstance(wf, dict)
            else None,
        }
        out["artifacts"]["walk_forward_governance_report_last_json"] = str(WF_LAST_JSON).replace(
            "\\", "/"
        )
        out["artifacts"]["walk_forward_governance_report_last_md"] = str(WF_LAST_MD).replace(
            "\\", "/"
        )
    except WEEKLY_REVIEW_BEST_EFFORT_EXCEPTIONS as exc:
        out["status"] = "partial_error"
        out["results"]["walk_forward_governance_report"] = {"status": "error", "error": str(exc)}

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
        out["results"]["trading_policy_tuning_report"] = {
            "status": str(tp.get("status") or ""),
            "window_end": window_end,
            "best_candidate": (best.get("candidate") if isinstance(best, dict) else None),
        }
        out["artifacts"]["trading_policy_tuning_last"] = str(TP_TUNING_LAST).replace("\\", "/")
    except WEEKLY_REVIEW_BEST_EFFORT_EXCEPTIONS as exc:
        out["status"] = "partial_error"
        out["results"]["trading_policy_tuning_report"] = {"status": "error", "error": str(exc)}

    # 4.1) 市场广度三源交叉摘要（facts-only；只读展示，不参与门禁/调仓）
    try:
        market_breadth, market_breadth_path = _load_market_breadth_daily_snapshot(window_end=window_end)
        out["results"]["market_breadth_crosscheck"] = _build_market_breadth_crosscheck_summary(
            market_breadth=market_breadth,
            source_path=market_breadth_path,
        )
        if market_breadth_path:
            out["artifacts"]["market_breadth_daily"] = str(market_breadth_path).replace("\\", "/")
        sector_env = out["results"].get("sector_env_validation")
        sector_resonance = (
            sector_env.get("resonance_shadow_summary")
            if isinstance(sector_env, dict) and isinstance(sector_env.get("resonance_shadow_summary"), dict)
            else {}
        )
        out["results"]["stable_env_shadow_summary"] = build_stable_env_shadow_summary(
            market_breadth_crosscheck=out["results"].get("market_breadth_crosscheck"),
            sector_resonance_shadow=sector_resonance,
            market_breadth_source_path=market_breadth_path,
            sector_resonance_source_path=out["artifacts"].get("sector_env_validation_last"),
        )
    except WEEKLY_REVIEW_BEST_EFFORT_EXCEPTIONS as exc:
        out["status"] = "partial_error"
        out["results"]["market_breadth_crosscheck"] = {
            "status": "error",
            "error": str(exc),
            "facts_only": True,
            "no_behavior_change": True,
        }
        out["results"]["stable_env_shadow_summary"] = {
            "status": "error",
            "error": str(exc),
            "facts_only": True,
            "no_behavior_change": True,
        }

    # 5) Team/default 权重策略对照摘要（A4；facts-only）
    #
    # Source-of-truth: trading_plan_offline_eval_last.json 里对 window_end 的计划诊断快照。
    # 目的：让 UI/人无需再造回测工具，就能看到 off vs shadow/apply 的证据与切换指引。
    try:
        off_last = RUNTIME_DIR / "trading_plan_offline_eval_last.json"
        out["artifacts"]["trading_plan_offline_eval_last"] = str(off_last).replace("\\", "/")
        snap: dict[str, Any] | None = None
        if off_last.exists():
            obj = json.loads(off_last.read_text(encoding="utf-8"))
            if isinstance(obj, dict):
                inp = obj.get("inputs") if isinstance(obj.get("inputs"), dict) else {}
                snap = inp.get("team_arbitration_weight_policy_compare") if isinstance(inp, dict) else None
        out["results"]["team_arbitration_weight_policy_compare"] = (
            snap
            if isinstance(snap, dict)
            else {"status": "missing", "reason": "offline_eval_last_missing_or_no_snapshot", "facts_only": True}
        )
    except (OSError, json.JSONDecodeError, TypeError, ValueError, AttributeError) as exc:
        out["status"] = "partial_error"
        out["results"]["team_arbitration_weight_policy_compare"] = {
            "status": "error",
            "error": str(exc),
            "facts_only": True,
        }

    # 6) PositionSizing 模式对照摘要（fix-RL-1 Phase 1.5/2 的证据链；facts-only）
    #    Source-of-truth: runtime_data/position_sizing_mode_offline_compare_batch_last.json
    try:
        batch_last = RUNTIME_DIR / "position_sizing_mode_offline_compare_batch_last.json"
        out["artifacts"]["position_sizing_mode_offline_compare_batch_last"] = str(batch_last).replace("\\", "/")
        refresh_summary = _refresh_position_sizing_mode_compare_for_weekly_review(current_window_end=window_end) if window_end else {
            "status": "skipped",
            "reason": "missing_window_end_for_weekly_compare",
            "facts_only": True,
        }
        out["results"]["position_sizing_mode_compare_refresh"] = dict(refresh_summary)
        b = _try_read_json(batch_last)
        if isinstance(b, dict):
            out["results"]["position_sizing_mode_offline_compare_batch"] = _summarize_position_sizing_mode_compare_batch(batch=b)
        else:
            out["results"]["position_sizing_mode_offline_compare_batch"] = {
                "status": "missing",
                "reason": "batch_last_missing_or_invalid_json",
                "facts_only": True,
            }
    except WEEKLY_REVIEW_BEST_EFFORT_EXCEPTIONS as exc:
        out["status"] = "partial_error"
        out["results"]["position_sizing_mode_offline_compare_batch"] = {
            "status": "error",
            "error": str(exc),
            "facts_only": True,
        }

    # 6.1) PositionSizing 模式自动选择策略（fix-RL-1 建议2；facts-only）
    #      Source-of-truth: compare_batch_last + objective(gate) -> policy SSOT。
    try:
        from zservices.trading.position_sizing_mode_policy_service import (
            OUT_LAST as PS_POLICY_LAST,
            generate_position_sizing_mode_policy_report,
        )

        previous_policy = _try_read_json(PS_POLICY_LAST)
        pol = generate_position_sizing_mode_policy_report(
            compare_batch_last_path=str(batch_last).replace("\\", "/"),
            write=True,
            context={"source": "weekly_governance_review"},
        )
        policy_summary = {
            "status": str(pol.get("status") or ""),
            "mode_selected": ((pol.get("decision") or {}).get("mode_selected") if isinstance(pol.get("decision"), dict) else None),
            "reason": ((pol.get("decision") or {}).get("reason_human") if isinstance(pol.get("decision"), dict) else None),
            "reason_metrics": ((pol.get("decision") or {}).get("reason_metrics") if isinstance(pol.get("decision"), dict) else None),
            "usage_contract": (
                dict(pol.get("usage_contract"))
                if isinstance(pol.get("usage_contract"), dict)
                else {
                    "result_usage_scope": "position_sizing_mode_auto_policy_only",
                    "current_promote_guidance": "not_general_current_promote_evidence",
                    "facts_only": True,
                }
            ),
            "facts_only": True,
        }
        out["results"]["position_sizing_mode_policy"] = policy_summary
        out["artifacts"]["position_sizing_mode_policy_last"] = str(PS_POLICY_LAST).replace("\\", "/")
        auto_review = _build_position_sizing_auto_review_summary(
            refresh_summary=(out["results"].get("position_sizing_mode_compare_refresh") if isinstance(out.get("results"), dict) else None),
            policy_summary=policy_summary,
            previous_policy=previous_policy,
        )
        out["results"]["position_sizing_auto_review"] = auto_review
        if window_end:
            out["results"]["position_sizing_auto_review_alert"] = _emit_position_sizing_auto_review_alert(
                window_end=window_end,
                auto_review=auto_review,
            )
    except WEEKLY_REVIEW_BEST_EFFORT_EXCEPTIONS as exc:
        out["status"] = "partial_error"
        out["results"]["position_sizing_mode_policy"] = {"status": "error", "error": str(exc), "facts_only": True}
        out["results"]["position_sizing_auto_review"] = {"status": "error", "error": str(exc), "facts_only": True}

    # 6.2) ExitPolicy 离线对照 batch 摘要（fix-RL-1 Phase 1 验收证据；facts-only）
    #      Source-of-truth: runtime_data/exit_policy_offline_compare_batch_last.json
    try:
        ep_batch_last = RUNTIME_DIR / "exit_policy_offline_compare_batch_last.json"
        out["artifacts"]["exit_policy_offline_compare_batch_last"] = str(ep_batch_last).replace("\\", "/")
        b = _try_read_json(ep_batch_last)
        if isinstance(b, dict):
            out["results"]["exit_policy_offline_compare_batch"] = _summarize_exit_policy_offline_compare_batch(batch=b)
        else:
            out["results"]["exit_policy_offline_compare_batch"] = {
                "status": "missing",
                "reason": "batch_last_missing_or_invalid_json",
                "facts_only": True,
            }
    except WEEKLY_REVIEW_BEST_EFFORT_EXCEPTIONS as exc:
        out["status"] = "partial_error"
        out["results"]["exit_policy_offline_compare_batch"] = {"status": "error", "error": str(exc), "facts_only": True}

    # 7) Trader 风格快照（fix-RL-1 Phase 2 证据链；facts-only）
    #    Source-of-truth: runtime_data/trading_plan_offline_eval_last.json（由 offline_eval 生成）
    try:
        off_last = RUNTIME_DIR / "trading_plan_offline_eval_last.json"
        obj = _try_read_json(off_last)
        out["results"]["trader_style_snapshot"] = (
            _summarize_trader_style_from_offline_eval_last(offline_eval_last=obj) if isinstance(obj, dict) else {"status": "missing", "reason": "offline_eval_last_missing", "facts_only": True}
        )
    except (OSError, json.JSONDecodeError, TypeError, ValueError, AttributeError) as exc:
        out["status"] = "partial_error"
        out["results"]["trader_style_snapshot"] = {"status": "error", "error": str(exc), "facts_only": True}

    # Stable top-level window_end for indexing/history file name.
    out["window_end"] = window_end or ""

    if write:
        OUT_HIST_DIR.mkdir(parents=True, exist_ok=True)
        hist_path = OUT_HIST_DIR / f"{(out.get('window_end') or 'unknown')}_{run_id}_weekly_governance_review.json"
        out["artifacts"]["weekly_governance_review_last"] = str(OUT_LAST).replace("\\", "/")
        out["artifacts"]["weekly_governance_review_history"] = str(hist_path).replace("\\", "/")
        # Ensure the persisted SSOT includes the artifact pointers.
        _safe_write_json(OUT_LAST, out)
        _safe_write_json(hist_path, out)

    return out


__all__ = [
    "OUT_LAST",
    "OUT_HIST_DIR",
    "generate_weekly_governance_review_report",
]
