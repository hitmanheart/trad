"""
文件路径：strategies/ai_traders/trader_runtime_contracts.py
文件名：trader_runtime_contracts.py
文件职责：定义 4 个 trader 的正式轻量运行时契约，只约束生产信号与学习字段读取接口。
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Protocol, TypedDict, runtime_checkable

import pandas as pd

JsonDict = dict[str, object]


class TraderSignalPayload(TypedDict, total=False):
    """单 Trader 本地信号输出契约。

    该契约覆盖正式/兼容 `generate_signals` 最常见的单票输出字段；
    多票权重输出由回测侧 `dict[str, float]` 兼容契约承接。
    """

    action: str
    position: float
    target_position: float
    target_pct: float
    confidence: float
    raw_strength: float
    reasoning: str
    reason: str
    source: str
    seat_action_mode: str
    expected_return: float
    risk_score: float
    raw: object
    n: int
    combined_signal: float
    trend_strength: float
    momentum_strength: float
    trend_signals: Mapping[str, float]
    momentum_signals: Mapping[str, float]
    local_intended_target_position_before_position_sizing: float
    current_symbol_position: JsonDict
    seat_state_applied: bool
    held_reasoning_snapshot: JsonDict
    seat_state_features: JsonDict
    cash_reserve_ratio_hint: float
    approved_buying_power: float
    sellable_symbol_count: int
    locked_symbol_count: int
    last_price: float


class TraderLearningFieldsPayload(TypedDict, total=False):
    """单 Trader shadow 学习字段输出契约。"""

    technical_feature_snapshot: TraderTechnicalFeatureSnapshot
    local_intended_target_position_before_position_sizing: float
    local_urgency_before_rebalance_scheduler: float
    training_run_id: str
    training_manifest_path: str


class TraderTechnicalFeatureSnapshot(TypedDict, total=False):
    feature_version: str
    bar_count: int
    close: float
    ma5: float
    ma10: float
    ma20: float
    ma60: float
    close_vs_ma5_ratio: float
    close_vs_ma20_ratio: float
    close_vs_ma60_ratio: float
    ma5_vs_ma20_ratio: float
    ma20_vs_ma60_ratio: float
    macd: float
    macdsignal: float
    macdhist: float
    rsi14: float
    volume_ma5: float
    volume_ma10: float
    volume_vs_ma5_ratio: float
    volume_vs_ma10_ratio: float
    sector_pct_change: float
    sector_turnover_rate: float
    sector_count: int
    industry_net_amount: float
    industry_net_amount_rate: float
    industry_flow_balance_ratio: float
    industry_net_amount_per_company: float
    concept_net_amount: float
    concept_net_amount_rate: float
    concept_flow_balance_ratio: float
    cyq_winner_rate: float
    cyq_cost_50pct: float
    cyq_cost_band_width: float
    cyq_price_to_cost50: float
    market_env_status: str
    market_env_probability_top1: str
    market_env_probability_top1_probability: float
    market_env_probability_top2_margin: float
    market_env_probability_missing_flag: int
    market_env_probability_distribution: dict[str, float]
    market_env_confidence: float
    market_trend_strength: float


class TraderRuntimeStatusPayload(TypedDict, total=False):
    strategy_name: str
    training_entry_boundary: str
    formal_training_entrypoint: str
    trader_id: str
    version: str
    is_trained: bool
    enable_fundamental: bool
    trader_type: str
    seat_id: str
    primary_class_name: str
    formal_runtime_surface: str
    compatibility_role: str
    legacy_training_shell_present: bool
    legacy_prediction_shell_present: bool
    legacy_prediction_entrypoint: str
    formal_rl_mainline_ignores_rule_knobs: bool
    legacy_rule_knobs_runtime_tunable: bool
    legacy_rule_knob_values_exposed: bool
    legacy_rule_knob_status: str
    legacy_rule_internal_preset_locked: bool
    legacy_rule_compatibility_present: bool
    legacy_rule_compatibility_count: int


@runtime_checkable
class TraderSignalRuntimeContract(Protocol):
    """4 个 trader 的正式生产信号契约。"""

    def generate_signals(self, ohlcv: pd.DataFrame, **kwargs: object) -> TraderSignalPayload:
        """基于本地 OHLCV 生成确定性交易信号。"""


@runtime_checkable
class TraderLearningFieldsRuntimeContract(Protocol):
    """4 个 trader 的正式学习字段读取契约。"""

    def generate_learning_fields(
        self,
        ohlcv: pd.DataFrame,
        prediction: JsonDict | None = None,
        portfolio_context: JsonDict | None = None,
    ) -> TraderLearningFieldsPayload:
        """从正式训练产物中读取 shadow 学习字段。"""
