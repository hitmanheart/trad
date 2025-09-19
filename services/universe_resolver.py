#!/usr/bin/env python3
"""
UniverseResolver - 统一全市场标的解析服务

设计目标：
1. 统一股票、资金、指数数据的标的范围解析
2. 提供标准化的全市场A股列表（含ST、退市整理期）
3. 集成大盘指数常量定义和获取逻辑
4. 为UI与服务层提供一致的标的集合
5. 支持退市感知的时间窗口裁剪

核心功能：
- 全市场A股标的获取（基于StockPoolManager）
- 大盘指数列表定义和获取
- 标的元数据统一格式化
- 时间窗口与标的生命周期的交集计算
"""

import sys
from dataclasses import dataclass
from enum import Enum
from typing import Any

# 确保项目根目录在 sys.path 中
sys.path.insert(0, "/app")

import pandas as pd

from cache.index.index_list_cache import IndexListCache
from core.base.unified_base_manager import UnifiedBaseManager
from core.logging.log_config import get_logger
from trad_data.stock_pool_manager import StockPoolManager
from utils.error_handler import error_handler

logger = get_logger(__name__)


class AssetType(Enum):
    """资产类型枚举"""

    STOCK = "stock"  # A股股票
    INDEX = "index"  # 大盘指数


@dataclass
class AssetInfo:
    """标的资产信息"""

    symbol: str  # 标的代码（如000001.SZ, 000001.SH）
    name: str  # 标的名称
    asset_type: AssetType  # 资产类型
    exchange: str  # 交易所（上交所/深交所）
    list_date: str | None = None  # 上市日期 YYYY-MM-DD
    delist_date: str | None = None  # 退市日期 YYYY-MM-DD
    metadata: dict[str, Any] = None  # 额外元数据

    def __post_init__(self):
        if self.metadata is None:
            self.metadata = {}


