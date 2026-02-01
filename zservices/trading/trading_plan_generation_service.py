"""
文件路径：zservices/trading/trading_plan_generation_service.py
文件名：trading_plan_generation_service.py
主要功能/职责：提供“交易计划生成”的稳定 canonical 入口（供 TRADER_PLAN_EXPORT 任务使用）。
"""

from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from enum import Enum
from pathlib import Path
from typing import Any

import pandas as pd


@dataclass(frozen=True)
class TradingPlanGenerationConfig:
    """交易计划生成配置（最小稳定口径）。"""

    total_value_default: float = 100000.0
    max_position_size: float = 0.1
    target_gross_exposure: float = 1.0
    # Long-term (B): cap the total gross exposure (paper lane default). This is NOT a fixed "market exposure";
    # it becomes the upper bound for the learned/policy-driven target exposure for the day.
    exposure_cap: float = 0.9
    # Phase B: CandidatePool != orders. Keep per-trader orders bounded/executable.
    max_orders_per_trader: int = 3
    # Dynamic order cap upper bound (avoid order explosion when target exposure is high and max_position_size is low).
    max_orders_per_trader_cap: int = 15
    # Phase B3-2: trader signals are derived from local OHLCV; cap how many
    # candidate symbols we evaluate per trader (this is NOT order count).
    max_candidate_eval_per_trader: int = 60
    # Calendar lookback window for loading local OHLCV when generating trader signals.
    candidate_ohlcv_lookback_days: int = 180
    # Local-only data preflight (long-term default): prevent "short history" or missing-market-data symbols
    # from silently entering the plan generation chain.
    enable_local_market_data_preflight: bool = True
    # "短股"阈值：最多允许 N 只“历史覆盖不足”的股票被剔除；超过则 fail-fast（避免输出误导性计划）。
    local_market_data_max_insufficient_history_symbols: int = 2
    # "数据落后"阈值：最多允许 N 只股票的 max_date < as_of_date（例如个别 symbol 未及时更新）被剔除；
    # 超过则 fail-fast（避免输出基于不完整本地 SSOT 的误导性产物）。
    local_market_data_max_behind_symbols: int = 2
    # Phase B2: evidence-driven arbitration (local SSOT only).
    enable_offline_eval_weights: bool = True
    offline_eval_report_path: str = "runtime_data/trading_plan_offline_eval_last.json"
    offline_eval_horizon: int = 60
    # If offline-eval evidence is too stale vs the current as_of_date, ignore it (facts-only safeguard).
    offline_eval_max_staleness_trading_days: int = 10
    # If offline-eval evidence is missing/stale, carry-forward the last applied weights for up to this many
    # *trading days*. Beyond the limit, fall back to equal-weight and require fresh evidence.
    offline_eval_carry_forward_max_staleness_trading_days: int = 30
    # Evidence quality gate: when offline-eval is present but too weak (short window / partial data / missing days),
    # do NOT overwrite last weights; instead carry-forward last applied weights.
    offline_eval_min_evidence_quality: float = 0.7
    offline_eval_min_data_quality: float = 0.9
    offline_eval_min_plan_coverage: float = 0.9
    # Allow at most N traders to have low evidence/data/coverage quality without blocking the whole update.
    # Rationale: an "explorer" trader may legitimately have partial local data; we still want stable/trend/opportunistic
    # weights to update based on solid evidence rather than being blocked by one noisy lane.
    offline_eval_max_low_quality_traders: int = 1
    # Weight smoothing to reduce churn: w = alpha*new + (1-alpha)*prev, then apply per-update delta cap.
    offline_eval_weight_ema_alpha: float = 0.2
    offline_eval_weight_max_delta_per_update: float = 0.1
    # Phase C3: cost model SSOT (keep consistent with offline eval/backtest).
    commission: float | None = None
    slippage: float | None = None
    cost_model_id: str = "cn_a_stock_v0"

    def transaction_cost_rate(self) -> float:
        """Planner-friendly combined cost rate (facts only; does not change semantics)."""
        commission, slippage, _ = _resolve_cost_model(self)
        return float(commission) + float(slippage)


def _resolve_cost_model(cfg: TradingPlanGenerationConfig) -> tuple[float, float, str]:
    """
    Resolve (commission, slippage) with SSOT fallback.

    SSOT: config.unified_config_v2.get_backtest_config().{commission, slippage}
    """
    # Prefer explicit config.
    if cfg.commission is not None and cfg.slippage is not None:
        return float(cfg.commission), float(cfg.slippage), "explicit(trading_plan_generation_config)"

    # Allow mixed explicit + SSOT (fill the missing side from SSOT).
    from config.unified_config_v2 import get_backtest_config

    bt = get_backtest_config()
    c = float(bt.commission) if cfg.commission is None else float(cfg.commission)
    s = float(bt.slippage) if cfg.slippage is None else float(cfg.slippage)
    return c, s, "ssot(config.backtest)"


def _build_cost_model_snapshot(cfg: TradingPlanGenerationConfig) -> dict[str, Any]:
    """Return a JSON-able snapshot for plan_metadata.cost_model."""
    commission, slippage, source = _resolve_cost_model(cfg)
    return {
        "model_id": str(getattr(cfg, "cost_model_id", "") or "cn_a_stock_v0"),
        "commission": float(commission),
        "slippage": float(slippage),
        "transaction_cost_rate": float(cfg.transaction_cost_rate()),
        "source": str(source),
    }


def _get_unified_data_manager():  # noqa: ANN001
    """Return the UnifiedDataManager via the canonical SSOT entrypoint.

    Note: call through the module attribute so tests can patch
    `zinfra.persistence.unified_data_manager.get_unified_data_manager` without
    patch drift.
    """
    from zinfra.persistence import unified_data_manager as udm

    # Plan generation must be replayable and must not trigger implicit downloads.
    return udm.get_local_unified_data_manager()


def _ensure_dir(path: str) -> None:
    os.makedirs(path, exist_ok=True)


def _date_minus_days(date_str: str, *, days: int) -> str:
    try:
        dt = datetime.strptime(str(date_str), "%Y-%m-%d")
        return (dt - timedelta(days=int(days))).strftime("%Y-%m-%d")
    except Exception:
        return str(date_str)


def _normalize_iso_ymd(date_str: str) -> str | None:
    """Normalize date string to YYYY-MM-DD (best-effort, local-only helper)."""
    s = str(date_str or "").strip()
    if not s:
        return None
    if len(s) >= 10 and s[4] == "-" and s[7] == "-":
        return s[:10]
    if len(s) >= 8 and s[:8].isdigit():
        y = s[:8]
        return f"{y[:4]}-{y[4:6]}-{y[6:8]}"
    try:
        return pd.to_datetime(s, errors="coerce").date().isoformat()
    except Exception:
        return None


def _compute_auto_exclusions_for_snapshot(
    *,
    snapshot: dict[str, Any],
    as_of_date: str,
    cfg: TradingPlanGenerationConfig,
    data_manager: Any | None,
) -> tuple[set[str], dict[str, Any]]:
    """Compute local-only, facts-only symbol exclusions for a stock-selection snapshot.

    Goals (long-term clean path):
    - 防止“短股/缺数据”静默进入计划生成（影响可执行性与评估口径）。
    - 明确剔除“停牌/不可交易（as_of 当日 volume<=0 或无 bar）”标的。
    - 输出 diagnostics（facts-only），用于 UI/报告解释与后续数据补齐治理。
    """
    diag: dict[str, Any] = {
        "status": "skipped",
        "as_of_date": str(as_of_date),
        "candidate_symbols_checked": 0,
        "excluded_total": 0,
        "excluded_behind": 0,
        "excluded_insufficient_history": 0,
        "excluded_not_tradable_as_of": 0,
        "excluded_preview": [],
        "facts_only": True,
        "source": "zservices.trading.trading_plan_generation_service",
    }

    if data_manager is None:
        diag["status"] = "skipped"
        diag["reason"] = "data_manager_missing"
        return set(), diag

    as_of_iso = _normalize_iso_ymd(str(as_of_date))
    if as_of_iso is None:
        diag["status"] = "skipped"
        diag["reason"] = "invalid_as_of_date"
        return set(), diag

    # Collect a bounded set of symbols that could realistically become orders.
    by_trader = snapshot.get("stock_selection_by_trader") or {}
    if not isinstance(by_trader, dict) or not by_trader:
        diag["status"] = "skipped"
        diag["reason"] = "empty_snapshot"
        return set(), diag

    preflight_candidates: list[str] = []
    for tr, payload in by_trader.items():
        if not isinstance(payload, dict):
            continue
        syms_obj = payload.get("selected_symbols") or []
        if not isinstance(syms_obj, list) or not syms_obj:
            continue
        scores_map = _extract_scores_from_stock_selection_snapshot(snapshot, trader_type=str(tr))
        syms = [str(s).strip() for s in syms_obj if str(s).strip()]
        if scores_map:
            syms = [s for s in syms if float(scores_map.get(s, 0.0) or 0.0) > 0.0]
        eval_syms = _select_eval_candidates(syms, scores_map, cap=int(cfg.max_candidate_eval_per_trader))
        preflight_candidates.extend(eval_syms)

    # De-dup (keep order stable-ish).
    candidates = _dedup_keep_order([str(s) for s in preflight_candidates if str(s)])
    diag["candidate_symbols_checked"] = int(len(candidates))
    if not candidates:
        diag["status"] = "skipped"
        diag["reason"] = "no_candidates"
        return set(), diag

    excluded: set[str] = set()
    # 1) Short-history gate (180 calendar days lookback; allow <=N exclusions; otherwise fail-fast).
    if bool(getattr(cfg, "enable_local_market_data_preflight", True)):
        try:
            from zservices.preflight.local_data_coverage_service import (
                LocalMarketDataCoverageError,
                ensure_local_stock_daily_covers_trading_day_window,
            )

            pre = ensure_local_stock_daily_covers_trading_day_window(
                symbols=list(candidates),
                window_end=str(as_of_iso),
                horizon_trading_days=int(cfg.offline_eval_horizon),
                calendar_lookback_days=int(cfg.candidate_ohlcv_lookback_days),
                max_insufficient_history_symbols=int(cfg.local_market_data_max_insufficient_history_symbols),
                max_behind_symbols=int(cfg.local_market_data_max_behind_symbols),
                sample_limit=max(200, int(len(candidates))),
                use_cache=True,
                write_report=True,
            )
            excluded_insuf = pre.get("excluded_symbols_insufficient_history") or []
            excluded_behind = pre.get("excluded_symbols_behind") or []
            excl_set: set[str] = set()
            if isinstance(excluded_insuf, list):
                s1 = {str(s).strip() for s in excluded_insuf if str(s).strip()}
                excl_set |= s1
                diag["excluded_insufficient_history"] = int(len(s1))
            if isinstance(excluded_behind, list):
                s2 = {str(s).strip() for s in excluded_behind if str(s).strip()}
                excl_set |= s2
                diag["excluded_behind"] = int(len(s2))
            if excl_set:
                excluded.update(excl_set)
            # Keep a small, stable preflight summary for explainability.
            diag["preflight"] = {
                "status": str(pre.get("status") or ""),
                "need_start_yyyymmdd": pre.get("need_start_yyyymmdd"),
                "need_end_yyyymmdd": pre.get("need_end_yyyymmdd"),
                "behind_count": pre.get("behind_count"),
                "insufficient_history": pre.get("insufficient_history"),
                "excluded_symbols_count": pre.get("excluded_symbols_count"),
                "max_insufficient_allowed": int(cfg.local_market_data_max_insufficient_history_symbols),
                "max_behind_allowed": int(cfg.local_market_data_max_behind_symbols),
                "degraded": bool(pre.get("degraded")),
            }
        except LocalMarketDataCoverageError as exc:
            # Fail-fast: missing/behind/too-many-short-history must block plan export.
            diag["status"] = "error"
            diag["reason"] = "local_market_data_preflight_failed"
            diag["preflight_error"] = getattr(exc, "diag", {"error": str(exc)})
            return set(), diag
        except Exception as exc:
            diag["status"] = "error"
            diag["reason"] = f"local_market_data_preflight_error:{exc}"
            return set(), diag

    # 2) Tradability gate on as_of_date (停牌/不可交易：volume<=0 or missing bar).
    not_tradable: list[str] = []
    for sym in candidates:
        if sym in excluded:
            continue
        try:
            df = data_manager.get_stock_data(symbol=str(sym), start_date=str(as_of_iso), end_date=str(as_of_iso))
        except Exception:
            df = None
        if df is None or getattr(df, "empty", True):
            not_tradable.append(str(sym))
            continue
        vol = None
        try:
            if hasattr(df, "columns") and "volume" in df.columns:
                # UnifiedDataManager returns trade_date indexed data; single-row window is expected here.
                vol = float(df["volume"].iloc[-1])
        except Exception:
            vol = None
        if vol is not None and vol <= 0.0:
            not_tradable.append(str(sym))
    if not_tradable:
        excluded.update({str(s).strip() for s in not_tradable if str(s).strip()})
        diag["excluded_not_tradable_as_of"] = int(len(not_tradable))

    diag["excluded_total"] = int(len(excluded))
    diag["excluded_preview"] = sorted(list(excluded))[:10]
    diag["status"] = "success"
    return excluded, diag


def _select_eval_candidates(
    symbols: list[str],
    scores_by_symbol: dict[str, float],
    *,
    cap: int,
) -> list[str]:
    """Select a bounded candidate list for local OHLCV evaluation (NOT orders)."""
    syms = _dedup_keep_order([str(s) for s in symbols if str(s)])
    limit = int(max(0, cap))
    if limit <= 0 or not syms:
        return []
    if not scores_by_symbol:
        return syms[:limit]

    scored: list[tuple[str, float]] = []
    for sym in syms:
        try:
            scored.append((sym, float(scores_by_symbol.get(sym, 0.0) or 0.0)))
        except Exception:
            scored.append((sym, 0.0))
    scored.sort(key=lambda x: x[1], reverse=True)
    return [s for s, _ in scored[:limit] if s]


def _plan_path_for(output_dir: str, trader_type: str | None) -> str:
    name = f"trading_plan_{trader_type}.json" if trader_type else "trading_plan_default.json"
    return os.path.join(output_dir, name)


def _baseline_plan_path_for(output_dir: str, trader_type: str | None) -> str:
    label = trader_type if trader_type else "default"
    return os.path.join(output_dir, f"trading_plan_baseline_{label}.json")


def _governed_plan_path_for(output_dir: str, trader_type: str | None) -> str:
    label = trader_type if trader_type else "default"
    return os.path.join(output_dir, f"trading_plan_governed_{label}.json")


def _autogen_preview_plan_path_for(output_dir: str, trader_type: str | None) -> str:
    """Shadow lane artifact path: AutoGen champions -> preview plan signals (facts-only).

    Important:
    - This artifact MUST NOT be used as production execution input.
    - It exists to enable offline replay/compare and promotion evidence generation.
    """
    label = trader_type if trader_type else "default"
    return os.path.join(output_dir, f"trading_plan_autogen_preview_{label}.json")


def _try_read_json_dict(path: str) -> dict[str, Any] | None:
    try:
        from pathlib import Path

        p = Path(str(path))
        if not p.exists():
            return None
        raw = p.read_text(encoding="utf-8").strip()
        if not raw:
            return None
        obj = json.loads(raw)
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def _compute_auto_exclusions_for_symbol_list(
    *,
    symbols: list[str],
    as_of_date: str,
    cfg: TradingPlanGenerationConfig,
    data_manager: Any | None,
    context: dict[str, Any],
) -> tuple[set[str], dict[str, Any]]:
    """Local-only, facts-only exclusions for a plain symbol list.

    Reuse the same D1/D2 semantics as snapshot preflight:
    - short-history gate (180 calendar days lookback; allow <=N exclusions; else fail-fast)
    - as_of tradability gate (missing bar / volume<=0 => exclude)
    """
    diag: dict[str, Any] = {
        "status": "skipped",
        "as_of_date": str(as_of_date),
        "symbols_checked": 0,
        "excluded_total": 0,
        "excluded_behind": 0,
        "excluded_insufficient_history": 0,
        "excluded_not_tradable_as_of": 0,
        "excluded_preview": [],
        "facts_only": True,
        "source": "zservices.trading.trading_plan_generation_service",
        "context": dict(context or {}),
    }

    if data_manager is None:
        diag["status"] = "skipped"
        diag["reason"] = "data_manager_missing"
        return set(), diag

    as_of_iso = _normalize_iso_ymd(str(as_of_date))
    if as_of_iso is None:
        diag["status"] = "skipped"
        diag["reason"] = "invalid_as_of_date"
        return set(), diag

    candidates = _dedup_keep_order([str(s).strip() for s in (symbols or []) if str(s).strip()])
    diag["symbols_checked"] = int(len(candidates))
    if not candidates:
        diag["status"] = "skipped"
        diag["reason"] = "empty_symbols"
        return set(), diag

    excluded: set[str] = set()

    # 1) Short-history gate (same as snapshot preflight).
    if bool(getattr(cfg, "enable_local_market_data_preflight", True)):
        try:
            from zservices.preflight.local_data_coverage_service import (
                LocalMarketDataCoverageError,
                ensure_local_stock_daily_covers_trading_day_window,
            )

            pre = ensure_local_stock_daily_covers_trading_day_window(
                symbols=list(candidates),
                window_end=str(as_of_iso),
                horizon_trading_days=int(cfg.offline_eval_horizon),
                calendar_lookback_days=int(cfg.candidate_ohlcv_lookback_days),
                max_insufficient_history_symbols=int(cfg.local_market_data_max_insufficient_history_symbols),
                max_behind_symbols=int(cfg.local_market_data_max_behind_symbols),
                sample_limit=max(200, int(len(candidates))),
                use_cache=True,
                write_report=True,
            )
            excluded_insuf = pre.get("excluded_symbols_insufficient_history") or []
            excluded_behind = pre.get("excluded_symbols_behind") or []
            excl_set: set[str] = set()
            if isinstance(excluded_insuf, list):
                s1 = {str(s).strip() for s in excluded_insuf if str(s).strip()}
                excl_set |= s1
                diag["excluded_insufficient_history"] = int(len(s1))
            if isinstance(excluded_behind, list):
                s2 = {str(s).strip() for s in excluded_behind if str(s).strip()}
                excl_set |= s2
                diag["excluded_behind"] = int(len(s2))
            if excl_set:
                excluded.update(excl_set)
            diag["preflight"] = {
                "status": str(pre.get("status") or ""),
                "need_start_yyyymmdd": pre.get("need_start_yyyymmdd"),
                "need_end_yyyymmdd": pre.get("need_end_yyyymmdd"),
                "behind_count": pre.get("behind_count"),
                "insufficient_history": pre.get("insufficient_history"),
                "excluded_symbols_count": pre.get("excluded_symbols_count"),
                "max_insufficient_allowed": int(cfg.local_market_data_max_insufficient_history_symbols),
                "max_behind_allowed": int(cfg.local_market_data_max_behind_symbols),
                "degraded": bool(pre.get("degraded")),
            }
        except LocalMarketDataCoverageError as exc:
            diag["status"] = "error"
            diag["reason"] = "local_market_data_preflight_failed"
            diag["preflight_error"] = getattr(exc, "diag", {"error": str(exc)})
            return set(), diag
        except Exception as exc:
            diag["status"] = "error"
            diag["reason"] = f"local_market_data_preflight_error:{exc}"
            return set(), diag

    # 2) Tradability gate on as_of_date.
    not_tradable: list[str] = []
    for sym in candidates:
        if sym in excluded:
            continue
        try:
            df = data_manager.get_stock_data(symbol=str(sym), start_date=str(as_of_iso), end_date=str(as_of_iso))
        except Exception:
            df = None
        if df is None or getattr(df, "empty", True):
            not_tradable.append(str(sym))
            continue
        vol = None
        try:
            if hasattr(df, "columns") and "volume" in df.columns:
                vol = float(df["volume"].iloc[-1])
        except Exception:
            vol = None
        if vol is not None and vol <= 0.0:
            not_tradable.append(str(sym))
    if not_tradable:
        excluded.update({str(s).strip() for s in not_tradable if str(s).strip()})
        diag["excluded_not_tradable_as_of"] = int(len(not_tradable))

    diag["excluded_total"] = int(len(excluded))
    diag["excluded_preview"] = sorted(list(excluded))[:10]
    diag["status"] = "success"
    return excluded, diag


