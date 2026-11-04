# 路径: zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_effective_limits.py
# 文件: trading_plan_generation_service_effective_limits.py
# 职责: trading_plan_generation_service 的“当日有效生成限制/策略覆盖”计算实现（facts-only）。
#
# 设计要点:
# - 主文件保留 thin wrapper（tests 会 monkeypatch `_try_load_paper_active_trading_policy_override` 等符号）。
# - 本模块可被视为 Phase B 的“限额/策略参数”实现，但 A 阶段先做最小入侵下沉。

from __future__ import annotations

import json
import math
from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover
    from zservices.trading.trading_plan_generation_service import TradingPlanGenerationConfig

JsonDict = dict[str, object]

_RECOVERABLE_POLICY_PARAM_EXCEPTIONS = (
    AttributeError,
    KeyError,
    OSError,
    RuntimeError,
    TypeError,
    ValueError,
)


def _read_generation_limits_override(
    policy_config_override: Mapping[str, object] | None,
) -> JsonDict:
    if not isinstance(policy_config_override, Mapping) or not policy_config_override:
        return {}
    raw = policy_config_override.get("generation_limits_override")
    return _dict_or_empty(raw)


def _dict_or_empty(value: object) -> JsonDict:
    if not isinstance(value, Mapping):
        return {}
    return {str(key): item for key, item in value.items()}


def _try_load_paper_active_trading_policy_override() -> tuple[JsonDict | None, str | None]:
    """Best-effort: load paper-active TradingPolicy override (runtime-only SSOT).

    This enables weekly auto-evolution for paper trading without touching git-tracked configs.
    """
    try:
        p = Path("runtime_data") / "paper_active" / "trading_policy_config.json"
        if not p.exists():
            return None, None
        raw = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(raw, Mapping) or not raw:
            return None, None
        return _dict_or_empty(raw), str(p).replace("\\", "/")
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None, None


def _compute_effective_generation_config_for_day(
    *,
    cfg: TradingPlanGenerationConfig,
    as_of_date: str,
    market_env_evidence: Mapping[str, object] | None,
    market_env_cap_factor: float,
    policy_config_override: Mapping[str, object] | None,
    policy_config_override_source: str | None,
) -> tuple[TradingPlanGenerationConfig, JsonDict]:
    """Compute per-day effective generation limits (facts-only), used by plan generation.

    Core business intent (profitability gate):
    - Avoid chronic under-exposure driven by a small `max_orders_per_trader` and a per-symbol cap.
    - Keep exposure dynamic: driven by MarketEnv (cap_factor) + learned TradingPolicy cash ratio.

    NOTE: This applies to both team/default plan and per-trader plans to keep the system unified.
    """
    policy_override_payload = _dict_or_empty(policy_config_override)
    market_env_payload = _dict_or_empty(market_env_evidence)
    policy_source_path = str(policy_config_override_source or "").replace("\\", "/").strip()
    frozen_ssot_snapshot = policy_source_path in {
        "config/system/trading_policy_config.json",
        "built_in_baseline_defaults",
    }
    policy_source = "override" if policy_override_payload and not frozen_ssot_snapshot else "ssot"
    out: JsonDict = {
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
            "policy_override_source": "" if frozen_ssot_snapshot else policy_source_path,
        },
    }

    max_pos = float(cfg.max_position_size)
    if max_pos <= 0.0:
        out["status"] = "skipped"
        out["reason"] = "invalid_max_position_size"
        return cfg, out

    generation_limits_override = _read_generation_limits_override(policy_config_override)
    freeze_max_orders_at_base = bool(
        generation_limits_override.get("freeze_max_orders_at_base") is True
    )

    # Derive target_cash_ratio from TradingPolicy.
    # - If caller passes an explicit policy override: use it.
    # - Else: use git-tracked SSOT policy config (or deterministic in-code fallback).
    # Rationale: keep the system "always on" and avoid silent under-exposure when override is missing.
    target_cash_ratio: float | None
    risk_level: str | None
    policy_version: str | None
    try:
        from zservices.trading.trading_policy_service import derive_policy_params

        params, policy_diag, _cfg_used = derive_policy_params(
            market_env_evidence=dict(market_env_payload) if market_env_payload else None,
            policy_config_override=dict(policy_override_payload) if policy_override_payload else None,
        )
        target_cash_ratio = float(params.target_cash_ratio)
        risk_level = str(params.risk_level)
        policy_version = str(params.policy_version)
        policy_diag_dict = _dict_or_empty(policy_diag)
        market_env_behavior_gate = _dict_or_empty(policy_diag_dict.get("market_env_behavior_gate"))
    except _RECOVERABLE_POLICY_PARAM_EXCEPTIONS as exc:
        out["status"] = "partial_error"
        out["reason"] = f"policy_params_error:{exc}"
        target_cash_ratio = None
        risk_level = None
        policy_version = None
        market_env_behavior_gate = {}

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
    if freeze_max_orders_at_base:
        effective_orders = int(min(hard_cap, base_orders)) if hard_cap > 0 else int(base_orders)
    else:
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
        "market_env_behavior_gate": dict(market_env_behavior_gate),
        "env_cap": float(env_cap),
        "target_gross_exposure_effective": float(target_exposure),
        "required_orders_to_fill_budget": int(required_orders),
        "max_orders_per_trader_effective": int(effective_orders),
        "generation_limits_override": {
            "freeze_max_orders_at_base": bool(freeze_max_orders_at_base),
        },
    }

    return cfg_out, out


def risk_trade_permissions(risk_hard_limits: Mapping[str, object] | None) -> JsonDict:
    if not isinstance(risk_hard_limits, Mapping) or not risk_hard_limits:
        return {
            "allow_new_buy": True,
            "allow_reduce_sell": True,
            "allow_hold": True,
            "permission_mode": "normal",
        }
    risk = risk_hard_limits
    status = str(risk.get("status") or "").strip().lower()
    raw = _dict_or_empty(risk.get("trade_permissions"))
    permission_mode = str(raw.get("permission_mode") or "").strip().lower()
    allow_new_buy = raw.get("allow_new_buy")
    allow_reduce_sell = raw.get("allow_reduce_sell")
    allow_hold = raw.get("allow_hold")

    if allow_new_buy is None:
        allow_new_buy = status in {"ok", "risk_capped"}
    if allow_reduce_sell is None:
        allow_reduce_sell = status in {"ok", "risk_blocked", "risk_capped"}
    if allow_hold is None:
        allow_hold = status in {"ok", "risk_blocked", "risk_capped"}
    if not permission_mode:
        if status == "risk_blocked":
            permission_mode = "sell_only"
        elif status == "risk_capped":
            permission_mode = "capped_reentry"
        elif status == "ok":
            permission_mode = "normal"
        else:
            permission_mode = "halted"

    return {
        "allow_new_buy": bool(allow_new_buy),
        "allow_reduce_sell": bool(allow_reduce_sell),
        "allow_hold": bool(allow_hold),
        "permission_mode": str(permission_mode),
    }


def risk_blocks_all_order_building(risk_hard_limits: Mapping[str, object] | None) -> bool:
    permissions = risk_trade_permissions(risk_hard_limits)
    return not bool(permissions.get("allow_new_buy") or permissions.get("allow_reduce_sell"))