class UniverseResolver(UnifiedBaseManager):
    """统一全市场标的解析服务"""

    # 大盘指数常量定义
    MAJOR_INDICES = {
        "000001.SH": {"name": "上证指数", "exchange": "上交所"},
        "399001.SZ": {"name": "深证成指", "exchange": "深交所"},
        "399006.SZ": {"name": "创业板指", "exchange": "深交所"},
        "000300.SH": {"name": "沪深300", "exchange": "上交所"},
        "000905.SH": {"name": "中证500", "exchange": "上交所"},
        "000852.SH": {"name": "中证1000", "exchange": "上交所"},
        "399102.SZ": {"name": "创业板综", "exchange": "深交所"},
    }

    def __init__(self, config_manager=None, stock_pool_manager=None):
        # 先初始化属性，避免在_initialize中访问未定义的属性
        self.config_manager = config_manager
        self.stock_pool_manager = stock_pool_manager
        self.index_list_cache = None

        # 添加UniverseResolver级别的缓存
        self._stocks_cache = None
        self._stocks_cache_timestamp = None
        self._stocks_cache_ttl = 300  # 5分钟缓存

        # 调用父类初始化，会触发_initialize方法
        super().__init__()

    def _initialize(self, **kwargs):
        """实现抽象基类的初始化方法"""
        # 从kwargs中获取参数
        config_manager = kwargs.get("config_manager", self.config_manager)
        stock_pool_manager = kwargs.get("stock_pool_manager", self.stock_pool_manager)

        self.config_manager = config_manager
        self.stock_pool_manager = stock_pool_manager

        # 初始化指数列表缓存
        self.index_list_cache = IndexListCache()

        # 延迟初始化StockPoolManager
        if self.stock_pool_manager is None:
            self._init_stock_pool_manager()

    def _init_stock_pool_manager(self):
        """初始化股票池管理器"""
        try:
            from config.unified_config import UnifiedConfigManager
            from core.data_manager_factory import get_loader
            from core.data_source_helper import get_preferred_data_source

            if self.config_manager is None:
                self.config_manager = UnifiedConfigManager()

            self.stock_pool_manager = StockPoolManager(self.config_manager)

            # 设置data_loader
            # 从配置中获取首选数据源，避免硬编码
            preferred_source = get_preferred_data_source("stock_basic")
            data_loader = get_loader(singleton=True, source=preferred_source)
            logger.info(f"UniverseResolver使用数据源: {preferred_source}")
            self.stock_pool_manager.set_data_loader(data_loader)

        except Exception as e:
            self.logger.error(f"初始化股票池管理器失败: {e}")
            self.stock_pool_manager = None

    @error_handler
    def get_all_stocks(
        self, include_st: bool = True, include_delisted: bool = True
    ) -> list[AssetInfo]:
        """获取全市场A股列表（带缓存）

        Args:
            include_st: 是否包含ST股票
            include_delisted: 是否包含退市整理期股票

        Returns:
            List[AssetInfo]: A股标的信息列表
        """
        if self.stock_pool_manager is None:
            self.logger.error("股票池管理器未初始化")
            return []

        try:
            # 检查缓存是否有效
            cache_key = f"stocks_{include_st}_{include_delisted}"
            if self._is_stocks_cache_valid(cache_key):
                self.logger.debug("使用UniverseResolver缓存的股票数据")
                return self._stocks_cache[cache_key]

            # 获取全市场股票数据
            all_stocks_df = self.stock_pool_manager.get_all_stocks_full()

            if all_stocks_df.empty:
                self.logger.warning("获取到的全市场股票列表为空")
                return []

            stock_assets = []

            for _, row in all_stocks_df.iterrows():
                # 提取股票代码
                symbol = row.get("code", row.get("symbol", ""))
                if not symbol:
                    continue

                # ST股票过滤
                name = row.get("name", "")
                if not include_st and ("ST" in name or "*ST" in name):
                    continue

                # 退市股票过滤（基于退市日期或状态）
                delist_date = row.get("delist_date")
                if not include_delisted and delist_date and delist_date != "":
                    # 如果有退市日期且不包含退市股票，跳过
                    try:
                        delist_dt = pd.to_datetime(delist_date)
                        if delist_dt <= pd.Timestamp.now():
                            continue
                    except Exception as e:
                        self.logger.warning(f"退市日期解析失败: {delist_date}, 错误: {e}")
                        # 出于谨慎考虑，如果无法解析退市日期，仍然包含该股票
                        pass

                # 确定交易所
                if symbol.endswith(".SZ"):
                    exchange = "深交所"
                elif symbol.endswith(".SH"):
                    exchange = "上交所"
                else:
                    # 根据代码前缀推断
                    code_prefix = symbol[:3] if len(symbol) >= 3 else symbol
                    if code_prefix in ["000", "002", "300"]:
                        exchange = "深交所"
                        if not symbol.endswith(".SZ"):
                            symbol = f"{symbol.split('.')[0]}.SZ"
                    elif code_prefix in ["600", "601", "603", "688"]:
                        exchange = "上交所"
                        if not symbol.endswith(".SH"):
                            symbol = f"{symbol.split('.')[0]}.SH"
                    else:
                        exchange = "未知"

                # 格式化日期
                list_date = self._format_date(row.get("list_date"))
                delist_date = self._format_date(row.get("delist_date"))

                asset_info = AssetInfo(
                    symbol=symbol,
                    name=name,
                    asset_type=AssetType.STOCK,
                    exchange=exchange,
                    list_date=list_date,
                    delist_date=delist_date,
                    metadata={
                        "board": row.get("board", ""),
                        "industry": row.get("industry", ""),
                        "market_cap": row.get("market_cap"),
                        "raw_data": dict(row),
                    },
                )

                stock_assets.append(asset_info)

            # 保存到缓存
            self._save_stocks_to_cache(cache_key, stock_assets)

            self.logger.info(f"获取到{len(stock_assets)}只A股标的")
            return stock_assets

        except Exception as e:
            self.logger.error(f"获取全市场股票列表失败: {e}")
            return []

    @error_handler
    def get_major_indices(self) -> list[AssetInfo]:
        """获取大盘指数列表

        Returns:
            List[AssetInfo]: 大盘指数信息列表
        """
        index_assets = []

        for symbol, info in self.MAJOR_INDICES.items():
            asset_info = AssetInfo(
                symbol=symbol,
                name=info["name"],
                asset_type=AssetType.INDEX,
                exchange=info["exchange"],
                list_date=None,  # 指数通常没有明确的上市日期
                delist_date=None,
                metadata={
                    "is_major_index": True,
                    "category": "broad_market",  # 大盘指数
                },
            )
            index_assets.append(asset_info)

        self.logger.info(f"获取到{len(index_assets)}个大盘指数")
        return index_assets

    def get_major_indices_cached(self) -> list[AssetInfo]:
        """
        获取大盘指数列表（带缓存）

        Returns:
            List[AssetInfo]: 大盘指数信息列表
        """
        try:
            # 尝试从缓存获取
            cached_data = self.index_list_cache.get_cached_index_list()
            if cached_data:
                # 将缓存数据转换为AssetInfo对象
                index_assets = []
                for item in cached_data:
                    asset_info = AssetInfo(
                        symbol=item["symbol"],
                        name=item["name"],
                        asset_type=AssetType.INDEX,
                        exchange=item["exchange"],
                        list_date=item.get("list_date"),
                        delist_date=item.get("delist_date"),
                        metadata=item.get("metadata", {}),
                    )
                    index_assets.append(asset_info)

                self.logger.info(f"从缓存获取到{len(index_assets)}个大盘指数")
                return index_assets

            # 缓存未命中，获取最新数据
            index_assets = self.get_major_indices()

            # 转换为可序列化的格式并保存到缓存
            cache_data = []
            for asset in index_assets:
                cache_item = {
                    "symbol": asset.symbol,
                    "name": asset.name,
                    "exchange": asset.exchange,
                    "list_date": asset.list_date,
                    "delist_date": asset.delist_date,
                    "metadata": asset.metadata or {},
                }
                cache_data.append(cache_item)

            # 保存到缓存
            self.index_list_cache.save_index_list_to_cache(cache_data)

            return index_assets

        except Exception as e:
            self.logger.error(f"获取缓存指数列表失败: {e}")
            # 降级到直接获取
            return self.get_major_indices()

    @error_handler
    def get_all_assets(
        self,
        include_stocks: bool = True,
        include_indices: bool = True,
        include_st: bool = True,
        include_delisted: bool = True,
    ) -> list[AssetInfo]:
        """获取全部资产列表（股票+指数）

        Args:
            include_stocks: 是否包含股票
            include_indices: 是否包含指数
            include_st: 是否包含ST股票
            include_delisted: 是否包含退市股票

        Returns:
            List[AssetInfo]: 全部资产信息列表
        """
        all_assets = []

        if include_stocks:
            stocks = self.get_all_stocks(include_st=include_st, include_delisted=include_delisted)
            all_assets.extend(stocks)

        if include_indices:
            indices = self.get_major_indices()
            all_assets.extend(indices)

        self.logger.info(f"获取到全部{len(all_assets)}个资产标的")
        return all_assets

    @error_handler
    def get_symbols_by_type(self, asset_type: AssetType, **kwargs) -> list[str]:
        """按资产类型获取标的代码列表

        Args:
            asset_type: 资产类型
            **kwargs: 其他过滤参数

        Returns:
            List[str]: 标的代码列表

        Raises:
            ValueError: 当股票基础信息获取失败或股票池为空时
        """
        if asset_type == AssetType.STOCK:
            assets = self.get_all_stocks(**kwargs)
            # 增加股票基础信息有效性检查
            if not assets:
                error_msg = "股票基础信息获取失败或股票池为空，无法进行缺口分析"
                self.logger.error(error_msg)
                raise ValueError(error_msg)
        elif asset_type == AssetType.INDEX:
            assets = self.get_major_indices()
        else:
            self.logger.warning(f"不支持的资产类型: {asset_type}")
            return []

        return [asset.symbol for asset in assets]

    @error_handler
    def clip_time_window_by_asset_lifecycle(
        self, symbol: str, global_start: str, global_end: str
    ) -> tuple[str, str]:
        """根据标的生命周期裁剪时间窗口

        Args:
            symbol: 标的代码
            global_start: 全局开始日期 YYYY-MM-DD
            global_end: 全局结束日期 YYYY-MM-DD

        Returns:
            Tuple[str, str]: 裁剪后的(开始日期, 结束日期)
        """
        try:
            # 获取标的信息
            asset_info = self._get_asset_info(symbol)
            if not asset_info:
                # 如果找不到标的信息，返回原始窗口
                return global_start, global_end

            clipped_start = global_start
            clipped_end = global_end

            # 根据上市日期调整开始时间
            if asset_info.list_date:
                clipped_start = max(clipped_start, asset_info.list_date)

            # 根据退市日期调整结束时间
            if asset_info.delist_date:
                clipped_end = min(clipped_end, asset_info.delist_date)

            # 确保开始时间不晚于结束时间
            if clipped_start > clipped_end:
                self.logger.warning(
                    f"标的{symbol}的有效时间窗口为空: {clipped_start} > {clipped_end}"
                )
                return clipped_start, clipped_start  # 返回空窗口

            return clipped_start, clipped_end

        except Exception as e:
            self.logger.error(f"裁剪标的{symbol}时间窗口失败: {e}")
            return global_start, global_end

    def _get_asset_info(self, symbol: str) -> AssetInfo | None:
        """获取单个标的信息"""
        # 先尝试从股票中查找
        stocks = self.get_all_stocks()
        for stock in stocks:
            if stock.symbol == symbol:
                return stock

        # 再尝试从指数中查找
        indices = self.get_major_indices()
        for index in indices:
            if index.symbol == symbol:
                return index

        return None

    def _format_date(self, date_value) -> str | None:
        """格式化日期为YYYY-MM-DD格式"""
        if not date_value or date_value == "":
            return None

        try:
            if isinstance(date_value, str):
                # 尝试解析不同格式的日期字符串
                if len(date_value) == 8 and date_value.isdigit():  # YYYYMMDD
                    return f"{date_value[:4]}-{date_value[4:6]}-{date_value[6:8]}"
                elif "-" in date_value:  # YYYY-MM-DD
                    return pd.to_datetime(date_value).strftime("%Y-%m-%d")
                else:
                    return pd.to_datetime(date_value).strftime("%Y-%m-%d")
            else:
                return pd.to_datetime(date_value).strftime("%Y-%m-%d")
        except Exception as e:
            self.logger.warning(f"日期格式化失败: {date_value}, 错误: {e}")
            return None

    def get_asset_count_summary(self) -> dict[str, int]:
        """获取资产数量汇总

        Returns:
            Dict[str, int]: 各类资产数量统计
        """
        try:
            stocks = self.get_all_stocks()
            indices = self.get_major_indices()

            # 统计ST股票数量
            st_count = sum(1 for stock in stocks if "ST" in stock.name)

            # 统计退市股票数量
            delisted_count = sum(1 for stock in stocks if stock.delist_date)

            return {
                "total_stocks": len(stocks),
                "st_stocks": st_count,
                "delisted_stocks": delisted_count,
                "normal_stocks": len(stocks) - st_count - delisted_count,
                "major_indices": len(indices),
                "total_assets": len(stocks) + len(indices),
            }
        except Exception as e:
            self.logger.info(f"获取资产数量汇总失败: {e}")
            return {}

    def _is_stocks_cache_valid(self, cache_key: str) -> bool:
        """检查股票缓存是否有效"""
        if self._stocks_cache is None or cache_key not in self._stocks_cache:
            return False

        if self._stocks_cache_timestamp is None or cache_key not in self._stocks_cache_timestamp:
            return False

        import time

        current_time = time.time()
        cache_time = self._stocks_cache_timestamp[cache_key]

        return (current_time - cache_time) < self._stocks_cache_ttl

    def _save_stocks_to_cache(self, cache_key: str, stock_assets: list[AssetInfo]):
        """保存股票数据到缓存"""
        if self._stocks_cache is None:
            self._stocks_cache = {}
        if self._stocks_cache_timestamp is None:
            self._stocks_cache_timestamp = {}

        import time

        self._stocks_cache[cache_key] = stock_assets
        self._stocks_cache_timestamp[cache_key] = time.time()

        self.logger.debug(f"股票数据已保存到缓存，键: {cache_key}")

    def clear_stocks_cache(self):
        """清空股票缓存"""
        self._stocks_cache = None
        self._stocks_cache_timestamp = None
        self.logger.info("UniverseResolver股票缓存已清空")
