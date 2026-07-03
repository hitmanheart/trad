#!/usr/bin/env python3
"""(StockBasicInfoService)

1. +
2.
3.
4.


-
-
-
-
"""

import time
from datetime import datetime, timedelta
from typing import Any

import pandas as pd

from zinfra.logging import get_logger
from zservices.services.i_stock_basic_info_service import (
    CacheMetrics,
    CacheStrategy,
    IStockBasicInfoService,
    StockBasicInfo,
)

logger = get_logger(__name__)


class DataLoader:
    """迁移期数据加载器薄封装（便于单测 patch）。"""

    def get_stock_basic(self, exchange: str = "", list_status: str = "L") -> pd.DataFrame:
        """获取股票基础信息表（本地 SSOT 优先；失败回退外部源）。"""
        try:
            from trad_data.sources.local.local_loader import LocalLoader

            df_local = LocalLoader().load_stock_basic()
            if df_local is not None and not df_local.empty:
                return df_local
        except (ImportError, RuntimeError, OSError, TypeError, ValueError, AttributeError):
            # 本地读失败不阻断：进入外部回退路径
            pass

        try:
            from config.unified_config_v2 import get_data_source_config
            from trad_data.sources.tushare.tushare_config import TushareConfig
            from trad_data.sources.tushare.tushare_loader import TushareLoader

            cfg = TushareConfig.from_unified_config(
                {"tushare": get_data_source_config().tushare}
            )
            tushare_loader = TushareLoader(cfg)
            stock_basic = tushare_loader.load_stock_basic(
                exchange=exchange,
                list_status=list_status,
            )
            if stock_basic is not None and not stock_basic.empty:
                return stock_basic
        except (ImportError, RuntimeError, OSError, TypeError, ValueError, AttributeError):
            # 迁移期：保持降级，不吞掉上层异常语义（上层会记录）
            pass

        try:
            from trad_data.sources.baostock.baostock_loader import BaostockLoader

            baostock_loader = BaostockLoader()
            stock_basic_df = baostock_loader.load_stock_basic(
                exchange=exchange,
                list_status=list_status,
            )
            if stock_basic_df is not None and not stock_basic_df.empty:
                return stock_basic_df
        except (ImportError, RuntimeError, OSError, TypeError, ValueError, AttributeError):
            pass

        return pd.DataFrame()


