"""
文件路径：tests/unit/test_share_types_trader_type_ssot.py
文件名：test_share_types_trader_type_ssot.py
主要功能/职责：回归测试：share.types.TraderType 必须指向“团队角色”枚举（stable/trend/opportunistic/explorer）。
"""

from __future__ import annotations


def test_share_types_trader_type_is_business_trader_role() -> None:
    from share.types import TraderType as PublicTraderType
    from share.types.business_types import TraderType as BusinessTraderType

    # The public unified import surface must match the canonical business TraderType.
    assert PublicTraderType is BusinessTraderType

    # Ensure it is the "role" enum (stable/trend/...) rather than a risk profile enum.
    assert BusinessTraderType.STABLE.value == "stable"
    assert BusinessTraderType.TREND.value == "trend"
    assert BusinessTraderType.OPPORTUNISTIC.value == "opportunistic"
    assert BusinessTraderType.EXPLORER.value == "explorer"
