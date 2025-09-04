import logging

from typing import Any, Iterable, Optional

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
            if hasattr(sm, "get_source_priority") and (priority_list := sm.get_source_priority()):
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
