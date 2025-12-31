"""
文件路径：zservices/trading/trading_plan_generation_service.py
文件名：trading_plan_generation_service.py
主要功能/职责：提供“交易计划生成”的稳定 canonical 入口（供 TRADER_PLAN_EXPORT 任务使用）。
"""

from __future__ import annotations

import json
import os
from enum import Enum
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class TradingPlanGenerationConfig:
    """交易计划生成配置（最小稳定口径）。"""

    total_value_default: float = 100000.0
    max_position_size: float = 0.1
    target_gross_exposure: float = 1.0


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
    candidate_symbols: list[str],
    cfg: TradingPlanGenerationConfig,
) -> dict[str, dict[str, Any]]:
    symbols = _dedup_keep_order([str(s) for s in candidate_symbols if str(s)])
    if not symbols:
        return {}

    base = float(cfg.target_gross_exposure) / float(max(1, len(symbols)))
    per_symbol = min(float(cfg.max_position_size), base)
    return {
        sym: {
            "target_position": float(per_symbol),
            "confidence": 0.5,
            "combined_signal": 1.0,
        }
        for sym in symbols
    }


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

    from strategies.planner import Planner

    planner = Planner(
        risk_manager=None,
        position_sizer=None,
        max_order_size=float(cfg.max_position_size),
        enable_position_optimization=False,
    )

    # 生成计划的对象集合：若提供 trader_types，则逐一输出；否则输出 default。
    targets: list[str | None] = trader_types if trader_types else [None]

    for tr_type in targets:
        candidate_symbols: list[str] = []
        governance: dict[str, Any] | None = None
        if plan_inputs:
            payload = plan_inputs.get(tr_type or "default") or {}
            cs = payload.get("candidate_symbols") or []
            if isinstance(cs, list):
                candidate_symbols = [str(s) for s in cs]
            gov = payload.get("governance")
            if isinstance(gov, dict) and gov:
                governance = dict(gov)

        signals = _build_signals_from_candidates(candidate_symbols=candidate_symbols, cfg=cfg)
        portfolio = {
            "cash": float(cfg.total_value_default),
            "total_value": float(cfg.total_value_default),
            "positions": {},
        }
        trading_plan = planner.generate_plan(signals, portfolio)

        full_plan = {
            "plan_metadata": {
                "as_of_date": str(as_of_date),
                "trader_type": str(tr_type) if tr_type else "default",
                "generator_id": "zservices.trading.trading_plan_generation_service:tp_v0",
            },
            "trading_plan": trading_plan,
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
                risk_manager=None,
                position_sizer=None,
                max_order_size=float(gov_cfg.max_position_size),
                enable_position_optimization=False,
            )
            gov_signals = _build_signals_from_candidates(
                candidate_symbols=candidate_symbols,
                cfg=gov_cfg,
            )
            gov_plan = gov_planner.generate_plan(gov_signals, portfolio)
            governed_full_plan = {
                "plan_metadata": {
                    "as_of_date": str(as_of_date),
                    "trader_type": str(tr_type) if tr_type else "default",
                    "generator_id": "zservices.trading.trading_plan_generation_service:tp_v1_governed",
                    "governed": True,
                },
                "trading_plan": gov_plan,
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
                    risk_manager=None,
                    position_sizer=None,
                    max_order_size=float(gov_cfg.max_position_size),
                    enable_position_optimization=False,
                )
                gov_signals = _build_signals_from_candidates(
                    candidate_symbols=candidate_symbols,
                    cfg=gov_cfg,
                )
                gov_plan = gov_planner.generate_plan(gov_signals, portfolio)
                governed_full_plan = {
                    "plan_metadata": {
                        "as_of_date": str(as_of_date),
                        "trader_type": str(tr_type) if tr_type else "default",
                        "generator_id": "zservices.trading.trading_plan_generation_service:tp_v1_governed",
                        "governed": True,
                    },
                    "trading_plan": gov_plan,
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
