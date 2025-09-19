#!/usr/bin/env python3
"""
股票基础信息服务 (StockBasicInfoService)

实现单一数据源架构，解决重复获取基础股票信息的问题。

核心特性：
1. 双层缓存（内存+文件）
2. 多数据源备用策略
3. 性能监控和数据一致性验证
4. 统一的股票基础信息获取接口

设计目标：
- 消除重复获取：所有服务通过此服务获取股票基础信息
- 高性能缓存：内存缓存秒级响应，文件缓存持久化
- 数据一致性：确保全系统使用相同的股票基础数据
- 可观测性：提供缓存命中率、性能指标监控
"""

import logging
import time
from datetime import datetime, timedelta
from typing import Any

import pandas as pd

from core.services.i_stock_basic_info_service import (
    CacheMetrics,
    CacheStrategy,
    IStockBasicInfoService,
    StockBasicInfo,
)

logger = logging.getLogger(__name__)


class StockBasicInfoService(IStockBasicInfoService):
    """股票基础信息服务实现类"""

    def __init__(self):
        """初始化服务"""
        self.logger = logger

        # 内存缓存
        self._memory_cache: dict[str, Any] = {}
        self._cache_timestamp: dict[str, datetime] = {}

        # 缓存配置
        self._memory_ttl = timedelta(hours=2)  # 内存缓存2小时
        self._file_ttl = timedelta(hours=24)  # 文件缓存24小时

        # 性能监控
        self._metrics = CacheMetrics(
            total_requests=0, cache_hits=0, api_calls=0, avg_response_time=0.0, cache_hit_rate=0.0
        )

        self.logger.info("StockBasicInfoService初始化完成")

    def get_all_stocks(
        self,
        exchange: str = "",
        list_status: str = "L",
        use_cache: bool = True,
        force_refresh: bool = False,
    ) -> pd.DataFrame:
        """获取所有股票基础信息"""
        start_time = time.time()
        self._metrics.total_requests += 1

        try:
            # 生成缓存键
            cache_key = f"all_stocks_{exchange}_{list_status}"

            # 检查缓存
            if use_cache and not force_refresh:
                cached_data = self._get_from_cache(cache_key)
                if cached_data is not None:
                    self._update_response_time(start_time)
                    return cached_data

            # 从数据源获取
            self.logger.info(
                f"从数据源获取股票基础信息: exchange={exchange}, list_status={list_status}"
            )
            stock_data = self._fetch_from_source(exchange, list_status)

            # 缓存数据
            if use_cache and stock_data is not None and not stock_data.empty:
                self._save_to_cache(cache_key, stock_data)

            self._metrics.api_calls += 1
            self._update_response_time(start_time)

            return stock_data if stock_data is not None else pd.DataFrame()

        except Exception as e:
            self.logger.error(f"获取股票基础信息失败: {e}")
            self._update_response_time(start_time)
            return pd.DataFrame()

    def get_stock_info(self, symbol: str, use_cache: bool = True) -> StockBasicInfo | None:
        """获取单只股票基础信息"""
        try:
            # 先获取全量数据
            all_stocks = self.get_all_stocks(use_cache=use_cache)

            if all_stocks.empty:
                return None

            # 查找指定股票
            stock_row = all_stocks[all_stocks["symbol"] == symbol]
            if stock_row.empty:
                return None

            row = stock_row.iloc[0]
            return StockBasicInfo(
                symbol=str(row.get("symbol", "")),
                name=str(row.get("name", "")),
                exchange=str(row.get("exchange", "")),
                list_status=str(row.get("list_status", "")),
                list_date=str(row.get("list_date", "")),
                delist_date=str(row.get("delist_date", "")),
                industry=str(row.get("industry", "")),
            )

        except Exception as e:
            self.logger.error(f"获取股票信息失败 {symbol}: {e}")
            return None

    def get_stocks_by_exchange(self, exchange: str, use_cache: bool = True) -> pd.DataFrame:
        """按交易所获取股票信息"""
        return self.get_all_stocks(exchange=exchange, use_cache=use_cache)

    def refresh_cache(self, cache_strategy: CacheStrategy = CacheStrategy.MEMORY_AND_FILE) -> bool:
        """刷新缓存"""
        try:
            # 清空现有缓存
            self.clear_cache(cache_strategy)

            # 重新加载数据到缓存
            self.get_all_stocks(use_cache=True, force_refresh=True)

            self.logger.info("缓存刷新完成")
            return True

        except Exception as e:
            self.logger.error(f"刷新缓存失败: {e}")
            return False

    def clear_cache(self, cache_strategy: CacheStrategy = CacheStrategy.MEMORY_AND_FILE) -> bool:
        """清空缓存"""
        try:
            if cache_strategy in [CacheStrategy.MEMORY_ONLY, CacheStrategy.MEMORY_AND_FILE]:
                self._memory_cache.clear()
                self._cache_timestamp.clear()
                self.logger.info("内存缓存已清空")

            if cache_strategy in [CacheStrategy.FILE_ONLY, CacheStrategy.MEMORY_AND_FILE]:
                # 这里应该清空文件缓存，暂时跳过
                self.logger.info("文件缓存刷新（暂未实现）")

            return True

        except Exception as e:
            self.logger.error(f"清空缓存失败: {e}")
            return False

    def get_cache_metrics(self) -> CacheMetrics:
        """获取缓存性能指标"""
        # 更新缓存命中率
        if self._metrics.total_requests > 0:
            self._metrics.cache_hit_rate = self._metrics.cache_hits / self._metrics.total_requests

        return self._metrics

    def validate_data_consistency(self) -> dict[str, Any]:
        """验证数据一致性"""
        try:
            # 获取当前数据
            current_data = self.get_all_stocks(use_cache=False)

            if current_data.empty:
                return {"status": "error", "message": "无法获取数据进行一致性验证"}

            # 基本统计
            stats = {
                "status": "success",
                "total_stocks": len(current_data),
                "exchanges": current_data["exchange"].value_counts().to_dict()
                if "exchange" in current_data.columns
                else {},
                "list_status": current_data["list_status"].value_counts().to_dict()
                if "list_status" in current_data.columns
                else {},
                "validation_time": datetime.now().isoformat(),
            }

            return stats

        except Exception as e:
            self.logger.error(f"数据一致性验证失败: {e}")
            return {"status": "error", "message": f"验证失败: {e}"}

    def _get_from_cache(self, cache_key: str) -> pd.DataFrame | None:
        """从缓存获取数据"""
        # 检查内存缓存
        if cache_key in self._memory_cache:
            cache_time = self._cache_timestamp.get(cache_key)
            if cache_time and datetime.now() - cache_time < self._memory_ttl:
                self._metrics.cache_hits += 1
                self.logger.debug(f"内存缓存命中: {cache_key}")
                return self._memory_cache[cache_key]
            else:
                # 缓存过期，清理
                self._memory_cache.pop(cache_key, None)
                self._cache_timestamp.pop(cache_key, None)

        # TODO: 实现文件缓存检查

        return None

    def _save_to_cache(self, cache_key: str, data: pd.DataFrame) -> None:
        """保存数据到缓存"""
        try:
            # 保存到内存缓存
            self._memory_cache[cache_key] = data.copy()
            self._cache_timestamp[cache_key] = datetime.now()

            # TODO: 实现文件缓存保存

            self.logger.debug(f"数据已缓存: {cache_key}, 记录数: {len(data)}")

        except Exception as e:
            self.logger.error(f"保存缓存失败 {cache_key}: {e}")

    def _fetch_from_source(self, exchange: str, list_status: str) -> pd.DataFrame | None:
        """从数据源获取股票基础信息"""
        try:
            # 使用Tushare作为主要数据源
            from config.env_loader import config
            from trad_data.sources.tushare.tushare_config import TushareConfig
            from trad_data.sources.tushare.tushare_loader import TushareLoader

            # 从配置文件中读取Tushare配置
            data_sources_config = config.get("data_sources", {})
            tushare_config = TushareConfig.from_unified_config(data_sources_config)
            tushare_loader = TushareLoader(tushare_config)

            # 调用load_stock_basic方法
            kwargs = {}
            if exchange:
                kwargs["exchange"] = exchange
            if list_status:
                kwargs["list_status"] = list_status

            stock_basic = tushare_loader.load_stock_basic(**kwargs)

            if stock_basic is None or (isinstance(stock_basic, pd.DataFrame) and stock_basic.empty):
                self.logger.warning("Tushare未返回股票基础信息")
                return self._try_backup_source(exchange, list_status)

            self.logger.info(f"从Tushare获取股票基础信息成功，共{len(stock_basic)}只股票")
            return stock_basic

        except Exception as e:
            self.logger.error(f"从Tushare获取股票基础信息失败: {str(e)}")
            return self._try_backup_source(exchange, list_status)

    def _try_backup_source(self, exchange: str, list_status: str) -> pd.DataFrame | None:
        """尝试备用数据源"""
        try:
            # 使用Baostock作为备用数据源
            from trad_data.sources.baostock.baostock_loader import BaostockLoader

            baostock_loader = BaostockLoader()
            stock_basic = baostock_loader.load_stock_basic(
                exchange=exchange, list_status=list_status
            )

            if stock_basic is not None and not stock_basic.empty:
                self.logger.info(
                    f"从Baostock备用数据源获取股票基础信息成功，共{len(stock_basic)}只股票"
                )
                return stock_basic

        except Exception as e:
            self.logger.error(f"备用数据源获取失败: {e}")

        return None

    def _update_response_time(self, start_time: float) -> None:
        """更新响应时间统计"""
        response_time = time.time() - start_time

        # 计算移动平均响应时间
        if self._metrics.total_requests == 1:
            self._metrics.avg_response_time = response_time
        else:
            # 使用指数移动平均
            alpha = 0.1
            self._metrics.avg_response_time = (
                alpha * response_time + (1 - alpha) * self._metrics.avg_response_time
            )
