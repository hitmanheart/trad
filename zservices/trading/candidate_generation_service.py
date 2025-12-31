"""Candidate generation service (Layer-1 候选预收敛，最小实现)."""

from __future__ import annotations

import json
from dataclasses import asdict
from typing import Any


def _safe_float(value: Any) -> float | None:
    try:
        if value is None:
            return None
        return float(value)
    except Exception:
        return None


def generate_candidates_by_trader(
    request,
    *,
    stock_pool,
    config: dict[str, Any] | None = None,
):
    from share.contracts.candidate_generation_contracts import CandidateGenerationResult

    if request is None:
        raise ValueError("request is required")
    if stock_pool is None:
        raise ValueError("stock_pool is required")

    cfg = dict(config) if isinstance(config, dict) else {}
    score_field = str(cfg.get("score_field") or "amount")

    try:
        import pandas as pd
    except Exception as exc:  # pragma: no cover
        raise RuntimeError("pandas is required for candidate generation") from exc

    df: pd.DataFrame = stock_pool
    if df.empty:
        return CandidateGenerationResult(request=request, base_trade_date=request.as_of_date)

    work = df.copy()
    if "symbol" not in work.columns:
        work = work.reset_index().rename(columns={"index": "symbol"})

    # 关键契约：必须尊重 request.universe_symbols（SSOT 输入），先做交集过滤再排序/TopN。
    universe_symbols = list(getattr(request, "universe_symbols", []) or [])
    if universe_symbols:
        allowed_full = {str(s) for s in universe_symbols}
        allowed_base = {str(s).split(".")[0].zfill(6) for s in universe_symbols}

        work_sym = work["symbol"].astype(str)
        work_base = work_sym.str.split(".").str[0].str.zfill(6)
        mask = work_sym.isin(allowed_full) | work_base.isin(allowed_base)
        before_rows = int(len(work))
        work = work[mask]
        after_rows = int(len(work))
    else:
        before_rows = int(len(work))
        after_rows = int(len(work))

    if score_field not in work.columns:
        score_field = (
            "amount"
            if "amount" in work.columns
            else "float_mv"
            if "float_mv" in work.columns
            else ""
        )

    if score_field:
        work["_cg_score"] = work[score_field].apply(_safe_float)
        work = work.sort_values(by=["_cg_score", "symbol"], ascending=[False, True])
    else:
        work = work.sort_values(by=["symbol"], ascending=[True])

    base_ranked = work

    try:
        from zservices.trading.trader_universe_policy import rank_universe_for_trader
    except Exception:  # pragma: no cover
        rank_universe_for_trader = None  # type: ignore[assignment]

    candidate_symbols_by_trader: dict[str, list[str]] = {}
    candidate_scores_by_trader: dict[str, list[dict[str, Any]]] = {}
    per_trader_diagnostics: dict[str, Any] = {}

    for trader_type in list(getattr(request, "trader_types", []) or []):
        tt = str(trader_type).lower()
        limit = None
        try:
            limit = int((getattr(request, "max_candidates_by_trader", {}) or {}).get(tt))
        except Exception:
            limit = None

        ranked = base_ranked
        if rank_universe_for_trader is not None:
            try:
                ranked, decision = rank_universe_for_trader(base_ranked, trader_type=tt)
                per_trader_diagnostics[tt] = {
                    "policy": {
                        "score_field": str(getattr(decision, "score_field", "")),
                        "used_fields": list(getattr(decision, "used_fields", []) or []),
                        "degraded": bool(getattr(decision, "degraded", False)),
                        "degrade_reason": str(getattr(decision, "degrade_reason", "")),
                    }
                }
            except Exception as exc:
                per_trader_diagnostics[tt] = {
                    "policy": {"degraded": True, "degrade_reason": f"policy_error: {exc!s}"}
                }
                ranked = base_ranked

        picked = ranked if not limit or limit <= 0 else ranked.head(int(limit))
        syms = picked["symbol"].astype(str).tolist()
        candidate_symbols_by_trader[tt] = syms

        scores: list[dict[str, Any]] = []
        if "_policy_score" in picked.columns:
            for idx, (_, row) in enumerate(picked.iterrows(), start=1):
                factors: dict[str, float] = {}
                for k in ("avg_amount_60d", "float_mv_billion", "volatility_20d", "return_20d"):
                    if k in picked.columns:
                        v = _safe_float(row.get(k))
                        if v is not None:
                            factors[k] = float(v)
                scores.append(
                    {
                        "symbol": str(row.get("symbol")),
                        "score": _safe_float(row.get("_policy_score")),
                        "rank": int(idx),
                        "factors": factors,
                        "meta": {},
                    }
                )
        elif "_cg_score" in picked.columns:
            for idx, (_, row) in enumerate(picked.iterrows(), start=1):
                scores.append(
                    {
                        "symbol": str(row.get("symbol")),
                        "score": _safe_float(row.get("_cg_score")),
                        "rank": int(idx),
                        "factors": {score_field: _safe_float(row.get(score_field))}
                        if score_field
                        else {},
                        "meta": {},
                    }
                )
        candidate_scores_by_trader[tt] = scores

    return CandidateGenerationResult(
        request=request,
        base_trade_date=getattr(request, "as_of_date", None),
        candidate_symbols_by_trader=candidate_symbols_by_trader,
        candidate_scores_by_trader=candidate_scores_by_trader,
        diagnostics={
            "config": cfg,
            "universe_filter": {
                "input_universe_count": int(len(universe_symbols)),
                "stock_pool_rows_before": int(before_rows),
                "stock_pool_rows_after": int(after_rows),
            },
            "per_trader": per_trader_diagnostics,
        },
    )


def write_candidate_generation_snapshot(result, path: str) -> None:
    if not path:
        raise ValueError("path is required")
    data = result.to_dict() if hasattr(result, "to_dict") else asdict(result)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


__all__ = ["generate_candidates_by_trader", "write_candidate_generation_snapshot"]
