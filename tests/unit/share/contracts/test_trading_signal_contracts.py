"""
文件路径：tests/unit/share/contracts/test_trading_signal_contracts.py
文件名：test_trading_signal_contracts.py
文件职责：保护交易信号转订单共享契约入口，并防止 zinfra 旧入口回流。
"""

from __future__ import annotations

import ast
import math
from pathlib import Path

import pytest

import zinfra.persistence.structures as legacy_structures
from share.contracts.trading_signal_contracts import (
    MarketSnapshot as DirectMarketSnapshot,
    MarketSnapshotRow as DirectMarketSnapshotRow,
    OrderRequest as DirectOrderRequest,
    OrderSide as DirectOrderSide,
    Signal as DirectSignal,
    get_buy_quantity_rule,
)


@pytest.mark.parametrize("symbol", ["688001.SH", "689009.SH", "688001", "688001.sh"])
def test_star_buy_minimum_is_separate_from_increment(symbol: str) -> None:
    rule = get_buy_quantity_rule(symbol)
    assert (rule.minimum, rule.increment) == (200, 1)
    for quantity in (0, 1, 100, 199, -200, math.nan, math.inf, -math.inf, True):
        assert rule.floor(quantity) == 0
        assert not rule.is_valid(quantity)
    for quantity in (200, 201, 299, 300):
        assert rule.floor(quantity) == quantity
        assert rule.is_valid(quantity)
    assert rule.floor(201.9) == 201
    assert not rule.is_valid(201.9)


@pytest.mark.parametrize("symbol", ["000001.SZ", "600000.SH", "300001.SZ", "688001.SZ", "", "bad"])
def test_other_buy_quantity_rules_keep_existing_hundred_share_increment(symbol: str) -> None:
    rule = get_buy_quantity_rule(symbol)
    assert (rule.minimum, rule.increment) == (100, 100)
    assert rule.floor(99.9) == 0
    assert rule.floor(201) == 200
    assert not rule.is_valid(201)
    assert rule.is_valid(100)
    assert rule.is_valid(200)


def test_zinfra_structures_no_longer_reexports_trading_signal_contracts() -> None:
    assert not hasattr(legacy_structures, "Signal")
    assert not hasattr(legacy_structures, "OrderRequest")
    assert not hasattr(legacy_structures, "OrderSide")


def test_trading_signal_contracts_keep_minimal_order_semantics() -> None:
    signal = DirectSignal(symbol="000001.SZ", target_position=0.25, signal_source="unit")
    order = DirectOrderRequest(asset_id=signal.symbol, side=DirectOrderSide.BUY, quantity=100)
    row: DirectMarketSnapshotRow = {"last_price": 10.5, "close": 10.5}
    snapshot: DirectMarketSnapshot = {signal.symbol: row}

    assert signal.symbol == "000001.SZ"
    assert signal.target_position == 0.25
    assert order.asset_id == "000001.SZ"
    assert order.side is DirectOrderSide.BUY
    assert order.quantity == 100
    assert snapshot[signal.symbol]["last_price"] == 10.5


def test_production_code_does_not_import_trading_signal_contracts_from_zinfra() -> None:
    root = Path(__file__).resolve().parents[4]
    forbidden_names = {"OrderRequest", "OrderSide", "Signal"}
    scan_roots = [
        root / "share",
        root / "backtest",
        root / "strategies",
        root / "tools",
        root / "zcore",
        root / "zservices",
        root / "zui",
    ]

    violations: list[str] = []
    for scan_root in scan_roots:
        if not scan_root.exists():
            continue
        for path in sorted(scan_root.rglob("*.py")):
            text = path.read_text(encoding="utf-8", errors="ignore")
            if "zinfra.persistence.structures" not in text:
                continue
            tree = ast.parse(text, filename=str(path))
            relative_path = path.relative_to(root).as_posix()
            for node in ast.walk(tree):
                if not isinstance(node, ast.ImportFrom):
                    continue
                if node.module != "zinfra.persistence.structures":
                    continue
                imported_names = {alias.name for alias in node.names}
                blocked = sorted(imported_names & forbidden_names)
                if blocked:
                    violations.append(f"{relative_path}: {', '.join(blocked)}")

    assert violations == []
