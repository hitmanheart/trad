"""
文件路径：strategies/ai_traders/trader_stable.py
文件名：trader_stable.py
文件职责：实现 stable 正式 trader runtime 的信号生成与学习字段输出。
"""

from typing import Any

import pandas as pd

from strategies.ai_traders.trader_runtime_base import TraderRuntimeBase
from strategies.ai_traders.trader_runtime_contracts import TraderSignalPayload
from strategies.ai_traders.trader_stable_observation import (
    D1_CYQ_FEATURE_NAMES as D1_CYQ_FEATURE_NAMES,
    D1_DISTRIBUTION_RISK_CANDIDATE_FEATURE_NAMES as D1_DISTRIBUTION_RISK_CANDIDATE_FEATURE_NAMES,
    D1_MARKET_ENV_PROBABILITY_FEATURE_NAMES as D1_MARKET_ENV_PROBABILITY_FEATURE_NAMES,
    D1_MARKET_ENV_PROBE_FEATURE_NAMES as D1_MARKET_ENV_PROBE_FEATURE_NAMES,
    D1_SECTOR_FEATURE_NAMES as D1_SECTOR_FEATURE_NAMES,
    D1_SECTOR_RAW_FACT_FEATURE_NAMES as D1_SECTOR_RAW_FACT_FEATURE_NAMES,
    D1_STOCK_BEHAVIOR_FEATURE_NAMES as D1_STOCK_BEHAVIOR_FEATURE_NAMES,
    FUNDAMENTAL_FEATURE_NAMES as FUNDAMENTAL_FEATURE_NAMES,
    PORTFOLIO_FEATURE_NAMES as PORTFOLIO_FEATURE_NAMES,
    TECHNICAL_FEATURE_NAMES as TECHNICAL_FEATURE_NAMES,
    TRADING_ENV_OBSERVATION_SCHEMA_VERSION as TRADING_ENV_OBSERVATION_SCHEMA_VERSION,
    build_portfolio_observation_features as build_portfolio_observation_features,
    build_trading_env_feature_names as build_trading_env_feature_names,
    build_trading_env_feature_set_id as build_trading_env_feature_set_id,
    build_trading_env_observation_contract as build_trading_env_observation_contract,
)
from strategies.risk.risk_manager import RiskManager
from zinfra.logging import get_logger

logger = get_logger(__name__)
_STABLE_CLOSE_CAST_EXCEPTIONS = (TypeError, ValueError, KeyError)


