#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/trading_policy_tuning_gate_preview.py
文件名：trading_policy_tuning_gate_preview.py
文件职责：
- fix-RL-1 / 推荐路线：TradingPolicy 调参“预览门禁报告”（facts-only, monitoring-only）。

回答 3 个业务问题（用人话 + 数字）：
1) 现在到底是不是“太保守导致不赚钱”（例如现金占比过高/压仓过强）？
2) tuning 目前搜到的最佳参数，方向是更保守还是更激进？是否与“更赚钱”目标一致？
3) 是否具备推进到更强（更贵）方案的条件（例如把 TradingPolicy 也纳入 production auto）？

设计约束（低风险、低复杂度、不改变业务语义）：
- 只读本地 SSOT：runtime_data/trading_policy_tuning_last.json + runtime_data/position_sizing_rootcause_last.json
- 只输出 SSOT：runtime_data/trading_policy_tuning_gate_preview_last.json（+ history）
- 不修改任何生产配置/权重；不写 paper_active；不触发下单。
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
TUNING_LAST = RUNTIME_DIR / "trading_policy_tuning_last.json"
ROOTCAUSE_LAST = RUNTIME_DIR / "position_sizing_rootcause_last.json"

OUT_LAST = RUNTIME_DIR / "trading_policy_tuning_gate_preview_last.json"
OUT_HIST_DIR = RUNTIME_DIR / "trading_policy_tuning_gate_preview_history"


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


def _mean(arr: list[float]) -> float | None:
    if not arr:
        return None
    return float(statistics.mean(arr))


def _pct(x: float | None) -> str:
    if x is None:
        return "NA"
    return f"{x * 100:.2f}%"


@dataclass(frozen=True)
class _CandidateView:
    cash_shift: float | None
    turnover_scale: float | None
    entry_delta_shift: float | None
    score: float | None
    total_return: float | None
    max_drawdown: float | None
    trade_count: float | None
    avg_cash_ratio: float | None
    avg_invested_ratio: float | None


def _candidate_view(row: dict[str, Any]) -> _CandidateView:
    cand = row.get("candidate") if isinstance(row.get("candidate"), dict) else {}
    mb = row.get("metrics_basic") if isinstance(row.get("metrics_basic"), dict) else {}
    ex = row.get("execution_diagnostics") if isinstance(row.get("execution_diagnostics"), dict) else {}
    cash = ex.get("cash_utilization") if isinstance(ex.get("cash_utilization"), dict) else {}
    return _CandidateView(
        cash_shift=_try_float(cand.get("cash_shift")),
        turnover_scale=_try_float(cand.get("turnover_scale")),
        entry_delta_shift=_try_float(cand.get("entry_delta_shift")),
        score=_try_float(row.get("score")),
        total_return=_try_float(mb.get("total_return")),
        max_drawdown=_try_float(mb.get("max_drawdown")),
        trade_count=_try_float(mb.get("trade_count")),
        avg_cash_ratio=_try_float(cash.get("avg_cash_ratio")),
        avg_invested_ratio=_try_float(cash.get("avg_invested_ratio")),
    )


