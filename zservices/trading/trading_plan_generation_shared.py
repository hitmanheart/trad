"""
文件路径：zservices/trading/trading_plan_generation_shared.py
文件名：trading_plan_generation_shared.py
文件职责：承载 TradingPlan 生成主 facade 与实现子模块共享的低层纯 helper，避免子模块回头依赖主 facade。
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timedelta
from enum import Enum
from pathlib import Path
from typing import Any, Protocol

from config import unified_config_v2 as unified_config

# 正式入口兼容文件：当前主链仍维护写入，但不再当第三类业务计划解释。
FORMAL_DEFAULT_PLAN_FILE = "trading_plan_default.json"
FORMAL_GOVERNED_DEFAULT_PLAN_FILE = "trading_plan_governed_default.json"

# 当前正式语义：只保留 baseline -> final 两层。
FORMAL_FINAL_PLAN_FILE = "trading_plan_final.json"
FORMAL_BASELINE_PLAN_FILE = "trading_plan_baseline.json"
FORMAL_TEAM_PLAN_FILE = FORMAL_FINAL_PLAN_FILE
FORMAL_GOVERNED_FINAL_PLAN_FILE = "trading_plan_governed_final.json"
FORMAL_GOVERNED_TEAM_PLAN_FILE = FORMAL_GOVERNED_FINAL_PLAN_FILE


class _CostModelConfigLike(Protocol):
    commission: float | None
    slippage: float | None
    cost_model_id: str | None


def resolve_cost_model(cfg: _CostModelConfigLike) -> tuple[float, float, str]:
    """
    Resolve (commission, slippage) with SSOT fallback.

    SSOT: config.unified_config_v2.get_backtest_config().{commission, slippage}
    """
    commission_override = cfg.commission
    slippage_override = cfg.slippage
    if commission_override is not None and slippage_override is not None:
        return (
            float(commission_override),
            float(slippage_override),
            "explicit(trading_plan_generation_config)",
        )

    bt = unified_config.get_backtest_config()
    commission = (
        float(bt.commission)
        if commission_override is None
        else float(commission_override)
    )
    slippage = (
        float(bt.slippage)
        if slippage_override is None
        else float(slippage_override)
    )
    return commission, slippage, "ssot(config.backtest)"


def build_cost_model_snapshot(cfg: _CostModelConfigLike) -> dict[str, Any]:
    """Return a JSON-able snapshot for plan_metadata.cost_model."""
    commission, slippage, source = resolve_cost_model(cfg)
    return {
        "model_id": str(getattr(cfg, "cost_model_id", "") or "cn_a_stock_v0"),
        "commission": float(commission),
        "slippage": float(slippage),
        "transaction_cost_rate": float(commission) + float(slippage),
        "source": str(source),
    }


def ensure_dir(path: str) -> None:
    os.makedirs(path, exist_ok=True)


def date_minus_days(date_str: str, *, days: int) -> str:
    try:
        dt = datetime.strptime(str(date_str), "%Y-%m-%d")
        return (dt - timedelta(days=int(days))).strftime("%Y-%m-%d")
    except (TypeError, ValueError, OverflowError):
        return str(date_str)


def formal_team_plan_file_candidates(*, governed: bool = False, include_baseline: bool = False) -> list[str]:
    names = (
        [FORMAL_GOVERNED_DEFAULT_PLAN_FILE, FORMAL_GOVERNED_TEAM_PLAN_FILE]
        if governed
        else [FORMAL_DEFAULT_PLAN_FILE, FORMAL_TEAM_PLAN_FILE]
    )
    if include_baseline and not governed:
        names.append(FORMAL_BASELINE_PLAN_FILE)
    seen: set[str] = set()
    out: list[str] = []
    for name in names:
        if name and name not in seen:
            seen.add(name)
            out.append(name)
    return out


def formal_team_plan_path(path: str | Path, *, governed: bool = False) -> Path:
    root = Path(str(path))
    name = FORMAL_GOVERNED_DEFAULT_PLAN_FILE if governed else FORMAL_DEFAULT_PLAN_FILE
    return root / name


def resolve_existing_formal_team_plan_path(
    path: str | Path,
    *,
    governed: bool = False,
    include_baseline: bool = False,
) -> Path | None:
    root = Path(str(path))
    for name in formal_team_plan_file_candidates(governed=governed, include_baseline=include_baseline):
        candidate = root / name
        if candidate.exists():
            return candidate
    return None


def plan_path_for(output_dir: str, trader_type: str | None) -> str:
    name = f"trading_plan_{trader_type}.json" if trader_type else FORMAL_TEAM_PLAN_FILE
    return os.path.join(output_dir, name)


def governed_plan_path_for(output_dir: str, trader_type: str | None) -> str:
    if trader_type:
        return os.path.join(output_dir, f"trading_plan_governed_{trader_type}.json")
    return os.path.join(output_dir, FORMAL_GOVERNED_TEAM_PLAN_FILE)


def held_add_experiment_plan_path_for(output_dir: str, trader_type: str | None) -> str:
    """Trader held_add experiment artifact path: minimal compare plan (facts-only)."""
    label = trader_type if trader_type else "default"
    return os.path.join(output_dir, f"trading_plan_held_add_experiment_{label}.json")


def describe_workflow_plan_file(file_name: str) -> dict[str, Any]:
    name = Path(str(file_name or "")).name
    if name == FORMAL_FINAL_PLAN_FILE:
        return {
            "file_name": name,
            "role": "final",
            "sort_priority": 0,
            "display_label": f"{name}｜final｜当前正式计划",
            "compat_mode": "formal_current",
        }
    if name == FORMAL_BASELINE_PLAN_FILE:
        return {
            "file_name": name,
            "role": "baseline",
            "sort_priority": 1,
            "display_label": f"{name}｜baseline｜前夜基础计划",
            "compat_mode": "formal_baseline",
        }
    if name == FORMAL_DEFAULT_PLAN_FILE:
        return {
            "file_name": name,
            "role": "formal_default_entry",
            "sort_priority": 2,
            "display_label": f"{name}｜正式入口（default）｜当前采用结果入口",
            "compat_mode": "formal_entry_alias",
        }
    if name == FORMAL_GOVERNED_FINAL_PLAN_FILE:
        return {
            "file_name": name,
            "role": "governed_final_shadow",
            "sort_priority": 3,
            "display_label": f"{name}｜governed final｜只读对照",
            "compat_mode": "readonly_shadow",
        }
    if name == FORMAL_GOVERNED_DEFAULT_PLAN_FILE:
        return {
            "file_name": name,
            "role": "legacy_governed_default_shadow",
            "sort_priority": 4,
            "display_label": f"{name}｜历史 governed default（已退役兼容）",
            "compat_mode": "legacy_readonly_shadow",
        }
    if name.startswith("trading_plan_baseline_") and name.endswith(".json"):
        trader_label = name[len("trading_plan_baseline_") : -len(".json")]
        trader_suffix = trader_label if trader_label else "unknown"
        return {
            "file_name": name,
            "role": "legacy_baseline_backup",
            "sort_priority": 5,
            "display_label": f"{name}｜历史 legacy baseline（已退役兼容）｜{trader_suffix}",
            "compat_mode": "legacy_backup",
        }
    if name.startswith("trading_plan_") and name.endswith(".json"):
        trader_label = name[len("trading_plan_") : -len(".json")]
        trader_suffix = trader_label if trader_label else "unknown"
        return {
            "file_name": name,
            "role": "per_trader_plan",
            "sort_priority": 6,
            "display_label": f"{name}｜per-trader｜{trader_suffix}",
            "compat_mode": "formal_trader_detail",
        }
    return {
        "file_name": name,
        "role": "unknown",
        "sort_priority": 99,
        "display_label": name or "unknown",
        "compat_mode": "unknown",
    }


def try_read_json_dict(path: str | Path) -> dict[str, Any] | None:
    try:
        p = Path(str(path))
        if not p.exists():
            return None
        raw = p.read_text(encoding="utf-8").strip()
        if not raw:
            return None
        obj = json.loads(raw)
        return obj if isinstance(obj, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


def dedup_keep_order(symbols: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for s in symbols:
        ss = str(s)
        if ss and ss not in seen:
            seen.add(ss)
            out.append(ss)
    return out


def to_jsonable(obj: object) -> object:
    if obj is None or isinstance(obj, (str, int, float, bool)):
        return obj

    if isinstance(obj, Enum):
        return to_jsonable(obj.value)

    item = getattr(obj, "item", None)
    if callable(item):
        try:
                return to_jsonable(item())
        except (TypeError, ValueError, OverflowError, AttributeError):
            pass

    if isinstance(obj, dict):
        return {str(k): to_jsonable(v) for k, v in obj.items()}

    if isinstance(obj, (list, tuple, set)):
        return [to_jsonable(v) for v in obj]

    return str(obj)


def try_load_json(path: str) -> dict[str, Any] | None:
    try:
        if not path:
            return None
        if not os.path.exists(path):
            return None
        with open(path, encoding="utf-8") as f:
            obj = json.load(f)
        return obj if isinstance(obj, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


def build_signals_summary(signals: dict[str, dict[str, Any]] | None) -> dict[str, Any]:
    """Summarize signals for evidence/trade gate (facts-only)."""
    sigs = signals or {}
    count = 0
    gross = 0.0
    neg_count = 0
    max_pos = 0.0
    for _sym, sig in sigs.items():
        try:
            tp = float((sig or {}).get("target_position") or 0.0)
        except (TypeError, ValueError, OverflowError):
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


def build_plan_summary(plan: dict[str, Any] | None) -> dict[str, Any]:
    p = plan or {}
    orders = p.get("orders") or []
    try:
        order_count = int(len(orders)) if isinstance(orders, list) else 0
    except TypeError:
        order_count = 0
    status = str(p.get("status") or "")
    return {
        "status": status,
        "order_count": order_count,
    }


def extract_stock_selection_snapshot_path(payload: dict[str, Any]) -> str:
    candidate_pool = payload.get("candidate_pool") or {}
    if not isinstance(candidate_pool, dict):
        return ""
    sp = candidate_pool.get("stock_selection_snapshot_paths") or {}
    if not isinstance(sp, dict):
        return ""
    return str(sp.get("runtime_history") or sp.get("runtime_latest") or "")


def extract_excluded_symbols_from_plan_inputs_payload(payload: dict[str, Any]) -> set[str]:
    """Extract symbol exclusions from plan_inputs.candidate_pool (facts-only)."""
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


def attach_contract_validation(plan: dict[str, Any]) -> None:
    """Attach minimal contract validation issues into plan.diagnostics (facts-only)."""
    diag = plan.get("diagnostics")
    gov = plan.get("governance")
    diag_container = diag if isinstance(diag, dict) else None
    gov_container = gov if isinstance(gov, dict) else None
    containers: list[dict[str, Any]] = [
        c for c in [diag_container, gov_container] if isinstance(c, dict)
    ]

    try:
        from zservices.trading.contracts import TradingPlanArtifact
    except (ImportError, ModuleNotFoundError, RuntimeError, TypeError, ValueError, AttributeError) as exc:
        payload = {"ok": False, "issues": [f"contract_import_error:{exc}"]}
        for c in containers:
            c["contract_validation"] = payload
        return

    try:
        issues = TradingPlanArtifact.from_dict(plan).validate_minimal()
    except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as exc:
        issues = [f"contract_validation_error:{exc}"]

    payload = {"ok": not issues, "issues": list(issues)}
    for c in containers:
        c["contract_validation"] = payload


def attach_snapshot_universe_exclusions_to_plan_diagnostics(
    *,
    plan_diagnostics: dict[str, Any],
    snapshot_universe_exclusions: dict[str, Any] | None,
) -> dict[str, Any]:
    """Attach snapshot-level universe_exclusions into plan diagnostics (facts-only)."""
    if not isinstance(plan_diagnostics, dict) or not plan_diagnostics:
        plan_diagnostics = dict(plan_diagnostics or {})
    if isinstance(snapshot_universe_exclusions, dict) and snapshot_universe_exclusions:
        plan_diagnostics.setdefault("universe_exclusions", dict(snapshot_universe_exclusions))
    return plan_diagnostics


def filter_stock_selection_snapshot_excluding_symbols(
    snapshot: dict[str, Any],
    *,
    excluded_symbols: set[str],
) -> dict[str, Any]:
    """Return an in-memory filtered snapshot, preserving v2 list alignment."""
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
                except (TypeError, ValueError, OverflowError):
                    new_scores.append(0.0)
            p2["selected_symbols"] = new_syms
            p2["scores"] = new_scores
        elif isinstance(syms, list):
            p2["selected_symbols"] = [
                str(s).strip()
                for s in syms
                if str(s).strip() and str(s).strip() not in excluded_symbols
            ]
        new_by_trader[str(tr)] = p2

    new_snapshot["stock_selection_by_trader"] = new_by_trader
    top_sel = new_snapshot.get("selected_symbols")
    if isinstance(top_sel, list):
        new_snapshot["selected_symbols"] = [
            str(s).strip()
            for s in top_sel
            if str(s).strip() and str(s).strip() not in excluded_symbols
        ]
    return new_snapshot


# 兼容旧调用面；后续消费者迁完再移除。
_resolve_cost_model = resolve_cost_model
_build_cost_model_snapshot = build_cost_model_snapshot
_ensure_dir = ensure_dir
_date_minus_days = date_minus_days
_try_read_json_dict = try_read_json_dict
_dedup_keep_order = dedup_keep_order
_to_jsonable = to_jsonable
_try_load_json = try_load_json
_build_signals_summary = build_signals_summary
_build_plan_summary = build_plan_summary
_extract_stock_selection_snapshot_path = extract_stock_selection_snapshot_path
_extract_excluded_symbols_from_plan_inputs_payload = extract_excluded_symbols_from_plan_inputs_payload
_attach_contract_validation = attach_contract_validation
_attach_snapshot_universe_exclusions_to_plan_diagnostics = (
    attach_snapshot_universe_exclusions_to_plan_diagnostics
)
_filter_stock_selection_snapshot_excluding_symbols = filter_stock_selection_snapshot_excluding_symbols


__all__ = [
    "attach_contract_validation",
    "attach_snapshot_universe_exclusions_to_plan_diagnostics",
    "build_cost_model_snapshot",
    "build_plan_summary",
    "build_signals_summary",
    "date_minus_days",
    "dedup_keep_order",
    "ensure_dir",
    "extract_excluded_symbols_from_plan_inputs_payload",
    "extract_stock_selection_snapshot_path",
    "filter_stock_selection_snapshot_excluding_symbols",
    "describe_workflow_plan_file",
    "formal_team_plan_file_candidates",
    "formal_team_plan_path",
    "governed_plan_path_for",
    "held_add_experiment_plan_path_for",
    "plan_path_for",
    "resolve_existing_formal_team_plan_path",
    "resolve_cost_model",
    "to_jsonable",
    "try_load_json",
    "try_read_json_dict",
    "_attach_contract_validation",
    "_attach_snapshot_universe_exclusions_to_plan_diagnostics",
    "_build_cost_model_snapshot",
    "_build_plan_summary",
    "_build_signals_summary",
    "_date_minus_days",
    "_dedup_keep_order",
    "_ensure_dir",
    "_extract_excluded_symbols_from_plan_inputs_payload",
    "_extract_stock_selection_snapshot_path",
    "_filter_stock_selection_snapshot_excluding_symbols",
    "_resolve_cost_model",
    "_to_jsonable",
    "_try_load_json",
    "_try_read_json_dict",
]