def _build_autogen_preview_plan_payload(
    *,
    as_of_date: str,
    trader_type: str,
    output_dir: str,
    cfg: TradingPlanGenerationConfig,
    data_manager: Any | None,
    overwrite: bool = False,
) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    """Build a facts-only AutoGen preview plan payload for a single trader_type.

    Contract:
    - Produces ONLY signals (target_position) based on current local OHLCV.
    - Does NOT produce executable orders and must NOT influence production execution.
    - Missing champions/data => returns (None, diag) and must not fabricate signals.
    """
    diag: dict[str, Any] = {
        "status": "skipped",
        "as_of_date": str(as_of_date),
        "trader_type": str(trader_type),
        "output_path": _autogen_preview_plan_path_for(output_dir, trader_type),
        "facts_only": True,
        "source": "zservices.trading.trading_plan_generation_service",
    }

    out_path = diag["output_path"]
    if not overwrite and os.path.exists(str(out_path)):
        diag["status"] = "skipped"
        diag["reason"] = "already_exists"
        return None, diag

    champions = _try_read_json_dict("runtime_data/autogen_champions_last.json")
    if not isinstance(champions, dict):
        diag["status"] = "skipped"
        diag["reason"] = "autogen_champions_missing"
        return None, diag
    if str(champions.get("status") or "").lower() != "success":
        diag["status"] = "skipped"
        diag["reason"] = f"autogen_champions_status:{champions.get('status')}"
        return None, diag
    if champions.get("is_stub") is True:
        diag["status"] = "skipped"
        diag["reason"] = "autogen_champions_is_stub"
        return None, diag

    by_trader = champions.get("champions_by_trader_type")
    if not isinstance(by_trader, dict):
        diag["status"] = "skipped"
        diag["reason"] = "champions_by_trader_type_missing"
        return None, diag

    tr_key = str(trader_type).strip().lower()
    entry = by_trader.get(tr_key)
    if not isinstance(entry, dict):
        diag["status"] = "skipped"
        diag["reason"] = "no_champion_for_trader"
        return None, diag

    params = entry.get("parameters_summary")
    if not isinstance(params, dict):
        diag["status"] = "skipped"
        diag["reason"] = "champion_parameters_missing_or_invalid"
        return None, diag

    uni_by_trader = champions.get("universe_by_trader_type")
    universe_raw = uni_by_trader.get(tr_key) if isinstance(uni_by_trader, dict) else None
    universe = [str(s).strip() for s in (universe_raw or []) if str(s).strip()] if isinstance(universe_raw, list) else []
    if not universe:
        diag["status"] = "skipped"
        diag["reason"] = "champion_universe_missing"
        return None, diag

    excluded, excl_diag = _compute_auto_exclusions_for_symbol_list(
        symbols=list(universe),
        as_of_date=str(as_of_date),
        cfg=cfg,
        data_manager=data_manager,
        context={"lane": "autogen_preview", "trader_type": tr_key},
    )
    if str(excl_diag.get("status") or "").lower() == "error":
        diag["status"] = "skipped"
        diag["reason"] = "local_market_data_preflight_failed"
        diag["preflight"] = dict(excl_diag)
        return None, diag
    diag["preflight"] = dict(excl_diag)

    kept = [s for s in universe if s not in excluded]
    if not kept:
        diag["status"] = "skipped"
        diag["reason"] = "all_symbols_excluded"
        return None, diag

    # Load local OHLCV window to allow indicator computation inside GeneratedStrategy.
    as_of_iso = _normalize_iso_ymd(str(as_of_date)) or str(as_of_date)
    start_date = _date_minus_days(as_of_iso, days=int(max(60, int(cfg.candidate_ohlcv_lookback_days))))
    frames: dict[str, Any] = {}
    missing_data: list[str] = []
    if data_manager is None:
        diag["status"] = "skipped"
        diag["reason"] = "data_manager_missing"
        return None, diag
    for sym in kept:
        try:
            df = data_manager.load_stock_data(
                symbol=str(sym),
                start_date=str(start_date),
                end_date=str(as_of_iso),
                with_indicators=False,
                use_cache=True,
                force_refresh=False,
            )
        except Exception:
            df = None
        if df is None or getattr(df, "empty", True):
            missing_data.append(str(sym))
            continue
        frames[str(sym)] = df

    if missing_data:
        diag["missing_ohlcv_count"] = int(len(missing_data))
        diag["missing_ohlcv_preview"] = missing_data[:10]
    if not frames:
        diag["status"] = "skipped"
        diag["reason"] = "no_ohlcv_frames"
        return None, diag

    try:
        from zservices.autogen.generated_strategy import GeneratedStrategy
    except Exception as exc:
        diag["status"] = "skipped"
        diag["reason"] = f"import_generated_strategy_failed:{exc}"
        return None, diag

    strat_id = str(entry.get("strategy_id") or "").strip() or f"autogen_preview:{tr_key}"
    strategy_content = {
        "class": "zservices.autogen.generated_strategy.GeneratedStrategy",
        "symbols": list(frames.keys()),
        "params": dict(params),
    }
    strat = GeneratedStrategy(
        strategy_id=strat_id,
        content=strategy_content,
        language="python",
        parameters=dict(params),
        symbols=list(frames.keys()),
    )

    # Best-effort: ensure indicators / internal state are ready.
    # Do not fail-fast here; missing indicator classes should surface as no_signals or generate_signals_failed.
    try:
        strat.initialize()
    except Exception:
        pass

    try:
        raw_pos = strat.generate_signals(market_data=dict(frames))
    except Exception as exc:
        diag["status"] = "skipped"
        diag["reason"] = f"generate_signals_failed:{exc}"
        return None, diag

    pos_by_symbol: dict[str, float] = {}
    if isinstance(raw_pos, dict):
        for sym, v in raw_pos.items():
            if not isinstance(sym, str) or not sym.strip():
                continue
            try:
                w = float(v or 0.0)
            except Exception:
                w = 0.0
            if w <= 0.0:
                continue
            pos_by_symbol[str(sym).strip()] = float(max(0.0, min(1.0, w)))

    if not pos_by_symbol:
        diag["status"] = "success"
        diag["reason"] = "no_signals"
        payload = {
            "plan_metadata": {
                "as_of_date": str(as_of_date),
                "trader_type": str(tr_key),
                "generator_id": "zservices.trading.trading_plan_generation_service:autogen_preview_v1",
                "source_run_id": str(champions.get("run_id") or ""),
                "source_generated_at": str(champions.get("generated_at") or ""),
            },
            "trading_plan": {"orders": [], "total_value": 0.0, "status": "signals_only", "reason": "no_signals"},
            "signals": [],
            "diagnostics": dict(diag),
            "facts_only": True,
        }
        return _to_jsonable(payload), diag

    # Normalize to a portfolio-like constraint to keep replay comparable/stable.
    max_pos = float(cfg.max_position_size)
    tgt_gross = float(cfg.target_gross_exposure)
    clipped: dict[str, float] = {s: min(max_pos, float(w)) for s, w in pos_by_symbol.items() if float(w) > 0.0}
    total = float(sum(clipped.values()))
    scale = 1.0
    if tgt_gross > 0.0 and total > tgt_gross:
        scale = float(tgt_gross) / float(total)
    scaled: dict[str, float] = {s: float(w) * float(scale) for s, w in clipped.items()}

    diag["signals_raw_count"] = int(len(pos_by_symbol))
    diag["signals_kept_count"] = int(len(scaled))
    diag["signals_total_weight_before_scale"] = float(total)
    diag["signals_scale_factor"] = float(scale)
    diag["signals_total_weight_after_scale"] = float(sum(scaled.values()))
    diag["status"] = "success"

    signals_list: list[dict[str, Any]] = []
    for sym, w in sorted(scaled.items(), key=lambda kv: kv[1], reverse=True):
        if w <= 0.0:
            continue
        signals_list.append(
            {
                "symbol": str(sym),
                "target_position": float(w),
                "source": "autogen_champions",
                "strategy_id": str(strat_id),
            }
        )

    payload = {
        "plan_metadata": {
            "as_of_date": str(as_of_date),
            "trader_type": str(tr_key),
            "generator_id": "zservices.trading.trading_plan_generation_service:autogen_preview_v1",
            "source_run_id": str(champions.get("run_id") or ""),
            "source_generated_at": str(champions.get("generated_at") or ""),
        },
        # Keep a shallow trading_plan stub for downstream tooling/UI (signals-only).
        "trading_plan": {"orders": [], "total_value": 0.0, "status": "signals_only"},
        "signals": signals_list,
        "diagnostics": dict(diag),
        "facts_only": True,
    }
    return _to_jsonable(payload), diag