def generate_trading_policy_tuning_gate_preview_report(
    *,
    tuning_last_path: str = str(TUNING_LAST),
    rootcause_last_path: str = str(ROOTCAUSE_LAST),
    low_exposure_ratio_threshold: float = 0.25,
    high_cash_ratio_threshold: float = 0.60,
    min_windows_for_auto_promotion: int = 52,
    write: bool = True,
) -> dict[str, Any]:
    tuning = _load_json_dict(Path(tuning_last_path))
    root = _load_json_dict(Path(rootcause_last_path))

    if tuning is None:
        out = {
            "schema_id": "trading_policy_tuning_gate_preview_v1",
            "generated_at": _utc_now_iso(),
            "facts_only": True,
            "monitoring_only": True,
            "status": "missing_tuning_last",
            "reason_human": "缺少 trading_policy_tuning_last.json：无法判断 TradingPolicy 是否过度保守/是否存在可用调参候选。",
            "inputs": {"tuning_last_path": str(tuning_last_path).replace("\\", "/"), "rootcause_last_path": str(rootcause_last_path).replace("\\", "/")},
        }
        if write:
            run_id = uuid.uuid4().hex[:8]
            _safe_write_json(OUT_LAST, out)
            _safe_write_json(OUT_HIST_DIR / f"{run_id}_trading_policy_tuning_gate_preview.json", out)
        return out

    best = tuning.get("best") if isinstance(tuning.get("best"), dict) else {}
    results = tuning.get("results") if isinstance(tuning.get("results"), list) else []
    window_end = tuning.get("window_end")

    best_v = _candidate_view(best)

    # Find baseline candidate (0, 1.0, 0)
    baseline_row = None
    for r in results:
        if not isinstance(r, dict):
            continue
        c = r.get("candidate") if isinstance(r.get("candidate"), dict) else {}
        if _try_float(c.get("cash_shift")) == 0.0 and _try_float(c.get("turnover_scale")) == 1.0 and _try_float(c.get("entry_delta_shift")) == 0.0:
            baseline_row = r
            break
    baseline_v = _candidate_view(baseline_row) if isinstance(baseline_row, dict) else None

    # Rootcause signals
    kn = ((root or {}).get("summary") or {}).get("key_numbers") if isinstance(((root or {}).get("summary") or {}).get("key_numbers"), dict) else {}
    policy_ratio_p50_b = _try_float(kn.get("policy_ratio_after_over_before_p50_b"))
    rate_cap_a = _try_float(kn.get("rate_any_cap_triggered_a"))
    rate_boost_b = _try_float(kn.get("rate_any_boost_by_posterior_b"))
    main_bottleneck = ((root or {}).get("summary") or {}).get("main_bottleneck_guess")

    is_low_exposure = (policy_ratio_p50_b is not None) and (policy_ratio_p50_b < float(low_exposure_ratio_threshold))
    is_high_cash = (best_v.avg_cash_ratio is not None) and (best_v.avg_cash_ratio > float(high_cash_ratio_threshold))

    # Core recommendation logic (preview-only)
    # - If low exposure and tuning best is also high cash: tuning search space likely points to stability, not profit.
    # - Recommend expanding tuning grid first (still facts-only), before promoting any auto changes.
    decision = {"recommended_stage": "stay_recommended_route", "recommend_backup_auto_promotion": False}
    # 推荐动作必须与 reason_human 口径一致：
    # - 只有在“压仓偏强 + best 仍高现金（明显过度保守）”时才建议继续扩展搜索空间；
    # - 如果压仓偏强但 best 已不高现金：优先走 paper 灰度收集反馈（不要无休止扩网格）。
    recommended_next_action = "paper_apply_best_candidate_then_recheck"
    if is_low_exposure and is_high_cash:
        recommended_next_action = "expand_tuning_search_space_for_profit"

    # Human reason (must be readable)
    reason_lines = []
    reason_lines.append(f"RootCause：policy_ratio_p50_b={_pct(policy_ratio_p50_b)}（TradingPolicy 压仓强度；越低越保守）。")
    reason_lines.append(
        f"Tuning(best)：cash_shift={best_v.cash_shift}, turnover_scale={best_v.turnover_scale}, entry_delta_shift={best_v.entry_delta_shift}；"
        f"avg_cash_ratio≈{_pct(best_v.avg_cash_ratio)}，avg_invested_ratio≈{_pct(best_v.avg_invested_ratio)}。"
    )
    if is_low_exposure and is_high_cash:
        reason_lines.append("判断：当前不赚钱更像“过度保守/压仓过强”；但 tuning 搜到的最佳候选仍偏保守（现金占比高），方向可能与“更赚钱”目标不一致。")
        reason_lines.append("建议：先扩展 tuning 的候选搜索空间（加入更激进的 cash_shift/turnover/entry_delta 组合）做事实对照，再谈晋升到更强方案。")
    elif is_low_exposure:
        reason_lines.append("判断：存在压仓偏强；但 best 候选未显示明显高现金，仍需看多窗口证据，先按推荐路线走 paper 再晋升。")
    else:
        reason_lines.append("判断：压仓并不算极端；可以优先用 best 候选走 paper（不影响生产默认），再看多窗口回测是否稳定更赚钱。")

    # Backup plan promotion gate (conservative)
    # We only allow recommending backup (production auto) if we already have multi-window evidence (not just 1 window_end tuning).
    # This tool does not compute multi-window tuning; it only checks if such evidence exists.
    have_multi_window = False
    if isinstance(root, dict):
        # RootCause itself was computed on many window_ends (n_rows_ok).
        n_rows_ok = _try_float((root.get("summary") or {}).get("n_rows_ok"))
        have_multi_window = (n_rows_ok is not None) and (n_rows_ok >= float(min_windows_for_auto_promotion))
    # Even if we have multi-window rootcause, we still do NOT have multi-window tuning evidence.
    # So recommend_backup_auto_promotion stays False by default.
    decision["gate"] = {
        "low_exposure_ratio_threshold": float(low_exposure_ratio_threshold),
        "high_cash_ratio_threshold": float(high_cash_ratio_threshold),
        "min_windows_for_auto_promotion": int(min_windows_for_auto_promotion),
        "is_low_exposure": bool(is_low_exposure),
        "is_high_cash_in_best": bool(is_high_cash),
        "have_multi_window_rootcause": bool(have_multi_window),
        "have_multi_window_tuning": False,
    }

    # Provide a concrete expansion plan (numbers, not vague)
    expansion = {
        "cash_shift_options": [-0.15, -0.10, -0.05],
        "turnover_scale_options": [0.8, 1.0, 1.2],
        "entry_delta_shift_options": [-0.09, -0.06, -0.03],
        "why_human": "人话：把“更敢买/更少留现金/更容易入场”的方向也纳入对照，看看是否能显著提高收益（同时用回撤门禁兜底）。",
    }
    grid_used: dict[str, Any] | None = None
    try:
        t_inputs = tuning.get("inputs") if isinstance(tuning.get("inputs"), dict) else {}
        grid_used = t_inputs.get("tuning_grid_options") if isinstance(t_inputs.get("tuning_grid_options"), dict) else None
    except AttributeError:
        grid_used = None

    # Top-3 candidates by score for context
    cands = []
    for r in results:
        if not isinstance(r, dict):
            continue
        v = _candidate_view(r)
        cands.append(v)
    cands_sorted = sorted([x for x in cands if x.score is not None], key=lambda x: float(x.score), reverse=True)
    top3 = [
        {
            "candidate": {"cash_shift": x.cash_shift, "turnover_scale": x.turnover_scale, "entry_delta_shift": x.entry_delta_shift},
            "score": x.score,
            "metrics_basic": {"total_return": x.total_return, "max_drawdown": x.max_drawdown, "trade_count": x.trade_count},
            "cash_utilization": {"avg_cash_ratio": x.avg_cash_ratio, "avg_invested_ratio": x.avg_invested_ratio},
        }
        for x in cands_sorted[:3]
    ]

    out: dict[str, Any] = {
        "schema_id": "trading_policy_tuning_gate_preview_v1",
        "generated_at": _utc_now_iso(),
        "facts_only": True,
        "monitoring_only": True,
        "status": str(tuning.get("status") or "ok"),
        "inputs": {
            "tuning_last_path": str(tuning_last_path).replace("\\", "/"),
            "rootcause_last_path": str(rootcause_last_path).replace("\\", "/"),
        },
        "evidence": {
            "tuning": {
                "window_end": window_end,
                "summary": tuning.get("summary"),
                "grid_used": dict(grid_used) if isinstance(grid_used, dict) else None,
                "best_candidate": {
                    "candidate": {
                        "cash_shift": best_v.cash_shift,
                        "turnover_scale": best_v.turnover_scale,
                        "entry_delta_shift": best_v.entry_delta_shift,
                    },
                    "score": best_v.score,
                    "metrics_basic": {
                        "total_return": best_v.total_return,
                        "max_drawdown": best_v.max_drawdown,
                        "trade_count": best_v.trade_count,
                    },
                    "cash_utilization": {"avg_cash_ratio": best_v.avg_cash_ratio, "avg_invested_ratio": best_v.avg_invested_ratio},
                },
                "baseline_candidate": (
                    {
                        "candidate": {
                            "cash_shift": baseline_v.cash_shift,
                            "turnover_scale": baseline_v.turnover_scale,
                            "entry_delta_shift": baseline_v.entry_delta_shift,
                        },
                        "score": baseline_v.score,
                        "metrics_basic": {
                            "total_return": baseline_v.total_return,
                            "max_drawdown": baseline_v.max_drawdown,
                            "trade_count": baseline_v.trade_count,
                        },
                        "cash_utilization": {
                            "avg_cash_ratio": baseline_v.avg_cash_ratio,
                            "avg_invested_ratio": baseline_v.avg_invested_ratio,
                        },
                    }
                    if baseline_v is not None
                    else None
                ),
                "top3_by_score": top3,
            },
            "rootcause": {
                "main_bottleneck_guess": main_bottleneck,
                "policy_ratio_after_over_before_p50_b": policy_ratio_p50_b,
                "rate_any_cap_triggered_a": rate_cap_a,
                "rate_any_boost_by_posterior_b": rate_boost_b,
            },
        },
        "decision": {
            **decision,
            "recommended_next_action": recommended_next_action,
            "recommended_expansion_plan": expansion if recommended_next_action == "expand_tuning_search_space_for_profit" else None,
        },
        "reason_human": " ".join([str(x) for x in reason_lines if str(x).strip()]),
        "reason_metrics": {
            "policy_ratio_after_over_before_p50_b": policy_ratio_p50_b,
            "best_avg_cash_ratio": best_v.avg_cash_ratio,
            "best_avg_invested_ratio": best_v.avg_invested_ratio,
            "low_exposure_ratio_threshold": float(low_exposure_ratio_threshold),
            "high_cash_ratio_threshold": float(high_cash_ratio_threshold),
            "is_low_exposure": bool(is_low_exposure),
            "is_high_cash_in_best": bool(is_high_cash),
        },
    }

    if write:
        run_id = uuid.uuid4().hex[:8]
        _safe_write_json(OUT_LAST, out)
        _safe_write_json(OUT_HIST_DIR / f"{run_id}_trading_policy_tuning_gate_preview.json", out)
        out["artifacts"] = {
            "out_last": str(OUT_LAST).replace("\\", "/"),
            "out_hist": str(OUT_HIST_DIR / f"{run_id}_trading_policy_tuning_gate_preview.json").replace("\\", "/"),
        }

    return out


