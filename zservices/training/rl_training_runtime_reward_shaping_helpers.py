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
    raw = value or 0.0
    try:
        return float(raw)
    except (TypeError, ValueError, OverflowError) as exc:
        if isinstance(raw, (str, bytes, bytearray)):
            raise
        raise TypeError(f"expected numeric reward shaping value, got {type(value).__name__}") from exc


def build_reward_candidate_shaping(
    *,
    reward_shaping_config: Mapping[str, object] | None,
    current_step: int,
    symbol_views: Sequence[Mapping[str, object]],
    lookup_future_price_fn: FuturePriceLookup,
) -> JsonDict:
    cfg = _dict_or_empty(reward_shaping_config)
    if not bool(cfg.get("enabled")):
        return {"enabled": False, "reward_adjustment": 0.0, "components": {}}
    weights = _dict_or_empty(cfg.get("multi_horizon_return_weights"))
    h5_w = _float_or_zero(weights.get("h5"))
    h10_w = _float_or_zero(weights.get("h10"))
    h20_w = _float_or_zero(weights.get("h20"))
    h60_w = _float_or_zero(weights.get("h60"))
    retrace_penalty_coef = float(max(0.0, _float_or_zero(cfg.get("retrace_penalty_coef"))))
    extension_gate = _dict_or_empty(cfg.get("extension_gate"))
    early_peak_decay_guard = _dict_or_empty(cfg.get("early_peak_decay_guard"))
    false_repair_penalty = _dict_or_empty(cfg.get("false_repair_penalty"))
    false_breakout_penalty = _dict_or_empty(cfg.get("false_breakout_penalty"))
    weighted_return_sum = 0.0
    retrace_penalty_sum = 0.0
    extension_bonus_sum = 0.0
    early_peak_decay_penalty_sum = 0.0
    false_reversal_penalty_sum = 0.0
    active_count = 0
    per_symbol: list[JsonDict] = []
    for view in list(symbol_views or []):
        shares = _float_or_zero(view.get("shares"))
        current_price = _float_or_zero(view.get("current_price"))
        pnl_ratio = _float_or_zero(view.get("pnl_ratio"))
        symbol = str(view.get("symbol") or "")
        if shares <= 0.0 or current_price <= 0.0 or not symbol:
            continue
        future_5 = lookup_future_price_fn(symbol=symbol, current_step=int(current_step), horizon_days=5)
        future_10 = lookup_future_price_fn(symbol=symbol, current_step=int(current_step), horizon_days=10)
        future_20 = lookup_future_price_fn(symbol=symbol, current_step=int(current_step), horizon_days=20)
        future_60 = lookup_future_price_fn(symbol=symbol, current_step=int(current_step), horizon_days=60)
        ret5 = ((float(future_5) - current_price) / current_price) if future_5 and future_5 > 0.0 else 0.0
        ret10 = ((float(future_10) - current_price) / current_price) if future_10 and future_10 > 0.0 else 0.0
        ret20 = ((float(future_20) - current_price) / current_price) if future_20 and future_20 > 0.0 else 0.0
        ret60 = ((float(future_60) - current_price) / current_price) if future_60 and future_60 > 0.0 else 0.0
        weighted_return = float(h5_w * ret5 + h10_w * ret10 + h20_w * ret20 + h60_w * ret60)
        future_candidates = [
            float(x)
            for x in (future_5, future_10, future_20, future_60)
            if isinstance(x, (int, float)) and float(x) > 0.0
        ]
        peak_price = max([current_price] + future_candidates) if future_candidates else current_price
        peak_pnl_ratio = float((peak_price - current_price) / current_price) if current_price > 0.0 else 0.0
        retrace_from_peak_ratio = 0.0
        if peak_price > 0.0 and future_candidates:
            tail_price = future_candidates[-1]
            retrace_from_peak_ratio = float(max(0.0, (peak_price - float(tail_price)) / peak_price))
        retrace_penalty = float(max(0.0, pnl_ratio) * retrace_from_peak_ratio * retrace_penalty_coef)
        extension_bonus = 0.0
        if (
            pnl_ratio >= _float_or_zero(extension_gate.get("min_unrealized_pnl_ratio"))
            and _float_or_zero(view.get("take_profit_progress_ratio"))
            >= _float_or_zero(extension_gate.get("min_take_profit_progress_ratio"))
            and retrace_from_peak_ratio <= _float_or_zero(extension_gate.get("max_retrace_from_peak_ratio"))
        ):
            extension_bonus = _float_or_zero(extension_gate.get("bonus"))
        early_peak_decay_penalty = 0.0
        if (
            peak_pnl_ratio >= _float_or_zero(early_peak_decay_guard.get("min_peak_pnl_ratio"))
            and retrace_from_peak_ratio >= _float_or_zero(early_peak_decay_guard.get("min_drawdown_from_peak_ratio"))
            and _float_or_zero(view.get("take_profit_progress_ratio")) < 1.0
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
                and _float_or_zero(view.get("take_profit_progress_ratio")) < 1.0
            ):
                false_reversal_penalty = _float_or_zero(reversal_cfg.get("penalty"))
        weighted_return_sum += float(weighted_return)
        retrace_penalty_sum += float(retrace_penalty)
        extension_bonus_sum += float(extension_bonus)
        early_peak_decay_penalty_sum += float(early_peak_decay_penalty)
        false_reversal_penalty_sum += float(false_reversal_penalty)
        active_count += 1
        per_symbol.append(
            {
                "symbol": symbol,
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
    divisor = float(max(1, active_count))
    multi_horizon_return = float(weighted_return_sum / divisor)
    retrace_penalty_mean = float(retrace_penalty_sum / divisor)
    extension_bonus_mean = float(extension_bonus_sum / divisor)
    early_peak_decay_penalty_mean = float(early_peak_decay_penalty_sum / divisor)
    false_reversal_penalty_mean = float(false_reversal_penalty_sum / divisor)
    reward_adjustment = float(
        multi_horizon_return
        - retrace_penalty_mean
        + extension_bonus_mean
        - early_peak_decay_penalty_mean
        - false_reversal_penalty_mean
    )
    return {
        "enabled": True,
        "pack_id": str(cfg.get("pack_id") or ""),
        "active_symbol_count": int(active_count),
        "reward_adjustment": float(reward_adjustment),
        "components": {
            "multi_horizon_return": float(multi_horizon_return),
            "retrace_penalty": float(retrace_penalty_mean),
            "extension_bonus": float(extension_bonus_mean),
            "early_peak_decay_penalty": float(early_peak_decay_penalty_mean),
            "false_reversal_penalty": float(false_reversal_penalty_mean),
        },
        "per_symbol": per_symbol,
    }
