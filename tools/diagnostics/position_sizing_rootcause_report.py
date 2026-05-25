#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/position_sizing_rootcause_report.py
文件名：position_sizing_rootcause_report.py
文件职责：
- fix-RL-1 / Phase 1.5 的“RootCause（根因）解释报告”（facts-only, monitoring-only）：
  - 用离线对照（kelly_cap_only vs bayes_kelly）的批量证据 + 计划产物，回答：
    1) 为什么 bayes_kelly 的增益看起来不大？
    2) 增益主要来自哪里（加仓/减仓/回撤变化/成本变化）？
    3) 真正限制“赚钱”的瓶颈更像是哪里（仓位器 vs TradingPolicy 的现金/换手约束 vs 证据不足）？

设计取向（贴近真实炒股赚钱 + 低风险）：
- 只读本地 SSOT/计划产物；不修改生产配置、不触发下单、不写入任何会影响交易决策的文件。
- 输出为 SSOT：runtime_data/position_sizing_rootcause_last.json（+ history）。
- 解释必须数字化（包含比例/分位数/覆盖率），避免“样本不足/太保守”这种空话。
"""

from __future__ import annotations

import argparse
import json
import statistics
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

RUNTIME_DIR = Path("runtime_data")
OUT_LAST = RUNTIME_DIR / "position_sizing_rootcause_last.json"
OUT_HIST_DIR = RUNTIME_DIR / "position_sizing_rootcause_history"


def _default_compare_usage_contract() -> dict[str, Any]:
    return {
        "result_usage_scope": "historical_attribution_only",
        "current_promote_guidance": "not_valid_for_current_promote_without_formal_current_pair",
        "usage_note": (
            "position_sizing_mode_offline_compare_batch 默认只回答历史归因/反事实对照；"
            "若后续要用于当前实施判断，必须附 formal-current 或 current-aligned replay 结果。"
        ),
        "facts_only": True,
    }


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _safe_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _load_json_dict(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        obj = json.loads(path.read_text(encoding="utf-8"))
        return obj if isinstance(obj, dict) else None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None


def _try_float(x: Any) -> float | None:
    try:
        if x is None:
            return None
        return float(x)
    except (TypeError, ValueError, OverflowError):
        return None


def _p(arr: list[float], q: float) -> float | None:
    if not arr:
        return None
    if q <= 0:
        return float(min(arr))
    if q >= 1:
        return float(max(arr))
    arr2 = sorted(arr)
    idx = int(round((len(arr2) - 1) * float(q)))
    return float(arr2[max(0, min(len(arr2) - 1, idx))])


def _mean(arr: list[float]) -> float | None:
    if not arr:
        return None
    return float(statistics.mean(arr))


def _rate(arr_bool: list[bool]) -> float | None:
    if not arr_bool:
        return None
    return float(sum(1 for x in arr_bool if x) / len(arr_bool))


@dataclass(frozen=True)
class _PlanExposure:
    signal_count: int
    exposure_before_policy: float | None
    exposure_after_policy: float | None
    policy_ratio_after_over_before: float | None
    per_signal_target_position_p50: float | None
    per_signal_target_position_p10: float | None
    per_signal_target_position_p90: float | None


def _extract_plan_exposure(*, plan: dict[str, Any]) -> _PlanExposure:
    sig = plan.get("signals")
    if not isinstance(sig, list):
        sig = []

    after = []
    before = []
    for row in sig:
        if not isinstance(row, dict):
            continue
        v_after = _try_float(row.get("target_position"))
        if v_after is not None:
            after.append(float(v_after))
        v_before = _try_float(row.get("policy_original_target_position"))
        if v_before is not None:
            before.append(float(v_before))

    exposure_after = float(sum(after)) if after else None
    exposure_before = float(sum(before)) if before else None
    ratio = None
    if exposure_before is not None and exposure_before > 0:
        ratio = float(exposure_after / exposure_before) if exposure_after is not None else 0.0

    return _PlanExposure(
        signal_count=int(len(sig)),
        exposure_before_policy=exposure_before,
        exposure_after_policy=exposure_after,
        policy_ratio_after_over_before=ratio,
        per_signal_target_position_p50=_p(after, 0.50) if after else None,
        per_signal_target_position_p10=_p(after, 0.10) if after else None,
        per_signal_target_position_p90=_p(after, 0.90) if after else None,
    )


@dataclass(frozen=True)
class _TradingPolicyThrottle:
    """
    人话：解释“为何仓位变低/现金变高”时最关键的 3 个量：
    - buy_raw：若要立刻达到原始目标，需要买入多少仓位（通常接近 target_exposure）
    - buy_budget：TradingPolicy 当天允许的买入换手上限
    - scale_buy：为了不超预算，实际对买入做了多大比例缩放（0.16 表示只执行 16%）
    """

    held_symbols: int | None
    signal_symbols: int | None
    buy_raw: float | None
    buy_budget: float | None
    scale_buy: float | None
    sell_raw: float | None
    sell_budget: float | None
    scale_sell_regular: float | None
    sell_forced: float | None


def _extract_trading_policy_throttle(*, plan: dict[str, Any]) -> _TradingPolicyThrottle:
    diag = plan.get("diagnostics") if isinstance(plan.get("diagnostics"), dict) else {}
    tp = diag.get("trading_policy") if isinstance(diag.get("trading_policy"), dict) else {}
    budgets = tp.get("budgets") if isinstance(tp.get("budgets"), dict) else {}
    eff = tp.get("effects") if isinstance(tp.get("effects"), dict) else {}
    turn = eff.get("turnover_estimated") if isinstance(eff.get("turnover_estimated"), dict) else {}
    return _TradingPolicyThrottle(
        held_symbols=int(eff.get("held_symbols")) if eff.get("held_symbols") is not None else None,
        signal_symbols=int(eff.get("signal_symbols")) if eff.get("signal_symbols") is not None else None,
        buy_raw=_try_float(turn.get("buy_raw")),
        buy_budget=_try_float(turn.get("buy")),
        scale_buy=_try_float(turn.get("scale_buy")),
        sell_raw=_try_float(turn.get("sell_raw")),
        sell_budget=_try_float(budgets.get("max_daily_turnover_sell")),
        scale_sell_regular=_try_float(turn.get("scale_sell_regular")),
        sell_forced=_try_float(turn.get("sell_forced")),
    )


@dataclass(frozen=True)
class _SizerEffects:
    symbol_count: int
    capped_symbol_count: int
    boosted_symbol_count: int
    shrunk_symbol_count: int
    cap_multiplier_p50: float | None
    cap_multiplier_min: float | None
    posterior_scale_p50: float | None
    posterior_scale_min: float | None
    bucket_shrink_p50: float | None
    bucket_shrink_min: float | None


def _extract_sizer_effects(*, plan: dict[str, Any]) -> _SizerEffects:
    ps = (plan.get("diagnostics") or {}).get("position_sizing")
    ps = ps if isinstance(ps, dict) else {}
    per = ps.get("per_symbol")
    per = per if isinstance(per, dict) else {}

    cap_mults: list[float] = []
    post_scales: list[float] = []
    bucket_shrinks: list[float] = []

    capped = 0
    boosted = 0
    shrunk = 0

    for _sym, rec in per.items():
        if not isinstance(rec, dict):
            continue
        cm = _try_float(rec.get("cap_multiplier"))
        if cm is not None:
            cap_mults.append(float(cm))
            if float(cm) + 1e-12 < 1.0:
                capped += 1

        reasons = rec.get("reasons")
        if isinstance(reasons, list):
            if any(str(x) == "boost_by_high_posterior" for x in reasons):
                boosted += 1
            if any(str(x) in ("shrink_by_low_posterior", "shrink_by_low_bucket_p10") for x in reasons):
                shrunk += 1

        pscl = _try_float(rec.get("posterior_scale"))
        if pscl is not None:
            post_scales.append(float(pscl))

        bsh = _try_float(rec.get("bucket_shrink"))
        if bsh is not None:
            bucket_shrinks.append(float(bsh))

    return _SizerEffects(
        symbol_count=int(len(per)),
        capped_symbol_count=int(capped),
        boosted_symbol_count=int(boosted),
        shrunk_symbol_count=int(shrunk),
        cap_multiplier_p50=_p(cap_mults, 0.50),
        cap_multiplier_min=_p(cap_mults, 0.0),
        posterior_scale_p50=_p(post_scales, 0.50),
        posterior_scale_min=_p(post_scales, 0.0),
        bucket_shrink_p50=_p(bucket_shrinks, 0.50),
        bucket_shrink_min=_p(bucket_shrinks, 0.0),
    )


def _join_metrics_from_compare_hist(*, out_hist_path: str | None) -> dict[str, Any]:
    """
    人话：从 position_sizing_mode_offline_compare_history 的单窗口事实报告里，
    取出“总收益/回撤/交易次数/成本”等与赚钱直接相关的字段（facts-only）。
    """
    if not out_hist_path:
        return {}
    p = Path(str(out_hist_path))
    if not p.exists():
        return {"status": "missing_out_hist", "out_hist_path": str(out_hist_path)}
    d = _load_json_dict(p) or {}
    m = d.get("metrics") if isinstance(d.get("metrics"), dict) else {}
    a = m.get("a") if isinstance(m.get("a"), dict) else {}
    b = m.get("b") if isinstance(m.get("b"), dict) else {}
    delta = m.get("delta") if isinstance(m.get("delta"), dict) else {}

    cost_a = a.get("cost") if isinstance(a.get("cost"), dict) else {}
    cost_b = b.get("cost") if isinstance(b.get("cost"), dict) else {}

    return {
        "status": "ok",
        "out_hist_path": str(out_hist_path),
        "a": {
            "total_return": _try_float(a.get("total_return")),
            "max_drawdown": _try_float(a.get("max_drawdown")),
            "trade_count": _try_float(a.get("trade_count")),
            "plan_coverage_ratio": _try_float(a.get("plan_coverage_ratio")),
            "total_cost": _try_float(cost_a.get("total_cost")),
        },
        "b": {
            "total_return": _try_float(b.get("total_return")),
            "max_drawdown": _try_float(b.get("max_drawdown")),
            "trade_count": _try_float(b.get("trade_count")),
            "plan_coverage_ratio": _try_float(b.get("plan_coverage_ratio")),
            "total_cost": _try_float(cost_b.get("total_cost")),
        },
        "delta": {
            "total_return": _try_float(delta.get("total_return")),
            "max_drawdown": _try_float(delta.get("max_drawdown")),
            "trade_count": _try_float(delta.get("trade_count")),
        },
    }


def generate_position_sizing_rootcause_report(
    *,
    compare_batch_last_path: str = "runtime_data/position_sizing_mode_offline_compare_batch_last.json",
    write: bool = True,
) -> dict[str, Any]:
    batch_path = Path(compare_batch_last_path)
    batch = _load_json_dict(batch_path) or {}
    source_compare_usage_contract = (
        dict(batch.get("usage_contract"))
        if isinstance(batch.get("usage_contract"), dict)
        else _default_compare_usage_contract()
    )

    fp = batch.get("inputs_fingerprint") if isinstance(batch.get("inputs_fingerprint"), dict) else {}
    fp_inputs = fp.get("inputs") if isinstance(fp.get("inputs"), dict) else {}

    window_ends = []
    if isinstance(batch.get("inputs"), dict) and isinstance(batch["inputs"].get("window_ends"), list):
        window_ends = [str(x) for x in batch["inputs"]["window_ends"] if str(x)]

    plan_root_a = Path(str(fp_inputs.get("plan_root_a") or "reports/position_sizing_mode_compare/plans_a"))
    plan_root_b = Path(str(fp_inputs.get("plan_root_b") or "reports/position_sizing_mode_compare/plans_b"))
    mode_a = str(fp_inputs.get("mode_a") or "kelly_cap_only")
    mode_b = str(fp_inputs.get("mode_b") or "bayes_kelly")
    hz = _try_float(fp_inputs.get("eval_horizon_trading_days"))

    rows: list[dict[str, Any]] = []
    missing_plan = 0
    missing_hist = 0

    # Aggregation arrays (for summary)
    ret_a: list[float] = []
    ret_b: list[float] = []
    dd_a: list[float] = []
    dd_b: list[float] = []
    dt_ret: list[float] = []
    dt_dd: list[float] = []
    dt_tc: list[float] = []
    exp_before_a: list[float] = []
    exp_after_a: list[float] = []
    exp_ratio_a: list[float] = []
    exp_before_b: list[float] = []
    exp_after_b: list[float] = []
    exp_ratio_b: list[float] = []
    capped_rate_a: list[bool] = []
    capped_rate_b: list[bool] = []
    boosted_rate_b: list[bool] = []
    shrunk_rate_b: list[bool] = []
    tp_scale_buy: list[float] = []
    tp_buy_raw: list[float] = []
    tp_buy_budget: list[float] = []
    tp_scale_sell_regular: list[float] = []
    tp_sell_raw: list[float] = []
    tp_sell_budget: list[float] = []
    tp_sell_forced: list[float] = []
    tp_rate_held_zero: list[bool] = []

    # Build an index from batch items to out_hist_path (facts-only metrics)
    item_by_we: dict[str, dict[str, Any]] = {}
    for it in (batch.get("items") or []):
        if not isinstance(it, dict):
            continue
        we = str(it.get("window_end") or "").strip()
        if we:
            item_by_we[we] = it

    for we in window_ends:
        plan_a_path = plan_root_a / str(we) / "trading_plan_default.json"
        plan_b_path = plan_root_b / str(we) / "trading_plan_default.json"
        plan_a = _load_json_dict(plan_a_path)
        plan_b = _load_json_dict(plan_b_path)
        if plan_a is None or plan_b is None:
            missing_plan += 1
            rows.append(
                {
                    "window_end": we,
                    "status": "missing_plan",
                    "plan_a_path": str(plan_a_path).replace("\\", "/"),
                    "plan_b_path": str(plan_b_path).replace("\\", "/"),
                }
            )
            continue

        exp_a = _extract_plan_exposure(plan=plan_a)
        exp_b = _extract_plan_exposure(plan=plan_b)
        eff_a = _extract_sizer_effects(plan=plan_a)
        eff_b = _extract_sizer_effects(plan=plan_b)
        tp_th = _extract_trading_policy_throttle(plan=plan_b)

        it = item_by_we.get(str(we)) or {}
        m = _join_metrics_from_compare_hist(out_hist_path=it.get("out_hist_path"))
        if m.get("status") != "ok":
            missing_hist += 1

        # Fill arrays
        if exp_a.exposure_before_policy is not None:
            exp_before_a.append(float(exp_a.exposure_before_policy))
        if exp_a.exposure_after_policy is not None:
            exp_after_a.append(float(exp_a.exposure_after_policy))
        if exp_a.policy_ratio_after_over_before is not None:
            exp_ratio_a.append(float(exp_a.policy_ratio_after_over_before))

        if exp_b.exposure_before_policy is not None:
            exp_before_b.append(float(exp_b.exposure_before_policy))
        if exp_b.exposure_after_policy is not None:
            exp_after_b.append(float(exp_b.exposure_after_policy))
        if exp_b.policy_ratio_after_over_before is not None:
            exp_ratio_b.append(float(exp_b.policy_ratio_after_over_before))

        capped_rate_a.append(bool(eff_a.capped_symbol_count > 0))
        capped_rate_b.append(bool(eff_b.capped_symbol_count > 0))
        boosted_rate_b.append(bool(eff_b.boosted_symbol_count > 0))
        shrunk_rate_b.append(bool(eff_b.shrunk_symbol_count > 0))
        if tp_th.scale_buy is not None:
            tp_scale_buy.append(float(tp_th.scale_buy))
        if tp_th.buy_raw is not None:
            tp_buy_raw.append(float(tp_th.buy_raw))
        if tp_th.buy_budget is not None:
            tp_buy_budget.append(float(tp_th.buy_budget))
        if tp_th.scale_sell_regular is not None:
            tp_scale_sell_regular.append(float(tp_th.scale_sell_regular))
        if tp_th.sell_raw is not None:
            tp_sell_raw.append(float(tp_th.sell_raw))
        if tp_th.sell_budget is not None:
            tp_sell_budget.append(float(tp_th.sell_budget))
        if tp_th.sell_forced is not None:
            tp_sell_forced.append(float(tp_th.sell_forced))
        if tp_th.held_symbols is not None:
            tp_rate_held_zero.append(bool(int(tp_th.held_symbols) == 0))

        if m.get("status") == "ok":
            ma = (m.get("a") or {}) if isinstance(m.get("a"), dict) else {}
            mb = (m.get("b") or {}) if isinstance(m.get("b"), dict) else {}
            md = (m.get("delta") or {}) if isinstance(m.get("delta"), dict) else {}
            if ma.get("total_return") is not None:
                ret_a.append(float(ma["total_return"]))
            if mb.get("total_return") is not None:
                ret_b.append(float(mb["total_return"]))
            if ma.get("max_drawdown") is not None:
                dd_a.append(float(ma["max_drawdown"]))
            if mb.get("max_drawdown") is not None:
                dd_b.append(float(mb["max_drawdown"]))
            if md.get("total_return") is not None:
                dt_ret.append(float(md["total_return"]))
            if md.get("max_drawdown") is not None:
                dt_dd.append(float(md["max_drawdown"]))
            if md.get("trade_count") is not None:
                dt_tc.append(float(md["trade_count"]))

        rows.append(
            {
                "window_end": we,
                "status": "ok",
                "exposure": {
                    "a": exp_a.__dict__,
                    "b": exp_b.__dict__,
                },
                "sizer_effects": {
                    "a": eff_a.__dict__,
                    "b": eff_b.__dict__,
                },
                "trading_policy_throttle": tp_th.__dict__,
                "metrics": m,
            }
        )

    # Core "rootcause" explanation (human readable + numeric)
    # Heuristic: if TradingPolicy post/before ratio is very low, it dominates the system behavior.
    ratio_p50_a = _p(exp_ratio_a, 0.50) if exp_ratio_a else None
    ratio_p50_b = _p(exp_ratio_b, 0.50) if exp_ratio_b else None
    main_bottleneck = None
    if ratio_p50_b is not None and ratio_p50_b < 0.30:
        main_bottleneck = "trading_policy_cash_throttle"
    else:
        main_bottleneck = "position_sizing_or_signal_quality"

    def _pct(x: float | None) -> str:
        if x is None:
            return "NA"
        return f"{x * 100:.2f}%"

    reason_human = (
        "bayes_kelly 的增益看起来不大，通常不是“算法没用”，而是被更上游的约束/信号强度限制住。"
        f"在本批次证据里，TradingPolicy 将计划总仓位从“策略原始目标”压缩到约 {_pct(ratio_p50_b)}（p50），"
        "因此仓位器再怎么优化，最多也只能在这部分仓位上做增益。"
    )
    scale_buy_p50 = _p(tp_scale_buy, 0.50) if tp_scale_buy else None
    if scale_buy_p50 is not None and scale_buy_p50 < 0.50:
        reason_human += (
            f" 进一步定位：TradingPolicy 的“单日买入换手预算”触发了缩放，典型 scale_buy(p50)≈{_pct(scale_buy_p50)}，"
            "人话：不允许一天把仓位买满，只能分多天逐步建仓（更稳，但会牺牲资金使用效率）。"
        )
    scale_sell_p50 = _p(tp_scale_sell_regular, 0.50) if tp_scale_sell_regular else None
    if scale_sell_p50 is not None and scale_sell_p50 < 0.50:
        reason_human += (
            f" 同时观察到卖出侧也被预算限制：scale_sell_regular(p50)≈{_pct(scale_sell_p50)}，"
            "人话：当日常规卖出（不含强制卖出）也被限制在预算内，可能导致减仓/止损变慢。"
        )

    out: dict[str, Any] = {
        "schema_id": "position_sizing_rootcause_v1",
        "generated_at": _utc_now_iso(),
        "facts_only": True,
        "monitoring_only": True,
        "usage_contract": {
            "result_usage_scope": "rootcause_readonly_diagnostics_only",
            "current_promote_guidance": "not_general_current_promote_evidence",
            "usage_note": (
                "本 rootcause 报告只用于解释 PositionSizing compare 的限制因素与收益归因；"
                "不能单独替代 formal-current 或 current-aligned replay。"
            ),
            "source_compare_usage_contract": dict(source_compare_usage_contract),
            "facts_only": True,
        },
        "inputs": {
            "compare_batch_last_path": str(batch_path).replace("\\", "/"),
            "plan_root_a": str(plan_root_a).replace("\\", "/"),
            "plan_root_b": str(plan_root_b).replace("\\", "/"),
            "mode_a": mode_a,
            "mode_b": mode_b,
            "eval_horizon_trading_days": hz,
            "window_end_min": (min(window_ends) if window_ends else None),
            "window_end_max": (max(window_ends) if window_ends else None),
        },
        "summary": {
            "n_window_ends": int(len(window_ends)),
            "n_rows_ok": int(sum(1 for r in rows if r.get("status") == "ok")),
            "n_missing_plan": int(missing_plan),
            "n_missing_compare_hist": int(missing_hist),
            "main_bottleneck_guess": str(main_bottleneck),
            "reason_human": reason_human,
            "key_numbers": {
                # “收益口径说明（防误读）”：这是每个 horizon=60 的滚动窗口指标的分布统计，不是两年累计收益。
                "total_return_60d_mean_a": _mean(ret_a),
                "total_return_60d_mean_b": _mean(ret_b),
                "delta_total_return_mean": _mean(dt_ret),
                "delta_max_drawdown_mean": _mean(dt_dd),
                "delta_trade_count_mean": _mean(dt_tc),
                "policy_ratio_after_over_before_p50_a": ratio_p50_a,
                "policy_ratio_after_over_before_p50_b": ratio_p50_b,
                "exposure_after_policy_p50_a": _p(exp_after_a, 0.50),
                "exposure_after_policy_p50_b": _p(exp_after_b, 0.50),
                "rate_any_cap_triggered_a": _rate(capped_rate_a),
                "rate_any_cap_triggered_b": _rate(capped_rate_b),
                "rate_any_boost_by_posterior_b": _rate(boosted_rate_b),
                "rate_any_shrink_by_posterior_or_bucket_b": _rate(shrunk_rate_b),
                "trading_policy_scale_buy_p50": scale_buy_p50,
                "trading_policy_scale_buy_mean": _mean(tp_scale_buy),
                "trading_policy_buy_budget_p50": _p(tp_buy_budget, 0.50) if tp_buy_budget else None,
                "trading_policy_buy_raw_p50": _p(tp_buy_raw, 0.50) if tp_buy_raw else None,
                "trading_policy_scale_sell_regular_p50": scale_sell_p50,
                "trading_policy_scale_sell_regular_mean": _mean(tp_scale_sell_regular),
                "trading_policy_sell_budget_p50": _p(tp_sell_budget, 0.50) if tp_sell_budget else None,
                "trading_policy_sell_raw_p50": _p(tp_sell_raw, 0.50) if tp_sell_raw else None,
                "trading_policy_sell_forced_p50": _p(tp_sell_forced, 0.50) if tp_sell_forced else None,
                "trading_policy_rate_held_symbols_zero": _rate(tp_rate_held_zero),
            },
        },
        "details": {
            "window_rows": rows,
        },
    }

    if write:
        run_id = uuid.uuid4().hex[:8]
        _safe_write_json(OUT_LAST, out)
        hist_path = OUT_HIST_DIR / f"{run_id}_position_sizing_rootcause.json"
        _safe_write_json(hist_path, out)
        out["artifacts"] = {
            "out_last": str(OUT_LAST).replace("\\", "/"),
            "out_hist": str(hist_path).replace("\\", "/"),
        }

    return out


def _parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--compare-batch-last",
        default="runtime_data/position_sizing_mode_offline_compare_batch_last.json",
        help="仓位模式 A/B 对照 batch SSOT（facts-only）",
    )
    ap.add_argument("--write", action="store_true", help="写入 *_last.json 与 history（默认写入）")
    ap.add_argument("--print-json", action="store_true", help="打印完整 JSON 到 stdout（用于调试）")
    return ap.parse_args()


def main() -> int:
    args = _parse_args()
    out = generate_position_sizing_rootcause_report(
        compare_batch_last_path=str(args.compare_batch_last),
        write=True if (not args.print_json) else bool(args.write),
    )
    if bool(args.print_json):
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        summ = (out.get("summary") or {}) if isinstance(out.get("summary"), dict) else {}
        kn = (summ.get("key_numbers") or {}) if isinstance(summ.get("key_numbers"), dict) else {}
        print(
            "position_sizing_rootcause_done",
            f"n={summ.get('n_rows_ok')}/{summ.get('n_window_ends')}",
            f"mean_total_return_60d_a={kn.get('total_return_60d_mean_a')}",
            f"mean_total_return_60d_b={kn.get('total_return_60d_mean_b')}",
            f"mean_delta_total_return={kn.get('delta_total_return_mean')}",
            f"policy_ratio_p50_b={kn.get('policy_ratio_after_over_before_p50_b')}",
            f"out_last={((out.get('artifacts') or {}).get('out_last') if isinstance(out.get('artifacts'), dict) else OUT_LAST.as_posix())}",
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