def _parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tuning-last", default=str(TUNING_LAST), help="输入：trading_policy_tuning_last.json")
    ap.add_argument("--rootcause-last", default=str(ROOTCAUSE_LAST), help="输入：position_sizing_rootcause_last.json")
    ap.add_argument("--print-json", action="store_true", help="打印完整 JSON 到 stdout")
    return ap.parse_args()


def main() -> int:
    args = _parse_args()
    out = generate_trading_policy_tuning_gate_preview_report(
        tuning_last_path=str(args.tuning_last),
        rootcause_last_path=str(args.rootcause_last),
        write=not bool(args.print_json),
    )
    if bool(args.print_json):
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        rm = out.get("reason_metrics") if isinstance(out.get("reason_metrics"), dict) else {}
        dec = out.get("decision") if isinstance(out.get("decision"), dict) else {}
        print(
            "trading_policy_tuning_gate_preview_done",
            f"window_end={((out.get('evidence') or {}).get('tuning') or {}).get('window_end')}",
            f"policy_ratio_p50_b={rm.get('policy_ratio_after_over_before_p50_b')}",
            f"best_avg_cash_ratio={rm.get('best_avg_cash_ratio')}",
            f"recommended_next_action={dec.get('recommended_next_action')}",
            f"out_last={((out.get('artifacts') or {}).get('out_last') if isinstance(out.get('artifacts'), dict) else OUT_LAST.as_posix())}",
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
