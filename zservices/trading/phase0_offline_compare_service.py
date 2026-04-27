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
import os
import uuid
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from zservices.trading.calendar_service import get_calendar_service
from zservices.trading.trading_plan_generation_service import (
    _build_trading_plan_generation_config_with_overrides,
    generate_trading_plan_for_date,
)
from zservices.trading.trading_plan_offline_evaluation_service import (
    generate_trading_plan_offline_evaluation_report,
)

RUNTIME_DIR = Path("runtime_data")
OUT_LAST = RUNTIME_DIR / "phase0_offline_compare_last.json"
OUT_HIST_DIR = RUNTIME_DIR / "phase0_offline_compare_history"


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
    except Exception:
        return None


def _parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser()
    ap.add_argument("--window-end", required=True, help="YYYY-MM-DD (must have stock_selection_history snapshot)")
    ap.add_argument("--eval-horizon-trading-days", type=int, default=60, help="offline-eval window length (trading days)")
    ap.add_argument("--snapshot-root", default="runtime_data/stock_selection_history")
    ap.add_argument("--plan-root-off", default="reports/phase0_compare/plans_off")
    ap.add_argument("--plan-root-on", default="reports/phase0_compare/plans_on")
    ap.add_argument("--overwrite-plans", action="store_true", help="overwrite existing plan files under plan roots")
    ap.add_argument(
        "--max-trade-fraction-per-day",
        type=float,
        default=0.5,
        help="RebalanceScheduler 每日最多推进比例（0~1）",
    )
    return ap.parse_args()


def _plan_path_for(plan_root: Path, *, day: str) -> Path:
    return plan_root / str(day) / "trading_plan_default.json"


def _snapshot_path_for(snapshot_root: Path, *, day: str) -> Path:
    return snapshot_root / f"{str(day)}_stock_selection_by_trader.json"


