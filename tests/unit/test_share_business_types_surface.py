"""
文件路径：tests/unit/test_share_business_types_surface.py
文件名：test_share_business_types_surface.py
主要功能/职责：约束 share.types.business_types 只保留当前正式高层业务枚举，防止历史泛枚举回流。
"""

from __future__ import annotations

import share.types.business_types as business_types


def test_business_types_only_keeps_formal_high_level_enums() -> None:
    assert hasattr(business_types, "StrategyStatus")
    assert hasattr(business_types, "StrategyType")
    assert hasattr(business_types, "TraderType")

    retired_names = [
        "OrderType",
        "TimeInForce",
        "OrderStatus",
        "MarketEnvironment",
        "MarketPhase",
        "ExpertType",
        "ActionType",
        "DownloadMode",
        "DataTypeEnum",
        "NewsType",
        "ValidationLevel",
        "ContractStatus",
    ]
    for name in retired_names:
        assert not hasattr(business_types, name), f"{name} 不应回流到 business_types.py"
