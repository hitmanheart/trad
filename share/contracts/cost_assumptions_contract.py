"""
文件路径：share/contracts/cost_assumptions_contract.py
文件名：cost_assumptions_contract.py
文件职责：定义“成本/滑点假设”的最小契约与构造器（facts-only），用于把训练/评估的成本口径显式落盘，
         防止不同窗口/脚本各写一套导致口径漂移（人话：同一策略在不同地方算出来不一样）。
"""

from __future__ import annotations

from typing import Literal, TypedDict


class EnvCostProxySnapshot(TypedDict):
    """RL env 成本 proxy 口径快照（facts-only）。

    说明（人话）：
    - 这是训练/评估环境内部用于 step reward 的“近似成本”，不是生产撮合口径。
    - 该快照的价值在于：让所有结果都能解释“这次的成本假设到底是什么”，而不是靠猜。
    """

    reward_mode_effective: str
    turnover_penalty_coef: float
    invalid_action_penalty: float
    slippage_model: Literal["none"]
    slippage_model_enabled: bool
    notes: str


class AShareRateOnlyFeeAssumptions(TypedDict):
    """A股 rate-only 成本假设（不含最低佣金）。"""

    model_name: Literal["rate_only_min0"]
    commission: float
    stamp_duty_rate: float
    transfer_fee_rate: float
    min_commission: float


class AShareRewardFeeAssumptions(TypedDict):
    """A股训练主路 reward 成本假设（贴近真实券商口径）。"""

    model_name: Literal["broker_min5_v1"]
    commission: float
    stamp_duty_rate: float
    transfer_fee_rate: float
    min_commission: float


def build_env_cost_proxy_snapshot(
    *,
    reward_mode_effective: str,
    turnover_penalty_coef: float,
    invalid_action_penalty: float,
    slippage_model: str,
    notes: str,
) -> EnvCostProxySnapshot:
    """构造 env_cost_proxy 快照（Contract First）。

    约束：
    - 当前 RL env 不启用滑点模型，因此 slippage_model 只允许 "none"。
    - 若未来引入滑点，应先扩展本契约（并同步更新契约测试），再改业务代码，避免脑裂。
    """

    sm = (slippage_model or "").strip().lower()
    if sm != "none":
        raise ValueError(
            "当前契约只允许 slippage_model='none'（RL env 尚未启用滑点模型）。"
            f"实际={slippage_model!r}；如需扩展请先更新 cost_assumptions_contract.py"
        )

    return {
        "reward_mode_effective": str(reward_mode_effective),
        "turnover_penalty_coef": float(turnover_penalty_coef),
        "invalid_action_penalty": float(invalid_action_penalty),
        "slippage_model": "none",
        "slippage_model_enabled": False,
        "notes": str(notes),
    }


def build_a_share_rate_only_fee_assumptions() -> AShareRateOnlyFeeAssumptions:
    """构造诊断/历史对照用的 rate-only 费率口径。"""

    return {
        "model_name": "rate_only_min0",
        "commission": 0.00018,
        "stamp_duty_rate": 0.001,
        "transfer_fee_rate": 0.00002,
        "min_commission": 0.0,
    }


def build_a_share_reward_fee_assumptions() -> AShareRewardFeeAssumptions:
    """构造正式 baseline reward 的默认券商口径。"""

    return {
        "model_name": "broker_min5_v1",
        "commission": 0.00018,
        "stamp_duty_rate": 0.001,
        "transfer_fee_rate": 0.00002,
        "min_commission": 5.0,
    }


def estimate_a_share_trade_fee(
    *,
    symbol: str,
    side: str,
    trade_value: float,
    commission: float,
    stamp_duty_rate: float,
    transfer_fee_rate: float,
    min_commission: float,
) -> float:
    """按给定费率/最低佣金估算单笔费用。"""

    value = float(max(0.0, float(trade_value or 0.0)))
    if value <= 0.0:
        return 0.0

    symbol_up = str(symbol or "").upper()
    side_low = str(side or "").strip().lower()
    commission_value = float(value * float(commission))
    if float(min_commission) > 0.0:
        commission_value = float(max(commission_value, float(min_commission)))
    stamp_duty = float(value * float(stamp_duty_rate)) if side_low == "sell" else 0.0
    transfer_fee = float(value * float(transfer_fee_rate)) if "SH" in symbol_up else 0.0
    return float(round(commission_value + stamp_duty + transfer_fee, 4))


def estimate_a_share_trade_fee_rate_only(
    *,
    symbol: str,
    side: str,
    trade_value: float,
    assumptions: AShareRateOnlyFeeAssumptions | None = None,
) -> float:
    """按 A 股 rate-only 口径估算单笔费用。

    规则：
    - 佣金：买卖双边收取；
    - 印花税：仅卖出收取；
    - 过户费：仅沪市收取；
    - 最低佣金固定为 0，避免当前 fractional shares 训练环境被额外放大。
    """

    ass = assumptions or build_a_share_rate_only_fee_assumptions()
    return estimate_a_share_trade_fee(
        symbol=symbol,
        side=side,
        trade_value=trade_value,
        commission=float(ass["commission"]),
        stamp_duty_rate=float(ass["stamp_duty_rate"]),
        transfer_fee_rate=float(ass["transfer_fee_rate"]),
        min_commission=float(ass["min_commission"]),
    )


def estimate_a_share_trade_fee_reward(
    *,
    symbol: str,
    side: str,
    trade_value: float,
    assumptions: AShareRewardFeeAssumptions | None = None,
) -> float:
    """按正式 baseline reward 口径估算单笔费用。"""

    ass = assumptions or build_a_share_reward_fee_assumptions()
    return estimate_a_share_trade_fee(
        symbol=symbol,
        side=side,
        trade_value=trade_value,
        commission=float(ass["commission"]),
        stamp_duty_rate=float(ass["stamp_duty_rate"]),
        transfer_fee_rate=float(ass["transfer_fee_rate"]),
        min_commission=float(ass["min_commission"]),
    )
