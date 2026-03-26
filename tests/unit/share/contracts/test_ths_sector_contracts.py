"""
文件路径：tests/unit/share/contracts/test_ths_sector_contracts.py
文件职责：
- 合约测试（Contract Test）：THS 板块 SSOT 契约字段名是否与预期一致（避免口径漂移）。
"""

from __future__ import annotations

from share.contracts.market_env_contracts import (
    ThsSectorDailyContract,
    ThsSectorIndexContract,
    ThsSectorMemberContract,
)


def test_ths_sector_daily_contract_fields_are_stable() -> None:
    keys = set(ThsSectorDailyContract.__annotations__.keys())
    # Load-bearing SSOT fields (tushare ths_daily)
    assert {"ts_code", "trade_date", "open", "high", "low", "close"}.issubset(keys)
    assert "pct_change" in keys
    assert "vol" in keys


def test_ths_sector_index_contract_fields_are_stable() -> None:
    keys = set(ThsSectorIndexContract.__annotations__.keys())
    assert {"ts_code", "name"}.issubset(keys)
    assert "type" in keys


def test_ths_sector_member_contract_fields_are_stable() -> None:
    keys = set(ThsSectorMemberContract.__annotations__.keys())
    assert {"ts_code", "con_code"}.issubset(keys)
    assert "is_new" in keys
