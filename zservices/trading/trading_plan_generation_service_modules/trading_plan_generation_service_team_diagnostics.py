# 路径: zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_team_diagnostics.py
# 文件: trading_plan_generation_service_team_diagnostics.py
# 职责: team signals 的诊断指标（facts-only）实现下沉。

from __future__ import annotations

from typing import Any


def _compute_team_signal_homogeneity(
    *,
    per_trader_signals: dict[str, dict[str, dict[str, Any]]],
    ranked: list[tuple[str, float, int, float]],
    chosen: list[str],
) -> dict[str, Any]:
    """Compute lightweight homogeneity metrics for team signals (facts-only).

    Design:
    - Use *final per-trader buy signals* (already capped) to keep it cheap and directly
      relevant to today's plan.
    - Diagnostics-only; MUST NOT affect trading decisions.
    """
    traders = sorted(str(k) for k in per_trader_signals.keys())
    sym_sets: dict[str, set[str]] = {
        str(tr): {str(s) for s in (per_trader_signals.get(tr) or {}).keys() if str(s)}
        for tr in traders
    }

    pairs: list[dict[str, Any]] = []
    j_vals: list[float] = []
    max_pair: dict[str, Any] | None = None
    for i, a in enumerate(traders):
        for b in traders[i + 1 :]:
            sa = sym_sets.get(a) or set()
            sb = sym_sets.get(b) or set()
            inter = len(sa & sb)
            uni = len(sa | sb)
            j = float(inter) / float(uni) if uni > 0 else None
            row = {
                "a": str(a),
                "b": str(b),
                "intersection": int(inter),
                "union": int(uni),
                "jaccard": float(j) if j is not None else None,
            }
            pairs.append(row)
            if j is not None:
                j_vals.append(float(j))
                if max_pair is None or float(j) > float(max_pair.get("jaccard") or 0.0):
                    max_pair = dict(row)

    # Consensus stats from ranked list (how many traders agree on each candidate).
    chosen_set = {str(s) for s in chosen if str(s)}
    consensus: list[int] = []
    if ranked:
        for sym, _mx, cnt, _sm in ranked:
            if chosen_set and str(sym) not in chosen_set:
                continue
            consensus.append(int(cnt))

    return {
        "facts_only": True,
        "trader_count": int(len(traders)),
        "symbol_count_by_trader": {tr: int(len(sym_sets.get(tr) or set())) for tr in traders},
        "pairwise_jaccard": pairs,
        "avg_pairwise_jaccard": float(sum(j_vals) / len(j_vals)) if j_vals else None,
        "max_pairwise_jaccard": max_pair,
        "consensus_count_stats": {
            "scope": "chosen" if chosen_set else "ranked",
            "count": int(len(consensus)),
            "min": int(min(consensus)) if consensus else None,
            "max": int(max(consensus)) if consensus else None,
            "avg": float(sum(consensus) / len(consensus)) if consensus else None,
        },
    }


def _compute_team_contribution_summary(
    *,
    contribs: dict[str, list[tuple[str, float, float]]],
    chosen: list[str],
    weights_by_trader: dict[str, float],
) -> dict[str, Any]:
    """Summarize which trader contributes how much to today's chosen symbols (facts-only)."""
    chosen_set = {str(s) for s in chosen if str(s)}
    if not chosen_set:
        return {"facts_only": True, "reason": "no_chosen_symbols"}

    score_by_trader: dict[str, float] = {}
    symbols_by_trader: dict[str, set[str]] = {}
    total = 0.0
    for sym in sorted(chosen_set):
        for tr, rs, tw in (contribs.get(sym) or []):
            try:
                sc = float(max(0.0, float(rs))) * float(max(0.0, float(tw)))
            except (TypeError, ValueError, OverflowError):
                continue
            if sc <= 0.0:
                continue
            t = str(tr)
            score_by_trader[t] = float(score_by_trader.get(t, 0.0) + sc)
            symbols_by_trader.setdefault(t, set()).add(str(sym))
            total += float(sc)

    rows: list[dict[str, Any]] = []
    for tr in sorted({str(k) for k in weights_by_trader.keys()} | {str(k) for k in score_by_trader.keys()}):
        sc = float(score_by_trader.get(tr, 0.0))
        pct = float(sc) / float(total) if total > 0 else 0.0
        rows.append(
            {
                "trader": str(tr),
                "weight_used": float(weights_by_trader.get(tr, 0.0) or 0.0),
                "contribution_score": float(sc),
                "contribution_pct": float(pct),
                "symbol_count": int(len(symbols_by_trader.get(tr) or set())),
            }
        )
    rows.sort(
        key=lambda x: (float(x.get("contribution_pct") or 0.0), float(x.get("contribution_score") or 0.0)),
        reverse=True,
    )
    return {
        "facts_only": True,
        "scope": "chosen_symbols",
        "chosen_symbol_count": int(len(chosen_set)),
        "method": "sum(raw_strength*trader_weight) over chosen symbols, then normalize",
        "total_weighted_score": float(total),
        "by_trader": rows,
    }