def _is_path_equal_or_under(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def _validate_phase0_compare_plan_roots(*, plan_root_off: Path, plan_root_on: Path) -> dict[str, Any]:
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


def _extract_metrics(rep: dict[str, Any], *, trader_key: str) -> dict[str, Any]:
    res = rep.get("results") if isinstance(rep.get("results"), dict) else {}
    blk = res.get(trader_key) if isinstance(res.get(trader_key), dict) else {}
    cand = blk.get("candidate") if isinstance(blk.get("candidate"), dict) else {}
    m = cand.get("metrics") if isinstance(cand.get("metrics"), dict) else {}
    return {
        "success": bool(m.get("success")),
        "total_return": m.get("total_return"),
        "max_drawdown": m.get("max_drawdown"),
        "sharpe_ratio": m.get("sharpe_ratio"),
        "volatility": m.get("volatility"),
        "trade_count": m.get("trade_count"),
        "plan_coverage_ratio": blk.get("plan_coverage_ratio"),
        "window_start": blk.get("window_start"),
        "window_end": blk.get("window_end"),
        "plan_missing_days_count": blk.get("plan_missing_days_count"),
    }


def _delta(a: Any, b: Any) -> float | None:
    try:
        if a is None or b is None:
            return None
        return float(b) - float(a)
    except Exception:
        return None


def _summarize_phase0_effects(*, plan_off_path: Path, plan_on_path: Path) -> dict[str, Any]:
    """Quantify whether Phase0 modules actually took effect on window_end plan (operator-facing)."""
    off = _try_read_json(plan_off_path) or {}
    on = _try_read_json(plan_on_path) or {}
    off_diag = off.get("diagnostics") if isinstance(off.get("diagnostics"), dict) else {}
    on_diag = on.get("diagnostics") if isinstance(on.get("diagnostics"), dict) else {}

    out: dict[str, Any] = {
        "window_end_day": str(plan_off_path.parent.name),
        "position_sizing": None,
        "rebalance_scheduler": None,
        "degradation_events_off": list(off_diag.get("degradation_events") or [])
        if isinstance(off_diag.get("degradation_events"), list)
        else [],
        "degradation_events_on": list(on_diag.get("degradation_events") or [])
        if isinstance(on_diag.get("degradation_events"), list)
        else [],
        "facts_only": True,
    }

    # PositionSizer: count how many symbols were capped (final < base).
    ps = on_diag.get("position_sizing") if isinstance(on_diag.get("position_sizing"), dict) else None
    if isinstance(ps, dict):
        per = ps.get("per_symbol") if isinstance(ps.get("per_symbol"), dict) else {}
        capped = 0
        for _sym, row in per.items():
            if not isinstance(row, dict):
                continue
            try:
                base = float(row.get("base_target_position") or 0.0)
                fin = float(row.get("final_target_position") or 0.0)
            except Exception:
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

    # RebalanceScheduler: count how many symbols have non-zero scheduled_delta_today.
    rs = on_diag.get("rebalance_scheduler") if isinstance(on_diag.get("rebalance_scheduler"), dict) else None
    if isinstance(rs, dict):
        per = rs.get("per_symbol") if isinstance(rs.get("per_symbol"), dict) else {}
        nonzero = 0
        total_abs_sched = 0.0
        total_abs_desired = 0.0
        for _sym, row in per.items():
            if not isinstance(row, dict):
                continue
            try:
                d = float(row.get("desired_delta") or 0.0)
                s = float(row.get("scheduled_delta_today") or 0.0)
            except Exception:
                continue
            total_abs_desired += abs(d)
            total_abs_sched += abs(s)
            if abs(s) > 1e-9:
                nonzero += 1
        out["rebalance_scheduler"] = {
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

    return out


def generate_phase0_offline_compare_report(
    *,
    window_end: str,
    eval_horizon_trading_days: int = 60,
    snapshot_root: str = "runtime_data/stock_selection_history",
    plan_root_off: str = "reports/phase0_compare/plans_off",
    plan_root_on: str = "reports/phase0_compare/plans_on",
    overwrite_plans: bool = False,
    max_trade_fraction_per_day: float = 0.5,
    print_json: bool = True,
) -> dict[str, Any]:
    args = argparse.Namespace(
        window_end=str(window_end),
        eval_horizon_trading_days=int(eval_horizon_trading_days),
        snapshot_root=str(snapshot_root),
        plan_root_off=str(plan_root_off),
        plan_root_on=str(plan_root_on),
        overwrite_plans=bool(overwrite_plans),
        max_trade_fraction_per_day=float(max_trade_fraction_per_day),
    )
    window_end = str(args.window_end).strip()
    hz = int(args.eval_horizon_trading_days)
    overwrite = bool(args.overwrite_plans)
    max_frac = float(args.max_trade_fraction_per_day or 0.0)

    snapshot_root = Path(str(args.snapshot_root))
    plan_root_off = Path(str(args.plan_root_off))
    plan_root_on = Path(str(args.plan_root_on))
    root_validation = _validate_phase0_compare_plan_roots(
        plan_root_off=plan_root_off,
        plan_root_on=plan_root_on,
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

    cfg = _build_trading_plan_generation_config_with_overrides(
        local_market_data_max_behind_symbols=10
    )

    def _set_env_for_mode(*, mode: str) -> None:
        # Avoid leaking state between roots.
        for k in [
            "TRADING_PLAN_POSITION_SIZING_MODE_REQUESTED",
            "TRADING_PLAN_POSITION_SIZING_APPLY_MODE_REQUESTED",
            "TRADING_PLAN_REBALANCE_SCHEDULER_MODE_REQUESTED",
            "TRADING_PLAN_REBALANCE_SCHEDULER_APPLY_MODE_REQUESTED",
            "TRADING_PLAN_REBALANCE_SCHEDULER_MAX_TRADE_FRACTION_PER_DAY",
            "TRADING_PLAN_EXIT_POLICY_APPLY_MODE_REQUESTED",
        ]:
            if k in os.environ:
                os.environ.pop(k, None)

        # Isolate Phase0: always disable ExitPolicy here (its compare uses another dedicated tool).
        os.environ["TRADING_PLAN_EXIT_POLICY_APPLY_MODE_REQUESTED"] = "off"

        if mode == "off":
            os.environ["TRADING_PLAN_POSITION_SIZING_MODE_REQUESTED"] = "off"
            os.environ["TRADING_PLAN_REBALANCE_SCHEDULER_MODE_REQUESTED"] = "off"
            return

        # "on": enforce behavior (but modules themselves仍可能因证据不足降级到 shadow，且必须显式留痕)
        os.environ["TRADING_PLAN_POSITION_SIZING_MODE_REQUESTED"] = "kelly_cap_only"
        os.environ["TRADING_PLAN_POSITION_SIZING_APPLY_MODE_REQUESTED"] = "enforce"
        os.environ["TRADING_PLAN_REBALANCE_SCHEDULER_MODE_REQUESTED"] = "static_urgency_v1"
        os.environ["TRADING_PLAN_REBALANCE_SCHEDULER_APPLY_MODE_REQUESTED"] = "enforce"
        os.environ["TRADING_PLAN_REBALANCE_SCHEDULER_MAX_TRADE_FRACTION_PER_DAY"] = str(max_frac)

    def _gen_one_root(*, plan_root: Path, mode: str) -> None:
        plan_root.mkdir(parents=True, exist_ok=True)
        _set_env_for_mode(mode=mode)

        for d in window_days:
            out_dir = plan_root / str(d)
            out_dir.mkdir(parents=True, exist_ok=True)
            plan_path = _plan_path_for(plan_root, day=str(d))
            if plan_path.exists() and not overwrite:
                continue
            snap = _snapshot_path_for(snapshot_root, day=str(d))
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
                account_config={},
                output_dir=str(out_dir).replace("\\", "/"),
                plan_inputs=plan_inputs,
                config=cfg,
                prefer_governed_output=False,
            )

    _gen_one_root(plan_root=plan_root_off, mode="off")
    _gen_one_root(plan_root=plan_root_on, mode="on")

    # Run offline-eval on both plan roots (write=False to avoid overwriting global SSOT last).
    rep_off = generate_trading_plan_offline_evaluation_report(
        plan_root=str(plan_root_off).replace("\\", "/"),
        window_end=str(window_end),
        trader_types=["default"],
        horizons=[int(hz)],
        write=False,
        evidence_mode="backfill",  # compare is a dev evidence path
    )
    rep_on = generate_trading_plan_offline_evaluation_report(
        plan_root=str(plan_root_on).replace("\\", "/"),
        window_end=str(window_end),
        trader_types=["default"],
        horizons=[int(hz)],
        write=False,
        evidence_mode="backfill",
    )

    trader_key = f"default__{int(hz)}"
    m_off = _extract_metrics(rep_off, trader_key=trader_key)
    m_on = _extract_metrics(rep_on, trader_key=trader_key)

    effects = _summarize_phase0_effects(
        plan_off_path=_plan_path_for(plan_root_off, day=str(window_end)),
        plan_on_path=_plan_path_for(plan_root_on, day=str(window_end)),
    )

    delta_total = _delta(m_off.get("total_return"), m_on.get("total_return"))
    delta_dd = _delta(m_off.get("max_drawdown"), m_on.get("max_drawdown"))
    delta_trades = _delta(m_off.get("trade_count"), m_on.get("trade_count"))
    window_td = int(len(window_days))
    reason_metrics = {
        "window_trading_days": window_td,
        "window_start": (str(window_days[0]) if window_days else None),
        "window_end": (str(window_days[-1]) if window_days else None),
        "delta_total_return": delta_total,
        "delta_max_drawdown": delta_dd,
        "delta_trade_count": delta_trades,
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
            "snapshot_root": str(snapshot_root).replace("\\", "/"),
            "plan_root_off": str(plan_root_off).replace("\\", "/"),
            "plan_root_on": str(plan_root_on).replace("\\", "/"),
            "overwrite_plans": bool(overwrite),
            "max_trade_fraction_per_day": float(max_frac),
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
                "plan_coverage_ratio": _delta(m_off.get("plan_coverage_ratio"), m_on.get("plan_coverage_ratio")),
            },
        },
        "artifacts": {
            "window_days_count": int(len(window_days)),
            "window_start": (str(window_days[0]) if window_days else None),
            "window_end": (str(window_days[-1]) if window_days else None),
            "phase0_effects_on_window_end_plan": dict(effects),
        },
        "notes": [
            "本报告为 facts-only 离线对照：不触发下单、不改写生产配置。",
            "若 plan_missing_days_count > 0，说明计划文件缺口会被 carry-forward；指标解释需结合 coverage。",
        ],
    }

    # Write SSOT (last + history) for audit.
    OUT_HIST_DIR.mkdir(parents=True, exist_ok=True)
    hist = OUT_HIST_DIR / f"{window_end}_{run_id}_phase0_offline_compare.json"
    _safe_write_json(OUT_LAST, out)
    _safe_write_json(hist, out)

    if bool(print_json):
        print(json.dumps(out, ensure_ascii=False, indent=2))
    return out


def main() -> int:
    args = _parse_args()
    generate_phase0_offline_compare_report(
        window_end=str(args.window_end),
        eval_horizon_trading_days=int(args.eval_horizon_trading_days),
        snapshot_root=str(args.snapshot_root),
        plan_root_off=str(args.plan_root_off),
        plan_root_on=str(args.plan_root_on),
        overwrite_plans=bool(args.overwrite_plans),
        max_trade_fraction_per_day=float(args.max_trade_fraction_per_day),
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
