#!/usr/bin/env python3
"""
文件路径：zservices/trading/phase0_offline_compare_service.py
文件名：phase0_offline_compare_service.py
文件职责：Phase 0 离线对照 canonical service（facts-only）：生成两套计划（Phase0 off vs enforce），并对比离线评估指标。

我们想做什么（目标）：
- 用同一份本地 SSOT 数据，把“开/关 Phase0（PositionSizer + RebalanceScheduler）”的收益差异数字化落盘，
  避免拍脑袋启用“分批/仓位 cap”。

为什么要做（贴近炒股赚钱）：
- Phase0 的目的不是花活，而是：降低换手与成本、减少冲动全仓导致的回撤；但如果做错也可能拖累收益，
  所以必须用统一 offline_eval 口径做消融对照。

做完如何判断有没有用（验收）：
- 报告里必须给出：回测窗口（window_start/window_end/交易日数）、扣费后收益(total_return)、最大回撤(max_drawdown)、交易次数(trade_count)，
  以及 on-off 的差值（delta_*）；并写清“cap/分批”在 window_end 当天到底是否真的生效（诊断字段）。
"""

from __future__ import annotations

import argparse
import json
import sys
import uuid
from collections.abc import Mapping
from datetime import date, datetime, timezone
from pathlib import Path
from typing import TypeAlias

from zservices.trading.calendar_service import get_calendar_service
from zservices.trading.trading_plan_generation_service import (
    build_trading_plan_generation_config_with_overrides,
    generate_trading_plan_for_date,
)
from zservices.trading.trading_plan_offline_evaluation_service import (
    generate_trading_plan_offline_evaluation_report,
)

RUNTIME_DIR = Path("runtime_data")
OUT_LAST = RUNTIME_DIR / "phase0_offline_compare_last.json"
OUT_HIST_DIR = RUNTIME_DIR / "phase0_offline_compare_history"
JsonDict: TypeAlias = dict[str, object]
JsonList: TypeAlias = list[object]


def _compare_usage_contract(*, compare_name: str) -> JsonDict:
    return {
        "result_usage_scope": "historical_attribution_only",
        "current_promote_guidance": "not_valid_for_current_promote_without_formal_current_pair",
        "usage_note": (
            f"{compare_name} 默认只回答历史归因/反事实对照，不直接构成当前生产更优证据；"
            "若后续要用于当前实施判断，必须附 formal-current 或 current-aligned replay 结果。"
        ),
        "facts_only": True,
    }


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
        return obj if isinstance(obj, dict) else None
    except (OSError, json.JSONDecodeError, TypeError, ValueError, AttributeError):
        return None


def _dict_or_empty(value: object) -> JsonDict:
    return dict(value) if isinstance(value, dict) else {}


def _list_or_empty(value: object) -> JsonList:
    return list(value) if isinstance(value, list) else []


def _coerce_float(value: object) -> float | None:
    if value is None or value == "":
        return None
    try:
        if isinstance(value, str | bytes | bytearray):
            return float(value)
        if hasattr(value, "__float__"):
            return float(value)
        if hasattr(value, "__index__"):
            return float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return None


def _to_float(value: object, default: float = 0.0) -> float:
    coerced = _coerce_float(value)
    return float(default) if coerced is None else float(coerced)


def _to_int(value: object, default: int = 0) -> int:
    try:
        if isinstance(value, str | bytes | bytearray):
            return int(value)
        if isinstance(value, int):
            return int(value)
        if isinstance(value, float):
            return int(value)
    except (TypeError, ValueError, OverflowError):
        return int(default)
    return int(default)


def _try_float(v: object) -> float | None:
    return _coerce_float(v)


def _parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser()
    ap.add_argument("--window-end", required=True, help="YYYY-MM-DD (must have stock_selection_history snapshot)")
    ap.add_argument("--eval-horizon-trading-days", type=int, default=60, help="offline-eval window length (trading days)")
    ap.add_argument("--snapshot-root", default="runtime_data/stock_selection_history")
    ap.add_argument(
        "--account-snapshot-root",
        default=None,
        help="研究 compare 可选：隔离账户快照根目录（accounting 或 account_snapshot_history）；默认只读正式账户快照",
    )
    ap.add_argument("--plan-root-off", default="reports/phase0_compare/plans_off")
    ap.add_argument("--plan-root-on", default="reports/phase0_compare/plans_on")
    ap.add_argument("--overwrite-plans", action="store_true", help="overwrite existing plan files under plan roots")
    ap.add_argument(
        "--skip-plan-generation",
        action="store_true",
        help="只复用已有隔离计划并运行 offline_eval；不得与 --overwrite-plans 同用",
    )
    ap.add_argument(
        "--max-plan-build-count",
        type=int,
        default=40,
        help="不显式允许长跑时，最多允许新生成的 A/B 计划文件数",
    )
    ap.add_argument(
        "--allow-long-plan-rebuild",
        action="store_true",
        help="允许超过 --max-plan-build-count 的长 I/O 计划生成",
    )
    ap.add_argument(
        "--max-trade-fraction-per-day",
        type=float,
        default=0.5,
        help="RebalanceScheduler 每日最多推进比例（0~1）",
    )
    ap.add_argument(
        "--target-gross-exposure-off",
        type=float,
        default=None,
        help="总暴露预算单变量对照：off 侧 0~1；必须与 on 侧同时传入",
    )
    ap.add_argument(
        "--target-gross-exposure-on",
        type=float,
        default=None,
        help="总暴露预算单变量对照：on 侧 0~1；必须与 off 侧同时传入",
    )
    ap.add_argument("--position-sizing-mode-off", default=None)
    ap.add_argument("--position-sizing-mode-on", default=None)
    ap.add_argument("--position-sizing-apply-mode-off", default=None)
    ap.add_argument("--position-sizing-apply-mode-on", default=None)
    ap.add_argument("--rebalance-scheduler-mode-off", default=None)
    ap.add_argument("--rebalance-scheduler-mode-on", default=None)
    ap.add_argument("--rebalance-scheduler-apply-mode-off", default=None)
    ap.add_argument("--rebalance-scheduler-apply-mode-on", default=None)
    return ap.parse_args()


def _plan_path_for(plan_root: Path, *, day: str) -> Path:
    from zservices.trading.trading_plan_generation_shared import plan_path_for

    return Path(plan_path_for((plan_root / str(day)).as_posix(), None))


