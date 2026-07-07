"""
文件路径：zservices/trading/trading_plan_offline_evaluation_service_modules/trading_plan_offline_evaluation_service_policy_tuning_support.py
文件名：trading_plan_offline_evaluation_service_policy_tuning_support.py
文件职责：
- 从 trading_plan_offline_evaluation_service.py 拆分：policy_tuning 相关的轻量配置与小工具函数实现；
- 主文件保持稳定入口（thin wrapper），本模块仅被主文件调用/导入。
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

JsonDict = dict[str, object]


@dataclass(frozen=True)
class TradingPolicyTuningConfig:
    horizon_trading_days: int = 60
    # fix-RL-1 Phase 1.6：
    # RootCause 已证明“资金使用效率偏低/压仓”是主要瓶颈之一。
    # 这里扩展 tuning 网格，覆盖“更敢买/更少留现金/更容易入场”的方向，
    # 用事实对照来判断是否能更赚钱（仍由回撤/换手惩罚兜底）。
    #
    # 证据（facts，2026-03-05 多窗口 probe）：
    # - 更激进网格（-10/-5/0 的 cash_shift，1.0/1.2/1.4 的 turnover_scale，-0.06/-0.03/0 的 entry_delta_shift）
    #   在 52 个 window_end 上表现为“平均更赚钱”，但回撤均值会略变差；
    # - 为保持高性价比：默认网格继续保持 27 候选，但把搜索中心向“更敢买”方向平移。
    cash_shift_options: tuple[float, ...] = (-0.10, -0.05, 0.0)
    turnover_scale_options: tuple[float, ...] = (1.0, 1.2, 1.4)
    entry_delta_shift_options: tuple[float, ...] = (-0.06, -0.03, 0.0)
    drawdown_penalty: float = 0.5
    turnover_penalty: float = 0.02
    max_candidates: int = 27


def avg_nav(portfolio_history: Sequence[Mapping[str, object]]) -> float | None:
    vals: list[float] = []
    for row in portfolio_history or []:
        if not isinstance(row, dict):
            continue
        try:
            vals.append(float(row.get("portfolio_value") or 0.0))
        except (TypeError, ValueError, OverflowError):
            continue
    vals = [v for v in vals if v > 0.0]
    if not vals:
        return None
    return float(sum(vals) / float(len(vals)))


def try_load_trading_policy_config_ssot(
    *,
    read_json_dict: Callable[[Path], Mapping[str, object] | None],
) -> JsonDict:
    p = Path("config") / "system" / "trading_policy_config.json"
    raw = read_json_dict(p)
    if isinstance(raw, dict) and raw:
        return {str(key): value for key, value in raw.items()}
    # Keep a deterministic fallback aligned with trading_policy_service.py
    return {
        "schema_version": 1,
        "policy_version": "tp_policy_v1_formal_20260522",
        "turnover_definition": "daily_turnover = trade_value / nav",
        "risk_level_defaults": {
            "low": {
                "target_cash_ratio": 0.0,
                "max_daily_turnover_buy": 0.20,
                "max_daily_turnover_sell": 0.25,
                "entry_delta_score": 0.0,
            },
            "medium": {
                "target_cash_ratio": 0.10,
                "max_daily_turnover_buy": 0.15,
                "max_daily_turnover_sell": 0.20,
                "entry_delta_score": 0.01,
            },
            "high": {
                "target_cash_ratio": 0.25,
                "max_daily_turnover_buy": 0.10,
                "max_daily_turnover_sell": 0.15,
                "entry_delta_score": 0.04,
            },
        },
        "take_profit_ladder": [
            {"profit_pct": 0.15, "sell_fraction": 0.3333333333},
            {"profit_pct": 0.30, "sell_fraction": 0.5},
        ],
    }
