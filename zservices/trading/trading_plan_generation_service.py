"""
文件路径：zservices/trading/trading_plan_generation_service.py
文件名：trading_plan_generation_service.py
主要功能/职责：提供“交易计划生成”的稳定 canonical 入口（供 TRADER_PLAN_EXPORT 任务使用）。
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from enum import Enum
from typing import Any


@dataclass(frozen=True)
class TradingPlanGenerationConfig:
    """交易计划生成配置（最小稳定口径）。"""

    total_value_default: float = 100000.0
    max_position_size: float = 0.1
    target_gross_exposure: float = 1.0
    # Phase B: CandidatePool != orders. Keep per-trader orders bounded/executable.
    max_orders_per_trader: int = 3


def _ensure_dir(path: str) -> None:
    os.makedirs(path, exist_ok=True)


def _plan_path_for(output_dir: str, trader_type: str | None) -> str:
    name = f"trading_plan_{trader_type}.json" if trader_type else "trading_plan_default.json"
    return os.path.join(output_dir, name)


def _baseline_plan_path_for(output_dir: str, trader_type: str | None) -> str:
    label = trader_type if trader_type else "default"
    return os.path.join(output_dir, f"trading_plan_baseline_{label}.json")


def _governed_plan_path_for(output_dir: str, trader_type: str | None) -> str:
    label = trader_type if trader_type else "default"
    return os.path.join(output_dir, f"trading_plan_governed_{label}.json")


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
        # Fallback: equal weight deterministic baseline
        base = target / float(max(1, len(symbols)))
        per_symbol = min(max_pos, base)
        return {
            sym: {
                "target_position": float(per_symbol),
                "signal_strength": 1.0,
                "confidence": 0.5,
            }
            for sym in symbols
        }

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


def _build_team_signals_from_stock_selection_snapshot(
    snapshot: dict[str, Any],
    *,
    cfg: TradingPlanGenerationConfig,
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    """Phase B1 deterministic baseline: derive a fused team signal set from a stock_selection snapshot."""
    by_trader = snapshot.get("stock_selection_by_trader") or {}
    if not isinstance(by_trader, dict) or not by_trader:
        return {}, {"reason": "missing_stock_selection_by_trader"}

    per_trader_top: dict[str, list[str]] = {}
    per_trader_scores: dict[str, dict[str, float]] = {}

    for tr in sorted(str(k) for k in by_trader.keys()):
        symbols = _extract_candidate_symbols_from_stock_selection_snapshot(
            snapshot,
            trader_type=tr,
        )
        scores = _extract_scores_from_stock_selection_snapshot(snapshot, trader_type=tr)
        top = _rank_and_cap_symbols_for_orders(
            symbols,
            scores,
            max_orders=int(cfg.max_orders_per_trader),
        )
        if top:
            per_trader_top[tr] = list(top)
            per_trader_scores[tr] = dict(scores)

    if not per_trader_top:
        return {}, {"reason": "no_trader_candidates"}

    contribs: dict[str, list[tuple[str, float]]] = {}
    for tr, syms in per_trader_top.items():
        sc_map = per_trader_scores.get(tr) or {}
        for sym in syms:
            try:
                sc = float(sc_map.get(sym, 0.0) or 0.0)
            except Exception:
                sc = 0.0
            contribs.setdefault(sym, []).append((tr, sc))

    ranked: list[tuple[str, float, int, float]] = []
    for sym, items in contribs.items():
        if not items:
            continue
        vals = [float(s) for _, s in items]
        max_score = max(vals) if vals else 0.0
        sum_score = float(sum(vals)) if vals else 0.0
        ranked.append((sym, float(max_score), int(len(items)), float(sum_score)))

    ranked.sort(key=lambda x: (x[1], x[2], x[3]), reverse=True)
    cap = int(max(0, cfg.max_orders_per_trader))
    chosen = [sym for sym, _mx, _cnt, _sum in ranked[:cap] if sym]
    if not chosen:
        return {}, {"reason": "no_team_candidates_after_ranking"}

    max_pos = float(cfg.max_position_size)
    target = float(cfg.target_gross_exposure)
    weights: list[float] = []
    for sym in chosen:
        items = contribs.get(sym) or []
        ss = 0.0
        for _tr, sc in items:
            try:
                ss += max(0.0, float(sc))
            except Exception:
                continue
        weights.append(float(ss))

    total_w = float(sum(weights))
    if total_w <= 0.0:
        total_w = float(len(chosen))
        weights = [1.0] * len(chosen)

    signals: dict[str, dict[str, Any]] = {}
    for sym, w in zip(chosen, weights, strict=False):
        weight = float(w) / total_w if total_w > 0 else 0.0
        pos = min(max_pos, target * weight)
        items = contribs.get(sym) or []
        src = [t for t, _ in items]
        score_by_trader = {t: float(sc) for t, sc in items}
        signals[sym] = {
            "target_position": float(max(0.0, pos)),
            "signal_strength": float(weight),
            "confidence": float(min(1.0, max(0.0, weight))),
            "source_traders": src,
            "team_score": float(max([float(sc) for _t, sc in items]) if items else 0.0),
            "score_by_trader": score_by_trader,
            "rank_reason": "rank_by(max_score,consensus,sum_score)",
        }

    diagnostics = {
        "per_trader_top": per_trader_top,
        "ranked": [
            {
                "symbol": sym,
                "max_score": mx,
                "consensus_count": cnt,
                "sum_score": sm,
            }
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

    if trader_type == "default":
        # Merge scores across traders by taking the max score per symbol.
        merged: dict[str, float] = {}
        for payload in by_trader.values():
            if not isinstance(payload, dict):
                continue
            syms = payload.get("selected_symbols") or []
            scores = payload.get("scores") or []
            if not isinstance(syms, list) or not isinstance(scores, list):
                continue
            for sym, score in zip(syms, scores, strict=False):
                try:
                    s = str(sym)
                    if not s:
                        continue
                    sc = float(score)
                except Exception:
                    continue
                prev = merged.get(s)
                merged[s] = sc if prev is None else max(prev, sc)
        return merged

    payload = by_trader.get(trader_type) or {}
    if not isinstance(payload, dict):
        return {}

    syms = payload.get("selected_symbols") or []
    scores = payload.get("scores") or []
    if not isinstance(syms, list) or not isinstance(scores, list):
        return {}

    out: dict[str, float] = {}
    for sym, score in zip(syms, scores, strict=False):
        try:
            s = str(sym)
            if not s:
                continue
            out[s] = float(score)
        except Exception:
            continue
    return out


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
      - trading_plan: Planner 输出，至少包含 {orders, total_value, status}
    """
    if not as_of_date:
        raise ValueError("as_of_date is required")
    if not output_dir:
        raise ValueError("output_dir is required")

    _ensure_dir(output_dir)
    cfg = config or TradingPlanGenerationConfig()

    # account_config 暂作为占位输入：当前阶段以可验证闭环为主，避免引入不确定依赖。
    _ = account_config

    # 生成计划的对象集合：若提供 trader_types，则逐一输出；否则输出 default。
    targets: list[str | None] = trader_types if trader_types else [None]

    for tr_type in targets:
        symbols_for_orders: list[str] = []
        scores_by_symbol: dict[str, float] = {}
        team_signals: dict[str, dict[str, Any]] = {}
        team_diagnostics: dict[str, Any] | None = None
        governance: dict[str, Any] | None = None
        if plan_inputs:
            payload = plan_inputs.get(tr_type or "default") or {}
            if isinstance(payload, dict):
                if tr_type is None:
                    snapshot_path = _extract_stock_selection_snapshot_path(payload)
                    snapshot = _try_load_json(snapshot_path)
                    if snapshot is not None:
                        team_signals, team_diagnostics = (
                            _build_team_signals_from_stock_selection_snapshot(
                                snapshot,
                                cfg=cfg,
                            )
                        )
                    else:
                        team_signals = {}
                        team_diagnostics = {"reason": "missing_stock_selection_snapshot"}
                else:
                    symbols_for_orders, scores_by_symbol = _resolve_candidate_pool_for_trader(
                        payload,
                        trader_type=str(tr_type),
                    )
            gov = payload.get("governance")
            if isinstance(gov, dict) and gov:
                governance = dict(gov)

        portfolio = {
            "cash": float(cfg.total_value_default),
            "total_value": float(cfg.total_value_default),
            "positions": {},
        }

        from strategies.planner import Planner
        from strategies.risk.risk_manager import RiskManager

        # Phase B: CandidatePool is NOT an order list.
        # - Per-trader plan: bounded and derived from that trader's scores.
        # - Default plan: fused team plan (Phase B1 deterministic baseline).
        if tr_type is None:
            signals = dict(team_signals or {})
            if not signals:
                trading_plan = {
                    "orders": [],
                    "total_value": float(cfg.total_value_default),
                    "status": "no_signals",
                    "reason": "no_team_signals (tp_v2_team_pipeline)",
                }
            else:
                planner = Planner(
                    risk_manager=RiskManager(),
                    position_sizer=None,
                    max_order_size=float(cfg.max_position_size),
                    enable_position_optimization=False,
                )
                trading_plan = planner.generate_plan(signals, portfolio)
        else:
            symbols_for_orders = _rank_and_cap_symbols_for_orders(
                symbols_for_orders,
                scores_by_symbol,
                max_orders=int(cfg.max_orders_per_trader),
            )
            if not symbols_for_orders:
                signals = {}
                trading_plan = {
                    "orders": [],
                    "total_value": float(cfg.total_value_default),
                    "status": "no_signals",
                    "reason": "no_candidates (tp_v2_team_pipeline)",
                }
            else:
                planner = Planner(
                    risk_manager=RiskManager(),
                    position_sizer=None,
                    max_order_size=float(cfg.max_position_size),
                    enable_position_optimization=False,
                )
                signals = _build_signals_from_candidates(
                    symbols_for_orders=symbols_for_orders,
                    scores_by_symbol=scores_by_symbol,
                    cfg=cfg,
                )
                trading_plan = planner.generate_plan(signals, portfolio)

        signals_list = [{"symbol": sym, **(sig or {})} for sym, sig in (signals or {}).items()]

        full_plan = {
            "plan_metadata": {
                "as_of_date": str(as_of_date),
                "trader_type": str(tr_type) if tr_type else "default",
                "generator_id": "zservices.trading.trading_plan_generation_service:tp_v2_team_pipeline",
            },
            "trading_plan": trading_plan,
            # Evidence: persist replayable signals used to generate orders (does not change execution).
            "signals": signals_list,
            "diagnostics": team_diagnostics,
            "plan_inputs": plan_inputs,
        }
        full_plan = _to_jsonable(full_plan)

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

        if prefer_governed_output and should_govern:
            # Preserve baseline as evidence artifact, but make canonical output governed.
            with open(baseline_backup_path, "w", encoding="utf-8") as f:
                json.dump(full_plan, f, ensure_ascii=False, indent=2)

            gov_cfg = TradingPlanGenerationConfig(
                total_value_default=float(cfg.total_value_default),
                max_position_size=float(cfg.max_position_size) * float(cap),
                target_gross_exposure=float(cfg.target_gross_exposure) * float(cap),
            )
            gov_planner = Planner(
                risk_manager=RiskManager(),
                position_sizer=None,
                max_order_size=float(gov_cfg.max_position_size),
                enable_position_optimization=False,
            )
            if tr_type is None:
                gov_signals: dict[str, dict[str, Any]] = {}
                for sym, sig in (signals or {}).items():
                    try:
                        tp = float((sig or {}).get("target_position") or 0.0)
                    except Exception:
                        tp = 0.0
                    tp2 = float(tp) * float(cap)
                    tp2 = min(float(gov_cfg.max_position_size), max(0.0, tp2))
                    if tp2 <= 0.0:
                        continue
                    merged = dict(sig or {})
                    merged["target_position"] = float(tp2)
                    gov_signals[str(sym)] = merged
            else:
                gov_signals = _build_signals_from_candidates(
                    symbols_for_orders=symbols_for_orders,
                    scores_by_symbol=scores_by_symbol,
                    cfg=gov_cfg,
                )

            if not gov_signals:
                gov_plan = {
                    "orders": [],
                    "total_value": float(cfg.total_value_default),
                    "status": "no_signals",
                    "reason": "no_governed_signals (tp_v2_team_pipeline)",
                }
            else:
                gov_plan = gov_planner.generate_plan(gov_signals, portfolio)
            gov_signals_list = [
                {"symbol": sym, **(sig or {})} for sym, sig in (gov_signals or {}).items()
            ]
            governed_full_plan = {
                "plan_metadata": {
                    "as_of_date": str(as_of_date),
                    "trader_type": str(tr_type) if tr_type else "default",
                    "generator_id": "zservices.trading.trading_plan_generation_service:tp_v2_team_pipeline:tp_v1_governed",
                    "governed": True,
                },
                "trading_plan": gov_plan,
                "signals": gov_signals_list,
                "governance": governance,
                "plan_inputs": plan_inputs,
            }
            governed_full_plan = _to_jsonable(governed_full_plan)
            with open(canonical_path, "w", encoding="utf-8") as f:
                json.dump(governed_full_plan, f, ensure_ascii=False, indent=2)
            # Keep a parallel governed artifact for audit/inspection (backward compatible with stage3 tooling).
            with open(governed_path, "w", encoding="utf-8") as f:
                json.dump(governed_full_plan, f, ensure_ascii=False, indent=2)
        else:
            # Baseline canonical output (default behavior).
            with open(canonical_path, "w", encoding="utf-8") as f:
                json.dump(full_plan, f, ensure_ascii=False, indent=2)

            # governed artifacts (stage3): optional extra plan output, not consumed by default
            if should_govern:
                gov_cfg = TradingPlanGenerationConfig(
                    total_value_default=float(cfg.total_value_default),
                    max_position_size=float(cfg.max_position_size) * float(cap),
                    target_gross_exposure=float(cfg.target_gross_exposure) * float(cap),
                )
                gov_planner = Planner(
                    risk_manager=RiskManager(),
                    position_sizer=None,
                    max_order_size=float(gov_cfg.max_position_size),
                    enable_position_optimization=False,
                )
                if tr_type is None:
                    gov_signals = {}
                    for sym, sig in (signals or {}).items():
                        try:
                            tp = float((sig or {}).get("target_position") or 0.0)
                        except Exception:
                            tp = 0.0
                        tp2 = float(tp) * float(cap)
                        tp2 = min(float(gov_cfg.max_position_size), max(0.0, tp2))
                        if tp2 <= 0.0:
                            continue
                        merged = dict(sig or {})
                        merged["target_position"] = float(tp2)
                        gov_signals[str(sym)] = merged
                else:
                    gov_signals = _build_signals_from_candidates(
                        symbols_for_orders=symbols_for_orders,
                        scores_by_symbol=scores_by_symbol,
                        cfg=gov_cfg,
                    )

                if not gov_signals:
                    gov_plan = {
                        "orders": [],
                        "total_value": float(cfg.total_value_default),
                        "status": "no_signals",
                        "reason": "no_governed_signals (tp_v2_team_pipeline)",
                    }
                else:
                    gov_plan = gov_planner.generate_plan(gov_signals, portfolio)
                gov_signals_list = [
                    {"symbol": sym, **(sig or {})} for sym, sig in (gov_signals or {}).items()
                ]
                governed_full_plan = {
                    "plan_metadata": {
                        "as_of_date": str(as_of_date),
                        "trader_type": str(tr_type) if tr_type else "default",
                        "generator_id": "zservices.trading.trading_plan_generation_service:tp_v2_team_pipeline:tp_v1_governed",
                        "governed": True,
                    },
                    "trading_plan": gov_plan,
                    "signals": gov_signals_list,
                    "governance": governance,
                    "plan_inputs": plan_inputs,
                }
                governed_full_plan = _to_jsonable(governed_full_plan)
                with open(governed_path, "w", encoding="utf-8") as f:
                    json.dump(governed_full_plan, f, ensure_ascii=False, indent=2)


__all__ = [
    "TradingPlanGenerationConfig",
    "generate_trading_plan_for_date",
]