def _snapshot_path_for(snapshot_root: Path, *, day: str) -> Path:
    return snapshot_root / f"{str(day)}_stock_selection_by_trader.json"


def _resolve_account_snapshot_history_dir(account_snapshot_root: str | Path | None) -> Path | None:
    text = str(account_snapshot_root or "").strip()
    if not text:
        return None
    root = Path(text)
    if root.name == "account_snapshot_history":
        return root
    if root.name == "accounting":
        return root / "account_snapshot_history"
    candidate = root / "account_snapshot_history"
    return candidate if candidate.exists() else root


def snapshot_has_effective_account_context(snapshot: Mapping[str, object]) -> bool:
    cash = _to_float(snapshot.get("cash"))
    total_value = _to_float(snapshot.get("current_portfolio_value"))
    positions = _dict_or_empty(snapshot.get("positions"))
    has_position = False
    for row in positions.values():
        try:
            if isinstance(row, dict):
                row_payload = _dict_or_empty(row)
                qty = max(
                    _to_float(row_payload.get("shares")),
                    _to_float(row_payload.get("shares_total")),
                )
            else:
                qty = _to_float(row)
        except (TypeError, ValueError, OverflowError):
            qty = 0.0
        if qty > 0.0:
            has_position = True
            break
    return bool(cash > 0.0 or total_value > 0.0 or has_position)


def _build_compare_account_config_from_snapshot(
    *, snapshot: Mapping[str, object], source: str, research_root: str | Path | None = None
) -> JsonDict:
    cash = _to_float(snapshot.get("cash"))
    total_value = _to_float(snapshot.get("current_portfolio_value"))
    positions = _dict_or_empty(snapshot.get("positions"))
    out: JsonDict = {
        "as_of_date": str(snapshot.get("as_of_date") or ""),
        "timezone": str(snapshot.get("timezone") or "Asia/Shanghai"),
        "source": str(source),
        # Offline compare accounts are research inputs.  Keep the identity
        # explicit so team-fact writers never have to infer isolation from a
        # source-path spelling.
        "research_only": True,
        "research_root": str(research_root or "").replace("\\", "/"),
        "research_account_identity": {
            "source": "offline_compare_account_snapshot",
            "lane_id": "compare",
            "epoch_id": f"offline_compare:{source}",
            "as_of_date": str(snapshot.get("as_of_date") or ""),
            "research_only": True,
        },
        "positions_schema_version": "account_positions_v1",
        "total_value": float(total_value),
        "cash": float(cash),
        "available_cash": float(cash),
        "positions": dict(positions),
        "seats": _dict_or_empty(snapshot.get("seats")),
        "risk_inputs": {
            "current_portfolio_value": _to_float(snapshot.get("current_portfolio_value")),
            "peak_portfolio_value": _to_float(snapshot.get("peak_portfolio_value")),
            "day_start_portfolio_value": _to_float(snapshot.get("day_start_portfolio_value")),
            "intraday_peak_portfolio_value": _to_float(snapshot.get("intraday_peak_portfolio_value")),
        },
    }
    return out


def try_build_compare_account_config(
    *, day: str, account_snapshot_root: str | Path | None = None,
    research_root: str | Path | None = None,
) -> JsonDict:
    hist_dir = _resolve_account_snapshot_history_dir(account_snapshot_root)
    if hist_dir is not None:
        snap = _try_read_json(hist_dir / f"{str(day)}_account_snapshot.json")
        if not isinstance(snap, dict):
            return {}
        if str(snap.get("status") or "").lower() != "ok":
            return {}
        if not snapshot_has_effective_account_context(snap):
            return {}
        return _build_compare_account_config_from_snapshot(
            snapshot=snap,
            source=f"isolated_account_snapshot_root({hist_dir.as_posix()})",
            research_root=research_root,
        )
    try:
        from zservices.accounting.account_snapshot_service import AccountSnapshotService

        snapshot_service = AccountSnapshotService()
        history_path = snapshot_service.paths.snapshot_history_path(as_of_date=str(day))
        snap = _try_read_json(history_path)
        if not isinstance(snap, dict):
            return {}
        if str(snap.get("status") or "").lower() != "ok":
            return {}
        if not snapshot_has_effective_account_context(snap):
            return {}
        provenance_failure = snapshot_service.validate_snapshot_provenance(
            snapshot=snap,
            as_of_date=str(day),
            require_provenance=True,
        )
        if provenance_failure:
            return {}
        return _build_compare_account_config_from_snapshot(
            snapshot=snap,
            source=f"formal_account_snapshot_history_readonly({history_path.as_posix()})",
            research_root=research_root,
        )
    except (ImportError, RuntimeError, OSError, TypeError, ValueError, AttributeError):
        return {}


