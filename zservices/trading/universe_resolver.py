#!/usr/bin/env python3
"""
UniverseResolver - 统一全市场标的解析服务

适配当前项目架构的简化实现。
借鉴333项目的设计思想，但使用当前项目的依赖和架构。
"""

from collections.abc import Iterable
from dataclasses import dataclass
from enum import Enum
from typing import Protocol, cast

from zinfra.logging import get_logger

logger = get_logger(__name__)
JsonDict = dict[str, object]


class _StockPoolFrameLike(Protocol):
    empty: bool

    def iterrows(self) -> Iterable[tuple[object, "_StockRowLike"]]: ...


class _StockRowLike(Protocol):
    def get(self, key: str, default: object = None) -> object: ...

    def __contains__(self, key: object) -> bool: ...


class _StockPoolFullProvider(Protocol):
    def get_all_stocks_full(self) -> _StockPoolFrameLike: ...


class _StockPoolProvider(Protocol):
    def get_stock_pool(self) -> _StockPoolFrameLike: ...


class _StockPoolManagerFactoryLike(Protocol):
    def get_stock_pool_manager(self) -> object: ...


class AssetType(Enum):
    """资产类型枚举"""

    STOCK = "stock"  # A股股票
    INDEX = "index"  # 大盘指数
    FUND = "fund"  # 基金/资金


@dataclass
class AssetInfo:
    """标的资产信息"""

    symbol: str  # 标的代码（如000001.SZ, 000001.SH）
    name: str  # 标的名称
    asset_type: AssetType  # 资产类型
    exchange: str  # 交易所（上交所/深交所）
    list_date: str | None = None  # 上市日期 YYYY-MM-DD
    delist_date: str | None = None  # 退市日期 YYYY-MM-DD
    metadata: JsonDict | None = None  # 额外元数据

    def __post_init__(self) -> None:
        if self.metadata is None:
            self.metadata = {}