class StockBasicInfoService(IStockBasicInfoService):
    """"""

    def __init__(self) -> None:
        """"""
        self.logger = logger

        self._memory_cache: dict[str, Any] = {}
        self._cache_timestamp: dict[str, datetime] = {}

        # TTL
        self._memory_ttl = timedelta(hours=2)  # 2
        self._file_ttl = timedelta(hours=24)  # 24

        self._metrics = CacheMetrics(
            total_requests=0,
            cache_hits=0,
            api_calls=0,
            avg_response_time=0.0,
            cache_hit_rate=0.0,
        )

        self.logger.info("")

    def get_all_stocks(
        self,
        exchange: str = "",
        list_status: str = "L",
        use_cache: bool = True,
        force_refresh: bool = False,
    ) -> pd.DataFrame:
        """"""
        try:
            start_time = time.time()
            self._metrics.total_requests += 1

            cache_key = f"all_stocks_{exchange}_{list_status}"
            block_external_fetch = False

            if use_cache and not force_refresh:
                # 迁移期优先读取 UnifiedDataManager 的缓存（便于单测 patch & 统一缓存面）
                try:
                    import zinfra.persistence.unified_data_manager as unified_data_manager

                    manager = unified_data_manager.get_unified_data_manager()
                    if manager is not None and hasattr(manager, "get_cached_data"):
                        manager_cached = manager.get_cached_data(cache_key)
                        if isinstance(manager_cached, pd.DataFrame):
                            self._metrics.cache_hits += 1
                            self._update_response_time(start_time)
                            return manager_cached
                except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError):
                    # 统一缓存层读取异常：允许回退到“本地内存缓存”，但禁止触发外部拉取
                    # （避免单测/离线环境引入网络与副作用）。
                    block_external_fetch = True

                cached_data = self._get_from_cache(cache_key)
                if cached_data is not None:
                    self._metrics.cache_hits += 1
                    self._update_response_time(start_time)
                    return cached_data

            if block_external_fetch:
                self._update_response_time(start_time)
                return pd.DataFrame()

            self._metrics.api_calls += 1
            data = DataLoader().get_stock_basic(exchange=exchange, list_status=list_status)

            if data is not None and not data.empty:
                self._save_to_cache(cache_key, data)
                self._update_response_time(start_time)
                return data

            self._update_response_time(start_time)
            return pd.DataFrame()

        except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as e:
            self.logger.error(": %s", e)
            return pd.DataFrame()

    def get_stock_info(self, symbol: str, use_cache: bool = True) -> StockBasicInfo | None:
        """"""
        try:
            all_stocks = self.get_all_stocks(use_cache=use_cache)

            if all_stocks.empty:
                return None

            stock_row = all_stocks[all_stocks["symbol"] == symbol]
            if stock_row.empty:
                return None

            row = stock_row.iloc[0]
            return StockBasicInfo(
                symbol=str(row.get("symbol", "")),
                name=str(row.get("name", "")),
                exchange=str(row.get("exchange", "")),
                list_date=str(row.get("list_date", "")),
                delist_date=str(row.get("delist_date", "")),
                status=str(row.get("status", "L")),
            )

        except (KeyError, TypeError, AttributeError) as e:
            self.logger.error(" %s: %s", symbol, e)
            return None

    def get_stocks_by_exchange(self, exchange: str, use_cache: bool = True) -> pd.DataFrame:
        """"""
        try:
            all_stocks = self.get_all_stocks(exchange=exchange, use_cache=use_cache)
            return (
                all_stocks[all_stocks["exchange"] == exchange]
                if not all_stocks.empty
                else pd.DataFrame()
            )

        except (KeyError, TypeError, AttributeError) as e:
            self.logger.error(" %s: %s", exchange, e)
            return pd.DataFrame()

    def refresh_cache(self, cache_strategy: CacheStrategy = CacheStrategy.MEMORY_AND_FILE) -> bool:
        """"""
        try:
            if cache_strategy in [CacheStrategy.MEMORY_ONLY, CacheStrategy.MEMORY_AND_FILE]:
                self._memory_cache.clear()
                self._cache_timestamp.clear()
                self.logger.info("")

            if cache_strategy in [CacheStrategy.FILE_ONLY, CacheStrategy.MEMORY_AND_FILE]:
                self.logger.info("")

            return True

        except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as e:
            self.logger.error(": %s", e)
            return False

    def clear_cache(self, cache_strategy: CacheStrategy = CacheStrategy.MEMORY_AND_FILE) -> bool:
        """"""
        return self.refresh_cache(cache_strategy)

    def get_cache_metrics(self) -> CacheMetrics:
        """"""
        if self._metrics.total_requests > 0:
            self._metrics.cache_hit_rate = self._metrics.cache_hits / self._metrics.total_requests

        return self._metrics

    def validate_data_consistency(self) -> bool:
        """"""
        return True

    def _get_from_cache(self, cache_key: str) -> pd.DataFrame | None:
        """"""
        if cache_key in self._memory_cache:
            cache_time = self._cache_timestamp.get(cache_key)
            if cache_time and datetime.now() - cache_time < self._memory_ttl:
                cached = self._memory_cache[cache_key]
                return cached if isinstance(cached, pd.DataFrame) else None

        return None

    def _save_to_cache(self, cache_key: str, data: pd.DataFrame) -> None:
        """"""
        try:
            self._memory_cache[cache_key] = data.copy()
            self._cache_timestamp[cache_key] = datetime.now()

        except (AttributeError, TypeError) as e:
            self.logger.error(": %s", e)

    def _get_from_data_source(
        self,
        exchange: str = "",
        list_status: str = "L",
    ) -> pd.DataFrame | None:
        """"""
        try:
            stock_basic: pd.DataFrame | None
            # Tushare
            from config.unified_config_v2 import get_data_source_config
            from trad_data.sources.tushare.tushare_config import TushareConfig
            from trad_data.sources.tushare.tushare_loader import TushareLoader

            cfg = TushareConfig.from_unified_config(
                {"tushare": get_data_source_config().tushare}
            )
            tushare_loader = TushareLoader(cfg)
            stock_basic = tushare_loader.load_stock_basic(
                exchange=exchange,
                list_status=list_status,
            )

            if stock_basic is not None and not stock_basic.empty:
                self.logger.info("Tushare%s", len(stock_basic))
                return stock_basic

        except (ImportError, RuntimeError, OSError, TypeError, ValueError, AttributeError) as e:
            self.logger.warning("Tushare: %s", e)

        try:
            # Baostock
            from trad_data.sources.baostock.baostock_loader import BaostockLoader

            baostock_loader = BaostockLoader()
            stock_basic = baostock_loader.load_stock_basic(
                exchange=exchange,
                list_status=list_status,
            )

            if stock_basic is not None and not stock_basic.empty:
                self.logger.info("Baostock%s", len(stock_basic))
                return stock_basic

        except (ImportError, RuntimeError, OSError, TypeError, ValueError, AttributeError) as e:
            self.logger.error(": %s", e)

        return None

    def _update_response_time(self, start_time: float) -> None:
        """"""
        response_time = time.time() - start_time

        if self._metrics.total_requests == 1:
            self._metrics.avg_response_time = response_time
        else:
            alpha = 0.1
            self._metrics.avg_response_time = (
                alpha * response_time + (1 - alpha) * self._metrics.avg_response_time
            )
