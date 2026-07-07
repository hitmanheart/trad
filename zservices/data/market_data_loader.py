"""Market data loader helpers for scheduler.

该模块提供最小的"行情快照"加载能力，供 DataUpdateScheduler 在选股时使用。
设计目标：
- 尽量依赖已存在的 UnifiedDataManager API（若注入了 data_manager）；
- 输出 pandas DataFrame（StockSelector 兼容），并包含 symbol 列；
- 数据缺失时 fail-fast（抛异常），由上层任务决定是否兜底。
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    import pandas as pd

JsonDict = dict[str, object]


class _MarketDataManager(Protocol):
    def get_stock_data(
        self,
        symbol: str,
        *,
        start_date: str,
        end_date: str,
        with_indicators: bool,
    ) -> "pd.DataFrame": ...


def _json_dict(value: object) -> JsonDict:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}


def load_equity_market_snapshot(
    *,
    as_of_date: str,
    universe: list[str],
    data_manager: _MarketDataManager,
) -> "pd.DataFrame":
    """加载指定 universe 在 as_of_date 的一行行情快照（按 symbol 聚合）。

    Returns:
        pandas.DataFrame: 每行一个 symbol，至少包含列 `symbol`。
    """
    if not as_of_date:
        raise ValueError("as_of_date is required")
    if not universe:
        raise ValueError("universe is required")
    if data_manager is None:
        raise ValueError("data_manager is required")

    try:
        import pandas as pd
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError("pandas is required for market snapshot loading") from exc

    rows: list[JsonDict] = []
    errors: list[str] = []

    for symbol in universe:
        try:
            df = data_manager.get_stock_data(
                str(symbol),
                start_date=str(as_of_date),
                end_date=str(as_of_date),
                with_indicators=False,
            )
        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as exc:
            errors.append(f"{symbol}: {exc}")
            continue

        if df is None or getattr(df, "empty", True):
            continue

        try:
            last_row = _json_dict(df.iloc[-1].to_dict())
        except (IndexError, TypeError, ValueError, AttributeError) as exc:
            errors.append(f"{symbol}: {exc}")
            continue

        last_row["symbol"] = str(symbol)
        rows.append(last_row)

    if not rows:
        detail = "; ".join(errors[:5])
        raise RuntimeError(f"no market snapshot rows loaded (errors: {detail})")

    snapshot = pd.DataFrame(rows)
    if "symbol" not in snapshot.columns:
        snapshot["symbol"] = [str(s) for s in universe[: len(snapshot)]]
    return snapshot
