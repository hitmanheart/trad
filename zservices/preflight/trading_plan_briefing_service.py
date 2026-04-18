"""
文件路径：zservices/preflight/trading_plan_briefing_service.py
文件名：trading_plan_briefing_service.py
文件职责：
- 只读复用正式计划、选股快照、市场环境与相似环境产物，生成每日结构化简报；
- 输出 `runtime_data/trading_plan_brief_last.json`（+ history），供人和 AI 快速看“明天主打什么、看哪几只票、风险边界是什么”。
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from zservices.preflight.review_case_pack_service import (
    resolve_cognitive_evidence_mode,
    resolve_cognitive_issue_contract,
)


SCHEMA_VERSION = "trading_plan_brief_v1"


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _default_output_root() -> Path:
    if os.environ.get("PYTEST_CURRENT_TEST"):
        return Path("runtime_data") / "test"
    return Path("runtime_data")


def _safe_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _try_read_json(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        obj = json.loads(path.read_text(encoding="utf-8"))
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def _load_runtime_artifact_snapshot(
    *,
    relative_last_path: Path,
    history_dir_name: str,
    as_of_date: str | None,
    preferred_root: Path,
) -> tuple[dict[str, Any] | None, str | None]:
    candidate_roots = [preferred_root]
    runtime_root = Path("runtime_data")
    if runtime_root not in candidate_roots:
        candidate_roots.append(runtime_root)

    if as_of_date:
        for root in candidate_roots:
            hist_dir = root / history_dir_name
            history_files = sorted(hist_dir.glob(f"{str(as_of_date)}__*.json")) if hist_dir.exists() else []
            if history_files:
                chosen = history_files[-1]
                payload = _try_read_json(chosen)
                if isinstance(payload, dict):
                    return payload, chosen.as_posix()

    for root in candidate_roots:
        path = root / relative_last_path
        payload = _try_read_json(path)
        if isinstance(payload, dict):
            return payload, path.as_posix()
    return None, None


def _try_read_runtime_json(*, relative_path: Path, preferred_root: Path) -> dict[str, Any] | None:
    candidates = [preferred_root / relative_path]
    runtime_root = Path("runtime_data")
    fallback = runtime_root / relative_path
    if fallback not in candidates:
        candidates.append(fallback)
    for path in candidates:
        payload = _try_read_json(path)
        if isinstance(payload, dict):
            return payload
    return None


def _resolve_as_of_date(plan_root: Path, as_of_date: str | None) -> str:
    if as_of_date:
        return str(as_of_date)
    candidates = sorted([p.name for p in plan_root.iterdir() if p.is_dir()]) if plan_root.exists() else []
    if not candidates:
        raise FileNotFoundError(f"trader_plan_root_empty:{plan_root}")
    return str(candidates[-1])


def _plan_path(plan_root: Path, as_of_date: str, *, governed: bool = False) -> Path:
    name = "trading_plan_governed_default.json" if governed else "trading_plan_default.json"
    return plan_root / str(as_of_date) / name


def _load_selection_snapshot(as_of_date: str) -> dict[str, Any] | None:
    return _try_read_json(Path("runtime_data") / "stock_selection_history" / f"{as_of_date}_stock_selection_by_trader.json")


def _build_orders_summary(orders: list[dict[str, Any]], trading_plan: dict[str, Any]) -> dict[str, Any]:
    symbols: list[str] = []
    for order in orders:
        if not isinstance(order, dict):
            continue
        for key in ("symbol", "ts_code", "stock_code"):
            val = order.get(key)
            if isinstance(val, str) and val:
                symbols.append(val)
                break
    return {
        "status": str(trading_plan.get("status") or ""),
        "reason": str(trading_plan.get("reason") or ""),
        "order_count": int(len(orders)),
        "total_value": float(trading_plan.get("total_value") or 0.0),
        "symbols_preview": symbols[:5],
    }


def _build_team_weights(plan_payload: dict[str, Any]) -> dict[str, Any]:
    diagnostics = plan_payload.get("diagnostics") if isinstance(plan_payload.get("diagnostics"), dict) else {}
    seat_budget = diagnostics.get("team_seat_budget") if isinstance(diagnostics.get("team_seat_budget"), dict) else {}
    seats = seat_budget.get("seats") if isinstance(seat_budget.get("seats"), dict) else {}
    market_suggestion = diagnostics.get("market_env_trader_suggestion") if isinstance(diagnostics.get("market_env_trader_suggestion"), dict) else {}
    suggestions = market_suggestion.get("suggestions") if isinstance(market_suggestion.get("suggestions"), dict) else {}
    team_gate = diagnostics.get("team_gate") if isinstance(diagnostics.get("team_gate"), dict) else {}
    market_env_bias = team_gate.get("market_env_bias") if isinstance(team_gate.get("market_env_bias"), dict) else {}
    weights_by_trader = team_gate.get("weights_by_trader") if isinstance(team_gate.get("weights_by_trader"), dict) else {}
    out: dict[str, Any] = {}
    for trader, seat in seats.items():
        seat_dict = seat if isinstance(seat, dict) else {}
        sug = suggestions.get(trader) if isinstance(suggestions.get(trader), dict) else {}
        out[str(trader)] = {
            "nav_target_ratio": float(seat_dict.get("nav_target_ratio") or 0.0),
            "max_gross_exposure": float(seat_dict.get("max_gross_exposure") or 0.0),
            "max_new_risk_this_cycle": float(seat_dict.get("max_new_risk_this_cycle") or 0.0),
            "market_env_suggestion": sug,
            "weight_source_summary": {
                "facts_only": bool(team_gate.get("facts_only", True)),
                "scope": str(team_gate.get("scope") or "default_team_only"),
                "weights_source_mode": str(team_gate.get("weights_source_mode") or ""),
                "team_gate_weight": weights_by_trader.get(trader),
                "market_env_bias_mode": str(market_env_bias.get("mode") or ""),
                "market_env_bias_status": str(market_env_bias.get("status") or ""),
                "market_env_bias_reason": str(market_env_bias.get("reason") or ""),
            },
        }
    return out


def _order_target_by_symbol(orders: list[dict[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for order in orders:
        if not isinstance(order, dict):
            continue
        symbol = None
        for key in ("symbol", "ts_code", "stock_code"):
            if isinstance(order.get(key), str) and order.get(key):
                symbol = str(order.get(key))
                break
        if not symbol:
            continue
        target = None
        for key in ("target_position", "target_ratio", "target_weight"):
            if order.get(key) is not None:
                target = order.get(key)
                break
        out[symbol] = {
            "target_position": target,
        }
    return out


def _build_top_picks(*, selection_snapshot: dict[str, Any] | None, orders: list[dict[str, Any]], top_n: int) -> list[dict[str, Any]]:
    if not isinstance(selection_snapshot, dict):
        return []
    root = selection_snapshot.get("stock_selection_by_trader") if isinstance(selection_snapshot.get("stock_selection_by_trader"), dict) else {}
    aggregated: dict[str, dict[str, Any]] = {}
    order_targets = _order_target_by_symbol(orders)
    for trader, info in root.items():
        if not isinstance(info, dict):
            continue
        symbols = info.get("selected_symbols") if isinstance(info.get("selected_symbols"), list) else []
        selection_count = max(1, int(len(symbols)))
        for idx, symbol in enumerate(symbols[: max(top_n * 3, 10)]):
            if not isinstance(symbol, str) or not symbol:
                continue
            rank_score = float((selection_count - idx) / selection_count)
            item = aggregated.setdefault(
                symbol,
                {
                    "symbol": symbol,
                    "source_traders": [],
                    "team_score": 0.0,
                    "signal_strength": 0.0,
                    "target_position": None,
                    "trader_intended_target_position": None,
                    "training_evidence_ready": None,
                },
            )
            item["source_traders"].append(str(trader))
            item["team_score"] = float(item["team_score"]) + rank_score
            item["signal_strength"] = max(float(item["signal_strength"]), rank_score)
            target_info = order_targets.get(symbol) if isinstance(order_targets.get(symbol), dict) else {}
            if item.get("target_position") is None and target_info.get("target_position") is not None:
                item["target_position"] = target_info.get("target_position")
                item["trader_intended_target_position"] = target_info.get("target_position")
    ranked = sorted(
        aggregated.values(),
        key=lambda item: (-float(item.get("team_score") or 0.0), str(item.get("symbol") or "")),
    )
    return ranked[: max(1, int(top_n))]


def _build_active_experience_warnings(review_memory: dict[str, Any] | None) -> list[dict[str, Any]]:
    if not isinstance(review_memory, dict):
        return []
    rows = review_memory.get("active_experience_warnings")
    if not isinstance(rows, list):
        return []
    out: list[dict[str, Any]] = []
    for row in rows[:3]:
        if not isinstance(row, dict):
            continue
        contract = resolve_cognitive_issue_contract(str(row.get("code") or ""))
        source_lanes = row.get("source_lanes") if isinstance(row.get("source_lanes"), list) else []
        dominant_source_lane = str(row.get("source_lane") or "")
        item = dict(row)
        item["responsibility_layer"] = str(
            row.get("responsibility_layer")
            or contract.get("responsibility_layer")
            or "cognitive_review"
        )
        item["owner_module"] = str(
            row.get("owner_module")
            or contract.get("owner_module")
            or "zservices/preflight/review_case_pack_service.py"
        )
        item["evidence_mode"] = str(
            row.get("evidence_mode")
            or resolve_cognitive_evidence_mode(
                source_lanes=source_lanes,
                dominant_source_lane=dominant_source_lane,
            )
        )
        out.append(item)
    return out


def _build_position_sizing_posterior_brief(posterior: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(posterior, dict):
        return {"status": "missing"}
    diagnostics = posterior.get("diagnostics") if isinstance(posterior.get("diagnostics"), dict) else {}
    governed = posterior.get("governed") if isinstance(posterior.get("governed"), dict) else {}
    trader_credibility = (
        governed.get("trader_credibility_summary")
        if isinstance(governed.get("trader_credibility_summary"), dict)
        else {}
    )
    regime_credibility = (
        governed.get("regime_conditional_credibility")
        if isinstance(governed.get("regime_conditional_credibility"), dict)
        else {}
    )
    rebalance_thresholds = (
        governed.get("rebalance_evidence_thresholds")
        if isinstance(governed.get("rebalance_evidence_thresholds"), dict)
        else {}
    )
    return {
        "status": str(diagnostics.get("status") or ""),
        "reason": str(diagnostics.get("reason") or ""),
        "window_end_latest": str(governed.get("window_end_latest") or ""),
        "ready_for_governed_enforce": bool(diagnostics.get("ready_for_governed_enforce")),
        "trader_credibility_summary": trader_credibility,
        "regime_conditional_credibility": {
            "status": str(regime_credibility.get("status") or ""),
            "regime_count": len(regime_credibility.get("by_regime") or {})
            if isinstance(regime_credibility.get("by_regime"), dict)
            else 0,
            "policy": str(regime_credibility.get("policy") or ""),
        },
        "rebalance_evidence_thresholds": {
            "status": str(rebalance_thresholds.get("status") or ""),
            "threshold_source": str(rebalance_thresholds.get("threshold_source") or ""),
            "policy": str(rebalance_thresholds.get("policy") or ""),
        },
    }


def generate_trading_plan_briefing_report(
    *,
    as_of_date: str | None = None,
    write: bool = False,
    top_n: int = 3,
    plan_root: str | Path = Path("reports") / "trader_plans",
    output_root: str | Path | None = None,
) -> dict[str, Any]:
    plan_root = Path(plan_root)
    out_root = Path(output_root) if output_root is not None else _default_output_root()
    out_last = out_root / "trading_plan_brief_last.json"
    out_hist_dir = out_root / "trading_plan_brief_history"

    resolved_as_of = _resolve_as_of_date(plan_root=plan_root, as_of_date=as_of_date)
    default_plan_path = _plan_path(plan_root, resolved_as_of, governed=False)
    governed_plan_path = _plan_path(plan_root, resolved_as_of, governed=True)
    default_plan = _try_read_json(default_plan_path)
    if not isinstance(default_plan, dict):
        raise FileNotFoundError(f"trading_plan_default_missing:{default_plan_path}")
    governed_plan = _try_read_json(governed_plan_path)

    trading_plan = default_plan.get("trading_plan") if isinstance(default_plan.get("trading_plan"), dict) else {}
    diagnostics = default_plan.get("diagnostics") if isinstance(default_plan.get("diagnostics"), dict) else {}
    orders = trading_plan.get("orders") if isinstance(trading_plan.get("orders"), list) else []
    selection_snapshot = _load_selection_snapshot(resolved_as_of)
    regime_hint, regime_hint_path = _load_runtime_artifact_snapshot(
        relative_last_path=Path("market_env_regime_similarity_last.json"),
        history_dir_name="market_env_regime_similarity_history",
        as_of_date=resolved_as_of,
        preferred_root=out_root,
    )
    review_memory, review_memory_path = _load_runtime_artifact_snapshot(
        relative_last_path=Path("review") / "review_memory_last.json",
        history_dir_name=str(Path("review") / "review_memory_history"),
        as_of_date=resolved_as_of,
        preferred_root=out_root,
    )
    posterior_evidence, posterior_evidence_path = _load_runtime_artifact_snapshot(
        relative_last_path=Path("position_sizing_posterior_last.json"),
        history_dir_name="position_sizing_posterior_history",
        as_of_date=resolved_as_of,
        preferred_root=out_root,
    )

    out = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _utc_now_iso(),
        "status": "ok",
        "as_of_date": resolved_as_of,
        "input_sources": {
            "trading_plan_default": default_plan_path.as_posix(),
            "trading_plan_governed_default": governed_plan_path.as_posix() if governed_plan_path.exists() else None,
            "stock_selection_by_trader": (
                (Path("runtime_data") / "stock_selection_history" / f"{resolved_as_of}_stock_selection_by_trader.json").as_posix()
                if selection_snapshot is not None
                else None
            ),
            "market_env_regime_similarity": (
                str(regime_hint_path or "")
                if regime_hint is not None
                else None
            ),
            "review_memory_last": (
                str(review_memory_path or "")
                if review_memory is not None
                else None
            ),
            "position_sizing_posterior": (
                str(posterior_evidence_path or "")
                if posterior_evidence is not None
                else None
            ),
        },
        "market_env": diagnostics.get("market_env") if isinstance(diagnostics.get("market_env"), dict) else {"status": "missing"},
        "team_weights": _build_team_weights(default_plan),
        "top_picks": _build_top_picks(selection_snapshot=selection_snapshot, orders=orders, top_n=top_n),
        "orders_summary": _build_orders_summary(orders=orders, trading_plan=trading_plan),
        "governance_applied": {
            "status": "present" if isinstance(governed_plan, dict) else "missing",
            "reason": "governed_default_available" if isinstance(governed_plan, dict) else "governed_default_missing",
            "trade_gate": default_plan.get("trade_gate") if isinstance(default_plan.get("trade_gate"), dict) else {},
        },
        "regime_similarity_hint": (
            {
                "status": str(regime_hint.get("status") or ""),
                "as_of_date": str(regime_hint.get("as_of_date") or ""),
                "top_similar_days": list(regime_hint.get("similar_days") or [])[:3],
            }
            if isinstance(regime_hint, dict)
            else {"status": "missing"}
        ),
        "active_experience_warnings": _build_active_experience_warnings(review_memory),
        "posterior_evidence": _build_position_sizing_posterior_brief(posterior_evidence),
        "risk_boundary": {
            "trade_gate": diagnostics.get("trade_gate") if isinstance(diagnostics.get("trade_gate"), dict) else {},
            "executable_orders": diagnostics.get("executable_orders") if isinstance(diagnostics.get("executable_orders"), dict) else {},
            "team_account_exposure": diagnostics.get("team_account_exposure") if isinstance(diagnostics.get("team_account_exposure"), dict) else {},
        },
    }

    if write:
        _safe_write_json(out_last, out)
        stamp = datetime.now(tz=timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        _safe_write_json(out_hist_dir / f"{resolved_as_of}__{stamp}.json", out)
    return out


__all__ = ["generate_trading_plan_briefing_report"]