class UniverseResolver:
    """统一全市场标的解析服务 - 简化版"""

    # Major indices constants (tests depend on these values)
    MAJOR_INDICES = {
        "000001.SH": {"name": "SSE Composite Index", "exchange": "SSE"},
        "399001.SZ": {"name": "SZSE Component Index", "exchange": "SZSE"},
        "399006.SZ": {"name": "ChiNext Index", "exchange": "SZSE"},
        "000300.SH": {"name": "CSI 300", "exchange": "SSE"},
        "000905.SH": {"name": "CSI 500", "exchange": "SSE"},
        "000852.SH": {"name": "CSI 1000", "exchange": "SSE"},
        "399102.SZ": {"name": "ChiNext Composite", "exchange": "SZSE"},
        "000016.SH": {"name": "SSE 50", "exchange": "SSE"},
    }

    def __init__(
        self,
        config_manager: object | None = None,
        *,
        stock_pool_manager: object | None = None,
        stock_pool_factory: _StockPoolManagerFactoryLike | None = None,
    ) -> None:
        """初始化 Universe Resolver

        Args:
            config_manager: 配置管理器（可选）
        """
        self.config_manager = config_manager
        self._stock_pool_factory = stock_pool_factory
        self.stock_pool_manager: object | None = stock_pool_manager
        if self.stock_pool_manager is None:
            self._init_stock_pool_manager()
        logger.info("UniverseResolver初始化完成（简化版）")

    def _format_date(self, date_value: object | None) -> str | None:
        if not date_value:
            return None
        raw = str(date_value).strip()
        if not raw:
            return None
        if len(raw) == 8 and raw.isdigit():
            return f"{raw[0:4]}-{raw[4:6]}-{raw[6:8]}"
        if len(raw) == 10 and raw[4] == "-" and raw[7] == "-":
            return raw
        return None

    def get_all_stocks(
        self, include_st: bool = True, include_delisted: bool = True
    ) -> list[AssetInfo]:
        """获取全市场A股列表

        Args:
            include_st: 是否包含ST股票
            include_delisted: 是否包含退市整理期股票

        Returns:
            A股标的信息列表
        """
        if self.stock_pool_manager is None:
            logger.error("股票池管理器未初始化")
            return []

        try:
            if hasattr(self.stock_pool_manager, "get_all_stocks_full"):
                stock_pool = cast(_StockPoolFullProvider, self.stock_pool_manager).get_all_stocks_full()
            else:
                stock_pool = cast(_StockPoolProvider, self.stock_pool_manager).get_stock_pool()

            if stock_pool is None or stock_pool.empty:
                logger.warning("获取到的股票池为空")
                return []

            stock_assets = []
            for _, row in stock_pool.iterrows():
                try:
                    symbol = str(
                        row.get("code", row.get("symbol", row.get("ts_code", ""))) or ""
                    ).strip()
                    name = str(row.get("name", "") or "")

                    if not symbol:
                        continue

                    exchange = "SZSE" if symbol.endswith(".SZ") else "SSE"

                    asset = AssetInfo(
                        symbol=symbol,
                        name=name,
                        asset_type=AssetType.STOCK,
                        exchange=exchange,
                        list_date=self._format_date(row.get("list_date")),
                        delist_date=self._format_date(row.get("delist_date")),
                        metadata={
                            k: row.get(k) for k in ("board", "industry", "market_cap") if k in row
                        },
                    )
                    stock_assets.append(asset)
                except (AttributeError, KeyError, TypeError, ValueError) as e:
                    logger.warning("解析股票信息失败: %s", e)
                    continue

            logger.info("获取全市场A股: %s只", len(stock_assets))
            return stock_assets

        except (AttributeError, RuntimeError, TypeError, ValueError) as e:
            logger.error("获取全市场A股列表失败: %s", e, exc_info=True)
            return []

    def get_major_indices(self) -> list[AssetInfo]:
        """获取大盘指数列表"""
        try:
            indices = []
            for symbol, info in self.MAJOR_INDICES.items():
                asset = AssetInfo(
                    symbol=symbol,
                    name=info["name"],
                    asset_type=AssetType.INDEX,
                    exchange=info["exchange"],
                    metadata={"type": "major_index"},
                )
                indices.append(asset)

            logger.info("获取大盘指数: %s个", len(indices))
            return indices
        except (KeyError, TypeError, ValueError) as e:
            logger.error("获取大盘指数失败: %s", e, exc_info=True)
            return []

    def get_symbols_by_type(self, asset_type: AssetType) -> list[str]:
        if asset_type == AssetType.INDEX:
            return list(self.MAJOR_INDICES.keys())
        if asset_type == AssetType.STOCK:
            return [a.symbol for a in self.get_all_stocks()]
        if asset_type == AssetType.FUND:
            return []
        return []

    def get_stock_by_symbol(self, symbol: str) -> AssetInfo | None:
        """Legacy lookup helper used by UI/data diagnostics."""
        normalized = str(symbol or "").strip()
        if not normalized:
            return None
        for asset in self.get_all_stocks():
            if asset.symbol == normalized:
                return asset
        return None

    def get_stocks_by_exchange(self, exchange: str) -> list[AssetInfo]:
        """Return stocks whose exchange matches SSE/SZSE or legacy SH/SZ aliases."""
        normalized = str(exchange or "").strip().upper()
        if not normalized:
            return self.get_all_stocks()
        alias_map = {"SH": "SSE", "SZ": "SZSE"}
        expected = alias_map.get(normalized, normalized)
        return [asset for asset in self.get_all_stocks() if str(asset.exchange).upper() == expected]

    def resolve(self, asset_type: AssetType | str | None = None) -> list[AssetInfo]:
        """Legacy contract entrypoint: resolve a universe for a given asset type.

        - None / 'stock' / AssetType.STOCK -> all stocks
        - 'index' / AssetType.INDEX -> major indices
        - 'fund' / AssetType.FUND -> empty (not implemented)
        """
        if asset_type is None:
            return self.get_all_stocks()

        if isinstance(asset_type, str):
            normalized = asset_type.strip().lower()
            if normalized in ("stock", "stocks"):
                asset_type = AssetType.STOCK
            elif normalized in ("index", "indices"):
                asset_type = AssetType.INDEX
            elif normalized in ("fund", "funds"):
                asset_type = AssetType.FUND
            else:
                return []

        if asset_type == AssetType.STOCK:
            return self.get_all_stocks()
        if asset_type == AssetType.INDEX:
            return self.get_major_indices()
        if asset_type == AssetType.FUND:
            return []
        return []

    def _get_asset_info(self, symbol: str) -> AssetInfo | None:
        if symbol in self.MAJOR_INDICES:
            info = self.MAJOR_INDICES[symbol]
            return AssetInfo(
                symbol=symbol,
                name=info["name"],
                asset_type=AssetType.INDEX,
                exchange=info["exchange"],
                metadata={"type": "major_index"},
            )
        for asset in self.get_all_stocks():
            if asset.symbol == symbol:
                return asset
        return None

    def clip_time_window_by_asset_lifecycle(
        self, symbol: str, start_date: str, end_date: str
    ) -> tuple[str, str]:
        asset = self._get_asset_info(symbol)
        if asset is None:
            return start_date, end_date
        start = max(start_date, asset.list_date) if asset.list_date else start_date
        end = min(end_date, asset.delist_date) if asset.delist_date else end_date
        return start, end

    def get_asset_count_summary(self) -> dict[str, int]:
        stocks = self.get_all_stocks()
        indices = self.get_major_indices()
        st_stocks = sum(1 for a in stocks if (a.name or "").startswith("*ST"))
        delisted_stocks = sum(1 for a in stocks if a.delist_date is not None)
        normal_stocks = len(stocks) - st_stocks - delisted_stocks
        return {
            "total_stocks": len(stocks),
            "st_stocks": st_stocks,
            "delisted_stocks": delisted_stocks,
            "normal_stocks": normal_stocks,
            "major_indices": len(indices),
            "total_assets": len(stocks) + len(indices),
        }

    def get_index_symbols(self) -> list[str]:
        """获取指数代码列表（便捷方法）"""
        return list(self.MAJOR_INDICES.keys())

    def _init_stock_pool_manager(self) -> None:
        """初始化股票池管理器"""
        try:
            factory = self._get_stock_pool_factory()
            self.stock_pool_manager = factory.get_stock_pool_manager()
            logger.info("股票池管理器初始化成功")

        except (ImportError, AttributeError, RuntimeError, TypeError, ValueError) as e:
            logger.error("初始化股票池管理器失败: %s", e, exc_info=True)
            self.stock_pool_manager = None

    def _get_stock_pool_factory(self) -> _StockPoolManagerFactoryLike:
        if self._stock_pool_factory is not None:
            return self._stock_pool_factory

        from trad_data.stock_pool_factory import get_stock_pool_manager_factory

        return get_stock_pool_manager_factory()


def get_universe_resolver(config_manager: object | None = None) -> UniverseResolver:
    """Compatibility factory for callers that still import the legacy helper."""
    return UniverseResolver(config_manager)
