"""Candidate generation service (Layer-1 候选预收敛，最小实现)."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import asdict
from math import isfinite
from numbers import Real
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    import pandas as pd

    from share.contracts.candidate_generation_contracts import (
        CandidateGenerationRequest,
        CandidateGenerationResult,
    )

JsonDict = dict[str, object]

_DISCOVERY_FACTOR_FIELDS: tuple[str, ...] = (
    "avg_amount_60d",
    "float_mv_billion",
    "return_20d",
    "volatility_20d",
)

RECOVERABLE_CANDIDATE_GENERATION_EXCEPTIONS = (
    ImportError,
    ModuleNotFoundError,
    RuntimeError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)


class _RankUniverseForTraderFn(Protocol):
    def __call__(
        self,
        df: pd.DataFrame,
        *,
        trader_type: str,
        policy_config: Mapping[str, object] | None = None,
    ) -> tuple[pd.DataFrame, object]: ...


def _safe_float(value: object) -> float | None:
    if not isinstance(value, (str, bytes, bytearray, Real)):
        return None
    try:
        parsed = float(value)
        return parsed if isfinite(parsed) else None
    except (TypeError, ValueError, OverflowError):
        return None


def generate_candidates_by_trader(
    request: CandidateGenerationRequest,
    *,
    stock_pool: pd.DataFrame,
    config: Mapping[str, object] | None = None,
) -> CandidateGenerationResult:
    from share.contracts.candidate_generation_contracts import (
        CandidateGenerationResult,
        CandidateScoreDict,
    )

    if request is None:
        raise ValueError("request is required")
    if stock_pool is None:
        raise ValueError("stock_pool is required")

    cfg: JsonDict = dict(config) if isinstance(config, Mapping) else {}
    score_field = str(cfg.get("score_field") or "amount")

    df = stock_pool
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

    # Discovery ranks are consumed by the AI request contract, which requires
    # all four local factors to be finite.  Do not let a missing price window
    # enter the rank and later serialize as non-standard JSON NaN/Infinity.
    # When an input fixture lacks these optional columns entirely, leave it to
    # the downstream contract to report the missing data; this preserves the
    # lightweight candidate-generation API used by older callers and tests.
    discovery_quality: JsonDict = {"status": "not_applicable"}
    if all(field in work.columns for field in _DISCOVERY_FACTOR_FIELDS):
        before_discovery_rows = int(len(work))
        finite_mask = work.loc[:, list(_DISCOVERY_FACTOR_FIELDS)].apply(
            lambda column: column.map(lambda value: _safe_float(value) is not None)
        ).all(axis=1)
        work = work.loc[finite_mask].copy()
        discovery_quality = {
            "status": "filtered",
            "required_fields": list(_DISCOVERY_FACTOR_FIELDS),
            "rows_before": before_discovery_rows,
            "rows_after": int(len(work)),
            "rows_dropped": int(before_discovery_rows - len(work)),
        }

    base_ranked = work

    rank_universe_for_trader: _RankUniverseForTraderFn | None
    try:
        from zservices.trading.trader_universe_policy import (
            rank_universe_for_trader as _rank_universe_for_trader,
        )

        rank_universe_for_trader = _rank_universe_for_trader
    except (ImportError, ModuleNotFoundError):  # pragma: no cover
        rank_universe_for_trader = None

    candidate_symbols_by_trader: dict[str, list[str]] = {}
    candidate_scores_by_trader: dict[str, list[CandidateScoreDict]] = {}
    per_trader_diagnostics: JsonDict = {}

    for trader_type in list(getattr(request, "trader_types", []) or []):
        tt = str(trader_type).lower()
        try:
            from zservices.trading.candidate_generation_config.index_service import (
                resolve_candidate_generation_config_for_trader,
            )

            tt_cfg = resolve_candidate_generation_config_for_trader(cfg, trader_type=tt)
        except RECOVERABLE_CANDIDATE_GENERATION_EXCEPTIONS:
            tt_cfg = cfg
        limit: int | None = None
        raw_limits = getattr(request, "max_candidates_by_trader", {}) or {}
        raw_limit = raw_limits.get(tt) if isinstance(raw_limits, dict) else None
        if raw_limit is not None:
            try:
                limit = int(raw_limit)
            except (TypeError, ValueError, OverflowError):
                limit = None

        ranked = base_ranked
        if rank_universe_for_trader is not None:
            try:
                ranked, decision = rank_universe_for_trader(
                    base_ranked,
                    trader_type=tt,
                    policy_config=tt_cfg,
                )
                per_trader_diagnostics[tt] = {
                    "effective_config": {
                        "keys": sorted([str(k) for k in (tt_cfg or {}).keys()]),
                        "config_version_id": str((tt_cfg or {}).get("config_version_id") or ""),
                    },
                    "role_contract_version": str(getattr(decision, "role_contract_version", "") or ""),
                    "role_identity": str(getattr(decision, "role_identity", "") or ""),
                    "divergence_seed_fields": list(getattr(decision, "divergence_seed_fields", []) or []),
                    "policy": {
                        "score_field": str(getattr(decision, "score_field", "")),
                        "used_fields": list(getattr(decision, "used_fields", []) or []),
                        "role_contract_version": str(getattr(decision, "role_contract_version", "") or ""),
                        "role_identity": str(getattr(decision, "role_identity", "") or ""),
                        "divergence_seed_fields": list(getattr(decision, "divergence_seed_fields", []) or []),
                        "degraded": bool(getattr(decision, "degraded", False)),
                        "degrade_reason": str(getattr(decision, "degrade_reason", "")),
                    }
                }
            except RECOVERABLE_CANDIDATE_GENERATION_EXCEPTIONS as exc:
                per_trader_diagnostics[tt] = {
                    "effective_config": {"keys": sorted([str(k) for k in (tt_cfg or {}).keys()])},
                    "policy": {"degraded": True, "degrade_reason": f"policy_error: {exc!s}"}
                }
                ranked = base_ranked

        picked = ranked if not limit or limit <= 0 else ranked.head(int(limit))
        syms = picked["symbol"].astype(str).tolist()
        candidate_symbols_by_trader[tt] = syms

        scores: list[CandidateScoreDict] = []
        if "_policy_score" in picked.columns:
            for idx, (_, row) in enumerate(picked.iterrows(), start=1):
                policy_factors: dict[str, float] = {}
                for k in ("avg_amount_60d", "float_mv_billion", "volatility_20d", "return_20d"):
                    if k in picked.columns:
                        v = _safe_float(row.get(k))
                        if v is not None:
                            policy_factors[k] = float(v)
                score_val = _safe_float(row.get("_policy_score"))
                policy_item: CandidateScoreDict = {
                    "symbol": str(row.get("symbol")),
                    "rank": int(idx),
                    "factors": policy_factors,
                    "meta": {},
                }
                if score_val is not None:
                    policy_item["score"] = float(score_val)
                scores.append(policy_item)
        elif "_cg_score" in picked.columns:
            for idx, (_, row) in enumerate(picked.iterrows(), start=1):
                cg_factors: dict[str, float] = {}
                if score_field:
                    v = _safe_float(row.get(score_field))
                    if v is not None:
                        cg_factors[score_field] = float(v)
                score_val = _safe_float(row.get("_cg_score"))
                cg_item: CandidateScoreDict = {
                    "symbol": str(row.get("symbol")),
                    "rank": int(idx),
                    "factors": cg_factors,
                    "meta": {},
                }
                if score_val is not None:
                    cg_item["score"] = float(score_val)
                scores.append(cg_item)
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
            "discovery_feature_quality": discovery_quality,
            "per_trader": per_trader_diagnostics,
        },
    )


def write_candidate_generation_snapshot(result: CandidateGenerationResult, path: str) -> None:
    if not path:
        raise ValueError("path is required")
    data = result.to_dict() if hasattr(result, "to_dict") else asdict(result)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


__all__ = ["generate_candidates_by_trader", "write_candidate_generation_snapshot"]
