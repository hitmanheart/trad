"""
文件路径：zservices/training/rl_training_runtime_reward_shaping_helpers.py
文件名：rl_training_runtime_reward_shaping_helpers.py
文件职责：承接 rl_training_runtime 中 reward candidate shaping 的纯计算逻辑。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Protocol

JsonDict = dict[str, object]


class FuturePriceLookup(Protocol):
    def __call__(self, *, symbol: str, current_step: int, horizon_days: int) -> float | None: ...


def _dict_or_empty(value: object) -> JsonDict:
    return dict(value) if isinstance(value, Mapping) else {}


def _float_or_zero(value: object) -> float:
    if value is None:
        return 0.0
    if isinstance(value, (int, float, str, bytes, bytearray)):
        return float(value or 0.0)
    raise TypeError(f"expected numeric reward shaping value, got {type(value).__name__}")


def _build_action_plan_by_symbol(
    slot_action_plans: Sequence[Mapping[str, object]] | None,
) -> dict[str, JsonDict]:
    plans_by_symbol: dict[str, JsonDict] = {}
    for raw_plan in list(slot_action_plans or []):
        plan = _dict_or_empty(raw_plan)
        symbol = str(plan.get("symbol") or "").strip()
        if symbol:
            plans_by_symbol[symbol] = plan
    return plans_by_symbol


def _build_nonrisk_reduce_continuity_summary(
    *,
    reward_shaping_config: Mapping[str, object],
    slot_action_plans: Sequence[Mapping[str, object]] | None,
) -> JsonDict:
    cfg = _dict_or_empty(reward_shaping_config.get("nonrisk_reduce_continuity_penalty"))
    coef = float(max(0.0, _float_or_zero(cfg.get("coef"))))
    free_delta = float(min(1.0, max(0.0, _float_or_zero(cfg.get("free_delta")))))
    if coef <= 0.0:
        return {
            "enabled": False,
            "coef": float(coef),
            "free_delta": float(free_delta),
            "qualifying_position_count": 0,
            "penalty": 0.0,
            "per_position": [],
        }

    per_position: list[JsonDict] = []
    for raw_plan in list(slot_action_plans or []):
        plan = _dict_or_empty(raw_plan)
        current_ratio = float(max(0.0, _float_or_zero(plan.get("current_position_ratio"))))
        target_ratio = float(max(0.0, _float_or_zero(plan.get("target_position_ratio"))))
        ratio_delta = float(target_ratio - current_ratio)
        signal = str(plan.get("signal") or "hold").strip().lower()
        if current_ratio <= 0.0 or ratio_delta >= 0.0 or signal == "stop_loss":
            continue
        excess_delta = float(max(0.0, abs(ratio_delta) - free_delta))
        if excess_delta <= 0.0:
            continue
        per_position.append(
            {
                "current_position_ratio": float(current_ratio),
                "target_position_ratio": float(target_ratio),
                "ratio_delta": float(ratio_delta),
                "excess_delta": float(excess_delta),
                "penalty": float(coef * excess_delta),
            }
        )

    divisor = float(max(1, len(per_position)))
    penalty = float(sum(_float_or_zero(item.get("penalty")) for item in per_position) / divisor)
    return {
        "enabled": True,
        "coef": float(coef),
        "free_delta": float(free_delta),
        "qualifying_position_count": int(len(per_position)),
        "penalty": float(penalty),
        "per_position": per_position,
    }


def build_reward_candidate_shaping(
    *,
    reward_shaping_config: Mapping[str, object] | None,
    current_step: int,
    symbol_views: Sequence[Mapping[str, object]],
    slot_action_plans: Sequence[Mapping[str, object]] | None = None,
    lookup_future_price_fn: FuturePriceLookup,
) -> JsonDict:
    cfg = _dict_or_empty(reward_shaping_config)
    if not bool(cfg.get("enabled")):
        return {"enabled": False, "reward_adjustment": 0.0, "components": {}}
    weights = _dict_or_empty(cfg.get("multi_horizon_return_weights"))
    default_horizon_weights = {
        "h5": _float_or_zero(weights.get("h5")),
        "h10": _float_or_zero(weights.get("h10")),
        "h20": _float_or_zero(weights.get("h20")),
        "h60": _float_or_zero(weights.get("h60")),
    }
    new_entry_weights_raw = _dict_or_empty(cfg.get("new_entry_horizon_weights"))
    new_entry_horizon_weights = (
        {
            "h5": _float_or_zero(new_entry_weights_raw.get("h5")),
            "h10": _float_or_zero(new_entry_weights_raw.get("h10")),
            "h20": _float_or_zero(new_entry_weights_raw.get("h20")),
            "h60": _float_or_zero(new_entry_weights_raw.get("h60")),
        }
        if new_entry_weights_raw
        else {}
    )
    action_plan_by_symbol = _build_action_plan_by_symbol(slot_action_plans)
    multi_horizon_return_aggregation = str(
        cfg.get("multi_horizon_return_aggregation") or "equal_active_v1"
    ).strip()
    if multi_horizon_return_aggregation not in {
        "equal_active_v1",
        "position_weighted_v1",
        "portfolio_exposure_weighted_v1",
        "portfolio_exposure_weighted_cross_sectional_v1",
    }:
        raise ValueError(
            "unsupported_multi_horizon_return_aggregation:"
            f"{multi_horizon_return_aggregation or 'missing'}"
        )
    future_horizon_maturity_mode = str(
        cfg.get("future_horizon_maturity_mode") or "legacy_terminal_clamp_v1"
    ).strip()
    if future_horizon_maturity_mode not in {
        "legacy_terminal_clamp_v1",
        "strict_available_renormalized_v1",
    }:
        raise ValueError(
            "unsupported_future_horizon_maturity_mode:"
            f"{future_horizon_maturity_mode or 'missing'}"
        )
    future_peak_maturity_mode = str(
        cfg.get("future_peak_maturity_mode") or "legacy_available_v1"
    ).strip()
    if future_peak_maturity_mode not in {
        "legacy_available_v1",
        "strict_weighted_horizons_v1",
    }:
        raise ValueError(
            "unsupported_future_peak_maturity_mode:"
            f"{future_peak_maturity_mode or 'missing'}"
        )
    retrace_penalty_coef = float(max(0.0, _float_or_zero(cfg.get("retrace_penalty_coef"))))
    extension_gate = _dict_or_empty(cfg.get("extension_gate"))
    early_peak_decay_guard = _dict_or_empty(cfg.get("early_peak_decay_guard"))
    false_repair_penalty = _dict_or_empty(cfg.get("false_repair_penalty"))
    false_breakout_penalty = _dict_or_empty(cfg.get("false_breakout_penalty"))
    nonrisk_reduce_continuity = _build_nonrisk_reduce_continuity_summary(
        reward_shaping_config=cfg,
        slot_action_plans=slot_action_plans,
    )
    future_price_cache: dict[tuple[str, int], float | None] = {}

    def _future_price(*, symbol: str, horizon_days: int) -> float | None:
        key = (str(symbol), int(horizon_days))
        if key not in future_price_cache:
            future_price_cache[key] = lookup_future_price_fn(
                symbol=str(symbol),
                current_step=int(current_step),
                horizon_days=int(horizon_days),
            )
        return future_price_cache[key]

    cross_sectional_reference_by_horizon = {
        "h5": 0.0,
        "h10": 0.0,
        "h20": 0.0,
        "h60": 0.0,
    }
    cross_sectional_reference_count = 0
    if multi_horizon_return_aggregation == "portfolio_exposure_weighted_cross_sectional_v1":
        cross_sectional_sums = dict(cross_sectional_reference_by_horizon)
        raw_slot_plans = list(slot_action_plans or [])
        valid_slot_price_count = 0
        for raw_plan in raw_slot_plans:
            plan = _dict_or_empty(raw_plan)
            symbol = str(plan.get("symbol") or "").strip()
            current_price = _float_or_zero(plan.get("current_price"))
            if not symbol or current_price <= 0.0:
                continue
            valid_slot_price_count += 1
            future_prices = {
                "h5": _future_price(symbol=symbol, horizon_days=5),
                "h10": _future_price(symbol=symbol, horizon_days=10),
                "h20": _future_price(symbol=symbol, horizon_days=20),
                "h60": _future_price(symbol=symbol, horizon_days=60),
            }
            available_weight = sum(
                float(configured_weight)
                for horizon, configured_weight in default_horizon_weights.items()
                if float(configured_weight) > 0.0
                and isinstance(future_prices[horizon], (int, float))
                and float(future_prices[horizon]) > 0.0
            )
            if future_horizon_maturity_mode == "strict_available_renormalized_v1" and available_weight <= 0.0:
                continue
            for horizon, configured_weight in default_horizon_weights.items():
                future_price = future_prices[horizon]
                if not isinstance(future_price, (int, float)) or float(future_price) <= 0.0:
                    continue
                effective_weight = float(configured_weight)
                if future_horizon_maturity_mode == "strict_available_renormalized_v1":
                    effective_weight = float(configured_weight) / float(available_weight)
                cross_sectional_sums[horizon] += float(
                    effective_weight * ((float(future_price) - current_price) / current_price)
                )
            cross_sectional_reference_count += 1
        if valid_slot_price_count <= 0:
            raise ValueError(
                "portfolio_exposure_weighted_cross_sectional_v1_requires_active_slot_prices"
            )
        if cross_sectional_reference_count > 0:
            cross_sectional_reference_by_horizon = {
                horizon: float(value / float(cross_sectional_reference_count))
                for horizon, value in cross_sectional_sums.items()
            }
    horizon_weighted_return_sums = {"h5": 0.0, "h10": 0.0, "h20": 0.0, "h60": 0.0}
    weighted_return_sum = 0.0
    retrace_penalty_sum = 0.0
    extension_bonus_sum = 0.0
    early_peak_decay_penalty_sum = 0.0
    false_reversal_penalty_sum = 0.0
    active_count = 0
    per_symbol: list[JsonDict] = []
    eligible_positions: list[tuple[Mapping[str, object], float, float, str, float]] = []
    for view in list(symbol_views or []):
        shares = _float_or_zero(view.get("shares"))
        current_price = _float_or_zero(view.get("current_price"))
        symbol = str(view.get("symbol") or "")
        if shares <= 0.0 or current_price <= 0.0 or not symbol:
            continue
        eligible_positions.append(
            (view, float(shares), float(current_price), symbol, float(shares * current_price))
        )
    total_position_value = float(sum(item[4] for item in eligible_positions))
    total_portfolio_value = 0.0
    if (
        multi_horizon_return_aggregation
        in {
            "portfolio_exposure_weighted_v1",
            "portfolio_exposure_weighted_cross_sectional_v1",
        }
        and eligible_positions
    ):
        portfolio_values = [
            _float_or_zero(view.get("total_portfolio_value"))
            for view, _shares, _current_price, _symbol, _position_value in eligible_positions
        ]
        if any(value <= 0.0 for value in portfolio_values):
            raise ValueError(
                "portfolio_exposure_weighted_v1_requires_positive_total_portfolio_value"
            )
        total_portfolio_value = float(portfolio_values[0])
        if any(
            abs(float(value) - total_portfolio_value)
            > max(1e-6, abs(total_portfolio_value) * 1e-9)
            for value in portfolio_values[1:]
        ):
            raise ValueError(
                "portfolio_exposure_weighted_v1_requires_aligned_total_portfolio_value"
            )
    for view, _shares, current_price, symbol, position_value in eligible_positions:
        action_plan = action_plan_by_symbol.get(symbol)
        slot_action_kind = str((action_plan or {}).get("slot_action_kind") or "unknown")
        is_new_entry = bool(
            new_entry_horizon_weights
            and action_plan is not None
            and _float_or_zero(action_plan.get("current_position_ratio")) <= 0.0
            and _float_or_zero(action_plan.get("target_position_ratio")) > 0.0
        )
        active_horizon_weights = (
            new_entry_horizon_weights if is_new_entry else default_horizon_weights
        )
        horizon_profile = "new_entry" if is_new_entry else "default"
        pnl_ratio = _float_or_zero(view.get("pnl_ratio"))
        take_profit_progress_ratio = _float_or_zero(view.get("take_profit_progress_ratio"))
        future_5 = _future_price(symbol=symbol, horizon_days=5)
        future_10 = _future_price(symbol=symbol, horizon_days=10)
        future_20 = _future_price(symbol=symbol, horizon_days=20)
        future_60 = _future_price(symbol=symbol, horizon_days=60)
        future_prices = {
            "h5": future_5,
            "h10": future_10,
            "h20": future_20,
            "h60": future_60,
        }
        horizon_returns = {
            horizon: (
                (float(future_price) - current_price) / current_price
                if isinstance(future_price, (int, float)) and float(future_price) > 0.0
                else 0.0
            )
            for horizon, future_price in future_prices.items()
        }
        effective_horizon_weights = dict(active_horizon_weights)
        missing_horizons: list[str] = []
        if future_horizon_maturity_mode == "strict_available_renormalized_v1":
            available_weight = 0.0
            available_horizons: set[str] = set()
            for horizon, configured_weight in active_horizon_weights.items():
                future_price = future_prices[horizon]
                if (
                    float(configured_weight) > 0.0
                    and isinstance(future_price, (int, float))
                    and float(future_price) > 0.0
                ):
                    available_weight += float(configured_weight)
                    available_horizons.add(str(horizon))
                elif float(configured_weight) > 0.0:
                    missing_horizons.append(str(horizon))
            effective_horizon_weights = {
                horizon: (
                    float(configured_weight) / available_weight
                    if available_weight > 0.0 and horizon in available_horizons
                    else 0.0
                )
                for horizon, configured_weight in active_horizon_weights.items()
            }
        ret5 = float(horizon_returns["h5"])
        ret10 = float(horizon_returns["h10"])
        ret20 = float(horizon_returns["h20"])
        ret60 = float(horizon_returns["h60"])
        horizon_weighted_returns = {
            "h5": float(effective_horizon_weights["h5"] * ret5),
            "h10": float(effective_horizon_weights["h10"] * ret10),
            "h20": float(effective_horizon_weights["h20"] * ret20),
            "h60": float(effective_horizon_weights["h60"] * ret60),
        }
        if multi_horizon_return_aggregation == "portfolio_exposure_weighted_cross_sectional_v1":
            horizon_weighted_returns = {
                horizon: float(contribution - cross_sectional_reference_by_horizon[horizon])
                for horizon, contribution in horizon_weighted_returns.items()
            }
        weighted_return = float(sum(horizon_weighted_returns.values()))
        future_price_by_horizon = {
            "h5": future_5,
            "h10": future_10,
            "h20": future_20,
            "h60": future_60,
        }
        weighted_horizons = [
            horizon
            for horizon, configured_weight in active_horizon_weights.items()
            if float(configured_weight) > 0.0
        ]
        peak_maturity_missing_horizons = [
            horizon
            for horizon in weighted_horizons
            if not (
                isinstance(future_price_by_horizon.get(horizon), (int, float))
                and float(future_price_by_horizon[horizon]) > 0.0
            )
        ]
        peak_retrace_mature = (
            future_peak_maturity_mode == "legacy_available_v1"
            or not peak_maturity_missing_horizons
        )
        future_candidates = (
            [
                float(future_price_by_horizon[horizon])
                for horizon in (
                    weighted_horizons
                    if future_peak_maturity_mode == "strict_weighted_horizons_v1"
                    else ("h5", "h10", "h20", "h60")
                )
                if isinstance(future_price_by_horizon.get(horizon), (int, float))
                and float(future_price_by_horizon[horizon]) > 0.0
            ]
            if peak_retrace_mature
            else []
        )
        peak_price = max([current_price] + future_candidates) if future_candidates else current_price
        peak_pnl_ratio = float((peak_price - current_price) / current_price) if current_price > 0.0 else 0.0
        retrace_from_peak_ratio = 0.0
        if peak_price > 0.0 and future_candidates:
            tail_price = future_candidates[-1]
            retrace_from_peak_ratio = float(max(0.0, (peak_price - float(tail_price)) / peak_price))
        retrace_penalty = float(max(0.0, pnl_ratio) * retrace_from_peak_ratio * retrace_penalty_coef)
        extension_bonus = 0.0
        if (
            peak_retrace_mature
            and
            pnl_ratio >= _float_or_zero(extension_gate.get("min_unrealized_pnl_ratio"))
            and take_profit_progress_ratio
            >= _float_or_zero(extension_gate.get("min_take_profit_progress_ratio"))
            and retrace_from_peak_ratio <= _float_or_zero(extension_gate.get("max_retrace_from_peak_ratio"))
        ):
            extension_bonus = _float_or_zero(extension_gate.get("bonus"))
        early_peak_decay_penalty = 0.0
        if (
            peak_pnl_ratio >= _float_or_zero(early_peak_decay_guard.get("min_peak_pnl_ratio"))
            and retrace_from_peak_ratio >= _float_or_zero(early_peak_decay_guard.get("min_drawdown_from_peak_ratio"))
            and take_profit_progress_ratio < 1.0
        ):
            early_peak_decay_penalty = _float_or_zero(early_peak_decay_guard.get("penalty"))
        false_reversal_penalty = 0.0
        reversal_cfg = false_repair_penalty if false_repair_penalty else false_breakout_penalty
        if reversal_cfg:
            min_peak_pnl_ratio = _float_or_zero(reversal_cfg.get("min_peak_pnl_ratio"))
            min_drawdown_from_peak_ratio = _float_or_zero(
                reversal_cfg.get("min_drawdown_from_peak_ratio")
                or reversal_cfg.get("min_retrace_from_peak_ratio")
            )
            if min_drawdown_from_peak_ratio <= 0.0:
                decay_confirm_window = str(reversal_cfg.get("decay_confirm_window") or "").strip().lower()
                if decay_confirm_window == "short":
                    min_drawdown_from_peak_ratio = 0.03
            if (
                peak_pnl_ratio >= min_peak_pnl_ratio
                and retrace_from_peak_ratio >= min_drawdown_from_peak_ratio
                and take_profit_progress_ratio < 1.0
            ):
                false_reversal_penalty = _float_or_zero(reversal_cfg.get("penalty"))
        aggregation_weight = (
            float(position_value)
            if multi_horizon_return_aggregation
            in {
                "position_weighted_v1",
                "portfolio_exposure_weighted_v1",
                "portfolio_exposure_weighted_cross_sectional_v1",
            }
            else 1.0
        )
        weighted_return_sum += float(weighted_return) * float(aggregation_weight)
        for horizon, contribution in horizon_weighted_returns.items():
            horizon_weighted_return_sums[horizon] += float(contribution) * float(aggregation_weight)
        retrace_penalty_sum += float(retrace_penalty)
        extension_bonus_sum += float(extension_bonus)
        early_peak_decay_penalty_sum += float(early_peak_decay_penalty)
        false_reversal_penalty_sum += float(false_reversal_penalty)
        active_count += 1
        per_symbol.append(
            {
                "symbol": symbol,
                "slot_action_kind": slot_action_kind,
                "horizon_profile": horizon_profile,
                "horizon_weights": dict(active_horizon_weights),
                "effective_horizon_weights": dict(effective_horizon_weights),
                "future_horizon_maturity_mode": future_horizon_maturity_mode,
                "future_peak_maturity_mode": future_peak_maturity_mode,
                "peak_retrace_maturity_status": (
                    "mature" if peak_retrace_mature else "insufficient_future_horizon"
                ),
                "peak_retrace_missing_horizons": list(peak_maturity_missing_horizons),
                "missing_horizons": list(missing_horizons),
                "current_pnl_ratio": float(pnl_ratio),
                "take_profit_progress_ratio": float(take_profit_progress_ratio),
                "ret5": float(ret5),
                "ret10": float(ret10),
                "ret20": float(ret20),
                "ret60": float(ret60),
                "weighted_return": float(weighted_return),
                "peak_pnl_ratio": float(peak_pnl_ratio),
                "retrace_from_peak_ratio": float(retrace_from_peak_ratio),
                "retrace_penalty": float(retrace_penalty),
                "extension_bonus": float(extension_bonus),
                "early_peak_decay_penalty": float(early_peak_decay_penalty),
                "false_reversal_penalty": float(false_reversal_penalty),
            }
        )
    active_divisor = float(max(1, active_count))
    return_divisor = (
        float(total_position_value)
        if multi_horizon_return_aggregation == "position_weighted_v1" and total_position_value > 0.0
        else (
            float(total_portfolio_value)
            if multi_horizon_return_aggregation
            in {
                "portfolio_exposure_weighted_v1",
                "portfolio_exposure_weighted_cross_sectional_v1",
            }
            and total_portfolio_value > 0.0
            else active_divisor
        )
    )
    multi_horizon_return = float(weighted_return_sum / return_divisor)
    retrace_penalty_mean = float(retrace_penalty_sum / active_divisor)
    extension_bonus_mean = float(extension_bonus_sum / active_divisor)
    early_peak_decay_penalty_mean = float(early_peak_decay_penalty_sum / active_divisor)
    false_reversal_penalty_mean = float(false_reversal_penalty_sum / active_divisor)
    nonrisk_reduce_continuity_penalty = _float_or_zero(nonrisk_reduce_continuity.get("penalty"))
    reward_adjustment = float(
        multi_horizon_return
        - retrace_penalty_mean
        + extension_bonus_mean
        - early_peak_decay_penalty_mean
        - false_reversal_penalty_mean
        - nonrisk_reduce_continuity_penalty
    )
    return {
        "enabled": True,
        "pack_id": str(cfg.get("pack_id") or ""),
        "future_horizon_maturity_mode": future_horizon_maturity_mode,
        "future_peak_maturity_mode": future_peak_maturity_mode,
        "active_symbol_count": int(active_count),
        "cross_sectional_reference_count": int(cross_sectional_reference_count),
        "cross_sectional_reference_return": float(
            sum(cross_sectional_reference_by_horizon.values())
        ),
        "reward_adjustment": float(reward_adjustment),
        "components": {
            "multi_horizon_return": float(multi_horizon_return),
            "multi_horizon_return_h5": float(horizon_weighted_return_sums["h5"] / return_divisor),
            "multi_horizon_return_h10": float(horizon_weighted_return_sums["h10"] / return_divisor),
            "multi_horizon_return_h20": float(horizon_weighted_return_sums["h20"] / return_divisor),
            "multi_horizon_return_h60": float(horizon_weighted_return_sums["h60"] / return_divisor),
            "retrace_penalty": float(retrace_penalty_mean),
            "extension_bonus": float(extension_bonus_mean),
            "early_peak_decay_penalty": float(early_peak_decay_penalty_mean),
            "false_reversal_penalty": float(false_reversal_penalty_mean),
            "nonrisk_reduce_continuity_penalty": float(nonrisk_reduce_continuity_penalty),
        },
        "nonrisk_reduce_continuity": dict(nonrisk_reduce_continuity),
        "per_symbol": per_symbol,
    }