def _is_path_equal_or_under(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def _validate_phase0_compare_plan_roots(*, plan_root_off: Path, plan_root_on: Path) -> JsonDict:
    protected_roots = {
        "formal_trading_plan_root": Path("reports/trader_plans").resolve(),
        "formal_accounting_root": Path("runtime_data/accounting").resolve(),
    }
    for param_name, plan_root in {
        "plan_root_off": plan_root_off.resolve(),
        "plan_root_on": plan_root_on.resolve(),
    }.items():
        for root_name, root in protected_roots.items():
            if _is_path_equal_or_under(plan_root, root):
                return {
                    "ok": False,
                    "status": "error",
                    "reason": "phase0_compare_plan_root_points_to_formal_root",
                    "parameter": param_name,
                    "protected_root": root_name,
                    "plan_root": str(plan_root).replace("\\", "/"),
                    "formal_root": str(root).replace("\\", "/"),
                    "facts_only": True,
                }
    return {"ok": True, "facts_only": True}


def extract_metrics(rep: Mapping[str, object], *, trader_key: str) -> JsonDict:
    res = _dict_or_empty(rep.get("results"))
    blk = _dict_or_empty(res.get(trader_key))
    cand = _dict_or_empty(blk.get("candidate"))
    m = _dict_or_empty(cand.get("metrics"))
    exec_diag = _dict_or_empty(cand.get("execution_diagnostics"))
    cost = _dict_or_empty(exec_diag.get("cost"))
    cash_util = _dict_or_empty(exec_diag.get("cash_utilization"))
    orders = _dict_or_empty(exec_diag.get("orders"))
    return {
        "success": bool(m.get("success")),
        "total_return": m.get("total_return"),
        "max_drawdown": m.get("max_drawdown"),
        "sharpe_ratio": m.get("sharpe_ratio"),
        "volatility": m.get("volatility"),
        "trade_count": m.get("trade_count"),
        "trade_days": exec_diag.get("trade_days"),
        "idle_days": exec_diag.get("idle_days"),
        "turnover": cost.get("turnover"),
        "fees_total": cost.get("fees_total"),
        "slippage_cost_abs": cost.get("slippage_cost_abs"),
        "buy_trades": cost.get("buy_trades"),
        "sell_trades": cost.get("sell_trades"),
        "orders_total": orders.get("total"),
        "orders_filled": orders.get("filled"),
        "orders_rejected": orders.get("rejected"),
        "avg_cash_ratio": cash_util.get("avg_cash_ratio"),
        "avg_invested_ratio": cash_util.get("avg_invested_ratio"),
        "plan_coverage_ratio": blk.get("plan_coverage_ratio"),
        "window_start": blk.get("window_start"),
        "window_end": blk.get("window_end"),
        "plan_missing_days_count": blk.get("plan_missing_days_count"),
    }


def resolve_side_config(
    *,
    side: str,
    position_sizing_mode: str | None,
    position_sizing_apply_mode: str | None,
    rebalance_scheduler_mode: str | None,
    rebalance_scheduler_apply_mode: str | None,
) -> dict[str, str]:
    """Keep legacy Phase0 defaults while allowing explicit A/B research overrides."""
    legacy_off = str(side) == "off"
    ps_mode_default = "off" if legacy_off else "kelly_cap_only"
    ps_apply_default = "shadow" if legacy_off else "enforce"
    rs_mode_default = "off" if legacy_off else "static_urgency_v1"
    rs_apply_default = "shadow" if legacy_off else "enforce"
    return {
        "position_sizing_mode_requested": str(position_sizing_mode or ps_mode_default).strip(),
        "position_sizing_apply_mode_requested": str(position_sizing_apply_mode or ps_apply_default).strip(),
        "rebalance_scheduler_mode_requested": str(rebalance_scheduler_mode or rs_mode_default).strip(),
        "rebalance_scheduler_apply_mode_requested": str(
            rebalance_scheduler_apply_mode or rs_apply_default
        ).strip(),
    }


def resolve_gross_exposure_compare(
    *,
    target_gross_exposure_off: float | None,
    target_gross_exposure_on: float | None,
    side_cfg_off: Mapping[str, object],
    side_cfg_on: Mapping[str, object],
    default_target_gross_exposure: float,
) -> JsonDict:
    """Validate the explicit one-variable budget compare before plan generation."""
    if target_gross_exposure_off is None and target_gross_exposure_on is None:
        return {
            "comparison_scope": "phase0_modules",
            "target_gross_exposure_off": float(default_target_gross_exposure),
            "target_gross_exposure_on": float(default_target_gross_exposure),
            "single_variable_guard": "not_requested",
        }
    if target_gross_exposure_off is None or target_gross_exposure_on is None:
        raise ValueError("gross_exposure_compare_requires_both_sides")
    off = float(target_gross_exposure_off)
    on = float(target_gross_exposure_on)
    if not 0.0 <= off <= 1.0 or not 0.0 <= on <= 1.0:
        raise ValueError("gross_exposure_compare_target_out_of_range_0_1")
    if abs(off - on) <= 1e-12:
        raise ValueError("gross_exposure_compare_requires_distinct_targets")
    if dict(side_cfg_off) != dict(side_cfg_on):
        raise ValueError("gross_exposure_compare_requires_identical_phase0_side_configs")
    return {
        "comparison_scope": "target_gross_exposure_only",
        "target_gross_exposure_off": float(off),
        "target_gross_exposure_on": float(on),
        "single_variable_guard": "position_sizing_and_rebalance_scheduler_identical",
    }


def _delta(a: object, b: object) -> float | None:
    a_f = _coerce_float(a)
    b_f = _coerce_float(b)
    if a_f is None or b_f is None:
        return None
    return float(b_f) - float(a_f)


def _summarize_rebalance_scheduler_diag(rs: Mapping[str, object] | None) -> JsonDict | None:
    if not isinstance(rs, dict):
        return None
    per = _dict_or_empty(rs.get("per_symbol"))
    nonzero = 0
    total_abs_sched = 0.0
    total_abs_desired = 0.0
    for _sym, row in per.items():
        if not isinstance(row, dict):
            continue
        try:
            row_payload = _dict_or_empty(row)
            d = _to_float(
                row_payload.get("desired_delta_position", row_payload.get("desired_delta"))
            )
            s = _to_float(row_payload.get("scheduled_delta_today"))
        except (TypeError, ValueError, OverflowError):
            continue
        total_abs_desired += abs(d)
        total_abs_sched += abs(s)
        if abs(s) > 1e-9:
            nonzero += 1
    return {
        "status": rs.get("status"),
        "reason": rs.get("reason"),
        "mode_requested": rs.get("mode_requested"),
        "mode_effective": rs.get("mode_effective"),
        "apply_mode_requested": rs.get("apply_mode_requested"),
        "apply_mode_effective": rs.get("apply_mode_effective"),
        "scheduled_nonzero_symbols_count": int(nonzero),
        "per_symbol_count": int(len(per)),
        "total_abs_desired_delta": float(total_abs_desired),
        "total_abs_scheduled_delta": float(total_abs_sched),
        "scheduled_vs_desired_ratio": float(total_abs_sched / total_abs_desired)
        if total_abs_desired > 1e-12
        else None,
    }


def _rebalance_scheduler_ab_diff(
    *,
    off_rs: Mapping[str, object] | None,
    on_rs: Mapping[str, object] | None,
) -> JsonDict:
    off_per = _dict_or_empty(off_rs.get("per_symbol") if isinstance(off_rs, dict) else None)
    on_per = _dict_or_empty(on_rs.get("per_symbol") if isinstance(on_rs, dict) else None)
    symbols = sorted({str(x) for x in off_per.keys()} | {str(x) for x in on_per.keys()})
    scheduled_target_diff_count = 0
    scheduled_delta_diff_count = 0
    total_abs_scheduled_target_diff = 0.0
    total_abs_scheduled_delta_diff = 0.0
    max_abs_scheduled_target_diff = 0.0
    max_abs_scheduled_delta_diff = 0.0
    for sym in symbols:
        off_row = _dict_or_empty(off_per.get(sym))
        on_row = _dict_or_empty(on_per.get(sym))
        off_target = _try_float(off_row.get("scheduled_target_today"))
        on_target = _try_float(on_row.get("scheduled_target_today"))
        off_delta = _try_float(off_row.get("scheduled_delta_today"))
        on_delta = _try_float(on_row.get("scheduled_delta_today"))
        target_diff = abs(float(on_target or 0.0) - float(off_target or 0.0))
        delta_diff = abs(float(on_delta or 0.0) - float(off_delta or 0.0))
        total_abs_scheduled_target_diff += float(target_diff)
        total_abs_scheduled_delta_diff += float(delta_diff)
        max_abs_scheduled_target_diff = max(max_abs_scheduled_target_diff, float(target_diff))
        max_abs_scheduled_delta_diff = max(max_abs_scheduled_delta_diff, float(delta_diff))
        if target_diff > 1e-9:
            scheduled_target_diff_count += 1
        if delta_diff > 1e-9:
            scheduled_delta_diff_count += 1
    return {
        "symbol_union_count": int(len(symbols)),
        "scheduled_target_diff_count": int(scheduled_target_diff_count),
        "scheduled_delta_diff_count": int(scheduled_delta_diff_count),
        "total_abs_scheduled_target_diff": float(total_abs_scheduled_target_diff),
        "total_abs_scheduled_delta_diff": float(total_abs_scheduled_delta_diff),
        "max_abs_scheduled_target_diff": float(max_abs_scheduled_target_diff),
        "max_abs_scheduled_delta_diff": float(max_abs_scheduled_delta_diff),
    }


def _order_value_by_symbol(plan: Mapping[str, object]) -> dict[str, float]:
    tp = _dict_or_empty(plan.get("trading_plan"))
    orders = _list_or_empty(tp.get("orders"))
    out: dict[str, float] = {}
    for order in orders:
        if not isinstance(order, dict):
            continue
        sym = str(order.get("symbol") or "").strip()
        if not sym:
            continue
        value = _try_float(order.get("value"))
        if value is None:
            continue
        action = str(order.get("action") or order.get("action_type") or "").strip().lower()
        signed_value = -float(value) if action in {"sell", "reduce"} else float(value)
        out[sym] = float(out.get(sym, 0.0)) + float(signed_value)
    return out


def _order_ab_diff(*, off_plan: Mapping[str, object], on_plan: Mapping[str, object]) -> JsonDict:
    off_values = _order_value_by_symbol(off_plan)
    on_values = _order_value_by_symbol(on_plan)
    symbols = sorted(set(off_values) | set(on_values))
    diff_count = 0
    total_abs_value_diff = 0.0
    max_abs_value_diff = 0.0
    for sym in symbols:
        diff = abs(float(on_values.get(sym, 0.0)) - float(off_values.get(sym, 0.0)))
        total_abs_value_diff += float(diff)
        max_abs_value_diff = max(max_abs_value_diff, float(diff))
        if diff > 1e-9:
            diff_count += 1
    return {
        "off_order_count": int(len(off_values)),
        "on_order_count": int(len(on_values)),
        "symbol_union_count": int(len(symbols)),
        "order_value_diff_count": int(diff_count),
        "total_abs_order_value_diff": float(total_abs_value_diff),
        "max_abs_order_value_diff": float(max_abs_value_diff),
    }


def assess_phase0_compare_quality(
    *,
    metrics_off: Mapping[str, object],
    metrics_on: Mapping[str, object],
    effects: Mapping[str, object],
    requested_rebalance_mode_on: str,
    comparison_scope: str = "phase0_modules",
) -> JsonDict:
    reasons: list[str] = []
    auxiliary_reasons: list[str] = []
    required_metric_fields = [
        "total_return",
        "max_drawdown",
        "trade_count",
        "turnover",
        "fees_total",
        "slippage_cost_abs",
    ]
    for side, metrics in (("off", metrics_off), ("on", metrics_on)):
        if metrics.get("success") is not True:
            reasons.append(f"{side}_metrics_not_success")
        if metrics.get("plan_coverage_ratio") != 1.0:
            reasons.append(f"{side}_plan_coverage_not_full")
        for field in required_metric_fields:
            if metrics.get(field) is None:
                reasons.append(f"{side}_{field}_missing")
        trade_count = _coerce_float(metrics.get("trade_count"))
        if trade_count is None:
            reasons.append(f"{side}_trade_count_invalid")
        elif trade_count <= 0.0:
            reasons.append(f"{side}_trade_count_zero")

    scope = str(comparison_scope or "phase0_modules")
    rb_on = _dict_or_empty(effects.get("rebalance_scheduler_on") or effects.get("rebalance_scheduler"))
    requested_on = str(requested_rebalance_mode_on or "").strip()
    scheduler_ab_useful = False
    downstream_order_diff_observable = False
    if scope == "target_gross_exposure_only":
        gross_off = _dict_or_empty(effects.get("gross_exposure_budget_off"))
        gross_on = _dict_or_empty(effects.get("gross_exposure_budget_on"))
        if not gross_off or not gross_on:
            reasons.append("gross_exposure_budget_diagnostics_missing")
        order_diff = _dict_or_empty(effects.get("order_ab_diff"))
        downstream_order_diff_observable = _to_float(order_diff.get("total_abs_order_value_diff")) > 1e-9
        if not downstream_order_diff_observable:
            auxiliary_reasons.append("window_end_orders_no_diff_after_lot_cash_filters")
    else:
        if requested_on and str(rb_on.get("mode_effective") or "") != requested_on:
            reasons.append("rebalance_scheduler_on_not_effective_requested_mode")
        if str(rb_on.get("apply_mode_effective") or "") != "enforce":
            reasons.append("rebalance_scheduler_on_not_enforced")

        rb_diff = _dict_or_empty(effects.get("rebalance_scheduler_ab_diff"))
        scheduled_target_diff = _to_float(rb_diff.get("total_abs_scheduled_target_diff"))
        scheduled_delta_diff = _to_float(rb_diff.get("total_abs_scheduled_delta_diff"))
        if scheduled_target_diff <= 1e-9 and scheduled_delta_diff <= 1e-9:
            reasons.append("rebalance_scheduler_window_end_schedule_no_diff")

        order_diff = _dict_or_empty(effects.get("order_ab_diff"))
        downstream_order_diff_observable = _to_float(order_diff.get("total_abs_order_value_diff")) > 1e-9
        if not downstream_order_diff_observable:
            auxiliary_reasons.append("window_end_orders_no_diff_after_lot_cash_filters")

    metrics_valid = not any(
        x.endswith("_metrics_not_success")
        or x.endswith("_plan_coverage_not_full")
        or x.endswith("_missing")
        or x.endswith("_trade_count_zero")
        or x.endswith("_trade_count_invalid")
        for x in reasons
    )
    if scope == "target_gross_exposure_only":
        comparison_useful = bool(metrics_valid and "gross_exposure_budget_diagnostics_missing" not in reasons)
    else:
        scheduler_ab_useful = metrics_valid and not any(
            x
            in {
                "rebalance_scheduler_on_not_effective_requested_mode",
                "rebalance_scheduler_on_not_enforced",
                "rebalance_scheduler_window_end_schedule_no_diff",
            }
            for x in reasons
        )
        comparison_useful = bool(scheduler_ab_useful)
    return {
        "metrics_valid": bool(metrics_valid),
        "scheduler_ab_useful": bool(scheduler_ab_useful),
        "comparison_scope": scope,
        "comparison_useful": bool(comparison_useful),
        "downstream_order_diff_observable": bool(downstream_order_diff_observable),
        "reasons": list(dict.fromkeys(reasons)),
        "auxiliary_reasons": list(dict.fromkeys(auxiliary_reasons)),
        "recommendation": "expand_window" if comparison_useful else "do_not_expand_until_window_or_chain_is_valid",
        "primary_boundary": (
            "trading_policy_gross_exposure_cap" if scope == "target_gross_exposure_only" else "rebalance_scheduler_module_output"
        ),
        "auxiliary_boundary": "downstream_order_builder_lot_cash_filters",
        "facts_only": True,
    }

def _summarize_phase0_effects(*, plan_off_path: Path, plan_on_path: Path) -> JsonDict:
    """Quantify whether Phase0 modules actually took effect on window_end plan (operator-facing)."""
    off = _try_read_json(plan_off_path) or {}
    on = _try_read_json(plan_on_path) or {}
    off_diag = _dict_or_empty(off.get("diagnostics"))
    on_diag = _dict_or_empty(on.get("diagnostics"))

    out: JsonDict = {
        "window_end_day": str(plan_off_path.parent.name),
        "position_sizing": None,
        "rebalance_scheduler": None,
        "degradation_events_off": _list_or_empty(off_diag.get("degradation_events")),
        "degradation_events_on": _list_or_empty(on_diag.get("degradation_events")),
        "facts_only": True,
    }

    def _gross_exposure_summary(diag: Mapping[str, object]) -> JsonDict | None:
        policy = _dict_or_empty(diag.get("trading_policy"))
        budgets = _dict_or_empty(policy.get("budgets"))
        strategy = _dict_or_empty(budgets.get("gross_exposure_cap_strategy"))
        if not budgets and not strategy:
            return None
        return {
            "target_gross_exposure_after_policy_cash": budgets.get("target_gross_exposure_after_policy_cash"),
            "target_cash_ratio_effective": budgets.get("target_cash_ratio_effective"),
            "gross_exposure_cap_strategy": dict(strategy),
        }

    gross_off = _gross_exposure_summary(off_diag)
    gross_on = _gross_exposure_summary(on_diag)
    if gross_off is not None:
        out["gross_exposure_budget_off"] = gross_off
    if gross_on is not None:
        out["gross_exposure_budget_on"] = gross_on

    # PositionSizer: count how many symbols were capped (final < base).
    ps = _dict_or_empty(on_diag.get("position_sizing"))
    if ps:
        per = _dict_or_empty(ps.get("per_symbol"))
        capped = 0
        for _sym, row in per.items():
            if not isinstance(row, dict):
                continue
            try:
                row_payload = _dict_or_empty(row)
                base = _to_float(row_payload.get("base_target_position"))
                fin = _to_float(row_payload.get("final_target_position"))
            except (TypeError, ValueError, OverflowError):
                continue
            if fin + 1e-9 < base:
                capped += 1
        out["position_sizing"] = {
            "status": ps.get("status"),
            "reason": ps.get("reason"),
            "mode_requested": ps.get("mode_requested"),
            "mode_effective": ps.get("mode_effective"),
            "apply_mode_requested": ps.get("apply_mode_requested"),
            "apply_mode_effective": ps.get("apply_mode_effective"),
            "capped_symbols_count": int(capped),
            "per_symbol_count": int(len(per)),
        }

    # RebalanceScheduler: summarize both A/B sides and quantify whether the window-end plan changed.
    off_rs = _dict_or_empty(off_diag.get("rebalance_scheduler"))
    on_rs = _dict_or_empty(on_diag.get("rebalance_scheduler"))
    off_rs_summary = _summarize_rebalance_scheduler_diag(off_rs)
    on_rs_summary = _summarize_rebalance_scheduler_diag(on_rs)
    if off_rs_summary is not None:
        out["rebalance_scheduler_off"] = dict(off_rs_summary)
    if on_rs_summary is not None:
        out["rebalance_scheduler"] = dict(on_rs_summary)
        out["rebalance_scheduler_on"] = dict(on_rs_summary)
    if off_rs_summary is not None or on_rs_summary is not None:
        out["rebalance_scheduler_ab_diff"] = _rebalance_scheduler_ab_diff(
            off_rs=off_rs,
            on_rs=on_rs,
        )
        out["order_ab_diff"] = _order_ab_diff(off_plan=off, on_plan=on)

    return out


def generate_phase0_offline_compare_report(
    *,
    window_end: str,
    eval_horizon_trading_days: int = 60,
    snapshot_root: str = "runtime_data/stock_selection_history",
    account_snapshot_root: str | None = None,
    plan_root_off: str = "reports/phase0_compare/plans_off",
    plan_root_on: str = "reports/phase0_compare/plans_on",
    overwrite_plans: bool = False,
    skip_plan_generation: bool = False,
    max_plan_build_count: int = 40,
    allow_long_plan_rebuild: bool = False,
    max_trade_fraction_per_day: float = 0.5,
    target_gross_exposure_off: float | None = None,
    target_gross_exposure_on: float | None = None,
    position_sizing_mode_off: str | None = None,
    position_sizing_mode_on: str | None = None,
    position_sizing_apply_mode_off: str | None = None,
    position_sizing_apply_mode_on: str | None = None,
    rebalance_scheduler_mode_off: str | None = None,
    rebalance_scheduler_mode_on: str | None = None,
    rebalance_scheduler_apply_mode_off: str | None = None,
    rebalance_scheduler_apply_mode_on: str | None = None,
    print_json: bool = True,
) -> JsonDict:
    args = argparse.Namespace(
        window_end=str(window_end),
        eval_horizon_trading_days=int(eval_horizon_trading_days),
        snapshot_root=str(snapshot_root),
        account_snapshot_root=account_snapshot_root,
        plan_root_off=str(plan_root_off),
        plan_root_on=str(plan_root_on),
        overwrite_plans=bool(overwrite_plans),
        skip_plan_generation=bool(skip_plan_generation),
        max_plan_build_count=int(max_plan_build_count),
        allow_long_plan_rebuild=bool(allow_long_plan_rebuild),
        max_trade_fraction_per_day=float(max_trade_fraction_per_day),
        target_gross_exposure_off=target_gross_exposure_off,
        target_gross_exposure_on=target_gross_exposure_on,
        position_sizing_mode_off=position_sizing_mode_off,
        position_sizing_mode_on=position_sizing_mode_on,
        position_sizing_apply_mode_off=position_sizing_apply_mode_off,
        position_sizing_apply_mode_on=position_sizing_apply_mode_on,
        rebalance_scheduler_mode_off=rebalance_scheduler_mode_off,
        rebalance_scheduler_mode_on=rebalance_scheduler_mode_on,
        rebalance_scheduler_apply_mode_off=rebalance_scheduler_apply_mode_off,
        rebalance_scheduler_apply_mode_on=rebalance_scheduler_apply_mode_on,
    )
    window_end = str(args.window_end).strip()
    hz = int(args.eval_horizon_trading_days)
    overwrite = bool(args.overwrite_plans)
    skip_plan_generation = bool(args.skip_plan_generation)
    if skip_plan_generation and overwrite:
        raise RuntimeError("skip_plan_generation_conflicts_with_overwrite_plans")
    max_frac = float(args.max_trade_fraction_per_day or 0.0)

    snapshot_root_path = Path(str(args.snapshot_root))
    account_snapshot_root = args.account_snapshot_root
    plan_root_off_path = Path(str(args.plan_root_off))
    plan_root_on_path = Path(str(args.plan_root_on))
    root_validation = _validate_phase0_compare_plan_roots(
        plan_root_off=plan_root_off_path,
        plan_root_on=plan_root_on_path,
    )
    if root_validation.get("ok") is not True:
        return {
            "schema_version": 1,
            "run_id": "",
            "generated_at": _utc_now_iso(),
            "status": "error",
            "reason": root_validation.get("reason"),
            "error": root_validation,
            "facts_only": True,
        }

    # Resolve window days.
    from datetime import timedelta  # keep header small

    cal = get_calendar_service()
    start_guess = (date.fromisoformat(str(window_end)) - timedelta(days=400)).isoformat()
    res = cal.get_trading_days(start_date=str(start_guess), end_date=str(window_end))
    days = [str(x) for x in (res.trading_days or []) if str(x) and str(x) <= str(window_end)]
    if not days:
        raise RuntimeError("calendar_empty_for_window_end")
    window_days = days[-hz:] if len(days) > hz else list(days)

    run_id = uuid.uuid4().hex[:8]
    generated_at = _utc_now_iso()

    cfg = build_trading_plan_generation_config_with_overrides(
        local_market_data_max_behind_symbols=10
    )
    side_cfg_off = resolve_side_config(
        side="off",
        position_sizing_mode=args.position_sizing_mode_off,
        position_sizing_apply_mode=args.position_sizing_apply_mode_off,
        rebalance_scheduler_mode=args.rebalance_scheduler_mode_off,
        rebalance_scheduler_apply_mode=args.rebalance_scheduler_apply_mode_off,
    )
    side_cfg_on = resolve_side_config(
        side="on",
        position_sizing_mode=args.position_sizing_mode_on,
        position_sizing_apply_mode=args.position_sizing_apply_mode_on,
        rebalance_scheduler_mode=args.rebalance_scheduler_mode_on,
        rebalance_scheduler_apply_mode=args.rebalance_scheduler_apply_mode_on,
    )
    gross_exposure_compare = resolve_gross_exposure_compare(
        target_gross_exposure_off=args.target_gross_exposure_off,
        target_gross_exposure_on=args.target_gross_exposure_on,
        side_cfg_off=side_cfg_off,
        side_cfg_on=side_cfg_on,
        default_target_gross_exposure=float(cfg.target_gross_exposure),
    )

    def _plan_generation_cost_for_root(*, plan_root: Path, days_to_build: list[str]) -> JsonDict:
        snapshot_days = 0
        existing = 0
        to_build = 0
        missing_snapshot = 0
        for d in days_to_build:
            snap = _snapshot_path_for(snapshot_root_path, day=str(d))
            if not snap.exists():
                missing_snapshot += 1
                continue
            snapshot_days += 1
            plan_path = _plan_path_for(plan_root, day=str(d))
            if plan_path.exists():
                existing += 1
                if overwrite:
                    to_build += 1
            else:
                to_build += 1
        return {
            "plan_root": str(plan_root).replace("\\", "/"),
            "snapshot_days": int(snapshot_days),
            "existing_plan_files": int(existing),
            "missing_snapshot_days": int(missing_snapshot),
            "planned_build_count": int(to_build),
            "overwrite_plans": bool(overwrite),
        }

    cost_off = _plan_generation_cost_for_root(plan_root=plan_root_off_path, days_to_build=list(window_days))
    cost_on = _plan_generation_cost_for_root(plan_root=plan_root_on_path, days_to_build=list(window_days))
    total_planned_build_count = _to_int(cost_off.get("planned_build_count")) + _to_int(
        cost_on.get("planned_build_count")
    )
    max_plan_build_count_value = _to_int(args.max_plan_build_count, 40)
    plan_generation_cost: JsonDict = {
        "off": dict(cost_off),
        "on": dict(cost_on),
        "total_planned_build_count": total_planned_build_count,
        "max_plan_build_count": max_plan_build_count_value,
        "allow_long_plan_rebuild": bool(args.allow_long_plan_rebuild),
        "skip_plan_generation": bool(skip_plan_generation),
        "guard_status": "not_checked",
    }
    if not skip_plan_generation:
        max_build = _to_int(plan_generation_cost.get("max_plan_build_count"), 40)
        total_build = _to_int(plan_generation_cost.get("total_planned_build_count"))
        if total_build > max_build and not bool(plan_generation_cost["allow_long_plan_rebuild"]):
            plan_generation_cost["guard_status"] = "blocked"
            raise RuntimeError(
                "phase0_compare_plan_rebuild_too_heavy:"
                f"planned_build_count={total_build}>max_plan_build_count={max_build}; "
                "rerun without --overwrite-plans to reuse existing isolation plans, "
                "pass --skip-plan-generation to evaluate existing plans, "
                "or pass --allow-long-plan-rebuild after accepting the long I/O cost"
            )
        plan_generation_cost["guard_status"] = "passed"
    else:
        plan_generation_cost["guard_status"] = "skipped_plan_generation"

    def _gen_one_root(*, plan_root: Path, mode: str) -> None:
        plan_root.mkdir(parents=True, exist_ok=True)
        side_cfg = side_cfg_off if str(mode) == "off" else side_cfg_on
        gross_exposure_key = "target_gross_exposure_off" if str(mode) == "off" else "target_gross_exposure_on"
        target_gross_exposure = _try_float(gross_exposure_compare.get(gross_exposure_key))
        if target_gross_exposure is None:
            raise RuntimeError("gross_exposure_compare_target_missing_after_validation")
        cfg_for_mode = type(cfg)(
            **{
                **cfg.__dict__,
                "target_gross_exposure": float(target_gross_exposure),
                "position_sizing_mode_requested_override": str(
                    side_cfg["position_sizing_mode_requested"]
                ),
                "position_sizing_apply_mode_requested_override": str(
                    side_cfg["position_sizing_apply_mode_requested"]
                ),
                "position_sizing_candidate_behavior_allowed_override": True,
                "rebalance_scheduler_mode_requested_override": str(
                    side_cfg["rebalance_scheduler_mode_requested"]
                ),
                "rebalance_scheduler_apply_mode_requested_override": str(
                    side_cfg["rebalance_scheduler_apply_mode_requested"]
                ),
                "rebalance_scheduler_candidate_behavior_allowed_override": True,
                "rebalance_scheduler_max_trade_fraction_per_day_override": float(max_frac),
                "exit_policy_apply_mode_requested_override": "off",
            }
        )

        for d in window_days:
            out_dir = plan_root / str(d)
            out_dir.mkdir(parents=True, exist_ok=True)
            plan_path = _plan_path_for(plan_root, day=str(d))
            if plan_path.exists() and not overwrite:
                continue
            snap = _snapshot_path_for(snapshot_root_path, day=str(d))
            if not snap.exists():
                # Skip: offline eval will carry-forward and record missing days (facts-only).
                continue
            plan_inputs = {
                "default": {
                    "as_of_date": str(d),
                    # Ensure we run the canonical default/team pipeline (not per-trader artifacts).
                    "trader_type": None,
                    "candidate_pool": {
                        "stock_selection_snapshot_paths": {
                            "runtime_history": str(snap).replace("\\", "/"),
                            "runtime_latest": str(snap).replace("\\", "/"),
                        }
                    },
                }
            }
            generate_trading_plan_for_date(
                as_of_date=str(d),
                trader_types=None,
                account_config=try_build_compare_account_config(
                    day=str(d),
                    account_snapshot_root=account_snapshot_root,
                    research_root=out_dir.parent,
                ),
                output_dir=str(out_dir).replace("\\", "/"),
                plan_inputs=plan_inputs,
                config=cfg_for_mode,
                prefer_governed_output=False,
            )

    if not skip_plan_generation:
        _gen_one_root(plan_root=plan_root_off_path, mode="off")
        _gen_one_root(plan_root=plan_root_on_path, mode="on")

    # Run offline-eval on both plan roots (write=False to avoid overwriting global SSOT last).
    rep_off = generate_trading_plan_offline_evaluation_report(
        plan_root=str(plan_root_off_path).replace("\\", "/"),
        window_end=str(window_end),
        trader_types=["default"],
        horizons=[int(hz)],
        write=False,
        evidence_mode="backfill",  # compare is a dev evidence path
    )
    rep_on = generate_trading_plan_offline_evaluation_report(
        plan_root=str(plan_root_on_path).replace("\\", "/"),
        window_end=str(window_end),
        trader_types=["default"],
        horizons=[int(hz)],
        write=False,
        evidence_mode="backfill",
    )

    trader_key = f"default__{int(hz)}"
    m_off = extract_metrics(rep_off, trader_key=trader_key)
    m_on = extract_metrics(rep_on, trader_key=trader_key)

    effects = _summarize_phase0_effects(
        plan_off_path=_plan_path_for(plan_root_off_path, day=str(window_end)),
        plan_on_path=_plan_path_for(plan_root_on_path, day=str(window_end)),
    )
    compare_quality = assess_phase0_compare_quality(
        metrics_off=m_off,
        metrics_on=m_on,
        effects=effects,
        requested_rebalance_mode_on=side_cfg_on["rebalance_scheduler_mode_requested"],
        comparison_scope=str(gross_exposure_compare["comparison_scope"]),
    )

    delta_total = _delta(m_off.get("total_return"), m_on.get("total_return"))
    delta_dd = _delta(m_off.get("max_drawdown"), m_on.get("max_drawdown"))
    delta_trades = _delta(m_off.get("trade_count"), m_on.get("trade_count"))
    delta_turnover = _delta(m_off.get("turnover"), m_on.get("turnover"))
    delta_fees = _delta(m_off.get("fees_total"), m_on.get("fees_total"))
    delta_slippage = _delta(m_off.get("slippage_cost_abs"), m_on.get("slippage_cost_abs"))
    window_td = int(len(window_days))
    reason_metrics = {
        "window_trading_days": window_td,
        "window_start": (str(window_days[0]) if window_days else None),
        "window_end": (str(window_days[-1]) if window_days else None),
        "position_sizing_mode_off": side_cfg_off["position_sizing_mode_requested"],
        "position_sizing_mode_on": side_cfg_on["position_sizing_mode_requested"],
        "rebalance_scheduler_mode_off": side_cfg_off["rebalance_scheduler_mode_requested"],
        "rebalance_scheduler_mode_on": side_cfg_on["rebalance_scheduler_mode_requested"],
        "comparison_scope": gross_exposure_compare["comparison_scope"],
        "target_gross_exposure_off": gross_exposure_compare["target_gross_exposure_off"],
        "target_gross_exposure_on": gross_exposure_compare["target_gross_exposure_on"],
        "delta_total_return": delta_total,
        "delta_max_drawdown": delta_dd,
        "delta_trade_count": delta_trades,
        "delta_turnover": delta_turnover,
        "delta_fees_total": delta_fees,
        "delta_slippage_cost_abs": delta_slippage,
        "scheduler_ab_metrics_valid": bool(compare_quality.get("metrics_valid")),
        "scheduler_ab_useful": bool(compare_quality.get("scheduler_ab_useful")),
        "scheduler_ab_recommendation": compare_quality.get("recommendation"),
    }
    reason = (
        f"window={reason_metrics['window_start']}→{reason_metrics['window_end']}({window_td} trading_days); "
        f"delta_total_return={delta_total}; delta_max_drawdown={delta_dd}; delta_trade_count={delta_trades}"
    )

    out = {
        "schema_version": 1,
        "run_id": str(run_id),
        "generated_at": str(generated_at),
        "status": "ok",
        "reason": str(reason),
        "reason_metrics": dict(reason_metrics),
        "inputs": {
            "window_end": str(window_end),
            "eval_horizon_trading_days": int(hz),
            "snapshot_root": str(snapshot_root_path).replace("\\", "/"),
            "account_snapshot_root": (
                str(Path(str(account_snapshot_root))).replace("\\", "/")
                if str(account_snapshot_root or "").strip()
                else None
            ),
            "plan_root_off": str(plan_root_off_path).replace("\\", "/"),
            "plan_root_on": str(plan_root_on_path).replace("\\", "/"),
            "overwrite_plans": bool(overwrite),
            "skip_plan_generation": bool(skip_plan_generation),
            "max_plan_build_count": int(args.max_plan_build_count or 40),
            "allow_long_plan_rebuild": bool(args.allow_long_plan_rebuild),
            "max_trade_fraction_per_day": float(max_frac),
            "gross_exposure_compare": dict(gross_exposure_compare),
            "plan_generation_cost": dict(plan_generation_cost),
            "side_configs": {
                "off": dict(side_cfg_off),
                "on": dict(side_cfg_on),
            },
        },
        "metrics": {
            "off": dict(m_off),
            "on": dict(m_on),
            "delta": {
                "total_return": delta_total,
                "max_drawdown": delta_dd,
                "sharpe_ratio": _delta(m_off.get("sharpe_ratio"), m_on.get("sharpe_ratio")),
                "volatility": _delta(m_off.get("volatility"), m_on.get("volatility")),
                "trade_count": delta_trades,
                "trade_days": _delta(m_off.get("trade_days"), m_on.get("trade_days")),
                "idle_days": _delta(m_off.get("idle_days"), m_on.get("idle_days")),
                "turnover": delta_turnover,
                "fees_total": delta_fees,
                "slippage_cost_abs": delta_slippage,
                "avg_cash_ratio": _delta(m_off.get("avg_cash_ratio"), m_on.get("avg_cash_ratio")),
                "avg_invested_ratio": _delta(m_off.get("avg_invested_ratio"), m_on.get("avg_invested_ratio")),
                "plan_coverage_ratio": _delta(m_off.get("plan_coverage_ratio"), m_on.get("plan_coverage_ratio")),
            },
        },
        "artifacts": {
            "window_days_count": int(len(window_days)),
            "window_start": (str(window_days[0]) if window_days else None),
            "window_end": (str(window_days[-1]) if window_days else None),
            "phase0_effects_on_window_end_plan": dict(effects),
            "compare_quality": dict(compare_quality),
            "plan_generation_cost": dict(plan_generation_cost),
        },
        "notes": [
            "本报告为 facts-only 离线对照：不触发下单、不改写生产配置。",
            "若 plan_missing_days_count > 0，说明计划文件缺口会被 carry-forward；指标解释需结合 coverage。",
        ],
        "usage_contract": _compare_usage_contract(compare_name="phase0_offline_compare"),
    }

    # Write SSOT (last + history) for audit.
    OUT_HIST_DIR.mkdir(parents=True, exist_ok=True)
    hist = OUT_HIST_DIR / f"{window_end}_{run_id}_phase0_offline_compare.json"
    _safe_write_json(OUT_LAST, out)
    _safe_write_json(hist, out)

    if bool(print_json):
        sys.stdout.write(json.dumps(out, ensure_ascii=False, indent=2) + "\n")
    return out


def main() -> int:
    args = _parse_args()
    generate_phase0_offline_compare_report(
        window_end=str(args.window_end),
        eval_horizon_trading_days=int(args.eval_horizon_trading_days),
        snapshot_root=str(args.snapshot_root),
        account_snapshot_root=args.account_snapshot_root,
        plan_root_off=str(args.plan_root_off),
        plan_root_on=str(args.plan_root_on),
        overwrite_plans=bool(args.overwrite_plans),
        skip_plan_generation=bool(args.skip_plan_generation),
        max_plan_build_count=int(args.max_plan_build_count),
        allow_long_plan_rebuild=bool(args.allow_long_plan_rebuild),
        max_trade_fraction_per_day=float(args.max_trade_fraction_per_day),
        target_gross_exposure_off=args.target_gross_exposure_off,
        target_gross_exposure_on=args.target_gross_exposure_on,
        position_sizing_mode_off=args.position_sizing_mode_off,
        position_sizing_mode_on=args.position_sizing_mode_on,
        position_sizing_apply_mode_off=args.position_sizing_apply_mode_off,
        position_sizing_apply_mode_on=args.position_sizing_apply_mode_on,
        rebalance_scheduler_mode_off=args.rebalance_scheduler_mode_off,
        rebalance_scheduler_mode_on=args.rebalance_scheduler_mode_on,
        rebalance_scheduler_apply_mode_off=args.rebalance_scheduler_apply_mode_off,
        rebalance_scheduler_apply_mode_on=args.rebalance_scheduler_apply_mode_on,
        print_json=True,
    )
    return 0


__all__ = [
    "OUT_LAST",
    "OUT_HIST_DIR",
    "generate_phase0_offline_compare_report",
]


if __name__ == "__main__":
    raise SystemExit(main())
