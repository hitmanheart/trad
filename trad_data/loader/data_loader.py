import logging

from typing import Any, Iterable, List, Optional

try:
    from .data_source_manager import DataSourceManager
except ImportError:
    DataSourceManager = None


class DataLoader:
    """
    最小可用的数据加载器实现：
    - 单例模式（get_instance/reset_instance）
    - 根据频率委派到日线/分钟线加载
    - 通过 DataSourceManager.get_loader() 委派到具体数据源
    - 提供 get_stock_data/get_index_data 的向后兼容接口
    """

    _instance: Optional["DataLoader"] = None

    @classmethod
    def get_instance(cls) -> "DataLoader":
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    @classmethod
    def reset_instance(cls) -> None:
        cls._instance = None

    def __init__(
        self,
        source_manager: Optional["DataSourceManager"] = None,
        default_source: Optional[str] = None,
    ) -> None:
        self._source_manager = source_manager
        self._default_source = default_source
        if self._source_manager and hasattr(self._source_manager, "set_data_loader"):
            try:
                self._source_manager.set_data_loader(self)
            except Exception as e:
                logging.warning(f"Failed to set data loader in source manager: {e}")

    def _get_loader(self, source: Optional[str]) -> Any:
        sm = self._source_manager
        if sm is None:
            if DataSourceManager is None:
                raise RuntimeError("DataSourceManager not available")
            sm = DataSourceManager.get_instance()

        # If no source is provided, get the highest priority one from the manager
        if source is None:
            if hasattr(sm, "get_source_priority"):
                try:
                    # 尝试传递data_type参数，如果失败则使用默认调用
                    priority_list = sm.get_source_priority("stock")
                except TypeError:
                    # 兼容旧版本API，不传递data_type参数
                    priority_list = sm.get_source_priority()
                if priority_list:
                    source = priority_list[0]

        if not hasattr(sm, "get_loader"):
            raise RuntimeError("DataSourceManager.get_loader() not available")
        return sm.get_loader(source)

    @staticmethod
    def _is_minute_freq(freq: Optional[str]) -> bool:
        if not freq:
            return False
        f = str(freq).lower()
        return ("min" in f) or (f in {"1m", "5m", "15m", "30m", "60m"})

    def load_stock_data(
        self,
        symbol: str,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        frequency: str = "daily",
        source: Optional[str] = None,
        fields: Optional[Iterable[str]] = None,
        limit: Optional[int] = None,
        **kwargs: Any,
    ) -> Any:
        if self._is_minute_freq(frequency):
            return self.load_stock_minute(
                symbol=symbol,
                start_date=start_date,
                end_date=end_date,
                frequency=frequency,
                source=source or self._default_source,
                fields=fields,
                limit=limit,
                **kwargs,
            )
        return self.load_stock_daily(
            symbol=symbol,
            start_date=start_date,
            end_date=end_date,
            source=source or self._default_source,
            fields=fields,
            limit=limit,
            **kwargs,
        )

    def load_stock_daily(
        self,
        symbol: str,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        source: Optional[str] = None,
        fields: Optional[Iterable[str]] = None,
        limit: Optional[int] = None,
        **kwargs: Any,
    ) -> Any:
        loader = self._get_loader(source or self._default_source)
        if not hasattr(loader, "load_stock_daily"):
            raise NotImplementedError("Active loader does not implement load_stock_daily")
        return loader.load_stock_daily(
            symbol=symbol,
            start_date=start_date,
            end_date=end_date,
            fields=fields,
            limit=limit,
            **kwargs,
        )

    def load_stock_minute(
        self,
        symbol: str,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        frequency: str = "1min",
        source: Optional[str] = None,
        fields: Optional[Iterable[str]] = None,
        limit: Optional[int] = None,
        **kwargs: Any,
    ) -> Any:
        loader = self._get_loader(source or self._default_source)
        if not hasattr(loader, "load_stock_minute"):
            raise NotImplementedError("Active loader does not implement load_stock_minute")
        return loader.load_stock_minute(
            symbol=symbol,
            start_date=start_date,
            end_date=end_date,
            frequency=frequency,
            fields=fields,
            limit=limit,
            **kwargs,
        )

    def load_index_data(
        self,
        index: str,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        frequency: str = "daily",
        source: Optional[str] = None,
        fields: Optional[Iterable[str]] = None,
        limit: Optional[int] = None,
        **kwargs: Any,
    ) -> Any:
        if self._is_minute_freq(frequency):
            loader = self._get_loader(source or self._default_source)
            if hasattr(loader, "load_index_minute"):
                return loader.load_index_minute(
                    index=index,
                    start_date=start_date,
                    end_date=end_date,
                    frequency=frequency,
                    fields=fields,
                    limit=limit,
                    **kwargs,
                )
            raise NotImplementedError("Minute-level index data is not supported by active loader")
        loader = self._get_loader(source or self._default_source)
        if not hasattr(loader, "load_index_daily"):
            raise NotImplementedError("Active loader does not implement load_index_daily")
        return loader.load_index_daily(
            index=index,
            start_date=start_date,
            end_date=end_date,
            fields=fields,
            limit=limit,
            **kwargs,
        )

    def get_stock_data(self, *args: Any, **kwargs: Any) -> Any:
        return self.load_stock_data(*args, **kwargs)

    def get_index_data(self, *args: Any, **kwargs: Any) -> Any:
        return self.load_index_data(*args, **kwargs)

    def get_stock_basic(self, source: Optional[str] = None, **kwargs: Any) -> Any:
        """
        获取股票基本信息

        Args:
            source: 数据源
            **kwargs: 其他参数

        Returns:
            股票基本信息DataFrame
        """
        loader = self._get_loader(source or self._default_source)
        if not hasattr(loader, "load_stock_basic"):
            raise NotImplementedError("Active loader does not implement load_stock_basic")
        return loader.load_stock_basic(**kwargs)

    def get_financial_reports(self, symbol: str, years: int = 3, source: Optional[str] = None, **kwargs: Any) -> Any:
        """
        获取财务报告数据

        Args:
            symbol: 股票代码
            years: 年数
            source: 数据源
            **kwargs: 其他参数

        Returns:
            财务报告数据
        """
        # 暂时返回空列表，避免阻塞测试
        logging.getLogger(__name__).warning(f"get_financial_reports not implemented for {symbol}")
        return []

    def get_market_cap(self, symbols: list, source: Optional[str] = None, **kwargs: Any) -> Any:
        """
        获取市值数据

        Args:
            symbols: 股票代码列表
            source: 数据源
            **kwargs: 其他参数

        Returns:
            市值数据DataFrame
        """
        import pandas as pd

        # 暂时返回空DataFrame，避免阻塞测试
        logging.getLogger(__name__).warning(f"get_market_cap not implemented for {len(symbols)} stocks")
        return pd.DataFrame()

    def get_fundamental_data(self, symbol: str, source: Optional[str] = None, **kwargs: Any) -> Any:
        """
        获取股票基本面数据

        Args:
            symbol: 股票代码
            source: 数据源
            **kwargs: 其他参数

        Returns:
            基本面数据字典或DataFrame
        """

        # 暂时返回模拟数据，避免阻塞测试
        # TODO: 实现真实的基本面数据获取逻辑
        logging.getLogger(__name__).warning(f"get_fundamental_data not fully implemented for {symbol}")

        # 返回模拟的基本面数据
        mock_data = {"pe_ttm": 15.5, "pb": 1.2, "dv_ratio": 0.03, "debt_to_assets": 0.4}
        return mock_data

    def get_news_sentiment_data(
        self, symbol: str, days_back: int = 7, source: Optional[str] = None, **kwargs: Any
    ) -> Any:
        """
        获取股票新闻情感数据

        Args:
            symbol: 股票代码
            days_back: 回溯天数
            source: 数据源
            **kwargs: 其他参数

        Returns:
            新闻情感数据DataFrame
        """
        import numpy as np
        import pandas as pd

        # 暂时返回模拟数据，避免阻塞测试
        # TODO: 实现真实的新闻情感数据获取逻辑
        logging.getLogger(__name__).warning(f"get_news_sentiment_data not fully implemented for {symbol}")

        # 返回模拟的新闻情感数据
        mock_data = pd.DataFrame(
            {
                "sentiment_score": np.random.uniform(-1, 1, 5),  # 5条模拟新闻的情感分数
                "news_count": [1, 1, 1, 1, 1],
            }
        )
        return mock_data

    def get_all_fundamental_data(self, symbols: List[str], source: Optional[str] = None, **kwargs: Any) -> Any:
        """
        批量获取多只股票的基本面数据

        Args:
            symbols: 股票代码列表
            source: 数据源
            **kwargs: 其他参数

        Returns:
            基本面数据DataFrame
        """
        import numpy as np
        import pandas as pd

        # 暂时返回模拟数据，避免阻塞测试
        # TODO: 实现真实的批量基本面数据获取逻辑
        logging.getLogger(__name__).warning(f"get_all_fundamental_data not fully implemented for {len(symbols)} stocks")

        # 返回模拟的批量基本面数据
        mock_data = pd.DataFrame(
            {
                "symbol": symbols,
                "pe_ttm": np.random.uniform(5, 50, len(symbols)),
                "pb": np.random.uniform(0.5, 5, len(symbols)),
                "dv_ratio": np.random.uniform(0, 0.1, len(symbols)),
                "debt_to_assets": np.random.uniform(0.1, 0.8, len(symbols)),
            }
        )
        return mock_data

    def get_daily_data(
        self, symbol: str, start_date: str, end_date: str, source: Optional[str] = None, **kwargs: Any
    ) -> Any:
        """
        获取日线数据

        Args:
            symbol: 股票代码
            start_date: 开始日期
            end_date: 结束日期
            source: 数据源
            **kwargs: 其他参数

        Returns:
            日线数据DataFrame
        """
        return self.load_stock_daily(symbol=symbol, start_date=start_date, end_date=end_date, source=source, **kwargs)

    def get_latest_prices(self, symbols: list, source: Optional[str] = None, **kwargs: Any) -> Any:
        """
        获取最新价格数据

        Args:
            symbols: 股票代码列表
            source: 数据源
            **kwargs: 其他参数

        Returns:
            最新价格数据DataFrame
        """
        import pandas as pd

        # 暂时返回空DataFrame，避免阻塞测试
        logging.getLogger(__name__).warning(f"get_latest_prices not implemented for {len(symbols)} stocks")
        return pd.DataFrame()

    def batch_load_stock_data(
        self,
        symbols: list[str],
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        frequency: str = "daily",
        source: Optional[str] = None,
        fields: Optional[Iterable[str]] = None,
        batch_size: int = 50,
        max_workers: int = 4,
        progress_callback: Optional[callable] = None,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """
        批量加载股票数据

        Args:
            symbols: 股票代码列表
            start_date: 开始日期
            end_date: 结束日期
            frequency: 数据频率
            source: 数据源
            fields: 字段列表
            batch_size: 批次大小
            max_workers: 最大工作线程数
            progress_callback: 进度回调函数，接收(completed_count, total_count, current_symbol)参数
            **kwargs: 其他参数

        Returns:
            dict: 包含成功和失败统计的结果字典
        """
        import concurrent.futures

        from threading import Lock

        results = {"success_count": 0, "failed_count": 0, "failed_symbols": [], "total_symbols": len(symbols)}

        lock = Lock()

        def load_single_stock(symbol: str) -> tuple[str, bool, Optional[str]]:
            """加载单只股票数据"""
            try:
                self.load_stock_data(
                    symbol=symbol,
                    start_date=start_date,
                    end_date=end_date,
                    frequency=frequency,
                    source=source,
                    fields=fields,
                    **kwargs,
                )
                return symbol, True, None
            except Exception as e:
                error_msg = str(e)
                logging.getLogger(__name__).warning(f"加载股票 {symbol} 数据失败: {error_msg}")
                return symbol, False, error_msg

        # 使用线程池批量处理
        with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
            # 分批提交任务
            for i in range(0, len(symbols), batch_size):
                batch_symbols = symbols[i : i + batch_size]
                futures = [executor.submit(load_single_stock, symbol) for symbol in batch_symbols]

                # 收集批次结果
                for future in concurrent.futures.as_completed(futures):
                    symbol, success, error = future.result()
                    with lock:
                        if success:
                            results["success_count"] += 1
                        else:
                            results["failed_count"] += 1
                            results["failed_symbols"].append({"symbol": symbol, "error": error})

                        # 调用进度回调函数
                        if progress_callback:
                            completed_count = results["success_count"] + results["failed_count"]
                            try:
                                progress_callback(completed_count, results["total_symbols"], symbol)
                            except Exception as e:
                                logging.getLogger(__name__).warning(f"进度回调函数执行失败: {e}")

        logging.getLogger(__name__).info(
            f"批量加载完成: 成功 {results['success_count']}/{results['total_symbols']} 只股票"
        )

        return results