class StableTrader(TraderRuntimeBase):
    """保守型AI交易员，优先考虑风险控制和资本保值。
    - 当前正式 trader 主脑以 `RL incumbent serving` 为准；
    - 本类保留的本地 `generate_signals(...)` 只用于历史兼容、局部诊断与最小本地闭环，
      不进入 stable 今日正式生产决策路径。
    - 当前兼容职责：不再保留额外历史推理入口，只保留本地确定性信号壳与 observation helper 门面。
    - 运行风格：保持偏保守的风险控制语义，避免把历史兼容基类误读成正式训练入口。
    - 正式跨年目标持有窗口（供风格理解，不是固定持有规则）：
      `20d > 10d > 5d`，`60d` 只做利润保留参考。

    边界说明：
    - 当前正式训练入口固定为 `zservices/training/rl_training_runtime.py`；
    - 本类已删除 `prepare_data / create_environment / train_model` 这组旧训练壳；
    - 本类不再保留额外历史推理壳，不得再从 trader 类身上寻找第二套推理入口。
    """

    TRADER_TYPE = "stable"
    SEAT_ID = "stable"
    PRIMARY_CLASS_NAME = "StableTrader"
    COMPAT_RULE_FIXED_PRESET = True
    COMPAT_POSITION_SIZE = 0.08

    def __init__(self, config: dict):
        """初始化保守型交易员。"""
        super().__init__(config)
        self.logger = logger
        self.risk_manager = RiskManager()

    def generate_signals(self, ohlcv: pd.DataFrame, **kwargs: Any) -> TraderSignalPayload:
        """生成交易信号（兼容壳：纯本地 OHLCV、确定性、A股 long-only）。

        说明：
        - 当前实现只用于历史兼容、局部排障与最小可回放闭环；
        - 正式 team plan 主链默认由 RL serving 先产出 stable trader 建议，再进入 team fusion。
        - 不引入 NEWS/POLICY（已按业务约束设为非必要项）。
        """
        portfolio_context = kwargs.get("portfolio_context") if isinstance(kwargs.get("portfolio_context"), dict) else {}
        current_symbol_position = self._extract_current_symbol_position(portfolio_context)
        if ohlcv is None or getattr(ohlcv, "empty", True):
            return {"action": "hold", "position": 0.0, "confidence": 0.0, "reasoning": "no_ohlcv"}

        if "close" not in ohlcv.columns:
            return {"action": "hold", "position": 0.0, "confidence": 0.0, "reasoning": "missing_close"}

        try:
            close = ohlcv["close"].astype(float)
        except _STABLE_CLOSE_CAST_EXCEPTIONS:
            return {"action": "hold", "position": 0.0, "confidence": 0.0, "reasoning": "close_cast_failed"}

        if len(close) < 30:
            return {"action": "hold", "position": 0.0, "confidence": 0.0, "reasoning": "insufficient_history"}

        # 简单稳定信号：偏向低波动、向上趋势。该规则必须保持确定性，供离线对照验证。
        ma_short = float(close.rolling(window=5).mean().iloc[-1])
        ma_long = float(close.rolling(window=20).mean().iloc[-1])
        last = float(close.iloc[-1])

        ret = close.pct_change().dropna()
        vol = float(ret.tail(20).std()) if len(ret) >= 20 else float(ret.std() or 0.0)
        vol = 0.0 if vol != vol else float(max(0.0, vol))  # NaN-safe

        trend_ok = bool(last > ma_long and ma_short > ma_long)
        low_vol = bool(vol <= 0.03)
        trend_strength = (ma_short / ma_long - 1.0) if ma_long > 0 else 0.0

        held_context = self._build_held_position_context(portfolio_context=portfolio_context, last_price=float(last))
        has_position = bool(held_context["has_position"])
        sellable_shares = float(held_context["sellable_shares"])
        locked_shares_today = float(held_context["locked_shares_today"])
        avg_cost = float(held_context["avg_cost"])
        seat_state = dict(held_context["seat_state"])
        current_position_ratio = float(held_context["current_position_ratio"])
        seat_budget = self._build_held_add_budget_context(
            current_position_ratio=float(current_position_ratio),
            current_symbol_position=current_symbol_position,
            seat_state=seat_state,
            last_price=float(last),
        )
        approved_buying_power = float(seat_budget["approved_buying_power"])
        deployable_cash = float(seat_budget["deployable_cash"])

        if has_position:
            trend_gap = float(max(0.0, (ma_long - last) / ma_long)) if ma_long > 0.0 else 0.0
            sell_conf = float(min(1.0, max(0.0, (vol - 0.02) * 12.0 + trend_gap * 18.0)))
            severe_exit = bool((not trend_ok and not low_vol) or vol >= 0.045 or trend_gap >= 0.03)
            reduce_target = float(max(0.0, min(current_position_ratio * 0.5, current_position_ratio - 0.01)))
            if sellable_shares > 0.0 and (not trend_ok or not low_vol):
                if not severe_exit and reduce_target > 0.0:
                    reasoning_snapshot = self._build_held_reasoning_snapshot(
                        "held_reduce_minimal",
                        metric_items=[
                            ("trend_ok", trend_ok, None),
                            ("low_vol", low_vol, None),
                            ("vol", vol, ".4f"),
                            ("trend_gap", trend_gap, ".4f"),
                        ],
                        sellable_shares=float(sellable_shares),
                        locked_shares_today=float(locked_shares_today),
                        current_position_ratio=float(current_position_ratio),
                        target_label="reduce_target",
                        target_position=float(reduce_target),
                        avg_cost=float(avg_cost),
                    )
                    return self._build_held_reduce_signal(
                        position=float(reduce_target),
                        confidence=float(max(0.30, sell_conf)),
                        source="stable.generate_signals",
                        current_symbol_position=current_symbol_position,
                        portfolio_context=portfolio_context,
                        reasoning=self._build_reasoning_text_from_snapshot(reasoning_snapshot),
                        reasoning_snapshot=reasoning_snapshot,
                    )
                reasoning_snapshot = self._build_held_reasoning_snapshot(
                    "held_exit_minimal",
                    metric_items=[
                        ("trend_ok", trend_ok, None),
                        ("low_vol", low_vol, None),
                        ("vol", vol, ".4f"),
                        ("trend_gap", trend_gap, ".4f"),
                    ],
                    sellable_shares=float(sellable_shares),
                    locked_shares_today=float(locked_shares_today),
                    current_position_ratio=float(current_position_ratio),
                    avg_cost=float(avg_cost),
                )
                return self._build_held_exit_signal(
                    confidence=float(max(0.35, sell_conf)),
                    source="stable.generate_signals",
                    current_symbol_position=current_symbol_position,
                    portfolio_context=portfolio_context,
                    reasoning=self._build_reasoning_text_from_snapshot(reasoning_snapshot),
                    reasoning_snapshot=reasoning_snapshot,
                )

            base_target = float(min(0.08, float(self.COMPAT_POSITION_SIZE)))
            add_step = float(min(0.02, max(0.01, base_target * 0.25)))
            desired_add_target = float(min(base_target, current_position_ratio + add_step))
            capped_add_target = float(
                self._cap_held_add_target(
                    desired_target=desired_add_target,
                    current_position_ratio=float(current_position_ratio),
                    budget_context=seat_budget,
                )
            )
            add_conf = float(min(1.0, max(0.0, trend_strength * 18.0 + (0.03 - vol) * 8.0)))
            if (
                trend_ok
                and low_vol
                and trend_strength >= 0.01
                and self._has_held_add_budget(
                    budget_context=seat_budget,
                    current_position_ratio=float(current_position_ratio),
                )
                and current_position_ratio <= base_target * 0.75
                and self._min_increment_satisfied(
                    target_position=float(capped_add_target),
                    current_position_ratio=float(current_position_ratio),
                    min_increment=0.01,
                )
            ):
                reasoning_snapshot = self._build_held_reasoning_snapshot(
                    "held_add_minimal",
                    metric_items=[
                        ("trend_ok", trend_ok, None),
                        ("low_vol", low_vol, None),
                        ("trend_strength", trend_strength, ".4f"),
                        ("vol", vol, ".4f"),
                    ],
                    sellable_shares=float(sellable_shares),
                    locked_shares_today=float(locked_shares_today),
                    current_position_ratio=float(current_position_ratio),
                    target_label="desired_target",
                    target_position=float(capped_add_target),
                    avg_cost=float(avg_cost),
                    approved_buying_power=float(approved_buying_power),
                    deployable_cash=float(deployable_cash),
                )
                return self._build_held_add_signal(
                    position=float(capped_add_target),
                    confidence=float(max(0.35, add_conf)),
                    source="stable.generate_signals",
                    current_symbol_position=current_symbol_position,
                    portfolio_context=portfolio_context,
                    reasoning=self._build_reasoning_text_from_snapshot(reasoning_snapshot),
                    reasoning_snapshot=reasoning_snapshot,
                    extra_fields={"last_price": float(last)},
                )

            reasoning_snapshot = self._build_held_reasoning_snapshot(
                "held_keep_minimal",
                metric_items=[
                    ("trend_ok", trend_ok, None),
                    ("low_vol", low_vol, None),
                ],
                sellable_shares=float(sellable_shares),
                locked_shares_today=float(locked_shares_today),
                current_position_ratio=float(current_position_ratio),
                avg_cost=float(avg_cost),
            )
            return self._build_held_keep_signal(
                confidence=float(min(1.0, max(0.0, trend_strength * 10.0 + 0.3))),
                current_position_ratio=float(current_position_ratio),
                source="stable.generate_signals",
                current_symbol_position=current_symbol_position,
                portfolio_context=portfolio_context,
                reasoning=self._build_reasoning_text_from_snapshot(reasoning_snapshot),
                reasoning_snapshot=reasoning_snapshot,
            )

        if not (trend_ok and low_vol):
            return {
                "action": "hold",
                "position": 0.0,
                "confidence": 0.0,
                "reasoning": f"filter_out(trend_ok={trend_ok},low_vol={low_vol},vol={vol:.4f})",
            }

        # 置信度：趋势强度越高、波动越低 -> 更高
        conf = float(min(1.0, max(0.0, trend_strength * 20.0 + (0.03 - vol) * 10.0)))

        # 仓位：稳定型保守配置
        pos = float(min(0.08, float(self.COMPAT_POSITION_SIZE)))
        signal = {
            "action": "buy",
            "position": float(max(0.0, pos)),
            "confidence": float(conf),
            "expected_return": float(trend_strength),
            "risk_score": float(min(1.0, max(0.0, vol / 0.03))) if 0.03 > 0 else 0.5,
            "source": "stable.generate_signals",
            "reasoning": f"trend_up_low_vol(trend_strength={trend_strength:.4f},vol={vol:.4f})",
        }
        return self._apply_buy_side_signal(signal, portfolio_context=portfolio_context)