def generate_autogen_preview_plans_for_date(
    *,
    as_of_date: str,
    trader_types: list[str] | None,
    output_dir: str,
    config: TradingPlanGenerationConfig | None = None,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Generate shadow-lane AutoGen preview plans (signals-only) for a given day.

    This function is intentionally side-effect limited:
    - It writes ONLY `trading_plan_autogen_preview_*.json` files (facts-only).
    - It does not touch `trading_plan_*.json` canonical production artifacts.
    """
    cfg = config or TradingPlanGenerationConfig()
    tts = trader_types or ["stable", "trend", "opportunistic", "explorer"]

    out: dict[str, Any] = {
        "facts_only": True,
        "as_of_date": str(as_of_date),
        "output_dir": str(output_dir),
        "status": "ok",
        "per_trader": {},
    }

    try:
        dm = _get_unified_data_manager()
    except Exception:
        dm = None

    for tt in tts:
        t = str(tt).strip().lower()
        if not t:
            continue
        payload, diag = _build_autogen_preview_plan_payload(
            as_of_date=str(as_of_date),
            trader_type=str(t),
            output_dir=str(output_dir),
            cfg=cfg,
            data_manager=dm,
            overwrite=bool(overwrite),
        )
        out["per_trader"][t] = dict(diag)
        if payload is None:
            continue
        try:
            with open(_autogen_preview_plan_path_for(str(output_dir), t), "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, indent=2)
        except Exception as exc:
            out["per_trader"][t] = dict(diag)
            out["per_trader"][t]["status"] = "error"
            out["per_trader"][t]["reason"] = f"write_failed:{exc}"
            out["status"] = "partial_error"

    return _to_jsonable(out)


def _dedup_keep_order(symbols: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for s in symbols:
        ss = str(s)
        if ss and ss not in seen:
            seen.add(ss)
            out.append(ss)
    return out


def _to_jsonable(obj: Any) -> Any:
    # Primitive fast path
    if obj is None or isinstance(obj, (str, int, float, bool)):
        return obj

    # Enum -> value
    if isinstance(obj, Enum):
        return _to_jsonable(obj.value)

    # Numpy/pandas scalar-like -> python scalar
    item = getattr(obj, "item", None)
    if callable(item):
        try:
            return _to_jsonable(item())
        except Exception:
            pass

    if isinstance(obj, dict):
        return {str(k): _to_jsonable(v) for k, v in obj.items()}

    if isinstance(obj, (list, tuple, set)):
        return [_to_jsonable(v) for v in obj]

    # Fallback: best-effort string
    return str(obj)


def _redistribute_target_positions(
    *,
    weights_by_symbol: dict[str, float],
    target_exposure: float,
    max_position_size: float,
    max_iterations: int = 10,
) -> tuple[dict[str, float], dict[str, Any]]:
    """Redistribute target exposure across symbols under a per-symbol cap (facts-only helper).

    Why:
    - The first-pass allocation uses proportional weights but clips at max_position_size.
      When some symbols hit the cap, the total exposure can fall well below target_exposure,
      leaving cash idle (core issue behind profitability gate failures).
    """
    diag: dict[str, Any] = {"facts_only": True, "status": "skipped"}

    max_pos = float(max_position_size)
    budget = float(target_exposure)
    if max_pos <= 0.0 or budget <= 0.0 or not weights_by_symbol:
        diag["reason"] = "no_budget_or_no_weights"
        return {}, diag

    # Normalize weights (non-negative only).
    weights: dict[str, float] = {}
    for sym, w in (weights_by_symbol or {}).items():
        s = str(sym or "").strip()
        if not s:
            continue
        try:
            ww = float(w or 0.0)
        except Exception:
            ww = 0.0
        if ww > 0.0:
            weights[s] = float(ww)
    if not weights:
        diag["reason"] = "no_positive_weights"
        return {}, diag

    # Pass 1: proportional allocation with cap.
    total_w = float(sum(weights.values()))
    alloc: dict[str, float] = {}
    if total_w <= 0.0:
        diag["reason"] = "invalid_weight_sum"
        return {}, diag
    for sym in sorted(weights.keys()):
        alloc[sym] = float(min(max_pos, budget * float(weights[sym]) / total_w))

    used = float(sum(alloc.values()))
    remaining = float(budget - used)
    iterations = 0
    # Pass 2+: redistribute leftover budget among symbols that are not capped.
    while remaining > 1e-12 and iterations < int(max_iterations):
        iterations += 1
        room_syms = [s for s in sorted(weights.keys()) if float(alloc.get(s, 0.0)) < max_pos - 1e-12]
        if not room_syms:
            break
        room_wsum = float(sum(weights.get(s, 0.0) for s in room_syms))
        if room_wsum <= 0.0:
            break
        changed = False
        for sym in room_syms:
            if remaining <= 1e-12:
                break
            cur = float(alloc.get(sym, 0.0))
            room = float(max_pos - cur)
            if room <= 0.0:
                continue
            add = remaining * float(weights.get(sym, 0.0)) / room_wsum
            add = float(min(room, add))
            if add > 0.0:
                alloc[sym] = float(cur + add)
                remaining -= float(add)
                changed = True
        if not changed:
            break

    diag.update(
        {
            "status": "success",
            "target_exposure": float(budget),
            "max_position_size": float(max_pos),
            "symbol_count": int(len(alloc)),
            "total_exposure_after": float(sum(alloc.values())),
            "iterations": int(iterations),
            "remaining_unallocated": float(max(0.0, remaining)),
        }
    )
    return alloc, diag


def _try_load_paper_active_trading_policy_override() -> tuple[dict[str, Any] | None, str | None]:
    """Best-effort: load paper-active TradingPolicy override (runtime-only SSOT).

    This enables weekly auto-evolution for paper trading without touching git-tracked configs.
    """
    try:
        p = Path("runtime_data") / "paper_active" / "trading_policy_config.json"
        if not p.exists():
            return None, None
        raw = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(raw, dict) or not raw:
            return None, None
        return dict(raw), str(p).replace("\\", "/")
    except Exception:
        return None, None


def _try_load_paper_active_trader_model_overrides() -> tuple[dict[str, Any] | None, str | None]:
    """Best-effort: load paper-active trader model overrides (runtime-only SSOT).

    Used by paper AutoGen promotion to switch a trader's signal source to AutoGen champions
    without touching git-tracked production configs.
    """
    try:
        p = Path("runtime_data") / "paper_active" / "trader_model_overrides.json"
        if not p.exists():
            return None, None
        raw = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(raw, dict) or not raw:
            return None, None
        return dict(raw), str(p).replace("\\", "/")
    except Exception:
        return None, None


def _attach_contract_validation(plan: dict[str, Any]) -> None:
    """Attach minimal contract validation issues into plan.diagnostics (facts-only).

    This helper MUST NOT introduce business rules or change trading behavior.
    """
    diag = plan.get("diagnostics")
    gov = plan.get("governance")
    diag_container = diag if isinstance(diag, dict) else None
    gov_container = gov if isinstance(gov, dict) else None
    containers: list[dict[str, Any]] = [
        c for c in [diag_container, gov_container] if isinstance(c, dict)
    ]

    try:
        from zservices.trading.contracts import TradingPlanArtifact
    except Exception as exc:
        payload = {"ok": False, "issues": [f"contract_import_error:{exc}"]}
        for c in containers:
            c["contract_validation"] = payload
        return

    try:
        issues = TradingPlanArtifact.from_dict(plan).validate_minimal()
    except Exception as exc:
        issues = [f"contract_validation_error:{exc}"]

    payload = {"ok": not issues, "issues": list(issues)}
    for c in containers:
        c["contract_validation"] = payload


def _attach_snapshot_universe_exclusions_to_plan_diagnostics(
    *,
    plan_diagnostics: dict[str, Any],
    snapshot_universe_exclusions: dict[str, Any] | None,
) -> dict[str, Any]:
    """Attach snapshot-level universe_exclusions into plan diagnostics (facts-only).

    Why:
    - snapshot_universe_exclusions is read early from stock_selection snapshot payload.
    - plan_diagnostics may be initialized later; attaching it once at a late, stable point
      avoids silent omission when earlier diagnostics is None.
    """
    if not isinstance(plan_diagnostics, dict) or not plan_diagnostics:
        plan_diagnostics = dict(plan_diagnostics or {})
    if isinstance(snapshot_universe_exclusions, dict) and snapshot_universe_exclusions:
        plan_diagnostics.setdefault("universe_exclusions", dict(snapshot_universe_exclusions))
    return plan_diagnostics


def _build_signals_summary(signals: dict[str, dict[str, Any]] | None) -> dict[str, Any]:
    """Summarize signals for evidence/trade gate (facts-only)."""
    sigs = signals or {}
    count = 0
    gross = 0.0
    neg_count = 0
    max_pos = 0.0
    for _sym, sig in sigs.items():
        try:
            tp = float((sig or {}).get("target_position") or 0.0)
        except Exception:
            tp = 0.0
        if tp < 0.0:
            neg_count += 1
            continue
        if tp <= 0.0:
            continue
        count += 1
        gross += float(tp)
        if tp > max_pos:
            max_pos = float(tp)
    return {
        "signal_count": int(count),
        "gross_target_exposure": float(gross),
        "max_target_position": float(max_pos),
        "negative_target_position_count": int(neg_count),
    }


def _build_plan_summary(plan: dict[str, Any] | None) -> dict[str, Any]:
    p = plan or {}
    orders = p.get("orders") or []
    try:
        order_count = int(len(orders)) if isinstance(orders, list) else 0
    except Exception:
        order_count = 0
    status = str(p.get("status") or "")
    return {
        "status": status,
        "order_count": order_count,
    }


def _build_trader_evidence_snapshot(
    *,
    as_of_date: str,
    trader_type: str,
    plan_inputs: dict[str, Any] | None,
    diagnostics: dict[str, Any] | None,
    signals_list: list[dict[str, Any]],
    trading_plan: dict[str, Any] | None,
    governance: dict[str, Any] | None,
) -> dict[str, Any]:
    """Build per-trader evidence snapshot (facts-only; stable contract).

    Notes:
    - This snapshot is designed for offline evaluation/promotion evidence to consume,
      without understanding internal diagnostics schema.
    - It MUST NOT change trading behavior.
    """

    def _pick_keys(d: dict[str, Any], keys: list[str]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for k in keys:
            if k in d:
                out[k] = d.get(k)
        return out

    # Resolve plan_inputs payload for this trader.
    payload: dict[str, Any] | None = None
    if isinstance(plan_inputs, dict):
        raw = plan_inputs.get(str(trader_type)) or plan_inputs.get("default")
        if isinstance(raw, dict):
            payload = raw

    snapshot_path: str = ""
    try:
        snapshot_path = _extract_stock_selection_snapshot_path(payload or {})
    except Exception:
        snapshot_path = ""

    candidate_pool = payload.get("candidate_pool") if isinstance(payload, dict) else None
    cp = candidate_pool if isinstance(candidate_pool, dict) else {}
    ss_paths = cp.get("stock_selection_snapshot_paths")
    has_snapshot_paths = bool(isinstance(ss_paths, dict) and ss_paths)
    candidate_count = cp.get("count")
    excluded_obj = cp.get("excluded_symbols") if isinstance(cp, dict) else None
    excluded_count = int(len(excluded_obj)) if isinstance(excluded_obj, list) else 0

    diag = diagnostics if isinstance(diagnostics, dict) else {}
    trader_diag = diag.get("trader") if isinstance(diag.get("trader"), dict) else {}
    dm_diag = diag.get("data_manager") if isinstance(diag.get("data_manager"), dict) else {}

    reason = str(trader_diag.get("reason") or diag.get("reason") or "")
    plan_sum = _build_plan_summary(trading_plan)

    gov: dict[str, Any] = {}
    if isinstance(governance, dict) and governance:
        gov = _pick_keys(dict(governance), ["cap_factor", "market_env_cap_factor", "sources"])

    return {
        "facts_only": True,
        "version": "v1",
        "as_of_date": str(as_of_date),
        "trader_type": str(trader_type),
        "stock_selection_snapshot_path": snapshot_path or None,
        "candidate_pool": {
            "count": candidate_count,
            "has_snapshot_paths": bool(has_snapshot_paths),
            "excluded_symbols_count": int(excluded_count),
        },
        "signals": {"count": int(len(signals_list))},
        "plan_summary": dict(plan_sum),
        "diagnostics": {
            "reason": reason,
            "trader": _pick_keys(
                dict(trader_diag),
                [
                    "reason",
                    "trader_type",
                    "candidate_count",
                    "eval_candidate_count",
                    "data_loaded",
                    "data_missing",
                    "chosen_count",
                    "start_date",
                    "end_date",
                ],
            )
            if isinstance(trader_diag, dict)
            else {},
            "data_manager": _pick_keys(dict(dm_diag), ["reason"]) if isinstance(dm_diag, dict) else {},
        },
        "governance": gov,
        "source": "zservices.trading.trading_plan_generation_service",
    }


def _build_trade_gate_fact(
    *,
    as_of_date: str,
    trader_type: str,
    selected_symbols: list[str],
    signals_summary: dict[str, Any] | None,
    plan_summary: dict[str, Any] | None,
) -> dict[str, Any] | None:
    """Emit trade gate facts (gate_v0 default; no behavior change)."""
    try:
        from zservices.trading.trade_gate_service import TradeGateService

        gate = TradeGateService(gate_version_id="gate_v0")
        return gate.decide(
            as_of_date=str(as_of_date),
            trader_type=str(trader_type),
            selected_symbols=[str(s) for s in (selected_symbols or []) if str(s)],
            signals_summary=dict(signals_summary) if isinstance(signals_summary, dict) else None,
            plan_summary=dict(plan_summary) if isinstance(plan_summary, dict) else None,
        )
    except Exception:
        return None


def _build_signals_from_candidates(
    *,
    symbols_for_orders: list[str],
    scores_by_symbol: dict[str, float],
    cfg: TradingPlanGenerationConfig,
) -> dict[str, dict[str, Any]]:
    symbols = _dedup_keep_order([str(s) for s in symbols_for_orders if str(s)])
    if not symbols:
        return {}

    target = float(cfg.target_gross_exposure)
    max_pos = float(cfg.max_position_size)

    # Phase B: use StockSelector scores (if available) to allocate exposure.
    # Long-only: negative scores are treated as 0.0.
    raw_weights: list[float] = []
    for sym in symbols:
        try:
            raw_weights.append(max(0.0, float(scores_by_symbol.get(sym, 0.0))))
        except Exception:
            raw_weights.append(0.0)

    total_w = float(sum(raw_weights))
    if total_w <= 0.0:
        # Do NOT fallback to "candidate => equal-weight orders" on missing/invalid scores.
        return {}

    out: dict[str, dict[str, Any]] = {}
    for sym, w in zip(symbols, raw_weights, strict=False):
        weight = float(w) / total_w if total_w > 0 else 0.0
        pos = min(max_pos, target * weight)
        out[sym] = {
            "target_position": float(pos),
            "signal_strength": float(weight),
            "confidence": float(min(1.0, max(0.0, weight))),
            "score": float(scores_by_symbol.get(sym, 0.0) or 0.0),
        }
    return out


def _extract_stock_selection_snapshot_path(payload: dict[str, Any]) -> str:
    candidate_pool = payload.get("candidate_pool") or {}
    if not isinstance(candidate_pool, dict):
        return ""
    sp = candidate_pool.get("stock_selection_snapshot_paths") or {}
    if not isinstance(sp, dict):
        return ""
    return str(sp.get("runtime_history") or sp.get("runtime_latest") or "")


def _extract_excluded_symbols_from_plan_inputs_payload(payload: dict[str, Any]) -> set[str]:
    """Extract symbol exclusions from plan_inputs.candidate_pool (facts-only).

    Contract:
    - candidate_pool.excluded_symbols: list[str] (symbols to exclude downstream)
    - candidate_pool.excluded_reason: str (optional, explainability only)
    """
    cp = payload.get("candidate_pool") or {}
    if not isinstance(cp, dict):
        return set()
    raw = cp.get("excluded_symbols") or []
    if not isinstance(raw, list) or not raw:
        return set()
    out: set[str] = set()
    for s in raw:
        sym = str(s or "").strip()
        if sym:
            out.add(sym)
    return out


def _filter_stock_selection_snapshot_excluding_symbols(
    snapshot: dict[str, Any],
    *,
    excluded_symbols: set[str],
) -> dict[str, Any]:
    """Return an in-memory filtered snapshot, preserving v2 list alignment (symbols <-> scores)."""
    if not excluded_symbols:
        return snapshot
    by_trader = snapshot.get("stock_selection_by_trader") or {}
    if not isinstance(by_trader, dict) or not by_trader:
        return snapshot

    new_snapshot = dict(snapshot)
    new_by_trader: dict[str, Any] = {}
    for tr, payload in by_trader.items():
        if not isinstance(payload, dict):
            continue
        p2 = dict(payload)
        syms = p2.get("selected_symbols")
        scores = p2.get("scores")
        if isinstance(syms, list) and isinstance(scores, list) and len(syms) == len(scores):
            new_syms: list[str] = []
            new_scores: list[float] = []
            for sym, sc in zip(syms, scores, strict=False):
                s = str(sym or "").strip()
                if not s or s in excluded_symbols:
                    continue
                new_syms.append(s)
                try:
                    new_scores.append(float(sc))
                except Exception:
                    new_scores.append(0.0)
            p2["selected_symbols"] = new_syms
            p2["scores"] = new_scores
        elif isinstance(syms, list):
            p2["selected_symbols"] = [str(s).strip() for s in syms if str(s).strip() and str(s).strip() not in excluded_symbols]
        new_by_trader[str(tr)] = p2

    new_snapshot["stock_selection_by_trader"] = new_by_trader
    top_sel = new_snapshot.get("selected_symbols")
    if isinstance(top_sel, list):
        new_snapshot["selected_symbols"] = [str(s).strip() for s in top_sel if str(s).strip() and str(s).strip() not in excluded_symbols]
    return new_snapshot


def _load_trader_weights_from_offline_eval(
    *,
    cfg: TradingPlanGenerationConfig,
    trader_types: list[str],
    as_of_date: str,
    market_env_trader_suggestions: dict[str, Any] | None = None,
) -> tuple[dict[str, float], dict[str, Any]]:
    """Phase B2: derive per-trader weights from offline evaluation SSOT (local only).

    Minimal rule:
    - Prefer horizon=cfg.offline_eval_horizon if available.
    - Use relative performance vs equal_weight baseline as the main signal.
    - Always return deterministic, normalized weights (no silent "equal-weight orders" fallback).
    """
    out_diag: dict[str, Any] = {
        "enabled": bool(cfg.enable_offline_eval_weights),
        "report_path": str(cfg.offline_eval_report_path),
        "horizon": int(cfg.offline_eval_horizon),
        "as_of_date": str(as_of_date),
        "max_staleness_trading_days": int(cfg.offline_eval_max_staleness_trading_days),
        "carry_forward_max_staleness_trading_days": int(
            cfg.offline_eval_carry_forward_max_staleness_trading_days
        ),
        "smoothing": {
            "ema_alpha": float(cfg.offline_eval_weight_ema_alpha),
            "max_delta_per_update": float(cfg.offline_eval_weight_max_delta_per_update),
        },
        "weights": {},
        "raw": {},
    }
    if not cfg.enable_offline_eval_weights:
        out_diag["mode"] = "disabled"
        return {}, out_diag

    # ---- Arbitration weights SSOT (facts-only) ----
    #
    # Why we need a separate SSOT:
    # - Offline-eval can be missing or stale (weekly job failure / data gap).
    # - We still want plan generation to be stable (carry-forward last applied weights),
    #   but only within a bounded trading-day window to avoid "stable but wrong forever".
    WEIGHTS_LAST = Path("runtime_data") / "trading_plan_arbitration_weights_last.json"
    WEIGHTS_HIST_DIR = Path("runtime_data") / "trading_plan_arbitration_weights_history"

    def _safe_read_json_dict(path: Path) -> dict[str, Any] | None:
        try:
            if not path.exists():
                return None
            obj = json.loads(path.read_text(encoding="utf-8"))
            return obj if isinstance(obj, dict) else None
        except Exception:
            return None

    def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
        # Keep this best-effort and local-only. Atomic write reduces partial/corrupt SSOT risk.
        try:
            from zinfra.utils.atomic_file_writer import AtomicFileWriter

            path.parent.mkdir(parents=True, exist_ok=True)
            AtomicFileWriter.write_text(
                path,
                json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
                backup=False,
            )
        except Exception:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    def _now_utc_iso() -> str:
        return datetime.utcnow().replace(microsecond=0).isoformat() + "Z"

    def _load_last_weights() -> dict[str, Any] | None:
        return _safe_read_json_dict(WEIGHTS_LAST)

    def _normalize_weights_for_traders(
        weights_raw: dict[str, Any] | None,
        *,
        traders: list[str],
    ) -> dict[str, float]:
        base: dict[str, float] = {}
        for tr in traders:
            try:
                base[str(tr)] = float((weights_raw or {}).get(str(tr), 0.0) or 0.0)
            except Exception:
                base[str(tr)] = 0.0
        total = float(sum(base.values()))
        if total <= 0.0:
            n = int(len(traders))
            if n <= 0:
                return {}
            return {str(tr): 1.0 / float(n) for tr in traders}
        return {k: float(v) / total for k, v in base.items()}

    def _clip_delta(
        prev: dict[str, float],
        target: dict[str, float],
        *,
        max_delta: float,
    ) -> dict[str, float]:
        md = float(max(0.0, max_delta))
        if md <= 0.0:
            return dict(target)
        out: dict[str, float] = {}
        for k in prev.keys():
            p = float(prev.get(k, 0.0))
            t = float(target.get(k, 0.0))
            d = t - p
            if d > md:
                t = p + md
            elif d < -md:
                t = p - md
            out[k] = float(max(0.0, t))
        return out

    def _persist_weights(
        *,
        mode: str,
        window_end: str | None,
        weights: dict[str, float],
        meta: dict[str, Any],
    ) -> dict[str, str]:
        generated_at = _now_utc_iso()
        payload = {
            "generated_at": generated_at,
            "as_of_date": str(as_of_date),
            "window_end": str(window_end or ""),
            "mode": str(mode),
            "weights": dict(weights),
            "meta": dict(meta),
            "facts_only": True,
        }
        _atomic_write_json(WEIGHTS_LAST, payload)
        try:
            WEIGHTS_HIST_DIR.mkdir(parents=True, exist_ok=True)
            # Keep file name readable + low collision risk.
            suffix = datetime.utcnow().strftime("%H%M%S%f")
            hist = WEIGHTS_HIST_DIR / f"{str(as_of_date)}_{suffix}.json"
            _atomic_write_json(hist, payload)
            return {
                "last": str(WEIGHTS_LAST).replace("\\", "/"),
                "history": str(hist).replace("\\", "/"),
                "generated_at": str(generated_at),
            }
        except Exception:
            return {
                "last": str(WEIGHTS_LAST).replace("\\", "/"),
                "generated_at": str(generated_at),
            }

    path = str(cfg.offline_eval_report_path or "").strip()
    if not path or not os.path.exists(path):
        out_diag["reason"] = "offline_eval_missing"
        # Try carry-forward last applied weights (bounded).
        last = _load_last_weights()
        if isinstance(last, dict) and isinstance(last.get("weights"), dict):
            out_diag["carry_forward"] = {"available": True, "source": str(WEIGHTS_LAST).replace("\\", "/")}
        else:
            out_diag["carry_forward"] = {"available": False, "reason": "weights_last_missing"}
        return _try_carry_forward_last_weights(
            cfg=cfg,
            trader_types=trader_types,
            as_of_date=as_of_date,
            out_diag=out_diag,
            last=last,
            weights_last_path=WEIGHTS_LAST,
        )

    try:
        with open(path, encoding="utf-8") as f:
            payload = json.load(f)
    except Exception as exc:
        out_diag["reason"] = f"offline_eval_load_error: {exc}"
        last = _load_last_weights()
        return _try_carry_forward_last_weights(
            cfg=cfg,
            trader_types=trader_types,
            as_of_date=as_of_date,
            out_diag=out_diag,
            last=last,
            weights_last_path=WEIGHTS_LAST,
        )

    # Staleness guard (facts-only): ignore weights when evidence is too old vs current as_of_date.
    # Motivation: a stale offline_eval report can silently bias weights away from current market regime.
    try:
        rep_end = payload.get("window_end") or (payload.get("inputs") or {}).get("window_end")
    except Exception:
        rep_end = None
    out_diag["window_end"] = rep_end
    rep_end_ymd = _as_yyyymmdd(rep_end)
    as_of_ymd = _as_yyyymmdd(as_of_date)

    def _read_local_open_days_upto(end_ymd: str) -> list[str]:
        try:
            from config.path_manager import PathManager

            pm = PathManager()
            p = pm.get_data_dir() / "trading_calendar.csv"
            if not p.exists():
                return []
            df = pd.read_csv(p, dtype=str)
            if df.empty:
                return []
            col = None
            for c in ("cal_date", "trade_date", "date"):
                if c in df.columns:
                    col = c
                    break
            if col is None:
                return []
            if "is_open" in df.columns:
                try:
                    df = df[df["is_open"].astype(int) == 1]
                except Exception:
                    pass
            s = df[col].astype(str).str.replace("-", "", regex=False)
            s = s[s.str.len() >= 8]
            days = sorted({str(x)[:8] for x in s.tolist() if str(x)[:8].isdigit()})
            return [d for d in days if d <= str(end_ymd)[:8]]
        except Exception:
            return []

    def _trading_day_gap(start_ymd: str, end_ymd2: str) -> int | None:
        if not start_ymd or not end_ymd2:
            return None
        if str(end_ymd2) <= str(start_ymd):
            return 0
        days = _read_local_open_days_upto(end_ymd2)
        if not days:
            return None
        # Map to nearest open day <= given date.
        s_idx = None
        e_idx = None
        for i, d in enumerate(days):
            if d <= str(start_ymd):
                s_idx = i
            if d <= str(end_ymd2):
                e_idx = i
        if s_idx is None or e_idx is None:
            return None
        return max(0, int(e_idx) - int(s_idx))

    gap = None
    if rep_end_ymd and as_of_ymd:
        gap = _trading_day_gap(rep_end_ymd, as_of_ymd)
    out_diag["staleness_trading_days"] = gap
    if gap is None:
        out_diag["reason"] = "offline_eval_staleness_unknown"
        last = _load_last_weights()
        return _try_carry_forward_last_weights(
            cfg=cfg,
            trader_types=trader_types,
            as_of_date=as_of_date,
            out_diag=out_diag,
            last=last,
            weights_last_path=WEIGHTS_LAST,
        )
    if gap > int(cfg.offline_eval_max_staleness_trading_days):
        out_diag["reason"] = "offline_eval_stale"
        last = _load_last_weights()
        return _try_carry_forward_last_weights(
            cfg=cfg,
            trader_types=trader_types,
            as_of_date=as_of_date,
            out_diag=out_diag,
            last=last,
            weights_last_path=WEIGHTS_LAST,
        )

    results = payload.get("results") or {}
    if not isinstance(results, dict) or not results:
        out_diag["reason"] = "offline_eval_empty_results"
        last = _load_last_weights()
        return _try_carry_forward_last_weights(
            cfg=cfg,
            trader_types=trader_types,
            as_of_date=as_of_date,
            out_diag=out_diag,
            last=last,
            weights_last_path=WEIGHTS_LAST,
        )

    raw_scores: dict[str, float] = {}
    raw_meta: dict[str, Any] = {}

    # Long-term weights: blend multi-horizon evidence when available.
    # Rationale:
    # - 单一 horizon 容易被短期噪音/节假日扰动；
    # - 5/20/60 是项目约束的最小集合（fix-liucheng.md 已固化），做加权融合更稳。
    horizon_weights: dict[int, float] = {60: 0.5, 20: 0.3, 5: 0.2}
    try:
        preferred_h = int(cfg.offline_eval_horizon)
    except Exception:
        preferred_h = 60
    if preferred_h not in horizon_weights:
        # 若用户配置了非标准 horizon（例如 90），也允许参与，但权重保持保守。
        horizon_weights[int(preferred_h)] = 0.5

    horizons_to_try: list[int] = []
    for h in [preferred_h, 60, 20, 5]:
        try:
            hh = int(h)
        except Exception:
            continue
        if hh not in horizons_to_try:
            horizons_to_try.append(hh)
    out_diag["horizons_to_try"] = list(horizons_to_try)
    out_diag["horizon_weights"] = dict(horizon_weights)

    def _safe_metric(d: Any, key: str) -> float | None:
        if not isinstance(d, dict):
            return None
        try:
            v = d.get(key)
            if v is None:
                return None
            return float(v)
        except Exception:
            return None

    # IMPORTANT (赚钱语义优先, 反硬编码):
    # - MarketEnv 仍会进入 diagnostics/governed_artifacts，但它不应以“固定 multiplier”
    #   直接改写生产权重（此前已被证据证明会抬高无评估数据的 trader，降低整体可控性）。
    # - 若需要 MarketEnv→权重影响，必须通过“历史证据校准 SSOT”产出（monitoring-only
    #   先验证，再逐步引入 governed artifacts / canonical）。
    # - 此处仅记录 MarketEnv suggestions 的存在；默认不施加 multiplier。
    me_status = str((market_env_trader_suggestions or {}).get("status") or "").lower()
    out_diag["market_env_bias"] = {
        "status": "disabled",
        "reason": "market_env_multiplier_retired; use calibrated_policy_ssot",
        "suggestions_status": me_status or "skipped",
        "mapping_version": (market_env_trader_suggestions or {}).get("mapping_version")
        if isinstance(market_env_trader_suggestions, dict)
        else None,
    }

    # Evidence quality baseline (赚钱语义优先):
    # - 缺少某个 horizon 的 report entry 视为“未尝试/未产出证据”并计入 attempted，
    #   否则会出现“只有 5d 有数据，20/60 缺失但 evidence_quality=1.0”的错误抬权。
    # - 但若本次 report 根本没有任何 trader 的该 horizon entry，则不应惩罚（视为未提供）。
    available_horizons: list[int] = []
    for h in horizons_to_try:
        try:
            hh = int(h)
        except Exception:
            continue
        if hh not in horizon_weights:
            continue
        if any(
            isinstance(results.get(f"{tr}__{hh}"), dict) and bool(results.get(f"{tr}__{hh}"))
            for tr in trader_types
        ):
            available_horizons.append(hh)
    out_diag["available_horizons"] = list(available_horizons)
    attempted_weight_baseline = float(
        sum(float(horizon_weights.get(int(h), 0.0)) for h in available_horizons)
    )

    for tr in trader_types:
        per_horizon: dict[str, Any] = {}
        score_sum = 0.0
        weight_sum = 0.0
        attempted_weight_sum = float(attempted_weight_baseline)
        success_weight_sum = 0.0
        data_quality_sum = 0.0
        data_quality_weight_sum = 0.0
        coverage_quality_sum = 0.0
        coverage_quality_weight_sum = 0.0

        for h in available_horizons:
            if int(h) not in horizon_weights:
                continue
            k = f"{tr}__{h}"
            per = results.get(k)
            if not isinstance(per, dict) or not per:
                per_horizon[str(int(h))] = {
                    "used_key": k,
                    "included_in_weighting": False,
                    "reason": "missing_entry",
                }
                continue

            cand_metrics = (
                ((per.get("candidate") or {}).get("metrics") or {})
                if isinstance(per.get("candidate"), dict)
                else {}
            )
            eq_metrics = (
                (((per.get("baselines") or {}).get("equal_weight") or {}).get("metrics") or {})
                if isinstance(per.get("baselines"), dict)
                else {}
            )
            cand_ok = bool(isinstance(cand_metrics, dict) and cand_metrics.get("success") is True)
            eq_ok = bool(isinstance(eq_metrics, dict) and eq_metrics.get("success") is True)

            cand_ret = _safe_metric(cand_metrics, "total_return") if cand_ok else None
            eq_ret = _safe_metric(eq_metrics, "total_return") if eq_ok else None
            cand_dd = _safe_metric(cand_metrics, "max_drawdown") if cand_ok else None
            eq_dd = _safe_metric(eq_metrics, "max_drawdown") if eq_ok else None

            w_h = float(horizon_weights.get(int(h), 0.0))

            # Do NOT synthesize "neutral" evidence when metrics are missing. Missing evidence
            # must not silently boost a trader weight.
            if cand_ret is None or eq_ret is None:
                per_horizon[str(int(h))] = {
                    "used_key": k,
                    "included_in_weighting": False,
                    "reason": "missing_metrics",
                    "candidate_success": bool(cand_ok),
                    "equal_weight_success": bool(eq_ok),
                    "candidate_reason": cand_metrics.get("reason") if isinstance(cand_metrics, dict) else None,
                    "equal_weight_reason": eq_metrics.get("reason") if isinstance(eq_metrics, dict) else None,
                }
                continue

            delta_ret = float(cand_ret - eq_ret)
            raw = 0.5 + max(-0.5, min(0.5, delta_ret))

            if cand_dd is not None and eq_dd is not None:
                delta_dd = abs(float(cand_dd)) - abs(float(eq_dd))
                raw = float(raw) - 0.25 * max(-0.5, min(0.5, float(delta_dd)))
            else:
                delta_dd = None

            raw = float(max(0.05, min(1.0, raw)))
            score_sum += float(raw) * w_h
            weight_sum += w_h
            success_weight_sum += w_h

            # Prefer report-provided data quality (if present); otherwise assume 1.0.
            try:
                drop_ratio = float(per.get("universe_drop_ratio") or 0.0)
            except Exception:
                drop_ratio = 0.0
            dq = float(max(0.0, min(1.0, 1.0 - drop_ratio)))
            data_quality_sum += dq * w_h
            data_quality_weight_sum += w_h

            # Plan coverage penalty: report.missing_days represents missing *plan files*,
            # which implies many days in the window are effectively "no-trade" (0 return)
            # and should not be treated as fully evidenced performance.
            try:
                cov = float(per.get("plan_coverage_ratio"))
            except Exception:
                cov = 1.0
            cov = float(max(0.0, min(1.0, cov)))
            coverage_quality_sum += cov * w_h
            coverage_quality_weight_sum += w_h
            per_horizon[str(int(h))] = {
                "used_key": k,
                "included_in_weighting": True,
                "delta_return_vs_equal_weight": delta_ret,
                "delta_drawdown_vs_equal_weight": delta_dd,
                "candidate_success": bool(cand_ok),
                "equal_weight_success": bool(eq_ok),
                "universe_drop_ratio": float(drop_ratio),
                "plan_coverage_ratio": float(cov),
            }

        if weight_sum <= 0.0:
            base_raw = 0.5
            raw_meta[tr] = {
                "reason": "offline_eval_missing_trader_key" if not per_horizon else "offline_eval_no_successful_horizons",
                "per_horizon": per_horizon,
            }
        else:
            base_raw = float(score_sum) / float(weight_sum)
            raw_meta[tr] = {"reason": "ok", "per_horizon": per_horizon}

        # Evidence quality penalty:
        # - If only short horizons (e.g., 5d) succeed while 20/60 fail, shrink hard.
        if attempted_weight_sum > 0.0:
            evidence_quality = float(success_weight_sum) / float(attempted_weight_sum)
        else:
            evidence_quality = 0.0

        # Data quality penalty: reflect partial-data filtering ratio.
        if data_quality_weight_sum > 0.0:
            data_quality = float(data_quality_sum) / float(data_quality_weight_sum)
        else:
            data_quality = 1.0

        # Plan coverage penalty: reflect missing plan days within a horizon window.
        if coverage_quality_weight_sum > 0.0:
            plan_coverage = float(coverage_quality_sum) / float(coverage_quality_weight_sum)
        else:
            plan_coverage = 1.0

        final_raw = (
            float(base_raw)
            * float(evidence_quality)
            * float(data_quality)
            * float(plan_coverage)
        )
        raw_scores[tr] = float(max(0.01, final_raw))
        raw_meta[tr]["evidence_quality"] = float(evidence_quality)
        raw_meta[tr]["data_quality"] = float(data_quality)
        raw_meta[tr]["plan_coverage"] = float(plan_coverage)
        raw_meta[tr]["market_env_multiplier"] = 1.0

    missing = [
        t for t, meta in raw_meta.items() if (meta or {}).get("reason") == "offline_eval_missing_trader_key"
    ]
    if missing:
        out_diag["missing_trader_keys"] = list(missing)
        if len(missing) >= len(trader_types):
            out_diag["reason"] = "offline_eval_all_trader_keys_missing"
        else:
            out_diag["reason"] = "offline_eval_partial_trader_keys_missing"

    if not raw_scores:
        out_diag["reason"] = "offline_eval_no_trader_keys"
        return {}, out_diag

    # Evidence-quality gate (赚钱语义优先):
    # - If offline-eval exists but provides weak/partial evidence, do NOT overwrite last weights.
    # - Carry-forward last weights instead (bounded by cfg.offline_eval_carry_forward_max_staleness_trading_days).
    try:
        def _f(d: dict[str, Any] | None, key: str, default: float) -> float:
            try:
                if not isinstance(d, dict):
                    return float(default)
                v = d.get(key)
                if v is None:
                    return float(default)
                return float(v)
            except Exception:
                return float(default)

        per_trader_quality: dict[str, dict[str, float]] = {}
        low_quality: list[str] = []
        for tr in trader_types:
            meta = raw_meta.get(tr) if isinstance(raw_meta, dict) else None
            ev = _f(meta if isinstance(meta, dict) else None, "evidence_quality", 0.0)
            dq = _f(meta if isinstance(meta, dict) else None, "data_quality", 1.0)
            pc = _f(meta if isinstance(meta, dict) else None, "plan_coverage", 1.0)
            per_trader_quality[str(tr)] = {
                "evidence_quality": float(ev),
                "data_quality": float(dq),
                "plan_coverage": float(pc),
            }
            if (
                ev < float(cfg.offline_eval_min_evidence_quality)
                or dq < float(cfg.offline_eval_min_data_quality)
                or pc < float(cfg.offline_eval_min_plan_coverage)
            ):
                low_quality.append(str(tr))

        min_ev_q = (
            min(v["evidence_quality"] for v in per_trader_quality.values())
            if per_trader_quality
            else 0.0
        )
        min_dq = (
            min(v["data_quality"] for v in per_trader_quality.values())
            if per_trader_quality
            else 1.0
        )
        min_pc = (
            min(v["plan_coverage"] for v in per_trader_quality.values())
            if per_trader_quality
            else 1.0
        )
        out_diag["evidence_quality_min"] = float(min_ev_q)
        out_diag["data_quality_min"] = float(min_dq)
        out_diag["plan_coverage_min"] = float(min_pc)
        out_diag["per_trader_quality"] = dict(per_trader_quality)
        out_diag["low_quality_traders"] = list(low_quality)
        out_diag["max_low_quality_traders"] = int(cfg.offline_eval_max_low_quality_traders)
        if (
            str(out_diag.get("reason") or "") == "offline_eval_all_trader_keys_missing"
            or len(low_quality) > int(cfg.offline_eval_max_low_quality_traders)
        ):
            out_diag["reason"] = "offline_eval_quality_insufficient"
            last = _load_last_weights()
            return _try_carry_forward_last_weights(
                cfg=cfg,
                trader_types=trader_types,
                as_of_date=as_of_date,
                out_diag=out_diag,
                last=last,
                weights_last_path=WEIGHTS_LAST,
            )
    except Exception as exc:
        # Be conservative if we cannot assess evidence quality.
        out_diag["reason"] = f"offline_eval_quality_gate_error:{exc}"
        last = _load_last_weights()
        return _try_carry_forward_last_weights(
            cfg=cfg,
            trader_types=trader_types,
            as_of_date=as_of_date,
            out_diag=out_diag,
            last=last,
            weights_last_path=WEIGHTS_LAST,
        )

    total = float(sum(raw_scores.values()))
    if total <= 0.0:
        out_diag["reason"] = "offline_eval_invalid_weights"
        last = _load_last_weights()
        return _try_carry_forward_last_weights(
            cfg=cfg,
            trader_types=trader_types,
            as_of_date=as_of_date,
            out_diag=out_diag,
            last=last,
            weights_last_path=WEIGHTS_LAST,
        )

    weights_new = {k: float(v) / total for k, v in raw_scores.items()}

    # Smoothing + bounded update (赚钱语义优先): reduce churn and transaction cost.
    last_payload = _load_last_weights()
    prev_raw = (
        (last_payload.get("weights") if isinstance(last_payload, dict) else None)
        if last_payload is not None
        else None
    )
    prev_norm = (
        _normalize_weights_for_traders(prev_raw, traders=trader_types)
        if isinstance(prev_raw, dict) and trader_types
        else {}
    )
    if prev_norm:
        alpha = float(cfg.offline_eval_weight_ema_alpha)
        alpha = float(max(0.0, min(1.0, alpha)))
        new_norm = _normalize_weights_for_traders(weights_new, traders=trader_types)
        blended = {
            tr: float(alpha * new_norm.get(tr, 0.0) + (1.0 - alpha) * prev_norm.get(tr, 0.0))
            for tr in trader_types
        }
        capped = _clip_delta(
            prev=prev_norm,
            target=blended,
            max_delta=float(cfg.offline_eval_weight_max_delta_per_update),
        )
        weights = _normalize_weights_for_traders(capped, traders=trader_types)
        out_diag["smoothing_applied"] = True
        out_diag["prev_weights_source"] = str(WEIGHTS_LAST).replace("\\", "/")
    else:
        weights = dict(weights_new)
        out_diag["smoothing_applied"] = False

    out_diag["weights"] = dict(weights)
    out_diag["raw"] = dict(raw_meta)

    # Persist applied weights as SSOT (for bounded carry-forward).
    try:
        artifacts = _persist_weights(
            mode="offline_eval_applied",
            window_end=str(rep_end or ""),
            weights=weights,
            meta={
                "report_path": str(path).replace("\\", "/"),
                "staleness_trading_days": gap,
                "trader_types": list(trader_types),
            },
        )
        out_diag["artifacts"] = dict(artifacts)
    except Exception as exc:
        out_diag["weights_persist_error"] = str(exc)

    out_diag["mode"] = "offline_eval_applied"
    return weights, out_diag


def _try_carry_forward_last_weights(
    *,
    cfg: TradingPlanGenerationConfig,
    trader_types: list[str],
    as_of_date: str,
    out_diag: dict[str, Any],
    last: dict[str, Any] | None,
    weights_last_path: Path,
) -> tuple[dict[str, float], dict[str, Any]]:
    """Carry-forward last applied arbitration weights (bounded), else fall back to equal-weight.

    This function is facts-only: it never invents performance; it only reuses previously applied
    weights within a bounded trading-day window.
    """
    # Helper: compute trading-day gap using the local trading calendar SSOT.
    def _as_yyyymmdd(v: Any) -> str:
        try:
            s = str(v or "").strip()
            if not s:
                return ""
            return s[:10].replace("-", "")
        except Exception:
            return ""

    def _read_local_open_days_upto(end_ymd: str) -> list[str]:
        try:
            from config.path_manager import PathManager

            pm = PathManager()
            p = pm.get_data_dir() / "trading_calendar.csv"
            if not p.exists():
                return []
            df = pd.read_csv(p, dtype=str)
            if df.empty:
                return []
            col = None
            for c in ("cal_date", "trade_date", "date"):
                if c in df.columns:
                    col = c
                    break
            if col is None:
                return []
            if "is_open" in df.columns:
                try:
                    df = df[df["is_open"].astype(int) == 1]
                except Exception:
                    pass
            s = df[col].astype(str).str.replace("-", "", regex=False)
            s = s[s.str.len() >= 8]
            days = sorted({str(x)[:8] for x in s.tolist() if str(x)[:8].isdigit()})
            return [d for d in days if d <= str(end_ymd)[:8]]
        except Exception:
            return []

    def _trading_day_gap(start_ymd: str, end_ymd2: str) -> int | None:
        if not start_ymd or not end_ymd2:
            return None
        if str(end_ymd2) <= str(start_ymd):
            return 0
        days = _read_local_open_days_upto(end_ymd2)
        if not days:
            return None
        s_idx = None
        e_idx = None
        for i, d in enumerate(days):
            if d <= str(start_ymd):
                s_idx = i
            if d <= str(end_ymd2):
                e_idx = i
        if s_idx is None or e_idx is None:
            return None
        return max(0, int(e_idx) - int(s_idx))

    def _normalize(weights_raw: dict[str, Any]) -> dict[str, float]:
        base: dict[str, float] = {}
        for tr in trader_types:
            try:
                base[str(tr)] = float(weights_raw.get(str(tr), 0.0) or 0.0)
            except Exception:
                base[str(tr)] = 0.0
        total = float(sum(base.values()))
        if total <= 0.0:
            n = int(len(trader_types))
            if n <= 0:
                return {}
            return {str(tr): 1.0 / float(n) for tr in trader_types}
        return {k: float(v) / total for k, v in base.items()}

    weights_raw = (last or {}).get("weights") if isinstance(last, dict) else None
    if not isinstance(weights_raw, dict) or not weights_raw:
        out_diag["mode"] = "equal_weight_fallback"
        out_diag["carry_forward"] = {"applied": False, "reason": "weights_last_missing_or_empty"}
        return {}, out_diag

    # Determine staleness for bounded carry-forward.
    last_end = (last or {}).get("window_end") or (last or {}).get("as_of_date")
    last_end_ymd = _as_yyyymmdd(last_end)
    as_of_ymd = _as_yyyymmdd(as_of_date)
    gap = _trading_day_gap(last_end_ymd, as_of_ymd) if last_end_ymd and as_of_ymd else None
    out_diag["carry_forward"] = {
        "available": True,
        "last_path": str(weights_last_path).replace("\\", "/"),
        "last_window_end": str(last_end or ""),
        "last_generated_at": str((last or {}).get("generated_at") or ""),
        "last_mode": str((last or {}).get("mode") or ""),
        "staleness_trading_days": gap,
    }
    if gap is None:
        out_diag["mode"] = "equal_weight_fallback"
        out_diag["carry_forward"]["applied"] = False
        out_diag["carry_forward"]["reason"] = "weights_staleness_unknown"
        return {}, out_diag

    max_gap = int(cfg.offline_eval_carry_forward_max_staleness_trading_days)
    if gap > max_gap:
        out_diag["mode"] = "equal_weight_due_to_expired_weights"
        out_diag["carry_forward"]["applied"] = False
        out_diag["carry_forward"]["reason"] = "weights_expired"
        out_diag["carry_forward"]["max_staleness_trading_days"] = int(max_gap)
        return {}, out_diag

    weights = _normalize(weights_raw)
    out_diag["mode"] = "carry_forward_last_weights"
    out_diag["carry_forward"]["applied"] = True
    out_diag["weights"] = dict(weights)
    return weights, out_diag


def _try_load_local_ohlcv(
    *,
    data_manager: Any,
    symbol: str,
    start_date: str,
    end_date: str,
) -> Any | None:
    try:
        df = data_manager.get_stock_data(
            str(symbol),
            start_date=str(start_date),
            end_date=str(end_date),
            with_indicators=False,
        )
    except Exception:
        return None
    if df is None or getattr(df, "empty", True):
        return None
    return df


def _try_get_last_close_price(
    *,
    data_manager: Any | None,
    symbol: str,
    as_of_date: str,
    lookback_days: int = 30,
) -> float | None:
    """Best-effort last close price for a symbol at/within lookback window.

    Contract:
    - local SSOT only (UnifiedDataManager)
    - deterministic
    """
    if data_manager is None:
        return None
    try:
        start_date = _date_minus_days(str(as_of_date), days=int(lookback_days))
        df = _try_load_local_ohlcv(
            data_manager=data_manager,
            symbol=str(symbol),
            start_date=str(start_date),
            end_date=str(as_of_date),
        )
        if df is None or getattr(df, "empty", True):
            return None
        if "close" in df.columns:
            try:
                v = df["close"].iloc[-1]
                p = float(v)
                return p if p > 0 else None
            except Exception:
                return None
    except Exception:
        return None
    return None


def _build_portfolio_for_planner(
    *,
    cfg: TradingPlanGenerationConfig,
    as_of_date: str,
    account_config: Any | None,
) -> tuple[dict[str, Any], dict[str, float], dict[str, Any]]:
    """Build a planner-friendly portfolio snapshot.

    Returns:
    - portfolio_for_planner: {cash,total_value,positions(weights)}
    - shares_by_symbol: raw share quantities (if provided), used for executable order annotation
    - diagnostics: facts-only
    """
    diag: dict[str, Any] = {"source": "default_empty"}
    total_value = float(cfg.total_value_default)
    cash = float(cfg.total_value_default)
    shares_by_symbol: dict[str, float] = {}
    cost_by_symbol: dict[str, float] = {}

    if isinstance(account_config, dict):
        diag["source"] = "account_config"
        try:
            total_value = float(account_config.get("total_value", total_value) or total_value)
        except Exception:
            total_value = float(cfg.total_value_default)
        try:
            cash = float(
                account_config.get("available_cash", account_config.get("cash", cash)) or cash
            )
        except Exception:
            cash = float(cfg.total_value_default)

        pos = account_config.get("positions")
        if isinstance(pos, dict):
            for sym, row in pos.items():
                if not sym:
                    continue
                if isinstance(row, dict):
                    if "shares" in row:
                        try:
                            shares_by_symbol[str(sym)] = float(row.get("shares") or 0.0)
                        except Exception:
                            shares_by_symbol[str(sym)] = 0.0
                    if "cost_price" in row:
                        try:
                            cost_by_symbol[str(sym)] = float(row.get("cost_price") or 0.0)
                        except Exception:
                            pass
                elif isinstance(row, (int, float)):
                    # Backward-compatible: if someone passes a float here, treat it as share count.
                    shares_by_symbol[str(sym)] = float(row)

    # Convert shares -> weights using local prices when possible (fallback to cost_price).
    positions: dict[str, float] = {}
    prices: dict[str, float] = {}
    try:
        dm = _get_unified_data_manager()
        dm_reason = "ok"
    except Exception as exc:
        dm = None
        dm_reason = f"data_manager_load_error: {exc}"
    diag["data_manager"] = {"reason": dm_reason}

    for sym, shares in shares_by_symbol.items():
        try:
            qty = float(shares or 0.0)
        except Exception:
            qty = 0.0
        if qty <= 0.0:
            continue
        price = _try_get_last_close_price(data_manager=dm, symbol=str(sym), as_of_date=str(as_of_date))
        if price is None or price <= 0.0:
            price = float(cost_by_symbol.get(sym, 0.0) or 0.0)
        if price <= 0.0:
            continue
        prices[str(sym)] = float(price)
        mv = float(qty) * float(price)
        if total_value > 0.0:
            positions[str(sym)] = float(mv) / float(total_value)

    portfolio_for_planner = {
        "cash": float(cash),
        "total_value": float(total_value),
        "positions": dict(positions),
        # facts-only: last close snapshot used for sizing/annotation
        "market_data": {sym: {"last_price": float(p), "close": float(p)} for sym, p in prices.items()},
    }
    diag["positions_symbol_count"] = int(len(positions))
    return portfolio_for_planner, shares_by_symbol, diag


def _build_executable_orders_from_signals(
    *,
    as_of_date: str,
    cfg: TradingPlanGenerationConfig,
    portfolio: dict[str, Any],
    shares_by_symbol: dict[str, float],
    signals: dict[str, dict[str, Any]],
    risk_hard_limits: dict[str, Any] | None = None,
    enable_rebalance: bool = False,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Build executable A-share orders (100-share lots) from replayable signals.

    Contract:
    - local SSOT only (UnifiedDataManager)
    - deterministic given the same inputs (signals/portfolio/as_of_date)
    - output orders MUST include: {symbol, action, value}
      (scheduler_trader_plan_export aggregates by these fields)

    Rebalance semantics (default/team plan only):
    - When enable_rebalance=True, holdings that are not present in `signals` are treated as
      target_position=0.0 (sell-to-zero candidates) to fund buys.
    - Orders are generated sequentially in a sell-then-buy manner and we simulate fills on a
      PaperTradingPortfolio so buy-side cash can include proceeds from sells.
    """
    diag: dict[str, Any] = {
        "status": "skipped",
        "reason": "",
        "lot_size": 100,
        "signal_count": int(len(signals or {})),
        "order_count": 0,
    }
    if not signals:
        diag["reason"] = "no_signals"
        return [], diag

    try:
        from datetime import date as _date, datetime as _dt, timedelta as _timedelta

        from zcore.execution.paper_trading import PaperTradingPortfolio
        from zcore.signal_to_order import SignalConverter
        from zinfra.persistence.structures import Signal
    except Exception as exc:
        diag["reason"] = f"import_error: {exc}"
        return [], diag

    try:
        dm = _get_unified_data_manager()
        dm_reason = "ok"
    except Exception as exc:
        dm = None
        dm_reason = f"data_manager_load_error: {exc}"
    diag["data_manager"] = {"reason": dm_reason}
    if dm is None:
        diag["reason"] = "data_manager_missing"
        return [], diag

    # Build latest market snapshot for symbols we may trade (signals + current holdings).
    syms: list[str] = _dedup_keep_order(
        [str(s) for s in list((signals or {}).keys()) + list((shares_by_symbol or {}).keys()) if str(s)]
    )
    latest_market_data: dict[str, dict[str, Any]] = {}
    missing_price: list[str] = []
    for sym in syms:
        p = _try_get_last_close_price(data_manager=dm, symbol=str(sym), as_of_date=str(as_of_date))
        if p is None or p <= 0.0:
            missing_price.append(str(sym))
            continue
        latest_market_data[str(sym)] = {"last_price": float(p), "close": float(p)}
    diag["missing_price_count"] = int(len(missing_price))
    # Keep list bounded (facts-only). Helps explain "no_orders" without dumping huge payloads.
    diag["missing_price_preview"] = list(missing_price[:10])

    # Portfolio adapter: shares-based holdings, used for sell/buy difference.
    # IMPORTANT: do not use truthiness-based defaults for numeric cash/total_value.
    # `0.0` is a valid state and must not be replaced by cfg.total_value_default.
    init_total_value = portfolio.get("total_value")
    if init_total_value is None:
        init_total_value = cfg.total_value_default
    pt = PaperTradingPortfolio(initial_capital=float(init_total_value))
    cash_value = portfolio.get("cash")
    if cash_value is None:
        cash_value = cfg.total_value_default
    try:
        pt.set_cash(float(cash_value))
    except Exception:
        pass
    try:
        as_of = _date.fromisoformat(str(as_of_date))
    except Exception:
        as_of = _date.today()
    for sym, shares in (shares_by_symbol or {}).items():
        try:
            qty = float(shares or 0.0)
        except Exception:
            qty = 0.0
        if qty <= 0.0:
            continue
        md = latest_market_data.get(str(sym))
        if not isinstance(md, dict):
            continue
        try:
            price = float(md.get("last_price") or 0.0)
        except Exception:
            price = 0.0
        if price <= 0.0:
            continue
        # purchase_date 设为 as_of-1，确保“可卖”，避免 T+1 规则在计划阶段误伤。
        try:
            pt.add_position_lot(str(sym), float(qty), float(price), as_of - _timedelta(days=1))
        except Exception:
            continue

    # Default/team plan rebalance: treat non-target holdings as target_position=0.0.
    # IMPORTANT: only apply to the default plan path to avoid duplicate liquidation across per-trader artifacts.
    signals_for_orders: dict[str, dict[str, Any]] = dict(signals or {})
    auto_sell_added = 0
    if bool(enable_rebalance):
        try:
            for sym, shares in (shares_by_symbol or {}).items():
                s = str(sym).strip()
                if not s:
                    continue
                try:
                    qty = float(shares or 0.0)
                except Exception:
                    qty = 0.0
                if qty <= 0.0:
                    continue
                if s in signals_for_orders:
                    continue
                signals_for_orders[s] = {"target_position": 0.0, "source_traders": ["rebalance_auto_sell"]}
                auto_sell_added += 1
        except Exception:
            auto_sell_added = 0

    per_name_cap: float | None = None
    if isinstance(risk_hard_limits, dict):
        # Evidence-only snapshot for debugging/offline compare.
        try:
            evidence_obj = risk_hard_limits.get("evidence")
            evidence: dict[str, Any] = evidence_obj if isinstance(evidence_obj, dict) else {}
            thresholds_obj = evidence.get("thresholds")
            thresholds: dict[str, Any] = (
                dict(thresholds_obj) if isinstance(thresholds_obj, dict) else {}
            )
            diag["risk_hard_limits"] = {
                "status": str(risk_hard_limits.get("status") or ""),
                "effective_position_limit": float(
                    risk_hard_limits.get("effective_position_limit", 0.0) or 0.0
                ),
                "max_position_size": float(risk_hard_limits.get("max_position_size", 0.0) or 0.0),
                "reasons": list(risk_hard_limits.get("reasons") or []),
                # Keep evidence small but useful: it explains why a limit was derived.
                "evidence": {
                    "peak_drawdown": float(evidence.get("peak_drawdown", 0.0) or 0.0),
                    "daily_drawdown": float(evidence.get("daily_drawdown", 0.0) or 0.0),
                    "daily_loss": float(evidence.get("daily_loss", 0.0) or 0.0),
                    "thresholds": dict(thresholds),
                },
            }
        except Exception:
            diag["risk_hard_limits"] = {"status": "error", "reason": "non_jsonable"}

        if str(risk_hard_limits.get("status") or "").lower() == "ok":
            try:
                per_name_cap = float(risk_hard_limits.get("effective_position_limit"))
            except Exception:
                per_name_cap = None
            if per_name_cap is not None and per_name_cap < 0.0:
                per_name_cap = 0.0

    sig_objs: list[Signal] = []
    for sym, sig in (signals_for_orders or {}).items():
        try:
            w = float((sig or {}).get("target_position") or 0.0)
        except Exception:
            w = 0.0
        if w < 0.0:
            # A 股 long-only：不生成负权重订单。
            continue
        # Apply hard caps (risk + cfg) before converting to lot-based orders.
        try:
            w = min(float(w), float(cfg.max_position_size))
        except Exception:
            w = float(w)
        if per_name_cap is not None:
            w = min(float(w), float(per_name_cap))
        if w <= 0.0:
            # Rebalance support: keep zero-weight signals only for symbols we actually hold,
            # so the converter can generate sell-to-zero orders.
            try:
                held = float((shares_by_symbol or {}).get(str(sym), 0.0) or 0.0) > 0.0
            except Exception:
                held = False
            if not held:
                continue
        sig_objs.append(
            Signal(
                symbol=str(sym),
                target_position=float(w),
                signal_source="tp_v2_team_pipeline",
            )
        )

    if not sig_objs:
        diag["reason"] = "no_valid_signals"
        return [], diag

    converter = SignalConverter(min_trade_value=200.0)

    # Generate orders sequentially (sell then buy), simulating fills so buys can use cash
    # released from sells. This avoids "signals exist but zero orders" when cash is low
    # but holdings are available to rotate.
    try:
        decision_value = float(converter._get_decision_value(pt, latest_market_data))  # noqa: SLF001
    except Exception:
        decision_value = 0.0
    if decision_value <= 0.0:
        # Fallback: still allow sell-to-zero orders based on current holdings.
        try:
            decision_value = float(portfolio.get("total_value", 0.0) or 0.0)
        except Exception:
            decision_value = 0.0

    diag["rebalance_enabled"] = bool(enable_rebalance)
    diag["auto_sell_added"] = int(auto_sell_added)
    try:
        diag["cash_before"] = float(getattr(pt, "get_cash", lambda: 0.0)())
    except Exception:
        diag["cash_before"] = None
    diag["decision_value"] = float(decision_value)

    # Deterministic execution timestamp for replayable planning diagnostics.
    try:
        exec_time = _dt.fromisoformat(f"{as_of_date}T00:00:00")
    except Exception:
        exec_time = _dt.utcnow()

    def _is_sell_target(signal: Signal) -> bool:
        sym = str(getattr(signal, "symbol", "") or "")
        if not sym:
            return False
        price = converter._get_latest_price(sym, latest_market_data)  # noqa: SLF001
        if not price or float(price) <= 0.0:
            return False
        try:
            target_qty = int(float(decision_value) * float(signal.target_position) / float(price))
        except Exception:
            target_qty = 0
        try:
            cur = int(converter._get_current_position(pt, sym))  # noqa: SLF001
        except Exception:
            cur = int(getattr(pt, "get_total_position", lambda _s: 0.0)(sym) or 0.0)
        return int(target_qty) < int(cur)

    sorted_signals = sorted(sig_objs, key=_is_sell_target, reverse=True)

    reqs = []
    cost_rate = float(cfg.transaction_cost_rate())
    diag["transaction_cost_rate"] = float(cost_rate)
    try:
        from zcore.execution.paper_trading import PaperTradingOrder, PaperTradingTrade
    except Exception as exc:
        diag["reason"] = f"import_error: {exc}"
        return [], diag

    # Facts-only: order sizing should be cash-feasible under the configured cost model.
    # SignalConverter uses a 1% cash buffer for buys; here we additionally ensure that
    # fees (and the combined commission+slippage proxy) cannot push cash negative.
    lot_size = 100
    try:
        lot_size = int(getattr(converter, "A_SHARE_LOT_SIZE", 100) or 100)
    except Exception:
        lot_size = 100
    if lot_size <= 0:
        lot_size = 100
    diag.setdefault("buy_qty_adjusted_count", 0)
    diag.setdefault("buy_qty_blocked_count", 0)
    diag.setdefault("buy_qty_adjusted_preview", [])

    for sig in sorted_signals:
        req = converter._create_order_request_for_signal(  # noqa: SLF001
            sig,
            pt,
            latest_market_data,
            float(decision_value),
        )
        if req is None:
            continue

        # Best-effort fill simulation for cash availability (facts-only).
        try:
            sym = str(getattr(req, "asset_id", "") or "")
            qty = float(getattr(req, "quantity", 0.0) or 0.0)
            if not sym or qty <= 0.0:
                continue
            price = converter._get_latest_price(sym, latest_market_data)  # noqa: SLF001
            if not price or float(price) <= 0.0:
                continue
            side = getattr(req, "side", None)
            side_v = getattr(side, "value", None) or str(side)
            side_s = "buy" if str(side_v).lower() in {"buy", "order_side.buy"} else "sell"

            if side_s == "buy":
                # Make quantity cash-feasible under (price + transaction_cost_rate).
                # required ~= qty * price * (1 + cost_rate) <= cash * 0.99
                cash_now = 0.0
                try:
                    cash_now = float(getattr(pt, "get_cash", lambda: 0.0)() or 0.0)
                except Exception:
                    cash_now = 0.0
                max_cash = float(cash_now) * 0.99
                denom = float(price) * (1.0 + float(cost_rate))
                if denom > 0.0 and max_cash > 0.0:
                    max_qty = int(max_cash / denom)
                    max_qty = int(max_qty // lot_size * lot_size)
                else:
                    max_qty = 0

                if max_qty <= 0:
                    diag["buy_qty_blocked_count"] = int(diag.get("buy_qty_blocked_count") or 0) + 1
                    continue

                if max_qty < int(qty):
                    orig_qty = int(qty)
                    qty = float(max_qty)
                    try:
                        setattr(req, "quantity", int(max_qty))
                    except Exception:
                        pass
                    diag["buy_qty_adjusted_count"] = int(diag.get("buy_qty_adjusted_count") or 0) + 1
                    prev = diag.get("buy_qty_adjusted_preview")
                    if isinstance(prev, list) and len(prev) < 10:
                        prev.append(
                            {
                                "symbol": str(sym),
                                "price": float(price),
                                "qty_before": int(orig_qty),
                                "qty_after": int(max_qty),
                                "cash_before": float(cash_now),
                            }
                        )

                # Re-check minimum trade value after adjustment.
                try:
                    min_trade_value = float(getattr(converter, "min_trade_value", 200.0) or 0.0)
                except Exception:
                    min_trade_value = 200.0
                if float(qty) * float(price) < float(min_trade_value):
                    diag["buy_qty_blocked_count"] = int(diag.get("buy_qty_blocked_count") or 0) + 1
                    continue

            # Only append orders that survive feasibility checks.
            reqs.append(req)

            value = float(qty) * float(price)
            fee = float(value) * float(cost_rate)
            order = PaperTradingOrder(
                asset_id=str(sym),
                quantity=float(qty),
                limit_price=float(price),
                order_type="market",
                side=str(side_s),
                timestamp=exec_time,
                tags={"source": "signal_converter", "planning": True},
            )
            trade = PaperTradingTrade(
                order=order,
                executed_quantity=float(qty),
                executed_price=float(price),
                execution_time=exec_time,
                fees=float(fee),
                tags={"planning": True},
            )
            pt.update_on_fill(trade)
        except Exception:
            continue

    try:
        diag["cash_after"] = float(getattr(pt, "get_cash", lambda: 0.0)())
    except Exception:
        diag["cash_after"] = None

    orders: list[dict[str, Any]] = []
    for r in reqs:
        try:
            sym = str(getattr(r, "asset_id", "") or "")
            if not sym:
                continue
            qty = int(getattr(r, "quantity", 0) or 0)
            if qty <= 0:
                continue
            side = getattr(r, "side", None)
            side_v = getattr(side, "value", None) or str(side)
            action = "buy" if str(side_v).lower() in {"buy", "order_side.buy"} else "sell"
            md = latest_market_data.get(sym) or {}
            try:
                price = float(md.get("last_price") or md.get("close") or 0.0)
            except Exception:
                price = 0.0
            value = float(qty) * float(price) if price > 0 else 0.0
            orders.append(
                {
                    "symbol": sym,
                    "action": action,
                    "action_type": action,
                    "quantity": int(qty),
                    "price": float(price) if price > 0 else None,
                    "value": float(value),
                    "lot_size": 100,
                    "transaction_cost_estimate": float(value) * float(cfg.transaction_cost_rate()),
                    "source": "signal_converter",
                }
            )
        except Exception:
            continue

    # Facts-only summary for UI/debugging: helps explain cash usage and churn.
    # IMPORTANT: this does not change order semantics.
    try:
        buy_orders = [o for o in orders if isinstance(o, dict) and str(o.get("action") or "") == "buy"]
        sell_orders = [o for o in orders if isinstance(o, dict) and str(o.get("action") or "") == "sell"]
        buy_value_total = float(sum(float(o.get("value") or 0.0) for o in buy_orders))
        sell_value_total = float(sum(float(o.get("value") or 0.0) for o in sell_orders))
        tc_total = float(sum(float(o.get("transaction_cost_estimate") or 0.0) for o in orders))
        diag["buy_order_count"] = int(len(buy_orders))
        diag["sell_order_count"] = int(len(sell_orders))
        diag["buy_value_total"] = float(buy_value_total)
        diag["sell_value_total"] = float(sell_value_total)
        diag["gross_turnover_value_total"] = float(buy_value_total + sell_value_total)
        diag["transaction_cost_estimate_total"] = float(tc_total)
        diag["net_cash_flow_estimate"] = float(sell_value_total - buy_value_total - tc_total)
    except Exception:
        pass

    diag["status"] = "success"
    diag["order_count"] = int(len(orders))
    # Final, stable summary bucket for UI/debugging (facts-only).
    try:
        diag["summary"] = _build_executable_orders_summary(diag)
    except Exception:
        pass
    return orders, diag


def _build_executable_orders_summary(diag: dict[str, Any]) -> dict[str, Any]:
    """Build a stable, facts-only summary for executable order conversion diagnostics.

    This is intended for UI display and quick debugging. It MUST NOT affect behavior.
    """
    status = str(diag.get("status") or "")
    reason = str(diag.get("reason") or "")

    def _as_int(v: Any) -> int:
        try:
            return int(v or 0)
        except Exception:
            return 0

    def _as_float(v: Any) -> float | None:
        try:
            if v is None:
                return None
            return float(v)
        except Exception:
            return None

    order_count = _as_int(diag.get("order_count"))
    missing_price_count = _as_int(diag.get("missing_price_count"))

    cash_before = _as_float(diag.get("cash_before"))
    cash_after = _as_float(diag.get("cash_after"))
    decision_value = _as_float(diag.get("decision_value"))

    buy_order_count = _as_int(diag.get("buy_order_count"))
    sell_order_count = _as_int(diag.get("sell_order_count"))
    buy_value_total = _as_float(diag.get("buy_value_total")) or 0.0
    sell_value_total = _as_float(diag.get("sell_value_total")) or 0.0
    tc_total = _as_float(diag.get("transaction_cost_estimate_total")) or 0.0

    reason_code: str
    if status != "success":
        # Keep a stable reason prefix for import/data issues.
        reason_code = reason.split(":", 1)[0] if reason else (status or "unknown")
    elif order_count <= 0:
        if missing_price_count > 0:
            reason_code = "no_orders_missing_price"
        elif (cash_before or 0.0) <= 0.0 and sell_value_total <= 0.0:
            reason_code = "no_orders_no_cash"
        else:
            reason_code = "no_orders"
    else:
        if buy_order_count > 0 and sell_order_count > 0:
            reason_code = "buy_and_sell"
        elif buy_order_count > 0:
            reason_code = "buy_only"
        elif sell_order_count > 0:
            reason_code = "sell_only"
        else:
            reason_code = "orders_unknown_mix"

    buy_ratio: float | None = None
    turnover_ratio: float | None = None
    if decision_value is not None and decision_value > 0.0:
        buy_ratio = float(buy_value_total) / float(decision_value)
        turnover_ratio = float(buy_value_total + sell_value_total) / float(decision_value)

    return {
        "status": status,
        "reason_code": reason_code,
        "reason": reason,
        "order_count": int(order_count),
        "missing_price_count": int(missing_price_count),
        "cash_before": cash_before,
        "cash_after": cash_after,
        "decision_value": decision_value,
        "buy_order_count": int(buy_order_count),
        "sell_order_count": int(sell_order_count),
        "buy_value_total": float(buy_value_total),
        "sell_value_total": float(sell_value_total),
        "transaction_cost_estimate_total": float(tc_total),
        "buy_value_ratio_of_decision_value": buy_ratio,
        "gross_turnover_ratio_of_decision_value": turnover_ratio,
        "facts_only": True,
    }


def _as_yyyymmdd(dt: Any) -> str | None:
    try:
        if dt is None:
            return None
        if isinstance(dt, str):
            # Accept YYYY-MM-DD or YYYYMMDD; normalize to YYYYMMDD when possible.
            s = dt.strip()
            if len(s) == 10 and s[4] == "-" and s[7] == "-":
                return datetime.strptime(s, "%Y-%m-%d").strftime("%Y%m%d")
            if len(s) == 8 and s.isdigit():
                return s
            return None
        if hasattr(dt, "strftime"):
            return dt.strftime("%Y%m%d")
    except Exception:
        return None
    return None


def _try_extract_df_max_date_yyyymmdd(df: Any) -> str | None:
    try:
        if df is None or getattr(df, "empty", True):
            return None
        idx = getattr(df, "index", None)
        if idx is not None and hasattr(idx, "max"):
            mx = idx.max()
            return _as_yyyymmdd(mx)
        # Fallback to common date columns
        for col in ("date", "trade_date"):
            if hasattr(df, "__contains__") and col in df:
                s = df[col]
                if hasattr(s, "max"):
                    return _as_yyyymmdd(s.max())
    except Exception:
        return None
    return None


def _compute_local_ohlcv_freshness(
    *,
    data_manager: Any | None,
    symbols: list[str],
    as_of_date: str,
    lookback_days: int,
) -> dict[str, Any]:
    """Compute observable local OHLCV freshness evidence (local SSOT only)."""
    out: dict[str, Any] = {
        "as_of_date": str(as_of_date),
        "lookback_days": int(lookback_days),
        "symbol_count": int(len(symbols)),
    }
    if data_manager is None:
        out["status"] = "skipped"
        out["reason"] = "data_manager_missing"
        return out

    syms = _dedup_keep_order([str(s) for s in (symbols or []) if str(s)])
    if not syms:
        out["status"] = "skipped"
        out["reason"] = "no_symbols"
        return out

    start_date = _date_minus_days(str(as_of_date), days=int(lookback_days))
    out["start_date"] = str(start_date)

    max_dates: dict[str, str] = {}
    missing: list[str] = []
    for sym in syms:
        df = _try_load_local_ohlcv(
            data_manager=data_manager,
            symbol=str(sym),
            start_date=str(start_date),
            end_date=str(as_of_date),
        )
        mx = _try_extract_df_max_date_yyyymmdd(df)
        if mx is None:
            missing.append(str(sym))
        else:
            max_dates[str(sym)] = str(mx)

    out["status"] = "success"
    out["max_date_by_symbol"] = dict(max_dates)
    out["missing_symbols"] = list(missing)
    out["missing_count"] = int(len(missing))

    try:
        out["max_date_global"] = max(max_dates.values()) if max_dates else None
    except Exception:
        out["max_date_global"] = None
    return out


def _estimate_trading_days_per_year(*, as_of_date: str) -> tuple[int | None, dict[str, Any]]:
    """Estimate trading days per year from local trading calendar SSOT.

    This is used for annualizing daily volatility without hardcoding 252.
    """
    diag: dict[str, Any] = {"status": "skipped", "as_of_date": str(as_of_date)}
    try:
        from zservices.trading.calendar_service import TradingCalendarService

        svc = TradingCalendarService()
    except Exception as exc:
        diag["reason"] = f"calendar_service_load_error: {exc}"
        return None, diag

    start_date = _date_minus_days(str(as_of_date), days=365)
    diag["start_date"] = str(start_date)
    try:
        res = svc.get_trading_days(start_date=str(start_date), end_date=str(as_of_date))
        days = list(getattr(res, "trading_days", []) or [])
        if not days:
            diag["reason"] = str(getattr(res, "error_message", None) or "no_trading_days")
            diag["source"] = getattr(getattr(res, "source", None), "value", None)
            return None, diag
        diag["status"] = "success"
        diag["count"] = int(len(days))
        diag["source"] = getattr(getattr(res, "source", None), "value", None)
        return int(len(days)), diag
    except Exception as exc:
        diag["reason"] = f"calendar_query_error: {exc}"
        return None, diag


def _compute_local_volatility_evidence(
    *,
    data_manager: Any | None,
    symbols: list[str],
    as_of_date: str,
    lookback_days: int,
    min_return_obs: int = 20,
) -> dict[str, Any]:
    """Compute realized volatility evidence from local OHLCV (local SSOT only).

    Output is facts/evidence only. It must be deterministic and must not pull remote data.
    """
    out: dict[str, Any] = {
        "status": "skipped",
        "as_of_date": str(as_of_date),
        "lookback_days": int(lookback_days),
        "min_return_obs": int(min_return_obs),
    }
    if data_manager is None:
        out["reason"] = "data_manager_missing"
        return out

    syms = _dedup_keep_order([str(s) for s in (symbols or []) if str(s)])
    out["symbol_count"] = int(len(syms))
    if not syms:
        out["reason"] = "no_symbols"
        return out

    start_date = _date_minus_days(str(as_of_date), days=int(lookback_days))
    out["start_date"] = str(start_date)
    out["end_date"] = str(as_of_date)

    tdpy, tdpy_diag = _estimate_trading_days_per_year(as_of_date=str(as_of_date))
    out["annualization"] = dict(tdpy_diag)
    if tdpy is None or tdpy <= 0:
        # Fallback is allowed but must be observable.
        tdpy = 252
        out["annualization"] = dict(out["annualization"])
        out["annualization"]["status"] = "fallback"
        out["annualization"]["fallback_trading_days_per_year"] = int(tdpy)

    ann_sqrt = float(tdpy) ** 0.5

    vol_by_symbol: dict[str, float] = {}
    daily_by_symbol: dict[str, float] = {}
    obs_by_symbol: dict[str, int] = {}
    max_date_by_symbol: dict[str, str] = {}
    missing_symbols: list[str] = []
    insufficient_symbols: list[str] = []

    for sym in syms:
        df = _try_load_local_ohlcv(
            data_manager=data_manager,
            symbol=str(sym),
            start_date=str(start_date),
            end_date=str(as_of_date),
        )
        mx = _try_extract_df_max_date_yyyymmdd(df)
        if mx is not None:
            max_date_by_symbol[str(sym)] = str(mx)
        if df is None or getattr(df, "empty", True):
            missing_symbols.append(str(sym))
            continue
        if "close" not in getattr(df, "columns", []):
            missing_symbols.append(str(sym))
            continue

        try:
            close = pd.to_numeric(df["close"], errors="coerce").astype("float64")
            rets = close.pct_change().dropna()
            rets = rets[rets.replace([float("inf"), float("-inf")], pd.NA).notna()]
            n = int(len(rets))
            obs_by_symbol[str(sym)] = n
            if n < int(min_return_obs):
                insufficient_symbols.append(str(sym))
                continue
            daily_vol = float(rets.std(ddof=0))
            if not (daily_vol > 0.0):
                insufficient_symbols.append(str(sym))
                continue
            ann_vol = float(daily_vol) * float(ann_sqrt)
            daily_by_symbol[str(sym)] = float(daily_vol)
            vol_by_symbol[str(sym)] = float(ann_vol)
        except Exception:
            insufficient_symbols.append(str(sym))
            continue

    out["status"] = "success"
    out["annualized_volatility_by_symbol"] = dict(vol_by_symbol)
    out["daily_volatility_by_symbol"] = dict(daily_by_symbol)
    out["return_obs_by_symbol"] = dict(obs_by_symbol)
    out["max_date_by_symbol"] = dict(max_date_by_symbol)
    out["missing_symbols"] = list(missing_symbols)
    out["insufficient_symbols"] = list(insufficient_symbols)
    out["missing_count"] = int(len(missing_symbols))
    out["insufficient_count"] = int(len(insufficient_symbols))
    out["covered_count"] = int(len(vol_by_symbol))
    return out


def _apply_inverse_vol_governance_to_signals(
    *,
    signals: dict[str, dict[str, Any]],
    vol_evidence: dict[str, Any],
    cfg: TradingPlanGenerationConfig,
    cap: float,
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    """Apply a deterministic inverse-vol sizing governance to signals (governed artifacts only).

    This must NOT affect canonical output by itself; caller should only use it for governed artifacts.
    """
    try:
        max_pos_after_cap = float(cfg.max_position_size) * float(cap)
    except Exception:
        max_pos_after_cap = float(cfg.max_position_size)
    try:
        target_exposure_after_cap = float(cfg.target_gross_exposure) * float(cap)
    except Exception:
        target_exposure_after_cap = float(cfg.target_gross_exposure)

    diag: dict[str, Any] = {
        "status": "skipped",
        "method": "inverse_vol_preserve_total_exposure",
        "cap_factor": float(cap),
        "constraints": {
            "max_position_size": float(cfg.max_position_size),
            "max_position_size_after_cap": float(max_pos_after_cap),
            "target_gross_exposure": float(cfg.target_gross_exposure),
            "target_gross_exposure_after_cap": float(target_exposure_after_cap),
            "no_amplify_above_baseline_after_cap": True,
        },
        "inputs": {
            "signal_symbol_count": int(len(signals or {})),
            "vol_evidence_status": str((vol_evidence or {}).get("status") or ""),
            "vol_evidence_lookback_days": (vol_evidence or {}).get("lookback_days"),
        },
        "annualization": {},
        "original_target_position_by_symbol": {},
        "baseline_target_position_by_symbol": {},
        "final_target_position_by_symbol": {},
        "volatility_by_symbol": {},
        "daily_volatility_by_symbol": {},
        "return_obs_by_symbol": {},
        "max_date_by_symbol": {},
        "weights_by_symbol": {},
        "raw_inverse_vol_score_by_symbol": {},
        "missing_vol_symbols": [],
    }
    if not signals:
        diag["reason"] = "no_signals"
        return {}, diag

    try:
        vols = dict((vol_evidence or {}).get("annualized_volatility_by_symbol") or {})
    except Exception:
        vols = {}

    try:
        daily_vols = dict((vol_evidence or {}).get("daily_volatility_by_symbol") or {})
    except Exception:
        daily_vols = {}
    try:
        obs = dict((vol_evidence or {}).get("return_obs_by_symbol") or {})
    except Exception:
        obs = {}
    try:
        max_dt = dict((vol_evidence or {}).get("max_date_by_symbol") or {})
    except Exception:
        max_dt = {}
    try:
        diag["annualization"] = dict((vol_evidence or {}).get("annualization") or {})
    except Exception:
        diag["annualization"] = {}

    # Step 1: baseline scaling by cap + per-symbol max cap (existing behavior).
    max_pos = float(max_pos_after_cap)
    baseline: dict[str, float] = {}
    for sym, sig in (signals or {}).items():
        try:
            tp = float((sig or {}).get("target_position") or 0.0)
        except Exception:
            tp = 0.0
        tp2 = min(float(max_pos), max(0.0, float(tp) * float(cap)))
        if tp2 <= 0.0:
            continue
        baseline[str(sym)] = float(tp2)
        try:
            orig = diag.get("original_target_position_by_symbol")
            if isinstance(orig, dict):
                orig[str(sym)] = float(tp)
        except Exception:
            pass

    if not baseline:
        diag["reason"] = "no_baseline_signals_after_cap"
        return {}, diag

    diag["baseline_target_position_by_symbol"] = dict(baseline)
    diag["symbol_count_before"] = int(len(baseline))
    try:
        diag["volatility_by_symbol"] = {s: float(vols.get(s)) for s in baseline if s in vols}
    except Exception:
        diag["volatility_by_symbol"] = {}
    try:
        diag["daily_volatility_by_symbol"] = {
            s: float(daily_vols.get(s)) for s in baseline if s in daily_vols
        }
    except Exception:
        diag["daily_volatility_by_symbol"] = {}
    try:
        diag["return_obs_by_symbol"] = {s: int(obs.get(s)) for s in baseline if s in obs}
    except Exception:
        diag["return_obs_by_symbol"] = {}
    try:
        diag["max_date_by_symbol"] = {s: str(max_dt.get(s)) for s in baseline if s in max_dt}
    except Exception:
        diag["max_date_by_symbol"] = {}

    total_base = float(sum(baseline.values()))
    budget = min(float(target_exposure_after_cap), float(total_base))
    diag["total_exposure_before"] = float(total_base)
    diag["budget"] = float(budget)

    # Step 2: inverse-vol weights if available; otherwise fallback to equal weights.
    raw_scores: dict[str, float] = {}
    missing_vol: list[str] = []
    for sym, tp2 in baseline.items():
        v = None
        try:
            v = float(vols.get(sym)) if sym in vols else None
        except Exception:
            v = None
        if v is None or not (v > 0.0):
            missing_vol.append(sym)
            continue
        raw_scores[sym] = float(tp2) / float(v)

    weights: dict[str, float] = {}
    if raw_scores and sum(raw_scores.values()) > 0:
        s = float(sum(raw_scores.values()))
        for sym, r in raw_scores.items():
            weights[sym] = float(r) / s
        diag["vol_mode"] = "inverse_vol"
    else:
        # Equal-weight fallback across baseline symbols.
        n = int(len(baseline))
        for sym in baseline:
            weights[sym] = 1.0 / float(n)
        diag["vol_mode"] = "equal_weight_fallback"

    diag["missing_vol_symbols"] = list(missing_vol)
    diag["weights_by_symbol"] = dict(weights)
    diag["raw_inverse_vol_score_by_symbol"] = dict(raw_scores)

    # Step 3: allocate budget and enforce per-symbol caps with redistribution.
    remaining = float(budget)
    remaining_syms = set(baseline.keys())
    final_tp: dict[str, float] = {}

    # Iterate until no cap violations or no remaining symbols.
    iterations = 0
    for _ in range(10):
        iterations += 1
        if not remaining_syms or remaining <= 0.0:
            break
        wsum = float(sum(weights.get(s, 0.0) for s in remaining_syms))
        if wsum <= 0.0:
            # fallback equal split for remaining
            wsum = float(len(remaining_syms))
            for s in remaining_syms:
                weights[s] = 1.0 / float(len(remaining_syms))
        capped_this_round: list[str] = []
        for sym in list(remaining_syms):
            w = float(weights.get(sym, 0.0) or 0.0)
            if w <= 0.0:
                continue
            alloc = remaining * (w / wsum)
            alloc = min(float(max_pos), float(alloc))
            # Do not exceed baseline preference after cap (avoid amplifying beyond baseline).
            alloc = min(float(alloc), float(baseline.get(sym, 0.0)))
            final_tp[sym] = float(alloc)
            if float(alloc) >= float(max_pos) - 1e-12 or float(alloc) >= float(baseline.get(sym, 0.0)) - 1e-12:
                capped_this_round.append(sym)

        used = float(sum(final_tp.get(s, 0.0) for s in remaining_syms))
        if used <= 0.0:
            break
        remaining = float(budget) - float(sum(final_tp.values()))
        if not capped_this_round:
            break
        for sym in capped_this_round:
            remaining_syms.discard(sym)

    diag["iterations"] = int(iterations)

    # Build signals dict with evidence fields.
    out_signals: dict[str, dict[str, Any]] = {}
    for sym, tp2 in final_tp.items():
        base = dict((signals or {}).get(sym) or {})
        base["original_target_position"] = float((signals or {}).get(sym, {}).get("target_position", 0.0) or 0.0)
        base["target_position"] = float(tp2)
        base["position_sizing_governed"] = True
        base["position_sizing_method"] = str(diag.get("vol_mode") or "unknown")
        out_signals[str(sym)] = base

    diag["status"] = "success"
    diag["final_target_position_by_symbol"] = dict(final_tp)
    diag["total_exposure_after"] = float(sum(float(v) for v in final_tp.values()))
    diag["symbol_count_after"] = int(len(out_signals))
    return out_signals, diag


def _try_get_market_env_evidence(
    *,
    as_of_date: str,
    index_symbol: str = "000001.SH",
    lookback_days: int = 120,
) -> dict[str, Any]:
    """Get MarketEnvJudge evidence using local index SSOT only (facts/evidence only)."""
    out: dict[str, Any] = {
        "status": "skipped",
        "as_of_date": str(as_of_date),
        "index_symbol": str(index_symbol),
        "lookback_days": int(lookback_days),
    }
    try:
        data_manager = _get_unified_data_manager()
    except Exception as exc:
        out["reason"] = f"data_manager_load_error: {exc}"
        return out

    start_date = _date_minus_days(str(as_of_date), days=int(lookback_days))
    out["start_date"] = str(start_date)

    try:
        idx = data_manager.load_index_data(
            str(index_symbol),
            start_date=str(start_date),
            end_date=str(as_of_date),
            with_indicators=False,
        )
    except Exception as exc:
        out["reason"] = f"load_index_data_error: {exc}"
        return out

    if idx is None or getattr(idx, "empty", True):
        out["reason"] = "index_data_missing"
        return out

    # Contract expects trade_date; UnifiedDataManager provides `date` as Timestamp.
    try:
        df = idx.copy()
        if "trade_date" not in df.columns:
            if "date" in df.columns:
                df["trade_date"] = pd.to_datetime(df["date"]).dt.strftime("%Y%m%d")
            else:
                mx = _try_extract_df_max_date_yyyymmdd(df)
                if mx is not None:
                    df["trade_date"] = str(mx)
        # Ensure minimal required columns exist.
        required = ["trade_date", "close", "open", "high", "low", "volume"]
        if any(c not in df.columns for c in required):
            out["reason"] = f"index_data_missing_columns:{[c for c in required if c not in df.columns]}"
            return out
        # Observability/fail-fast: distinguish 'neutral' vs 'no/short data' explicitly.
        try:
            out['input_rows'] = int(len(df))
            td = df['trade_date'].dropna().astype(str)
            out['input_trade_date_min'] = str(td.min()) if len(td) else None
            out['input_trade_date_max'] = str(td.max()) if len(td) else None
            min_bars = 20
            warn_bars = 60
            out['min_required_bars'] = int(min_bars)
            out['warn_short_history_bars'] = int(warn_bars)
            if int(len(df)) < int(min_bars):
                out['status'] = 'failed'
                out['reason'] = f"index_data_too_short:{len(df)}<{min_bars}"
                return out
            warnings = []
            if int(len(df)) < int(warn_bars):
                warnings.append(f"short_history:{len(df)}<{warn_bars}")
            if warnings:
                out['warnings'] = warnings
        except Exception:
            # Never block plan generation on observability-only fields.
            pass

    except Exception as exc:
        out["reason"] = f"index_data_prepare_error: {exc}"
        return out

    try:
        from zservices.market_env.market_env_judge_service import (
            MarketEnvJudgeService,
            ServiceConfig,
        )

        svc = MarketEnvJudgeService(config=ServiceConfig())
        state = svc.judge_market_state(index_data=df)
        risk_level = None
        try:
            risk_level = svc._assess_risk_level(state)  # noqa: SLF001
        except Exception:
            risk_level = None

        prob = {}
        try:
            for env, p in (state.probability_distribution or {}).items():
                key = getattr(env, "value", None) or str(env)
                prob[str(key)] = float(p)
        except Exception:
            prob = {}

        out.update({
            "status": "success",
            "as_of_date": str(as_of_date),
            "index_symbol": str(index_symbol),
            "start_date": str(start_date),
            "end_date": str(as_of_date),
            "environment": getattr(state.environment, "value", str(state.environment)),
            "confidence": float(state.confidence),
            "probability_distribution": prob,
            "volatility_state": getattr(state.volatility_state, "value", str(state.volatility_state)),
            "trend_direction": getattr(state.trend_direction, "value", str(state.trend_direction)),
            "trend_strength": float(state.trend_strength),
            "model_version": getattr(state, "model_version", None),
            "processing_time_ms": getattr(state, "processing_time_ms", None),
            "risk_level": risk_level,
        })
        return out
    except Exception as exc:
        out["reason"] = f"market_env_judge_error: {exc}"
        return out


def _suggest_cap_factor_from_market_env_evidence(evidence: dict[str, Any] | None) -> float:
    """Suggest a conservative cap_factor from MarketEnv evidence (governed artifacts only).

    IMPORTANT: This must not change default consumer behavior by itself. It is only used
    to emit optional governed artifacts / diagnostics.
    """
    e = evidence or {}
    if str(e.get("status") or "").lower() != "success":
        return 1.0
    risk = str(e.get("risk_level") or "").lower()
    if risk == "high":
        return 0.6
    if risk == "medium":
        return 0.85
    if risk == "low":
        return 1.0
    return 1.0


def _merge_cap_factor(*, base: float, extra: float) -> float:
    try:
        b = float(base)
    except Exception:
        b = 1.0
    try:
        x = float(extra)
    except Exception:
        x = 1.0
    if b <= 0.0:
        b = 1.0
    if x <= 0.0:
        x = 1.0
    return float(min(b, x))


def _compute_effective_generation_config_for_day(
    *,
    cfg: TradingPlanGenerationConfig,
    as_of_date: str,
    market_env_evidence: dict[str, Any] | None,
    market_env_cap_factor: float,
    policy_config_override: dict[str, Any] | None,
    policy_config_override_source: str | None,
) -> tuple[TradingPlanGenerationConfig, dict[str, Any]]:
    """Compute per-day effective generation limits (facts-only), used by plan generation.

    Core business intent (profitability gate):
    - Avoid chronic under-exposure driven by a small `max_orders_per_trader` and a per-symbol cap.
    - Keep exposure dynamic: driven by MarketEnv (cap_factor) + learned TradingPolicy cash ratio.

    NOTE: This applies to both team/default plan and per-trader plans to keep the system unified.
    """
    policy_source = "override" if isinstance(policy_config_override, dict) and policy_config_override else "ssot"
    out: dict[str, Any] = {
        "facts_only": True,
        "status": "success",
        "as_of_date": str(as_of_date),
        "inputs": {
            "max_position_size": float(cfg.max_position_size),
            "target_gross_exposure_cfg": float(cfg.target_gross_exposure),
            "exposure_cap": float(cfg.exposure_cap),
            "base_max_orders_per_trader": int(cfg.max_orders_per_trader),
            "max_orders_per_trader_cap": int(cfg.max_orders_per_trader_cap),
            "market_env_cap_factor": float(market_env_cap_factor),
            "policy_source": str(policy_source),
            "policy_override_source": str(policy_config_override_source or ""),
        },
    }

    max_pos = float(cfg.max_position_size)
    if max_pos <= 0.0:
        out["status"] = "skipped"
        out["reason"] = "invalid_max_position_size"
        return cfg, out

    # Derive target_cash_ratio from TradingPolicy.
    # - If paper_active override exists: use it.
    # - Else: use git-tracked SSOT policy config (or deterministic in-code fallback).
    # Rationale: keep the system "always on" and avoid silent under-exposure when override is missing.
    target_cash_ratio: float | None
    risk_level: str | None
    policy_version: str | None
    try:
        from zservices.trading.trading_policy_service import derive_policy_params

        params, _diag, _cfg_used = derive_policy_params(
            market_env_evidence=market_env_evidence,
            policy_config_override=policy_config_override,
        )
        target_cash_ratio = float(params.target_cash_ratio)
        risk_level = str(params.risk_level)
        policy_version = str(params.policy_version)
    except Exception as exc:
        out["status"] = "partial_error"
        out["reason"] = f"policy_params_error:{exc}"
        target_cash_ratio = None
        risk_level = None
        policy_version = None

    # Exposure cap for the day: base cap bounded by market_env_cap_factor.
    base_cap = float(min(float(cfg.target_gross_exposure), float(cfg.exposure_cap)))
    env_cap = float(base_cap) * float(max(0.0, market_env_cap_factor))
    env_cap = float(min(1.0, max(0.0, env_cap)))

    if target_cash_ratio is not None:
        cash_cap = float(min(1.0, max(0.0, 1.0 - float(target_cash_ratio))))
        target_exposure = float(min(env_cap, cash_cap))
    else:
        target_exposure = float(env_cap)

    # Minimum number of symbols needed to reach target_exposure under a per-symbol cap.
    required_orders = int(math.ceil(target_exposure / max_pos)) if target_exposure > 0.0 else 0
    base_orders = int(max(0, cfg.max_orders_per_trader))
    hard_cap = int(max(0, cfg.max_orders_per_trader_cap))
    effective_orders = (
        int(min(hard_cap, max(base_orders, required_orders)))
        if hard_cap > 0
        else int(max(base_orders, required_orders))
    )

    cfg_out = replace(
        cfg,
        target_gross_exposure=float(target_exposure),
        max_orders_per_trader=int(effective_orders),
    )

    out["derived"] = {
        "policy_source": str(policy_source),
        "risk_level": str(risk_level or ""),
        "policy_version": str(policy_version or ""),
        "target_cash_ratio": float(target_cash_ratio) if target_cash_ratio is not None else None,
        "env_cap": float(env_cap),
        "target_gross_exposure_effective": float(target_exposure),
        "required_orders_to_fill_budget": int(required_orders),
        "max_orders_per_trader_effective": int(effective_orders),
    }
    return cfg_out, out


def _derive_market_env_trader_suggestions_from_evidence(
    *,
    as_of_date: str,
    evidence: dict[str, Any] | None,
    traders: list[str],
) -> dict[str, Any]:
    """Evidence-only: per-trader adaptation suggestions derived from MarketEnv evidence.

    Design:
    - No additional MarketEnv “trader style” mapping to avoid brainsplit.
    - Deterministic, local-only, and fully observable in diagnostics.
    """
    out: dict[str, Any] = {
        "status": "skipped",
        "as_of_date": str(as_of_date),
        "mapping_version": "local_prob_matrix_v1",
        "suggestions": {},
    }
    e = evidence or {}
    if str(e.get("status") or "").lower() != "success":
        # Propagate the underlying reason (e.g., index_data_missing) for observability.
        out["reason"] = str(e.get("reason") or "market_env_evidence_missing_or_failed")
        return out
    prob_raw = e.get("probability_distribution")
    prob = prob_raw if isinstance(prob_raw, dict) else {}

    def _p(key: str) -> float:
        try:
            return float(prob.get(key, 0.0) or 0.0)
        except Exception:
            return 0.0

    # Preference weights (business-owned, minimal, deterministic):
    # - stable: prefer low volatility / range-bound / neutral
    # - trend: prefer trend up/down
    # - opportunistic: prefer high volatility
    # - explorer: prefer high volatility + trend (exploration-friendly)
    prefs: dict[str, dict[str, float]] = {
        "stable": {
            "low_volatility": 1.0,
            "calm_sideways": 0.8,
            "range_bound": 0.8,
            "neutral": 0.6,
        },
        "trend": {
            "trend_up": 1.0,
            "trend_down": 1.0,
            "bull_market": 0.6,
            "bear_market": 0.6,
        },
        "opportunistic": {"high_volatility": 1.0, "volatile_sideways": 0.6},
        "explorer": {"high_volatility": 0.8, "trend_up": 0.6, "trend_down": 0.6},
    }

    suggestions: dict[str, Any] = {}
    for tr in _dedup_keep_order([str(t) for t in traders if str(t)]):
        key = str(tr).strip().lower()
        w = prefs.get(key, {})
        if not w:
            continue
        num = 0.0
        den = 0.0
        for env_key, weight in w.items():
            num += float(max(0.0, float(weight))) * float(_p(str(env_key)))
            den += float(max(0.0, float(weight)))
        adap = float(num / den) if den > 0 else 0.0
        adap = float(max(0.0, min(1.0, adap)))
        suggestions[key] = {
            "adaptation_score": float(adap),
            "recommended_position_size": float(0.5 + 0.5 * adap),
        }

    out["status"] = "success"
    out["suggestions"] = suggestions
    out["trader_count"] = int(len(traders or []))
    out["market_env"] = {
        "environment": str(e.get("environment") or ""),
        "confidence": e.get("confidence"),
        "risk_level": str(e.get("risk_level") or ""),
    }
    return out


def _risk_thresholds_from_ssot() -> dict[str, Any]:
    """读取风险阈值 SSOT（仅用于 diagnostics 对照；不改变下单语义）。"""
    try:
        from config.unified_config_v2 import get_risk_management_config

        rm = get_risk_management_config()
        return {
            "max_peak_drawdown": float(rm.max_peak_drawdown),
            "max_daily_drawdown": float(rm.max_daily_drawdown),
            "max_daily_loss": float(rm.max_daily_loss),
            "max_position_size": float(rm.max_position_size),
            "max_consecutive_losses": int(rm.max_consecutive_losses),
        }
    except Exception:
        return {}


def _normalize_trader_prediction(pred: Any) -> dict[str, Any]:
    # Normalized output contract:
    # - action: "buy"|"sell"|"hold"
    # - position: float (>=0 for long-only target)
    # - confidence: float in [0,1]
    if isinstance(pred, dict):
        action = str(pred.get("action") or "hold").lower()
        try:
            position = float(pred.get("position", 0.0) or 0.0)
        except Exception:
            position = 0.0
        try:
            confidence = float(pred.get("confidence", 0.0) or 0.0)
        except Exception:
            confidence = 0.0
        return {
            "action": action if action in {"buy", "sell", "hold"} else "hold",
            "position": float(max(0.0, position)),
            "confidence": float(min(1.0, max(0.0, confidence))),
            "raw": pred,
        }

    # Non-contract trader may return an int action (-1/0/1).
    if isinstance(pred, (int, float)):
        try:
            a = int(pred)
        except Exception:
            a = 0
        if a > 0:
            return {"action": "buy", "position": 1.0, "confidence": 0.5, "raw": pred}
        if a < 0:
            return {"action": "sell", "position": 0.0, "confidence": 0.5, "raw": pred}
        return {"action": "hold", "position": 0.0, "confidence": 0.5, "raw": pred}

    return {"action": "hold", "position": 0.0, "confidence": 0.0, "raw": pred}


def _predict_trader_decision(*, trader: Any, trader_type: str, ohlcv: Any) -> dict[str, Any]:
    """Patchable prediction adapter.

    This function must be deterministic given the same local OHLCV input.
    """
    t = str(trader_type or "").lower()
    try:
        if hasattr(trader, "generate_signals"):
            pred = trader.generate_signals(ohlcv)
        else:
            # Canonical contract: production traders used by the team pipeline expose
            # `generate_signals(ohlcv) -> dict`. Missing this method means "no data".
            pred = {}
    except Exception as exc:
        return {"action": "hold", "position": 0.0, "confidence": 0.0, "error": str(exc)}

    # Int actions (-1/0/1) are treated as a non-contract adapter input. For CN A-stock long-only:
    # - negative actions do not translate to "short" and should not imply a sell signal here;
    #   we treat them as hold and let other parts of the system handle exit/portfolio rules.
    if isinstance(pred, (int, float)):
        try:
            a = int(pred)
        except Exception:
            a = 0
        try:
            pos_size = float(getattr(trader, "position_size", 0.0) or 0.0)
        except Exception:
            pos_size = 0.0
        pos_size = float(max(0.0, min(1.0, pos_size)))
        if a > 0:
            return _normalize_trader_prediction(
                {"action": "buy", "position": pos_size, "confidence": 0.5, "raw": pred, "source": f"int_action:{t}"}
            )
        return _normalize_trader_prediction(
            {"action": "hold", "position": 0.0, "confidence": 0.5, "raw": pred, "source": f"int_action:{t}"}
        )

    return _normalize_trader_prediction(pred)


def _create_trader_instance(*, trader_type: str) -> Any | None:
    t = str(trader_type or "").lower()
    if t == "trend":
        from strategies.ai_traders.trader_trend import TrendTrader

        return TrendTrader({"position_size": 0.15})
    if t == "opportunistic":
        from strategies.ai_traders.trader_opportunistic import OpportunisticTrader

        return OpportunisticTrader({"position_size": 0.1})
    if t == "stable":
        from strategies.ai_traders.trader_stable import StableTrader

        # NEWS/POLICY is non-mandatory in current business constraints.
        return StableTrader({"enable_news_policy_features": False})
    if t == "explorer":
        from strategies.ai_traders.trader_explorer import ExplorerTrader

        # Phase B3-2: explorer must be deterministic + local OHLCV only.
        return ExplorerTrader({"position_size": 0.15})
    return None


def _build_trader_signals_from_autogen_override(
    *,
    trader_type: str,
    as_of_date: str,
    cfg: TradingPlanGenerationConfig,
    data_manager: Any,
    history_cache: dict[str, Any],
    eval_syms: list[str],
    scores: dict[str, float],
    override_entry: dict[str, Any],
    override_source: str | None,
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    """Build per-trader signals using AutoGen champion parameters (paper-only override).

    Contract:
    - Deterministic given the same local OHLCV.
    - Does NOT synthesize signals if local data is missing (fail-open with diagnostics).
    """
    diag: dict[str, Any] = {
        "reason": "autogen_override",
        "override_source": str(override_source or ""),
        "strategy_id": str(override_entry.get("strategy_id") or ""),
        "data_loaded": 0,
        "data_missing": 0,
        "eval_count": int(len(eval_syms)),
    }

    params = override_entry.get("parameters_summary")
    if not isinstance(params, dict) or not params:
        return {}, {**diag, "reason": "autogen_override_invalid_parameters"}

    start_date = _date_minus_days(as_of_date, days=int(cfg.candidate_ohlcv_lookback_days))

    frames: dict[str, Any] = {}
    for sym in eval_syms:
        df = history_cache.get(sym)
        if df is None:
            df = _try_load_local_ohlcv(
                data_manager=data_manager,
                symbol=str(sym),
                start_date=start_date,
                end_date=str(as_of_date),
            )
            history_cache[sym] = df
        if df is None or getattr(df, "empty", True):
            diag["data_missing"] = int(diag.get("data_missing") or 0) + 1
            continue
        diag["data_loaded"] = int(diag.get("data_loaded") or 0) + 1
        frames[str(sym)] = df

    if not frames:
        return {}, {**diag, "reason": "autogen_override_no_ohlcv"}

    try:
        from zservices.autogen.generated_strategy import GeneratedStrategy
    except Exception as exc:
        return {}, {**diag, "reason": f"autogen_override_import_failed:{exc}"}

    # Use the same GeneratedStrategy wrapper as shadow-lane preview plans.
    strat_id = str(override_entry.get("strategy_id") or "").strip() or f"autogen_override:{str(trader_type).lower()}"
    strategy_content = {
        "class": "zservices.autogen.generated_strategy.GeneratedStrategy",
        "symbols": list(frames.keys()),
        "params": dict(params),
    }
    strat = GeneratedStrategy(
        strategy_id=strat_id,
        content=strategy_content,
        language="python",
        parameters=dict(params),
        symbols=list(frames.keys()),
    )

    try:
        raw_pos = strat.generate_signals(market_data=dict(frames))
    except Exception as exc:
        return {}, {**diag, "reason": f"autogen_override_generate_signals_failed:{exc}"}

    pos_by_symbol: dict[str, float] = {}
    if isinstance(raw_pos, dict):
        for sym, v in raw_pos.items():
            if not isinstance(sym, str) or not sym.strip():
                continue
            try:
                w = float(v or 0.0)
            except Exception:
                w = 0.0
            if w <= 0.0:
                continue
            pos_by_symbol[str(sym).strip()] = float(max(0.0, min(1.0, w)))

    if not pos_by_symbol:
        return {}, {**diag, "reason": "autogen_override_no_buy_signals"}

    preds: list[tuple[str, float, dict[str, Any]]] = []
    for sym, pos0 in pos_by_symbol.items():
        sel_score = float(scores.get(sym, 1.0) or 0.0)
        raw_strength = float(max(0.0, pos0) * max(0.0, sel_score))
        if raw_strength <= 0.0:
            continue
        preds.append(
            (
                str(sym),
                float(raw_strength),
                {
                    "position": float(max(0.0, pos0)),
                    "selection_score": float(sel_score),
                    "confidence": 0.8,
                },
            )
        )

    if not preds:
        return {}, {**diag, "reason": "autogen_override_no_signals_after_strength_gate"}

    preds.sort(key=lambda x: x[1], reverse=True)
    top = preds[: int(max(0, cfg.max_orders_per_trader))]
    strengths = [float(s) for _sym, s, _meta in top]
    total_strength = float(sum(strengths))
    if total_strength <= 0.0:
        return {}, {**diag, "reason": "autogen_override_invalid_strengths"}

    max_pos = float(cfg.max_position_size)
    target = float(cfg.target_gross_exposure)
    out: dict[str, dict[str, Any]] = {}
    for sym, strength, meta in top:
        w = float(strength) / total_strength if total_strength > 0 else 0.0
        out[sym] = {
            "target_position": float(min(max_pos, target * w)),
            "signal_strength": float(w),
            "confidence": float(meta.get("confidence") or 0.0),
            "source_traders": [str(trader_type)],
            "raw_strength": float(strength),
            "selection_score": float(meta.get("selection_score") or 0.0),
            "rank_reason": "rank_by(autogen_position*selection_score)",
            "signal_source": "autogen_champion_override",
            "strategy_id": str(strat_id),
        }

    return out, {**diag, "reason": "ok"}


def _build_trader_signals_from_stock_selection_snapshot(
    snapshot: dict[str, Any],
    *,
    trader_type: str,
    as_of_date: str,
    cfg: TradingPlanGenerationConfig,
    data_manager: Any | None,
    history_cache: dict[str, Any],
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    """Phase B3-2: derive per-trader signals from local OHLCV (with observable fallback)."""
    symbols = _extract_candidate_symbols_from_stock_selection_snapshot(
        snapshot,
        trader_type=trader_type,
    )
    scores = _extract_scores_from_stock_selection_snapshot(snapshot, trader_type=trader_type)

    # Fail-fast diagnostics for schema drift: if scores cannot be parsed but the
    # snapshot contains legacy score rows, surface a precise reason so the user
    # can run the migration tool and avoid silent no_signals.
    try:
        by_trader = snapshot.get("stock_selection_by_trader") or {}
        payload = by_trader.get(str(trader_type)) if isinstance(by_trader, dict) else None
        if isinstance(payload, dict):
            sc = payload.get("scores")
            if isinstance(sc, list) and sc and isinstance(sc[0], dict) and not scores:
                return {}, {
                    "reason": "snapshot_scores_schema_legacy_unmigrated",
                    "candidate_count": int(len(symbols)),
                    "migration_tool": "tools/migrate_stock_selection_snapshots_to_v2.py",
                }
    except Exception:
        pass

    # Pre-filter: only consider positive-score candidates; CandidatePool is NOT orders.
    scored_symbols: list[str] = []
    for sym in symbols:
        try:
            if float(scores.get(sym, 0.0) or 0.0) > 0.0:
                scored_symbols.append(str(sym))
        except Exception:
            continue
    if not scored_symbols:
        return {}, {"reason": "no_positive_scores", "candidate_count": int(len(symbols))}

    eval_syms = _select_eval_candidates(
        scored_symbols,
        scores,
        cap=int(cfg.max_candidate_eval_per_trader),
    )
    if not eval_syms:
        return {}, {"reason": "no_eval_candidates", "candidate_count": int(len(symbols))}

    # Paper-only override: use AutoGen champion parameters as the signal source for this trader_type.
    # This is driven by runtime_data/paper_active/trader_model_overrides.json (written by paper_autogen_promotion_service).
    override_attempt: dict[str, Any] | None = None
    ov_payload, ov_src = _try_load_paper_active_trader_model_overrides()
    try:
        if data_manager is not None and isinstance(ov_payload, dict) and ov_payload.get("enabled") is True:
            by_tt = ov_payload.get("overrides") if isinstance(ov_payload.get("overrides"), dict) else {}
            entry = by_tt.get(str(trader_type).lower()) if isinstance(by_tt, dict) else None
            if isinstance(entry, dict) and str(entry.get("source") or "") == "autogen_champion":
                sigs, a_diag = _build_trader_signals_from_autogen_override(
                    trader_type=str(trader_type),
                    as_of_date=str(as_of_date),
                    cfg=cfg,
                    data_manager=data_manager,
                    history_cache=history_cache,
                    eval_syms=list(eval_syms),
                    scores=dict(scores),
                    override_entry=dict(entry),
                    override_source=ov_src,
                )
                # If override is active and returns a deterministic outcome (including no_signals),
                # honor it. Only fall back to default trader models on hard errors.
                reason = str(a_diag.get("reason") or "")
                if sigs or reason in {
                    "autogen_override_no_buy_signals",
                    "autogen_override_no_signals_after_strength_gate",
                }:
                    return sigs, a_diag
                override_attempt = dict(a_diag)
    except Exception as exc:  # pragma: no cover - defensive fallback
        override_attempt = {"reason": f"autogen_override_exception:{exc}"}

    trader = _create_trader_instance(trader_type=trader_type)
    if trader is None:
        return {}, {"reason": "trader_type_unsupported", "trader_type": str(trader_type)}

    if data_manager is None:
        return {}, {"reason": "data_manager_missing", "trader_type": str(trader_type)}

    start_date = _date_minus_days(as_of_date, days=int(cfg.candidate_ohlcv_lookback_days))

    preds: list[tuple[str, float, dict[str, Any]]] = []
    data_loaded = 0
    data_missing = 0
    for sym in eval_syms:
        df = history_cache.get(sym)
        if df is None:
            df = _try_load_local_ohlcv(
                data_manager=data_manager,
                symbol=str(sym),
                start_date=start_date,
                end_date=str(as_of_date),
            )
            history_cache[sym] = df
        if df is None or getattr(df, "empty", True):
            data_missing += 1
            continue
        data_loaded += 1

        pred = _predict_trader_decision(trader=trader, trader_type=str(trader_type), ohlcv=df)
        action = str(pred.get("action") or "hold").lower()
        try:
            pos0 = float(pred.get("position", 0.0) or 0.0)
        except Exception:
            pos0 = 0.0
        try:
            conf = float(pred.get("confidence", 0.0) or 0.0)
        except Exception:
            conf = 0.0
        sel_score = float(scores.get(sym, 0.0) or 0.0)
        raw_strength = float(max(0.0, pos0) * max(0.0, conf) * max(0.0, sel_score))

        if action != "buy" or raw_strength <= 0.0:
            continue
        preds.append(
            (
                str(sym),
                raw_strength,
                {
                    "action": action,
                    "position": float(max(0.0, pos0)),
                    "confidence": float(min(1.0, max(0.0, conf))),
                    "selection_score": float(sel_score),
                },
            )
        )

    if not preds:
        return (
            {},
            {
                "reason": "no_trader_buy_signals",
                "candidate_count": int(len(symbols)),
                "eval_count": int(len(eval_syms)),
                "data_loaded": int(data_loaded),
                "data_missing": int(data_missing),
            },
        )

    preds.sort(key=lambda x: x[1], reverse=True)
    top = preds[: int(max(0, cfg.max_orders_per_trader))]
    if not top:
        return {}, {"reason": "no_trader_signals_after_cap"}

    strengths = [float(s) for _sym, s, _meta in top]
    total_strength = float(sum(strengths))
    if total_strength <= 0.0:
        return {}, {"reason": "invalid_strengths"}

    max_pos = float(cfg.max_position_size)
    target = float(cfg.target_gross_exposure)
    weights_by_symbol = {str(sym): float(strength) for sym, strength, _meta in top}
    alloc, alloc_diag = _redistribute_target_positions(
        weights_by_symbol=dict(weights_by_symbol),
        target_exposure=float(target),
        max_position_size=float(max_pos),
    )

    out: dict[str, dict[str, Any]] = {}
    for sym, strength, meta in top:
        w = float(strength) / total_strength if total_strength > 0 else 0.0
        out[sym] = {
            "target_position": float(alloc.get(str(sym), 0.0)),
            "signal_strength": float(w),
            "confidence": float(meta.get("confidence") or 0.0),
            "source_traders": [str(trader_type)],
            "raw_strength": float(strength),
            "selection_score": float(meta.get("selection_score") or 0.0),
            "rank_reason": "rank_by(trader_strength=pos*conf*selection_score)",
        }

    diag = {
        "reason": "ok",
        "candidate_count": int(len(symbols)),
        "eval_count": int(len(eval_syms)),
        "data_loaded": int(data_loaded),
        "data_missing": int(data_missing),
        "position_budget": dict(alloc_diag),
    }
    if override_attempt:
        diag = dict(diag)
        diag["autogen_override_attempt"] = dict(override_attempt)
    return out, diag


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
            except Exception:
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


def _build_team_signals_from_trader_models(
    snapshot: dict[str, Any],
    *,
    as_of_date: str,
    cfg: TradingPlanGenerationConfig,
    market_env_trader_suggestions: dict[str, Any] | None = None,
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    """Phase B3-2: team plan = trader signals -> arbitration weights -> fused signals."""
    by_trader = snapshot.get("stock_selection_by_trader") or {}
    if not isinstance(by_trader, dict) or not by_trader:
        return {}, {"reason": "missing_stock_selection_by_trader"}

    try:
        data_manager = _get_unified_data_manager()
        dm_reason = "ok"
    except Exception as exc:
        data_manager = None
        dm_reason = f"data_manager_load_error: {exc}"

    history_cache: dict[str, Any] = {}
    per_trader_signals: dict[str, dict[str, dict[str, Any]]] = {}
    per_trader_diag: dict[str, Any] = {"data_manager": {"reason": dm_reason}}

    for tr in sorted(str(k) for k in by_trader.keys()):
        sigs, diag = _build_trader_signals_from_stock_selection_snapshot(
            snapshot,
            trader_type=str(tr),
            as_of_date=str(as_of_date),
            cfg=cfg,
            data_manager=data_manager,
            history_cache=history_cache,
        )
        per_trader_diag[str(tr)] = diag
        if sigs:
            per_trader_signals[str(tr)] = sigs

    if not per_trader_signals:
        # C1 fail-fast: do NOT synthesize signals from candidate scores.
        # If we cannot derive trader signals from local OHLCV + snapshot, the correct behavior is
        # to output `no_signals` (or `error`) rather than produce plans that look tradable.
        return {}, {"reason": "no_trader_signals", "per_trader": per_trader_diag, "fail_fast": True}

    trader_types = sorted(per_trader_signals.keys())
    weights_by_trader, weights_diag = _load_trader_weights_from_offline_eval(
        cfg=cfg,
        trader_types=trader_types,
        as_of_date=str(as_of_date),
        market_env_trader_suggestions=market_env_trader_suggestions,
    )

    contribs: dict[str, list[tuple[str, float, float]]] = {}
    for tr, sigs in per_trader_signals.items():
        tw = float(weights_by_trader.get(tr, 1.0))
        for sym, sig in (sigs or {}).items():
            try:
                rs = float((sig or {}).get("raw_strength", 0.0) or 0.0)
            except Exception:
                rs = 0.0
            if rs <= 0.0:
                continue
            contribs.setdefault(str(sym), []).append((str(tr), rs, tw))

    ranked: list[tuple[str, float, int, float]] = []
    for sym, items in contribs.items():
        if not items:
            continue
        weighted_vals = [float(max(0.0, s) * w) for _t, s, w in items]
        max_score = max(weighted_vals) if weighted_vals else 0.0
        sum_score = float(sum(weighted_vals)) if weighted_vals else 0.0
        ranked.append((str(sym), float(max_score), int(len(items)), float(sum_score)))

    ranked.sort(key=lambda x: (x[1], x[2], x[3]), reverse=True)
    cap = int(max(0, cfg.max_orders_per_trader))
    chosen = [sym for sym, _mx, _cnt, _sum in ranked[:cap] if sym]
    if not chosen:
        return {}, {"reason": "no_team_candidates_after_ranking", "per_trader": per_trader_diag}

    max_pos = float(cfg.max_position_size)
    target = float(cfg.target_gross_exposure)
    weights_by_symbol: dict[str, float] = {}
    for sym in chosen:
        items = contribs.get(sym) or []
        ss = 0.0
        for _tr, sc, tw in items:
            try:
                ss += max(0.0, float(sc)) * float(tw)
            except Exception:
                continue
        weights_by_symbol[str(sym)] = float(ss)

    total_w = float(sum(weights_by_symbol.values()))
    if total_w <= 0.0:
        return {}, {"reason": "no_positive_scores", "per_trader": per_trader_diag}

    alloc, alloc_diag = _redistribute_target_positions(
        weights_by_symbol=dict(weights_by_symbol),
        target_exposure=float(target),
        max_position_size=float(max_pos),
    )

    signals: dict[str, dict[str, Any]] = {}
    for sym in chosen:
        w = float(weights_by_symbol.get(str(sym), 0.0))
        weight = float(w) / total_w if total_w > 0 else 0.0
        items = contribs.get(sym) or []
        src = [t for t, _sc, _tw in items]
        score_by_trader = {t: float(sc) for t, sc, _tw in items}
        trader_weights_used = {t: float(tw) for t, _sc, tw in items}
        signals[str(sym)] = {
            "target_position": float(alloc.get(str(sym), 0.0)),
            "signal_strength": float(weight),
            "confidence": float(min(1.0, max(0.0, weight))),
            "source_traders": src,
            "team_score": float(
                max([float(max(0.0, sc) * tw) for _t, sc, tw in items]) if items else 0.0
            ),
            "score_by_trader": score_by_trader,
            "trader_weights": trader_weights_used,
            "rank_reason": "rank_by(max_weighted,consensus,sum_weighted)",
        }

    diagnostics = {
        "fallback_mode": "trader_models",
        "per_trader": per_trader_diag,
        "arbitration_weights": weights_diag,
        "position_budget": dict(alloc_diag),
        # Facts-only: explain "why we listened to whom" for today's chosen symbols.
        "team_contributions": _compute_team_contribution_summary(
            contribs=contribs,
            chosen=chosen,
            weights_by_trader=weights_by_trader,
        ),
        # Facts-only: detect whether trader outputs are too similar (low diversification benefit).
        "signal_homogeneity": _compute_team_signal_homogeneity(
            per_trader_signals=per_trader_signals,
            ranked=ranked,
            chosen=chosen,
        ),
        "ranked": [
            {"symbol": sym, "max_score": mx, "consensus_count": cnt, "sum_score": sm}
            for sym, mx, cnt, sm in ranked
        ],
    }
    return signals, diagnostics


def _try_load_json(path: str) -> dict[str, Any] | None:
    try:
        if not path:
            return None
        if not os.path.exists(path):
            return None
        with open(path, encoding="utf-8") as f:
            obj = json.load(f)
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def _extract_candidate_symbols_from_stock_selection_snapshot(
    snapshot: dict[str, Any],
    *,
    trader_type: str,
) -> list[str]:
    by_trader = snapshot.get("stock_selection_by_trader") or {}
    if not isinstance(by_trader, dict):
        return []

    if trader_type == "default":
        merged: list[str] = []
        for payload in by_trader.values():
            if not isinstance(payload, dict):
                continue
            syms = payload.get("selected_symbols") or []
            if isinstance(syms, list) and syms:
                merged.extend([str(s) for s in syms if str(s)])
        return _dedup_keep_order(merged)

    payload = by_trader.get(trader_type) or {}
    if not isinstance(payload, dict):
        return []
    syms = payload.get("selected_symbols") or []
    if not isinstance(syms, list):
        return []
    return [str(s) for s in syms if str(s)]


def _extract_scores_from_stock_selection_snapshot(
    snapshot: dict[str, Any],
    *,
    trader_type: str,
) -> dict[str, float]:
    by_trader = snapshot.get("stock_selection_by_trader") or {}
    if not isinstance(by_trader, dict):
        return {}

    def _scores_from_payload(payload: dict[str, Any]) -> dict[str, float]:
        """Extract {symbol: score} from the v2 snapshot schema only.

        Contract (v2):
        - selected_symbols: list[str]
        - scores: list[float] aligned by index with selected_symbols

        Legacy schemas must be migrated via tools/migrate_stock_selection_snapshots_to_v2.py.
        """
        scores_obj = payload.get("scores")
        syms_obj = payload.get("selected_symbols") or []
        if not isinstance(syms_obj, list) or not isinstance(scores_obj, list):
            return {}
        if scores_obj and isinstance(scores_obj[0], dict):
            # Legacy schema must be migrated; do not parse it here (avoid backward compat).
            return {}
        out: dict[str, float] = {}
        for sym, score in zip(syms_obj, scores_obj, strict=False):
            try:
                s = str(sym)
                if not s:
                    continue
                out[s] = float(score)
            except Exception:
                continue
        return out

    if trader_type == "default":
        # Merge scores across traders by taking the max score per symbol.
        merged: dict[str, float] = {}
        for payload in by_trader.values():
            if not isinstance(payload, dict):
                continue
            scores_map = _scores_from_payload(payload)
            for sym, sc in scores_map.items():
                prev = merged.get(sym)
                merged[sym] = float(sc) if prev is None else max(float(prev), float(sc))
        return merged

    payload = by_trader.get(trader_type) or {}
    if not isinstance(payload, dict):
        return {}

    return _scores_from_payload(payload)


def _resolve_candidate_pool_for_trader(
    payload: dict[str, Any],
    *,
    trader_type: str,
) -> tuple[list[str], dict[str, float]]:
    snapshot_path = _extract_stock_selection_snapshot_path(payload)
    snapshot = _try_load_json(snapshot_path)
    if snapshot is None:
        return [], {}

    return (
        _extract_candidate_symbols_from_stock_selection_snapshot(
            snapshot,
            trader_type=trader_type,
        ),
        _extract_scores_from_stock_selection_snapshot(
            snapshot,
            trader_type=trader_type,
        ),
    )


def _rank_and_cap_symbols_for_orders(
    symbols: list[str],
    scores_by_symbol: dict[str, float],
    *,
    max_orders: int,
) -> list[str]:
    if not symbols:
        return []
    cap = int(max(0, max_orders))
    if cap <= 0:
        return []
    if not scores_by_symbol:
        return symbols[:cap]

    scored: list[tuple[str, float]] = []
    for sym in symbols:
        try:
            scored.append((sym, float(scores_by_symbol.get(sym, 0.0))))
        except Exception:
            scored.append((sym, 0.0))
    scored.sort(key=lambda x: x[1], reverse=True)
    return [sym for sym, _ in scored[:cap]]


def generate_trading_plan_for_date(
    *,
    as_of_date: str,
    trader_types: list[str] | None,
    account_config: Any | None,
    output_dir: str,
    plan_inputs: dict[str, Any] | None,
    config: TradingPlanGenerationConfig | None = None,
    prefer_governed_output: bool = False,
) -> None:
    """生成/更新指定日期的交易计划文件。

    Contract（供 scheduler_trader_plan_export 调用）：
    - 输出：在 output_dir 下写入 `trading_plan_{trader_type}.json`（或 default）
    - full_plan 结构（最小稳定口径）：
      - plan_metadata: {as_of_date, trader_type, generator_id}
      - trading_plan: 可执行订单输出（SignalConverter long-only + 一手规则），至少包含 {orders, total_value, status}
    """
    if not as_of_date:
        raise ValueError("as_of_date is required")
    if not output_dir:
        raise ValueError("output_dir is required")

    _ensure_dir(output_dir)
    cfg = config or TradingPlanGenerationConfig()

    # account_config 暂作为占位输入：当前阶段以可验证闭环为主，避免引入不确定依赖。
    portfolio_for_planner, shares_by_symbol, portfolio_diag = _build_portfolio_for_planner(
        cfg=cfg,
        as_of_date=str(as_of_date),
        account_config=account_config,
    )

    # Risk hard limits (optional): only when upstream provides explicit risk_inputs
    # derived from SSOT account snapshot (avoid faking risk inputs when missing).
    risk_hard_limits: dict[str, Any] | None = None
    if isinstance(account_config, dict):
        ri = account_config.get("risk_inputs")
        if isinstance(ri, dict) and ri:
            try:
                from strategies.risk.risk_manager import RiskManager

                risk_hard_limits = RiskManager().get_hard_risk_limits(dict(ri))
                portfolio_diag["risk_hard_limits"] = risk_hard_limits
            except Exception as exc:
                portfolio_diag["risk_hard_limits"] = {
                    "status": "error",
                    "reasons": [f"risk_manager_error:{exc}"],
                }
                risk_hard_limits = None

    # 生成计划的对象集合：若提供 trader_types，则逐一输出；否则输出 default。
    targets: list[str | None] = trader_types if trader_types else [None]

    # Evidence computed once per date (local SSOT only); reused across artifacts.
    market_env_evidence = _try_get_market_env_evidence(as_of_date=str(as_of_date))
    market_env_cap_factor = _suggest_cap_factor_from_market_env_evidence(market_env_evidence)
    if isinstance(market_env_evidence, dict):
        market_env_evidence = dict(market_env_evidence)
        market_env_evidence["suggested_cap_factor"] = float(market_env_cap_factor)
    market_env_trader_suggestions = _derive_market_env_trader_suggestions_from_evidence(
        as_of_date=str(as_of_date),
        evidence=dict(market_env_evidence or {}),
        traders=["stable", "trend", "opportunistic", "explorer"],
    )

    # Dynamic generation limits (long-term B): keep plans fully observable, and avoid chronic under-exposure.
    policy_override_cfg, policy_override_src = _try_load_paper_active_trading_policy_override()
    cfg_effective, generation_limits_diag = _compute_effective_generation_config_for_day(
        cfg=cfg,
        as_of_date=str(as_of_date),
        market_env_evidence=dict(market_env_evidence or {}),
        market_env_cap_factor=float(market_env_cap_factor),
        policy_config_override=dict(policy_override_cfg) if isinstance(policy_override_cfg, dict) else None,
        policy_config_override_source=str(policy_override_src or "") if policy_override_cfg is not None else None,
    )
    try:
        dm_for_fresh = _get_unified_data_manager()
    except Exception:
        dm_for_fresh = None

    # Cache auto-exclusions per snapshot_path to avoid repeated local IO across per-trader artifacts.
    snapshot_auto_exclusions_cache: dict[str, tuple[set[str], dict[str, Any]]] = {}

    for tr_type in targets:
        payload: dict[str, Any] = {}
        symbols_for_orders: list[str] = []
        team_signals: dict[str, dict[str, Any]] = {}
        team_diagnostics: dict[str, Any] | None = None
        governance: dict[str, Any] | None = None
        excluded_symbols: set[str] = set()
        excluded_info: dict[str, Any] | None = None
        snapshot_path: str = ""
        snapshot: dict[str, Any] | None = None
        snapshot_universe_exclusions: dict[str, Any] | None = None
        # Facts-only: local SSOT preflight summary for UI/ops explainability.
        local_market_data_preflight_diag: dict[str, Any] | None = None
        if plan_inputs:
            payload = plan_inputs.get(tr_type or "default") or {}
            if isinstance(payload, dict):
                excluded_symbols = _extract_excluded_symbols_from_plan_inputs_payload(payload)
                if excluded_symbols:
                    cp = payload.get("candidate_pool") or {}
                    excluded_info = {
                        "count": int(len(excluded_symbols)),
                        "preview": sorted(list(excluded_symbols))[:10],
                        "reason": (cp.get("excluded_reason") if isinstance(cp, dict) else None),
                    }

                snapshot_path = _extract_stock_selection_snapshot_path(payload)
                snapshot = _try_load_json(snapshot_path)
                if snapshot is not None:
                    try:
                        ue = snapshot.get("universe_exclusions")
                        snapshot_universe_exclusions = dict(ue) if isinstance(ue, dict) else None
                    except Exception:
                        snapshot_universe_exclusions = None
                    # Apply both user-provided exclusions and local-only auto-exclusions (facts-only).
                    if excluded_symbols:
                        snapshot = _filter_stock_selection_snapshot_excluding_symbols(
                            snapshot,
                            excluded_symbols=excluded_symbols,
                        )
                    if snapshot_path and bool(getattr(cfg, "enable_local_market_data_preflight", True)):
                        cached = snapshot_auto_exclusions_cache.get(str(snapshot_path))
                        if cached is None:
                            auto_excluded, auto_diag = _compute_auto_exclusions_for_snapshot(
                                snapshot=snapshot,
                                as_of_date=str(as_of_date),
                                cfg=cfg,
                                data_manager=dm_for_fresh,
                            )
                            snapshot_auto_exclusions_cache[str(snapshot_path)] = (set(auto_excluded), dict(auto_diag))
                            cached = snapshot_auto_exclusions_cache.get(str(snapshot_path))
                        auto_excluded, auto_diag = cached if cached is not None else (set(), {})
                        if isinstance(auto_diag, dict) and auto_diag:
                            local_market_data_preflight_diag = dict(auto_diag)
                        if isinstance(auto_diag, dict) and str(auto_diag.get("status") or "") == "error":
                            # Fail-fast: block plan export rather than emitting misleading artifacts.
                            reason = str(auto_diag.get("reason") or "local_market_data_preflight_failed")
                            detail = ""
                            pf = auto_diag.get("preflight_error")
                            if isinstance(pf, dict):
                                # Keep the exception message small but actionable for UI/logs.
                                for k in ("error", "reason", "message"):
                                    if pf.get(k):
                                        detail = str(pf.get(k))
                                        break
                            if detail:
                                raise RuntimeError(f"local_market_data_preflight_failed: {reason}: {detail}")
                            raise RuntimeError(f"local_market_data_preflight_failed: {reason}")
                        if auto_excluded:
                            excluded_symbols |= set(auto_excluded)
                            snapshot = _filter_stock_selection_snapshot_excluding_symbols(
                                snapshot,
                                excluded_symbols=excluded_symbols,
                            )
                            # Merge explainability (do not overwrite manual exclusion info).
                            if excluded_info is None:
                                excluded_info = {"count": 0, "preview": [], "reason": None}
                            excluded_info = dict(excluded_info)
                            excluded_info["auto_exclusions"] = {
                                "count": int(len(auto_excluded)),
                                "preview": sorted(list(auto_excluded))[:10],
                                "diagnostics": dict(auto_diag),
                            }

                if tr_type is None:
                    if snapshot is not None:
                        coordinator = TeamDecisionCoordinator(cfg=cfg_effective)
                        team_signals, team_diagnostics = coordinator.build_team_signals(
                            snapshot,
                            as_of_date=str(as_of_date),
                            market_env_trader_suggestions=market_env_trader_suggestions,
                        )
                        if local_market_data_preflight_diag and isinstance(team_diagnostics, dict):
                            pf = (
                                local_market_data_preflight_diag.get("preflight")
                                if isinstance(local_market_data_preflight_diag.get("preflight"), dict)
                                else {}
                            )
                            pfe_obj = local_market_data_preflight_diag.get("preflight_error")
                            pfe: dict[str, Any] | None = dict(pfe_obj) if isinstance(pfe_obj, dict) else None
                            pfe_out: dict[str, Any] | None = None
                            if isinstance(pfe, dict):
                                pfe_out = {
                                    k: pfe.get(k)
                                    for k in (
                                        "status",
                                        "reason",
                                        "error",
                                        "missing_files",
                                        "behind_count",
                                        "insufficient_history",
                                    )
                                    if k in pfe
                                }
                            team_diagnostics["local_market_data_preflight"] = {
                                "status": local_market_data_preflight_diag.get("status"),
                                "reason": local_market_data_preflight_diag.get("reason"),
                                "as_of_date": local_market_data_preflight_diag.get("as_of_date"),
                                "candidate_symbols_checked": local_market_data_preflight_diag.get(
                                    "candidate_symbols_checked"
                                ),
                                "excluded": {
                                    "total": local_market_data_preflight_diag.get("excluded_total"),
                                    "behind": local_market_data_preflight_diag.get("excluded_behind"),
                                    "insufficient_history": local_market_data_preflight_diag.get(
                                        "excluded_insufficient_history"
                                    ),
                                    "not_tradable_as_of": local_market_data_preflight_diag.get(
                                        "excluded_not_tradable_as_of"
                                    ),
                                    "preview": list(
                                        (local_market_data_preflight_diag.get("excluded_preview") or [])[:10]
                                    ),
                                },
                                "preflight": {
                                    k: pf.get(k)
                                    for k in (
                                        "status",
                                        "need_start_yyyymmdd",
                                        "need_end_yyyymmdd",
                                        "window_start",
                                        "window_end_iso",
                                        "checked",
                                        "missing_files",
                                        "behind_count",
                                        "insufficient_history",
                                        "excluded_symbols_count",
                                        "max_date_global",
                                        "min_date_global",
                                        "degraded",
                                        "cache_hit",
                                    )
                                    if k in pf
                                },
                                "preflight_error": pfe_out,
                            }
                            team_diagnostics["local_market_data_preflight_artifacts"] = {
                                "last": "runtime_data/local_market_data_preflight_last.json"
                            }
                        if excluded_info:
                            if team_diagnostics is None:
                                team_diagnostics = {}
                            if isinstance(team_diagnostics, dict):
                                team_diagnostics["candidate_pool_exclusions"] = dict(excluded_info)
                    else:
                        team_signals = {}
                        team_diagnostics = {"reason": "missing_stock_selection_snapshot"}
                        if excluded_info and isinstance(team_diagnostics, dict):
                            team_diagnostics["candidate_pool_exclusions"] = dict(excluded_info)
                else:
                    # Prefer deriving candidates from the already-loaded snapshot to avoid double IO.
                    if snapshot is not None:
                        symbols_for_orders = _extract_candidate_symbols_from_stock_selection_snapshot(
                            snapshot,
                            trader_type=str(tr_type),
                        )
            gov = payload.get("governance")
            if isinstance(gov, dict) and gov:
                governance = dict(gov)

        portfolio = dict(portfolio_for_planner)

        # Phase B: CandidatePool is NOT an order list.
        # - Per-trader plan: bounded and derived from that trader's scores.
        # - Default plan: fused team plan (Phase B1 deterministic baseline).
        if tr_type is None:
            signals = dict(team_signals or {})
            plan_diagnostics: dict[str, Any] | None = team_diagnostics
            if snapshot_universe_exclusions and isinstance(plan_diagnostics, dict):
                plan_diagnostics.setdefault(
                    "universe_exclusions",
                    dict(snapshot_universe_exclusions),
                )
            if not signals:
                team_reason = (
                    (team_diagnostics or {}).get("reason") if isinstance(team_diagnostics, dict) else None
                )
                reason = str(team_reason or "no_team_signals")
                trading_plan = {
                    "orders": [],
                    "total_value": float(cfg_effective.total_value_default),
                    "status": "no_signals",
                    "reason": f"{reason} (tp_v2_team_pipeline)",
                }
                exec_diag = {"status": "skipped", "reason": "no_signals"}
            else:
                if (
                    isinstance(risk_hard_limits, dict)
                    and str(risk_hard_limits.get("status") or "").lower() != "ok"
                ):
                    if isinstance(plan_diagnostics, dict):
                        plan_diagnostics["risk_hard_limits"] = dict(risk_hard_limits)
                    trading_plan = {
                        "orders": [],
                        "total_value": float(cfg_effective.total_value_default),
                        "status": "risk_blocked",
                        "reason": f"risk_hard_limits:{risk_hard_limits.get('status')}",
                    }
                    exec_diag = {"status": "skipped", "reason": "risk_hard_limits_blocked"}
                else:
                    # TradingPolicy (赚钱语义基线): apply to default/team plan only.
                    # - Deterministic, local-only, and fully observable in diagnostics.
                    # - Avoid mechanical liquidation: holdings can be carried forward unless budgets require selling.
                    try:
                        from zservices.trading.trading_policy_service import apply_trading_policy

                        policy_override = policy_override_cfg
                        policy_override_source = policy_override_src

                        cost_price_by_symbol: dict[str, float] = {}
                        if isinstance(account_config, dict):
                            pos = account_config.get("positions")
                            if isinstance(pos, dict):
                                for _sym, row in pos.items():
                                    if not _sym or not isinstance(row, dict):
                                        continue
                                    if "cost_price" in row:
                                        try:
                                            cp = float(row.get("cost_price") or 0.0)
                                        except Exception:
                                            cp = 0.0
                                        if cp > 0.0:
                                            cost_price_by_symbol[str(_sym)] = float(cp)

                        # Stop-loss trend evidence input: best-effort recent close series for current holdings.
                        closes_by_symbol: dict[str, list[float]] = {}
                        try:
                            dm2 = _get_unified_data_manager()
                        except Exception:
                            dm2 = None
                        if dm2 is not None:
                            try:
                                # Keep this bounded: only load history for current holdings.
                                lookback_days = 120
                                start_date = _date_minus_days(str(as_of_date), days=int(lookback_days))
                                for _sym in list((shares_by_symbol or {}).keys()):
                                    if not _sym:
                                        continue
                                    df = _try_load_local_ohlcv(
                                        data_manager=dm2,
                                        symbol=str(_sym),
                                        start_date=str(start_date),
                                        end_date=str(as_of_date),
                                    )
                                    if df is None or getattr(df, "empty", True) or "close" not in df.columns:
                                        continue
                                    try:
                                        series = [float(x) for x in df["close"].dropna().astype(float).tolist()]
                                    except Exception:
                                        continue
                                    if series:
                                        closes_by_symbol[str(_sym)] = series
                            except Exception:
                                closes_by_symbol = {}

                        per_name_cap: float | None = None
                        if isinstance(risk_hard_limits, dict) and str(
                            risk_hard_limits.get("status") or ""
                        ).lower() == "ok":
                            try:
                                per_name_cap = float(
                                    risk_hard_limits.get("effective_position_limit")
                                )
                            except Exception:
                                per_name_cap = None
                            if per_name_cap is not None and per_name_cap < 0.0:
                                per_name_cap = None

                        signals, policy_diag = apply_trading_policy(
                            as_of_date=str(as_of_date),
                            cfg=cfg_effective,
                            signals=dict(signals or {}),
                            market_env_evidence=dict(market_env_evidence or {}),
                            portfolio=dict(portfolio),
                            shares_by_symbol=dict(shares_by_symbol),
                            cost_price_by_symbol=dict(cost_price_by_symbol),
                            closes_by_symbol=dict(closes_by_symbol),
                            plan_context="team",
                            per_name_cap=per_name_cap,
                            policy_config_override=policy_override,
                        )
                        if plan_diagnostics is None:
                            plan_diagnostics = {}
                        if isinstance(plan_diagnostics, dict):
                            plan_diagnostics["trading_policy"] = dict(policy_diag)
                            if policy_override_source:
                                plan_diagnostics["trading_policy_active_source"] = {
                                    "status": "success",
                                    "path": str(policy_override_source),
                                }
                    except Exception as exc:
                        if plan_diagnostics is None:
                            plan_diagnostics = {}
                        if isinstance(plan_diagnostics, dict):
                            plan_diagnostics["trading_policy"] = {
                                "status": "error",
                                "reason": f"policy_error:{exc}",
                            }

                    orders, exec_diag = _build_executable_orders_from_signals(
                        as_of_date=str(as_of_date),
                        cfg=cfg_effective,
                        portfolio=portfolio,
                        shares_by_symbol=dict(shares_by_symbol),
                        signals=dict(signals or {}),
                        risk_hard_limits=risk_hard_limits,
                        enable_rebalance=True,
                    )
                    if not orders:
                        trading_plan = {
                            "orders": [],
                            "total_value": float(cfg_effective.total_value_default),
                            "status": "no_signals",
                            "reason": "no_executable_orders (tp_v2_team_pipeline)",
                        }
                    else:
                        trading_plan = {
                            "orders": list(orders),
                            "total_value": float(sum(float(o.get("value") or 0.0) for o in orders)),
                            "status": "success",
                            "source": "signal_converter",
                        }
        else:
            plan_diagnostics = None
            # Phase B3-2: per-trader evidence must be derivable from local SSOT snapshot paths.
            # Important: even if symbols_for_orders is empty (plan_inputs missing candidates), we still try
            # to build per-trader signals from the stock selection snapshot; this enables offline eval.
            trader_diag: dict[str, Any] | None = None
            signals = {}
            if snapshot is not None:
                try:
                    dm = _get_unified_data_manager()
                    dm_reason: str | None = "ok"
                except Exception as exc:
                    dm = None
                    dm_reason = f"data_manager_load_error: {exc}"
                history_cache: dict[str, Any] = {}
                signals, trader_diag = _build_trader_signals_from_stock_selection_snapshot(
                    snapshot,
                    trader_type=str(tr_type),
                    as_of_date=str(as_of_date),
                    cfg=cfg_effective,
                    data_manager=dm,
                    history_cache=history_cache,
                )
                plan_diagnostics = {"data_manager": {"reason": dm_reason}, "trader": trader_diag}
                if excluded_info and isinstance(plan_diagnostics, dict):
                    plan_diagnostics["candidate_pool_exclusions"] = dict(excluded_info)
                if snapshot_universe_exclusions and isinstance(plan_diagnostics, dict):
                    plan_diagnostics.setdefault(
                        "universe_exclusions",
                        dict(snapshot_universe_exclusions),
                    )
            else:
                plan_diagnostics = {
                    "reason": "missing_stock_selection_snapshot" if snapshot_path else "missing_stock_selection_snapshot_path"
                }
                if excluded_info and isinstance(plan_diagnostics, dict):
                    plan_diagnostics["candidate_pool_exclusions"] = dict(excluded_info)

            # C1 fail-fast: do NOT synthesize signals from candidate scores.
            # If we cannot derive trader signals from local SSOT (snapshot + local OHLCV),
            # output `no_signals`/`error` and record diagnostics; avoid generating tradable-looking plans.
            if plan_diagnostics is None:
                plan_diagnostics = {}
            plan_diagnostics["fail_fast"] = True

            if not signals:
                # Prefer a precise, stable reason code from diagnostics when we fail-fast
                # (C1): avoid emitting tradable-looking outputs without evidence.
                base_reason = "no_trader_signals"
                try:
                    if not symbols_for_orders and not str(snapshot_path or ""):
                        base_reason = "no_candidates"

                    diag_reason: str | None = None
                    if isinstance(plan_diagnostics, dict):
                        trader_diag = plan_diagnostics.get("trader")
                        if isinstance(trader_diag, dict):
                            diag_reason = str(trader_diag.get("reason") or "") or None
                        if diag_reason is None:
                            diag_reason = str(plan_diagnostics.get("reason") or "") or None
                    if diag_reason:
                        base_reason = diag_reason
                except Exception:
                    pass
                trading_plan = {
                    "orders": [],
                    "total_value": float(cfg_effective.total_value_default),
                    "status": "no_signals",
                    "reason": f"{base_reason} (tp_v2_team_pipeline)",
                }
                exec_diag = {"status": "skipped", "reason": "no_signals"}
            else:
                if (
                    isinstance(risk_hard_limits, dict)
                    and str(risk_hard_limits.get("status") or "").lower() != "ok"
                ):
                    if isinstance(plan_diagnostics, dict):
                        plan_diagnostics["risk_hard_limits"] = dict(risk_hard_limits)
                    trading_plan = {
                        "orders": [],
                        "total_value": float(cfg_effective.total_value_default),
                        "status": "risk_blocked",
                        "reason": f"risk_hard_limits:{risk_hard_limits.get('status')}",
                    }
                    exec_diag = {"status": "skipped", "reason": "risk_hard_limits_blocked"}
                else:
                    # TradingPolicy apply for the canonical default plan even when we are in the
                    # per-trader snapshot branch (e.g., default derived from snapshot paths).
                    # This ensures paper auto-evolution (runtime_data/paper_active) has an effect.
                    if str(tr_type) == "default":
                        try:
                            from zservices.trading.trading_policy_service import (
                                apply_trading_policy,
                            )

                            policy_override = policy_override_cfg
                            policy_override_source = policy_override_src

                            cost_price_by_symbol: dict[str, float] = {}
                            if isinstance(account_config, dict):
                                pos = account_config.get("positions")
                                if isinstance(pos, dict):
                                    for _sym, row in pos.items():
                                        if not _sym or not isinstance(row, dict):
                                            continue
                                        if "cost_price" in row:
                                            try:
                                                cp = float(row.get("cost_price") or 0.0)
                                            except Exception:
                                                cp = 0.0
                                            if cp > 0.0:
                                                cost_price_by_symbol[str(_sym)] = float(cp)

                            per_name_cap: float | None = None
                            if isinstance(risk_hard_limits, dict) and str(
                                risk_hard_limits.get("status") or ""
                            ).lower() == "ok":
                                try:
                                    per_name_cap = float(
                                        risk_hard_limits.get("effective_position_limit")
                                    )
                                except Exception:
                                    per_name_cap = None
                                if per_name_cap is not None and per_name_cap < 0.0:
                                    per_name_cap = None

                            signals, policy_diag = apply_trading_policy(
                                as_of_date=str(as_of_date),
                                cfg=cfg_effective,
                                signals=dict(signals or {}),
                                market_env_evidence=dict(market_env_evidence or {}),
                                portfolio=dict(portfolio),
                                shares_by_symbol=dict(shares_by_symbol),
                                cost_price_by_symbol=dict(cost_price_by_symbol),
                                per_name_cap=per_name_cap,
                                policy_config_override=policy_override,
                            )
                            if plan_diagnostics is None:
                                plan_diagnostics = {}
                            if isinstance(plan_diagnostics, dict):
                                plan_diagnostics["trading_policy"] = dict(policy_diag)
                                if policy_override_source:
                                    plan_diagnostics["trading_policy_active_source"] = {
                                        "status": "success",
                                        "path": str(policy_override_source),
                                    }
                        except Exception as exc:
                            if plan_diagnostics is None:
                                plan_diagnostics = {}
                            if isinstance(plan_diagnostics, dict):
                                plan_diagnostics["trading_policy"] = {
                                    "status": "error",
                                    "reason": f"policy_error:{exc}",
                                }

                    orders, exec_diag = _build_executable_orders_from_signals(
                        as_of_date=str(as_of_date),
                        cfg=cfg_effective,
                        portfolio=portfolio,
                        shares_by_symbol=dict(shares_by_symbol),
                        signals=dict(signals or {}),
                        risk_hard_limits=risk_hard_limits,
                    )
                    if not orders:
                        trading_plan = {
                            "orders": [],
                            "total_value": float(cfg_effective.total_value_default),
                            "status": "no_signals",
                            "reason": "no_executable_orders (tp_v2_team_pipeline)",
                        }
                    else:
                        trading_plan = {
                            "orders": list(orders),
                            "total_value": float(sum(float(o.get("value") or 0.0) for o in orders)),
                            "status": "success",
                            "source": "signal_converter",
                        }

        # Evidence: portfolio snapshot used for planning (facts-only).
        if plan_diagnostics is None:
            plan_diagnostics = {}
        # Evidence: snapshot-level universe_exclusions (non-tradable/stale) for explainability.
        # Attach it at a late point so it cannot be accidentally skipped when early diagnostics is None.
        if isinstance(plan_diagnostics, dict):
            plan_diagnostics = _attach_snapshot_universe_exclusions_to_plan_diagnostics(
                plan_diagnostics=dict(plan_diagnostics),
                snapshot_universe_exclusions=dict(snapshot_universe_exclusions)
                if isinstance(snapshot_universe_exclusions, dict)
                else None,
            )
        if isinstance(plan_diagnostics, dict) and "portfolio" not in plan_diagnostics:
            plan_diagnostics["portfolio"] = dict(portfolio_diag)

        # Evidence: executable order conversion result (A-share 100-share lots).
        try:
            eo = dict(exec_diag or {})
            # Keep a stable summary bucket even when conversion is skipped/error.
            # This is facts-only and MUST NOT affect behavior.
            if isinstance(eo, dict) and "summary" not in eo:
                try:
                    eo["summary"] = _build_executable_orders_summary(eo)
                except Exception:
                    pass
            plan_diagnostics["executable_orders"] = eo
        except Exception:
            plan_diagnostics["executable_orders"] = {"status": "skipped", "reason": "exec_diag_error"}

        signals_list = [{"symbol": sym, **(sig or {})} for sym, sig in (signals or {}).items()]

        trade_gate = _build_trade_gate_fact(
            as_of_date=str(as_of_date),
            trader_type=str(tr_type) if tr_type else "default",
            selected_symbols=list((signals or {}).keys()),
            signals_summary=_build_signals_summary(signals),
            plan_summary=_build_plan_summary(trading_plan),
        )
        if trade_gate is not None and plan_diagnostics is not None:
            plan_diagnostics = dict(plan_diagnostics)
            plan_diagnostics["trade_gate"] = dict(trade_gate)

        # Evidence: MarketEnvJudge output (local SSOT only). Does not change execution.
        if plan_diagnostics is None:
            plan_diagnostics = {}
        try:
            plan_diagnostics = dict(plan_diagnostics)
            plan_diagnostics["generation_limits"] = dict(generation_limits_diag or {})
            plan_diagnostics["market_env"] = dict(market_env_evidence or {})
            plan_diagnostics["market_env_trader_suggestion"] = dict(
                market_env_trader_suggestions or {}
            )
            # Facts-only: surface risk baseline and conservative suggestions without
            # changing canonical orders. Governed artifacts may choose to consume them.
            rh = risk_hard_limits if isinstance(risk_hard_limits, dict) else None
            ev = (rh or {}).get("evidence") if isinstance((rh or {}).get("evidence"), dict) else {}
            th = ev.get("thresholds") if isinstance(ev.get("thresholds"), dict) else {}

            ssot_th = _risk_thresholds_from_ssot()
            base_thresholds = dict(th) if th else dict(ssot_th)
            base_src = "risk_hard_limits" if th else ("ssot(config.risk_management)" if ssot_th else "missing")
            base_max_pos = float(base_thresholds.get("max_position_size", 0.0) or 0.0)
            eff_max_pos = float(base_max_pos) * float(market_env_cap_factor)

            plan_diagnostics["risk_recommendations"] = {
                "mode": "facts_only",
                "market_env_cap_factor": float(market_env_cap_factor),
                "base_thresholds_source": str(base_src),
                "base_thresholds": dict(base_thresholds),
                "base_max_position_size": float(base_max_pos),
                "effective_max_position_size_after_cap": float(eff_max_pos),
                "suggested_thresholds_after_cap": {
                    # Only suggest scaling exposure-related limits; drawdown thresholds
                    # generally should stay as absolute risk guardrails.
                    "max_position_size": float(eff_max_pos),
                },
                "note": "facts_only; canonical orders unchanged",
            }
        except Exception as exc:
            plan_diagnostics["market_env"] = {
                "status": "skipped",
                "reason": f"market_env_evidence_error: {exc}",
                "as_of_date": str(as_of_date),
            }
            plan_diagnostics["market_env_trader_suggestion"] = {
                "status": "skipped",
                "reason": f"market_env_trader_suggestion_error: {exc}",
                "as_of_date": str(as_of_date),
            }
            plan_diagnostics["risk_recommendations"] = {
                "status": "skipped",
                "reason": f"risk_recommendations_error: {exc}",
                "as_of_date": str(as_of_date),
            }

        # Phase B3: MarketEnv may suggest a conservative cap_factor for governed artifacts.
        # IMPORTANT: do not override canonical output; only generate governed artifacts.
        if tr_type is None and market_env_cap_factor < 1.0:
            if governance is None:
                governance = {
                    "cap_factor": float(market_env_cap_factor),
                    "source": "market_env",
                    "as_of_date": str(as_of_date),
                    "market_env": dict(market_env_evidence or {}),
                }
            else:
                try:
                    base_cap = float(governance.get("cap_factor", 1.0) or 1.0)
                except Exception:
                    base_cap = 1.0
                merged_cap = _merge_cap_factor(base=base_cap, extra=float(market_env_cap_factor))
                governance = dict(governance)
                governance["cap_factor"] = float(merged_cap)
                governance["market_env_cap_factor"] = float(market_env_cap_factor)
                governance.setdefault("sources", [])
                if isinstance(governance.get("sources"), list):
                    governance["sources"].append("market_env")

        # Evidence: local OHLCV freshness for order symbols (local SSOT only).
        order_symbols: list[str] = []
        try:
            orders = (trading_plan or {}).get("orders") or []
            if isinstance(orders, list):
                order_symbols = _dedup_keep_order(
                    [str(o.get("symbol") or "") for o in orders if isinstance(o, dict) and str(o.get("symbol") or "")]
                )
        except Exception:
            order_symbols = []
        # Strengthen evidence coverage: include symbols from signals / candidate pool / holdings,
        # so "no_orders/no_signals" cases still surface local SSOT freshness deterministically.
        fresh_symbols = _dedup_keep_order(
            [str(s) for s in (order_symbols or []) if str(s)]
            + [str(s) for s in list((signals or {}).keys()) if str(s)]
            + [str(s) for s in list((shares_by_symbol or {}).keys()) if str(s)]
            + [str(s) for s in list(symbols_for_orders or []) if str(s)]
        )
        try:
            df = _compute_local_ohlcv_freshness(
                data_manager=dm_for_fresh,
                symbols=fresh_symbols,
                as_of_date=str(as_of_date),
                lookback_days=int(cfg.candidate_ohlcv_lookback_days),
            )
            df = dict(df)
            df["symbols_source"] = {
                "orders": int(len(order_symbols)),
                "signals": int(len(list((signals or {}).keys()))),
                "holdings": int(len(list((shares_by_symbol or {}).keys()))),
                "candidates": int(len(list(symbols_for_orders or []))),
                "total_deduped": int(len(fresh_symbols)),
            }
            plan_diagnostics["data_freshness"] = df
        except Exception as exc:
            plan_diagnostics["data_freshness"] = {
                "status": "skipped",
                "reason": f"data_freshness_error: {exc}",
                "as_of_date": str(as_of_date),
                "symbol_count": int(len(fresh_symbols)),
            }

        # Evidence: local volatility preview for selected symbols (local SSOT only).
        try:
            plan_diagnostics["position_sizing_preview"] = _compute_local_volatility_evidence(
                data_manager=dm_for_fresh,
                symbols=list((signals or {}).keys()),
                as_of_date=str(as_of_date),
                lookback_days=int(cfg.candidate_ohlcv_lookback_days),
            )
        except Exception as exc:
            plan_diagnostics["position_sizing_preview"] = {
                "status": "skipped",
                "reason": f"position_sizing_preview_error: {exc}",
                "as_of_date": str(as_of_date),
            }

        full_plan = {
            "plan_metadata": {
                "as_of_date": str(as_of_date),
                "trader_type": str(tr_type) if tr_type else "default",
                "generator_id": "zservices.trading.trading_plan_generation_service:tp_v2_team_pipeline",
                "cost_model": _build_cost_model_snapshot(cfg),
            },
            "trading_plan": trading_plan,
            # Evidence: persist replayable signals used to generate orders (does not change execution).
            "signals": signals_list,
            # Evidence: stable per-trader snapshot (facts-only).
            "trader_evidence": _build_trader_evidence_snapshot(
                as_of_date=str(as_of_date),
                trader_type=str(tr_type) if tr_type else "default",
                plan_inputs=plan_inputs if isinstance(plan_inputs, dict) else None,
                diagnostics=plan_diagnostics if isinstance(plan_diagnostics, dict) else None,
                signals_list=list(signals_list),
                trading_plan=trading_plan if isinstance(trading_plan, dict) else None,
                governance=governance if isinstance(governance, dict) else None,
            ),
            # Facts-only gate decision; does not change execution behavior.
            "trade_gate": trade_gate,
            "diagnostics": plan_diagnostics,
            "plan_inputs": plan_inputs,
        }
        full_plan = _to_jsonable(full_plan)
        _attach_contract_validation(full_plan)

        label = tr_type if tr_type else "default"
        canonical_path = _plan_path_for(output_dir, label)
        baseline_backup_path = _baseline_plan_path_for(output_dir, tr_type)
        governed_path = _governed_plan_path_for(output_dir, tr_type)

        cap: float = 1.0
        if governance is not None:
            try:
                cap = float(governance.get("cap_factor", 1.0) or 1.0)
            except Exception:
                cap = 1.0

        should_govern = bool(governance is not None and cap > 0.0 and cap < 1.0)

        governed_full_plan: dict[str, Any] | None = None
        if should_govern:
            gov_cfg = TradingPlanGenerationConfig(
                total_value_default=float(cfg.total_value_default),
                max_position_size=float(cfg.max_position_size) * float(cap),
                target_gross_exposure=float(cfg.target_gross_exposure) * float(cap),
                max_orders_per_trader=int(cfg.max_orders_per_trader),
                max_candidate_eval_per_trader=int(cfg.max_candidate_eval_per_trader),
                candidate_ohlcv_lookback_days=int(cfg.candidate_ohlcv_lookback_days),
                enable_offline_eval_weights=bool(cfg.enable_offline_eval_weights),
                offline_eval_report_path=str(cfg.offline_eval_report_path),
                offline_eval_horizon=int(cfg.offline_eval_horizon),
                offline_eval_max_staleness_trading_days=int(cfg.offline_eval_max_staleness_trading_days),
                commission=cfg.commission,
                slippage=cfg.slippage,
                cost_model_id=str(cfg.cost_model_id),
            )

            if tr_type is None:
                vol_evidence: dict[str, Any] = {}
                try:
                    vol_evidence = dict((plan_diagnostics or {}).get("position_sizing_preview") or {})
                except Exception:
                    vol_evidence = {}
                gov_signals, ps_diag = _apply_inverse_vol_governance_to_signals(
                    signals=dict(signals or {}),
                    vol_evidence=dict(vol_evidence),
                    cfg=cfg,
                    cap=float(cap),
                )
                try:
                    governance = dict(governance or {})
                    governance["position_sizing"] = dict(ps_diag)
                    governance.setdefault("sources", [])
                    if isinstance(governance.get("sources"), list):
                        governance["sources"].append("position_sizing")
                except Exception:
                    pass
            else:
                # Per-trader governed artifacts: scale existing signals by cap.
                gov_signals = {}
                for sym, sig in (signals or {}).items():
                    if not isinstance(sig, dict):
                        continue
                    try:
                        tp = float(sig.get("target_position") or 0.0)
                    except Exception:
                        tp = 0.0
                    if tp <= 0.0:
                        continue
                    capped_tp = min(float(gov_cfg.max_position_size), float(tp) * float(cap))
                    if capped_tp <= 0.0:
                        continue
                    row = dict(sig)
                    row["target_position"] = float(capped_tp)
                    gov_signals[str(sym)] = row

            if not gov_signals:
                gov_plan = {
                    "orders": [],
                    "total_value": float(cfg.total_value_default),
                    "status": "no_signals",
                    "reason": "no_governed_signals (tp_v2_team_pipeline)",
                }
                gov_exec_diag = {"status": "skipped", "reason": "no_signals"}
            else:
                if (
                    isinstance(risk_hard_limits, dict)
                    and str(risk_hard_limits.get("status") or "").lower() != "ok"
                ):
                    gov_plan = {
                        "orders": [],
                        "total_value": float(cfg.total_value_default),
                        "status": "risk_blocked",
                        "reason": f"risk_hard_limits:{risk_hard_limits.get('status')}",
                    }
                    gov_exec_diag = {"status": "skipped", "reason": "risk_hard_limits_blocked"}
                else:
                    gov_orders, gov_exec_diag = _build_executable_orders_from_signals(
                        as_of_date=str(as_of_date),
                        cfg=gov_cfg,
                        portfolio=portfolio,
                        shares_by_symbol=dict(shares_by_symbol),
                        signals=dict(gov_signals or {}),
                        risk_hard_limits=risk_hard_limits,
                        enable_rebalance=(tr_type is None),
                    )
                    if not gov_orders:
                        gov_plan = {
                            "orders": [],
                            "total_value": float(cfg.total_value_default),
                            "status": "no_signals",
                            "reason": "no_executable_orders (tp_v2_team_pipeline:governed)",
                        }
                    else:
                        gov_plan = {
                            "orders": list(gov_orders),
                            "total_value": float(sum(float(o.get("value") or 0.0) for o in gov_orders)),
                            "status": "success",
                            "source": "signal_converter",
                        }

            gov_signals_list = [{"symbol": sym, **(sig or {})} for sym, sig in (gov_signals or {}).items()]
            gov_plan_diagnostics: dict[str, Any] = dict(plan_diagnostics or {})
            try:
                gov_plan_diagnostics["executable_orders"] = dict(gov_exec_diag or {})
                gov_plan_diagnostics["governed"] = True
            except Exception:
                pass

            governed_full_plan = {
                "plan_metadata": {
                    "as_of_date": str(as_of_date),
                    "trader_type": str(tr_type) if tr_type else "default",
                    "generator_id": "zservices.trading.trading_plan_generation_service:tp_v2_team_pipeline:tp_v1_governed",
                    "governed": True,
                    "cost_model": _build_cost_model_snapshot(gov_cfg),
                },
                "trading_plan": gov_plan,
                "signals": gov_signals_list,
                "trader_evidence": _build_trader_evidence_snapshot(
                    as_of_date=str(as_of_date),
                    trader_type=str(tr_type) if tr_type else "default",
                    plan_inputs=plan_inputs if isinstance(plan_inputs, dict) else None,
                    diagnostics=gov_plan_diagnostics if isinstance(gov_plan_diagnostics, dict) else None,
                    signals_list=list(gov_signals_list),
                    trading_plan=gov_plan if isinstance(gov_plan, dict) else None,
                    governance=governance if isinstance(governance, dict) else None,
                ),
                "trade_gate": _build_trade_gate_fact(
                    as_of_date=str(as_of_date),
                    trader_type=str(tr_type) if tr_type else "default",
                    selected_symbols=list((gov_signals or {}).keys()),
                    signals_summary=_build_signals_summary(gov_signals),
                    plan_summary=_build_plan_summary(gov_plan),
                ),
                "diagnostics": gov_plan_diagnostics,
                "governance": governance,
                "plan_inputs": plan_inputs,
            }
            governed_full_plan = _to_jsonable(governed_full_plan)
            _attach_contract_validation(governed_full_plan)
            with open(governed_path, "w", encoding="utf-8") as f:
                json.dump(governed_full_plan, f, ensure_ascii=False, indent=2)

        if bool(prefer_governed_output) and governed_full_plan is not None:
            # Preserve baseline as evidence artifact, but make canonical output governed.
            with open(baseline_backup_path, "w", encoding="utf-8") as f:
                json.dump(full_plan, f, ensure_ascii=False, indent=2)
            with open(canonical_path, "w", encoding="utf-8") as f:
                json.dump(governed_full_plan, f, ensure_ascii=False, indent=2)
        else:
            with open(canonical_path, "w", encoding="utf-8") as f:
                json.dump(full_plan, f, ensure_ascii=False, indent=2)

class TeamDecisionCoordinator:
    """Team decision coordinator (canonical, Phase B/B3).

    Notes:
    - Primary path (B3-2): derive per-trader signals from local OHLCV, then fuse with evidence-driven weights.
    - Fail-fast: if local market data is missing and no trader signals can be derived,
      return `no_trader_signals` (do not synthesize tradable-looking signals from scores).
    - It MUST NOT read any remote data sources and must remain deterministic for replay/verification.
    """

    def __init__(self, *, cfg: TradingPlanGenerationConfig) -> None:
        self._cfg = cfg

    def build_team_signals(
        self,
        snapshot: dict[str, Any],
        *,
        as_of_date: str,
        market_env_trader_suggestions: dict[str, Any] | None = None,
    ) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
        return _build_team_signals_from_trader_models(
            snapshot,
            as_of_date=str(as_of_date),
            cfg=self._cfg,
            market_env_trader_suggestions=market_env_trader_suggestions,
        )


__all__ = [
    "TradingPlanGenerationConfig",
    "generate_trading_plan_for_date",
    "generate_autogen_preview_plans_for_date",
]
