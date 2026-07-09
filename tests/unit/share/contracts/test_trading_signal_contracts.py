"""
文件路径：tests/unit/share/contracts/test_trading_signal_contracts.py
文件名：test_trading_signal_contracts.py
文件职责：保护交易信号转订单共享契约入口，并防止 zinfra 旧入口回流。
"""

from __future__ import annotations

import ast
from pathlib import Path

import zinfra.persistence.structures as legacy_structures
from share.contracts import (
    MarketSnapshot,
    MarketSnapshotRow,
    MarketSnapshotValue,
    OrderRequest,
    OrderSide,
    Signal,
)
from share.contracts.trading_signal_contracts import (
    MarketSnapshot as DirectMarketSnapshot,
    MarketSnapshotRow as DirectMarketSnapshotRow,
    MarketSnapshotValue as DirectMarketSnapshotValue,
    OrderRequest as DirectOrderRequest,
    OrderSide as DirectOrderSide,
    Signal as DirectSignal,
)


def test_trading_signal_contracts_are_exported_from_share_contracts() -> None:
    assert Signal is DirectSignal
    assert OrderRequest is DirectOrderRequest
    assert OrderSide is DirectOrderSide
    assert MarketSnapshot is DirectMarketSnapshot
    assert MarketSnapshotRow is DirectMarketSnapshotRow
    assert MarketSnapshotValue is DirectMarketSnapshotValue


def test_zinfra_structures_no_longer_reexports_trading_signal_contracts() -> None:
    assert not hasattr(legacy_structures, "Signal")
    assert not hasattr(legacy_structures, "OrderRequest")
    assert not hasattr(legacy_structures, "OrderSide")


def test_trading_signal_contracts_keep_minimal_order_semantics() -> None:
    signal = Signal(symbol="000001.SZ", target_position=0.25, signal_source="unit")
    order = OrderRequest(asset_id=signal.symbol, side=OrderSide.BUY, quantity=100)
    row: MarketSnapshotRow = {"last_price": 10.5, "close": 10.5}
    snapshot: MarketSnapshot = {signal.symbol: row}

    assert signal.symbol == "000001.SZ"
    assert signal.target_position == 0.25
    assert order.asset_id == "000001.SZ"
    assert order.side is OrderSide.BUY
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
