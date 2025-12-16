#!/usr/bin/env python3
"""
UniverseResolver - 统一全市场标的解析服务

适配当前项目架构的简化实现。
借鉴333项目的设计思想，但使用当前项目的依赖和架构。
"""

import logging
from dataclasses import dataclass
from enum import Enum
from typing import Any

logger = logging.getLogger(__name__)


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
    metadata: dict[str, Any] | None = None  # 额外元数据

    def __post_init__(self):
        if self.metadata is None:
            self.metadata = {}


class UniverseResolver:
    """统一全市场标的解析服务 - 简化版"""

    # 大盘指数常量定义
    MAJOR_INDICES = {
        "000001.SH": {"name": "上证指数", "exchange": "上交所"},
        "399001.SZ": {"name": "深证成指", "exchange": "深交所"},
        "399006.SZ": {"name": "创业板指", "exchange": "深交所"},
        "000300.SH": {"name": "沪深300", "exchange": "上交所"},
        "000905.SH": {"name": "中证500", "exchange": "上交所"},
        "000852.SH": {"name": "中证1000", "exchange": "上交所"},
        "399102.SZ": {"name": "创业板综", "exchange": "深交所"},
        "000016.SH": {"name": "上证50", "exchange": "上交所"},
    }

    def __init__(self, config_manager=None):
        """初始化 Universe Resolver

        Args:
            config_manager: 配置管理器（可选）
        """
        self.config_manager = config_manager
        self.stock_pool_manager = None
        logger.info("UniverseResolver初始化完成（简化版）")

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
            self._init_stock_pool_manager()

        if self.stock_pool_manager is None:
            logger.error("股票池管理器未初始化")
            return []

        try:
            # 获取股票池数据
            stock_pool = self.stock_pool_manager.get_stock_pool(lightweight=True)

            if stock_pool.empty:
                logger.warning("获取到的股票池为空")
                return []

            stock_assets = []
            for _, row in stock_pool.iterrows():
                try:
                    symbol = row.get("symbol", row.get("ts_code", ""))
                    name = row.get("name", "")

                    if not symbol:
                        continue

                    # 判断交易所
                    exchange = "深交所" if symbol.endswith(".SZ") else "上交所"

                    asset = AssetInfo(
                        symbol=symbol,
                        name=name,
                        asset_type=AssetType.STOCK,
                        exchange=exchange,
                        list_date=None,  # 简化实现，不获取上市日期
                        delist_date=None,
                        metadata={},
                    )
                    stock_assets.append(asset)
                except Exception as e:
                    logger.warning(f"解析股票信息失败: {e}")
                    continue

            logger.info(f"获取全市场A股: {len(stock_assets)}只")
            return stock_assets

        except Exception as e:
            logger.error(f"获取全市场A股列表失败: {e}", exc_info=True)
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

            logger.info(f"获取大盘指数: {len(indices)}个")
            return indices
        except Exception as e:
            logger.error(f"获取大盘指数失败: {e}", exc_info=True)
            return []

    def get_index_symbols(self) -> list[str]:
        """获取指数代码列表（便捷方法）"""
        return list(self.MAJOR_INDICES.keys())

    def _init_stock_pool_manager(self):
        """初始化股票池管理器"""
        try:
            from trad_data.stock_pool_factory import StockPoolManagerFactory

            factory = StockPoolManagerFactory.get_instance()
            self.stock_pool_manager = factory.get_stock_pool_manager()
            logger.info("股票池管理器初始化成功")

        except Exception as e:
            logger.error(f"初始化股票池管理器失败: {e}", exc_info=True)
            self.stock_pool_manager = None


# 全局单例实例
_universe_resolver_instance: UniverseResolver | None = None


def get_universe_resolver(config_manager=None) -> UniverseResolver:
    """获取Universe Resolver单例"""
    global _universe_resolver_instance
    if _universe_resolver_instance is None:
        _universe_resolver_instance = UniverseResolver(config_manager)
    return _universe_resolver_instance
