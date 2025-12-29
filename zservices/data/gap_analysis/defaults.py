"""
文件路径：zservices/data/gap_analysis/defaults.py
文件名：defaults.py
主要职责：GapAnalysisService 的默认门控阈值与估算参数（集中管理）。
"""

from __future__ import annotations

from typing import TypedDict

DEFAULT_GATE_THRESHOLDS: dict[str, int] = {
    # ✅ Phase 2.3: 调整为更合理的阈值，避免夸张的预估被Pass
    "max_gaps_warn": 500,      # 降低：500个缺口就应该警告
    "max_gaps_block": 2000,    # 降低：2000个缺口阻塞（原5000太高）
    "max_time_warn_minutes": 30,   # 降低：30分钟警告（原60）
    "max_time_block_minutes": 120,  # 降低：2小时阻塞（原3小时）
    "max_volume_warn_mb": 512,      # 降低：512MB警告（原1GB）
    "max_volume_block_mb": 2048,    # 降低：2GB阻塞（原5GB）
    "max_symbol_gap_days_warn": 180,   # 降低：半年警告（原1年）
    "max_symbol_gap_days_block": 730,  # 降低：2年阻塞（原3年）
}

class _EstimationParams(TypedDict, total=False):
    kb_per_trading_day: int
    seconds_per_trading_day: float
    update_frequency: str


DEFAULT_ESTIMATION_PARAMS: dict[str, _EstimationParams] = {
    # ✅ Phase 3.1: 差异化估算参数（基于10种数据类型的实际特征）
    "stock": {
        "kb_per_trading_day": 50,    # 股票日线：OHLCV + 基础字段
        "seconds_per_trading_day": 2,
    },
    "fund_data": {
        "kb_per_trading_day": 30,    # 基金数据：字段较少
        "seconds_per_trading_day": 1,
    },
    "index": {
        "kb_per_trading_day": 20,    # 指数：数量少，字段简单
        "seconds_per_trading_day": 1,
    },
    # ✅ 新增：技术指标类（数据量大）
    "stock_technical": {
        "kb_per_trading_day": 100,   # 技术指标：多列指标数据
        "seconds_per_trading_day": 3,
    },
    # ✅ 新增：资金流类（中等）
    "money_flow": {
        "kb_per_trading_day": 40,    # 龙虎榜/资金流：中等大小
        "seconds_per_trading_day": 2,
    },
    # ✅ 新增：基本面类（变化慢，按季度/年度更新）
    "fundamental": {
        "kb_per_trading_day": 15,    # 基本面：变化慢，数据量小
        "seconds_per_trading_day": 1,
        "update_frequency": "quarterly",  # 季度更新
    },
    # ✅ 新增：基本信息类（几乎不变）
    "basic_info": {
        "kb_per_trading_day": 5,     # 股票基本信息：几乎不变
        "seconds_per_trading_day": 0.5,
        "update_frequency": "rare",   # 很少更新
    },
}


def _clone_default_gate_thresholds() -> dict[str, int]:
    """Return a shallow copy of the default gate thresholds."""
    return DEFAULT_GATE_THRESHOLDS.copy()


def _clone_default_estimation_params() -> dict[str, _EstimationParams]:
    """Return a copy of the default estimation parameters."""
    return {category: params.copy() for category, params in DEFAULT_ESTIMATION_PARAMS.items()}
