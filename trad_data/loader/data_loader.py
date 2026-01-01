import logging
import math
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any, Optional

import pandas as pd

from zinfra.base.base_data_loader import BaseDataLoader
from zinfra.persistence.unified_data_manager import UnifiedDataManager
from zinfra.utils.offline_mode import is_offline_mode

# 导入统一数据管理器


class DataLoader(BaseDataLoader):
    """统一的数据加载器实现：
    - 单例模式（get_instance/reset_instance）
    - 根据频率委派到日线/分钟线加载
    - 通过 EnhancedDataManager 委派到具体数据源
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
        source: str | None = None,
        data_sources_config: dict | None = None,
        manager_name: str = "data_loader",
        **kwargs,
    ):
        """初始化DataLoader实例

        Args:
            source: 数据源类型 ('tushare', 'akshare', 'local')
            data_sources_config: 数据源配置字典，用于依赖注入，避免直接访问统一配置系统
            manager_name: 管理器名称
            **kwargs: 其他初始化参数

        """
        # BaseDataLoader 契约：name/config/logger；兼容历史调用使用 manager_name 参数。
        logger = kwargs.pop("logger", None)
        config = kwargs.pop("config", None)
        super().__init__(name=manager_name, config=config or {}, logger=logger)

        # 兼容旧字段命名（部分模块/测试会读取 _manager_name/logger）
        self._manager_name = manager_name
        self.logger = self._logger

        # 设置默认数据源
        self._default_source = source or self.get_config_value("default_source")

        # 保存注入的配置，优先使用注入的配置
        self._data_sources_config = data_sources_config

        # 延迟初始化统一数据管理器用于数据保存
        self._data_manager = None

    def get_config_value(self, key: str, default: Any = None) -> Any:
        """获取配置项（最小兼容实现）。

        说明：
        - 旧实现依赖统一配置系统；safe pytest 场景下只需要可实例化与可注入。
        - 优先读取 BaseDataLoader 的 config，未命中返回 default。
        """

        try:
            return self._config.get(key, default)
        except Exception:
            return default

    def _init_data_sources(self) -> None:
        """初始化数据源相关组件（迁移期占位）。"""

        self.logger.debug("DataLoader._init_data_sources: no-op (migration shim)")

    def _load_data(self, source: str | Path, **kwargs: Any) -> Any:
        """实现 BaseDataLoader 抽象方法，使 DataLoader 可实例化。

        约定：
        - 将 `source` 视为 symbol（股票代码）或路径字符串；
        - 通过现有 `_load_from_source` 路径加载数据。
        """

        symbol = str(source)
        start_date = kwargs.pop("start_date", None)
        end_date = kwargs.pop("end_date", None)
        return self._load_from_source(
            symbol=symbol, start_date=start_date, end_date=end_date, **kwargs
        )

    def _validate_config_impl(self, config: dict[str, Any]) -> dict[str, Any]:
        """验证配置的具体实现"""
        validated_config = config.copy()

        # 验证数据源配置
        if "data_sources" in validated_config:
            data_sources = validated_config["data_sources"]
            if not isinstance(data_sources, dict):
                raise ValueError("data_sources配置必须是字典类型")

        return validated_config

    def _on_config_updated(self, old_config: dict[str, Any], new_config: dict[str, Any]) -> None:
        """配置更新时的回调处理"""
        self.logger.info(f"DataLoader配置已更新: {self._manager_name}")

        # 检查数据源是否发生变化
        old_source = old_config.get("source", "tushare")
        new_source = new_config.get("source", "tushare")

        if old_source != new_source:
            self.logger.info(f"数据源从 {old_source} 更改为 {new_source}")
            # 重新初始化数据源相关组件
            self._init_data_sources()

    def _perform_health_check(self) -> dict[str, Any]:
        """执行健康检查"""
        health_info = {"subclass_health": "ok"}

        try:
            # 检查数据管理器状态
            if hasattr(self, "data_manager") and self.data_manager:
                health_info["data_manager"] = "available"
            else:
                health_info["data_manager"] = "unavailable"
                health_info["subclass_health"] = "warning"

            # 检查数据源配置
            if hasattr(self, "source") and self.source:
                health_info["data_source"] = self.source
            else:
                health_info["data_source"] = "not_configured"
                health_info["subclass_health"] = "warning"

        except Exception as e:
            health_info["health_check_error"] = str(e)
            health_info["subclass_health"] = "error"

        return health_info

    def _get_data_sources_config(self) -> dict:
        """获取数据源配置

        优先使用注入的配置，如果没有则从 unified_config_v2 获取

        Returns:
            数据源配置字典

        """
        if self._data_sources_config is not None:
            return self._data_sources_config

        # 从 unified_config_v2 获取配置
        try:
            from config.unified_config_v2 import get_data_source_config

            data_source_config = get_data_source_config()
            return {
                "source_priority": data_source_config.source_priority,
                "tushare": data_source_config.tushare,
                "akshare": data_source_config.akshare,
                "baostock": data_source_config.baostock,
            }
        except Exception as e:
            self.logger.error(f"获取数据源配置失败: {e}")
            return {}

    def _get_data_manager(self):
        """延迟初始化数据管理器，避免循环依赖"""
        if self._data_manager is None:
            self._data_manager = UnifiedDataManager()
        return self._data_manager

    def _get_default_config(self) -> dict:
        """获取默认配置"""
        base_config = super()._get_default_config()
        base_config.update(
            {
                "default_source": None,
                "supported_frequencies": ["daily", "1min", "5min", "15min", "30min", "60min"],
                "enable_financial_data": True,
                "enable_market_cap_data": True,
            },
        )
        return base_config

    def _initialize(
        self,
        source_manager: UnifiedDataManager | None = None,
        default_source: str | None = None,
        **kwargs,
    ) -> None:
        """初始化数据加载器

        Args:
            source_manager: 数据源管理器
            default_source: 默认数据源
            **kwargs: 其他初始化参数

        """
        super()._initialize(**kwargs)

        self._source_manager = source_manager
        self._default_source = default_source or self.get_config_value("default_source")

        if self._source_manager and hasattr(self._source_manager, "set_data_loader"):
            try:
                self._source_manager.set_data_loader(self)
            except Exception as e:
                self.logger.warning(f"Failed to set data loader in source manager: {e}")

    def _get_loader(self, source: str | None) -> Any:
        """获取数据源加载器"""
        try:
            if is_offline_mode() and source in {"akshare", "baostock"}:
                raise ValueError(f"offline_mode: disallow source={source}")

            if source == "tushare" or source is None:  # 默认使用tushare
                from trad_data.sources.tushare.tushare_config import TushareConfig
                from trad_data.sources.tushare.tushare_loader import TushareLoader

                # 使用统一的配置访问方法
                data_sources_config = self._get_data_sources_config()
                tushare_config = TushareConfig.from_unified_config(data_sources_config)
                return TushareLoader(tushare_config)
            if source == "akshare":
                from trad_data.sources.akshare.akshare_config import AkshareConfig

                from trad_data.sources.akshare.akshare_loader import AkshareLoader

                akshare_config = AkshareConfig()
                return AkshareLoader(akshare_config)
            if source == "local":
                from trad_data.sources.local.local_loader import LocalLoader

                return LocalLoader()
            raise ValueError(f"不支持的数据源: {source}")
        except Exception as e:
            self.logger.error(f"创建数据源加载器失败 {source}: {e}")
            raise

    def _load_from_source(
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
        **kwargs,
    ) -> pd.DataFrame | None:
        """从数据源加载数据的具体实现

        Args:
            symbol: 股票代码
            start_date: 开始日期
            end_date: 结束日期
            **kwargs: 其他参数

        Returns:
            加载的数据DataFrame

        """
        try:
            frequency = kwargs.get("frequency", "daily")
            source = kwargs.get("source", self._default_source)

            if self._is_minute_freq(frequency):
                return self._load_minute_data(
                    symbol,
                    start_date,
                    end_date,
                    frequency,
                    source,
                    **kwargs,
                )
            return self._load_daily_data(symbol, start_date, end_date, source, **kwargs)
        except Exception as e:
            self.logger.error(f"从数据源加载数据失败 {symbol}: {e}")
            return None

    def _load_daily_data(
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
        source: str | None = None,
        **kwargs,
    ) -> pd.DataFrame | None:
        """加载日线数据"""
        loader = self._get_loader(source)
        return loader.load_stock_data(
            symbol=symbol,
            start_date=start_date,
            end_date=end_date,
            with_indicators=False,
            **kwargs,
        )

    def _load_minute_data(
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
        frequency: str = "1min",
        source: str | None = None,
        **kwargs,
    ) -> pd.DataFrame | None:
        """加载分钟线数据"""
        loader = self._get_loader(source)
        return loader.load_stock_data(
            symbol=symbol,
            start_date=start_date,
            end_date=end_date,
            frequency=frequency,
            with_indicators=False,
            **kwargs,
        )

    @staticmethod
    def _is_minute_freq(freq: str | None) -> bool:
        if not freq:
            return False
        f = str(freq).lower()
        return ("min" in f) or (f in {"1m", "5m", "15m", "30m", "60m"})

    def load_stock_data(
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
        frequency: str = "daily",
        source: str | None = None,
        fields: Iterable[str] | None = None,
        limit: int | None = None,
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
        start_date: str | None = None,
        end_date: str | None = None,
        source: str | None = None,
        fields: Iterable[str] | None = None,
        limit: int | None = None,
        **kwargs: Any,
    ) -> Any:
        loader = self._get_loader(source or self._default_source)
        data = loader.load_stock_data(
            symbol=symbol,
            start_date=start_date,
            end_date=end_date,
            with_indicators=False,
            **kwargs,
        )

        # 保存加载的股票数据到统一数据目录
        if data is not None and not data.empty:
            try:
                self._get_data_manager().save_stock_data(symbol, data)
                logging.getLogger(__name__).info(f"股票数据已保存: {symbol}")
            except Exception as e:
                logging.getLogger(__name__).warning(f"保存股票数据失败 {symbol}: {e}")

        return data

    def load_stock_minute(
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
        frequency: str = "1min",
        source: str | None = None,
        fields: Iterable[str] | None = None,
        limit: int | None = None,
        **kwargs: Any,
    ) -> Any:
        loader = self._get_loader(source or self._default_source)
        return loader.load_stock_data(
            symbol=symbol,
            start_date=start_date,
            end_date=end_date,
            frequency=frequency,
            with_indicators=False,
            **kwargs,
        )

    def load_index_data(
        self,
        index: str,
        start_date: str | None = None,
        end_date: str | None = None,
        frequency: str = "daily",
        source: str | None = None,
        fields: Iterable[str] | None = None,
        limit: int | None = None,
        **kwargs: Any,
    ) -> Any:
        loader = self._get_loader(source or self._default_source)
        return loader.load_index_data(
            index_code=index,
            start_date=start_date,
            end_date=end_date,
            frequency=frequency,
            **kwargs,
        )

    def get_stock_data(self, *args: Any, **kwargs: Any) -> Any:
        return self.load_stock_data(*args, **kwargs)

    def get_index_data(self, *args: Any, **kwargs: Any) -> Any:
        return self.load_index_data(*args, **kwargs)

    def get_stock_basic(self, source: str | None = None, **kwargs: Any) -> Any:
        """获取股票基本信息

        Args:
            source: 数据源
            **kwargs: 其他参数

        Returns:
            股票基本信息DataFrame

        """
        if is_offline_mode():
            # 离线模式下强制走本地，避免触发 tushare stock_basic API。
            try:
                return self._get_loader("local").get_stock_basic(**kwargs)
            except Exception:
                return pd.DataFrame()

        loader = self._get_loader(source or self._default_source)
        return loader.get_stock_basic(**kwargs)

    def get_financial_reports(
        self,
        symbol: str,
        years: int = 3,
        source: str | None = None,
        **kwargs: Any,
    ) -> Any:
        """获取财务报告数据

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

    def get_market_cap(self, symbols: list, source: str | None = None, **kwargs: Any) -> Any:
        """获取市值数据

        Args:
            symbols: 股票代码列表
            source: 数据源
            **kwargs: 其他参数

        Returns:
            市值数据DataFrame

        """
        import pandas as pd

        # 暂时返回空DataFrame，避免阻塞测试
        logging.getLogger(__name__).warning(
            f"get_market_cap not implemented for {len(symbols)} stocks",
        )
        return pd.DataFrame()

    def get_fundamental_data(self, symbol: str, source: str | None = None, **kwargs: Any) -> Any:
        """获取股票基本面数据

        Args:
            symbol: 股票代码
            source: 数据源
            **kwargs: 其他参数

        Returns:
            基本面数据字典或DataFrame

        """
        _ = source
        # 严格约束：禁止返回假数据；本方法仅读取本地落盘 fundamental 文件。
        try:
            from datetime import datetime

            sym = str(symbol)
            data_root = Path(__file__).resolve().parent.parent / "unified" / "raw" / "stock" / "fundamental"
            candidates = [
                data_root / f"{sym}_fundamental.csv",
                data_root / "symbol" / f"{sym}_fundamental.csv",
            ]
            fp = next((p for p in candidates if p.exists()), None)
            if fp is None:
                return {}

            df = pd.read_csv(fp)
            if df.empty:
                return {}

            as_of = kwargs.get("as_of_date") or kwargs.get("end_date")
            if as_of is not None and "trade_date" in df.columns:
                try:
                    as_of_str = str(as_of).replace("-", "")
                    df["trade_date"] = df["trade_date"].astype(str)
                    df = df[df["trade_date"] <= as_of_str]
                except Exception:
                    pass

            if df.empty:
                return {}

            last = df.tail(1).iloc[0]
            out: dict[str, Any] = {}
            for k in (
                "pe",
                "pe_ttm",
                "pb",
                "ps",
                "ps_ttm",
                "dv_ratio",
                "dv_ttm",
                "turnover_rate",
                "volume_ratio",
                "total_mv",
                "circ_mv",
            ):
                if k not in df.columns:
                    continue
                try:
                    v = float(last.get(k))
                    if math.isfinite(v):
                        out[k] = v
                except Exception:
                    continue

            if "trade_date" in df.columns:
                out["trade_date"] = str(last.get("trade_date"))
            out["symbol"] = sym
            out["source"] = "local_fundamental_csv"
            out["path"] = str(fp)
            out["loaded_at"] = datetime.now().isoformat(timespec="seconds")
            return out
        except Exception as e:
            logging.getLogger(__name__).error(f"获取{symbol}基本面数据失败(本地): {e}")
            return {}

    def get_news_sentiment_data(
        self,
        symbol: str,
        days_back: int = 7,
        source: str | None = None,
        **kwargs: Any,
    ) -> Any:
        """获取股票新闻情感数据

        Args:
            symbol: 股票代码
            days_back: 回溯天数
            source: 数据源
            **kwargs: 其他参数

        Returns:
            新闻情感数据DataFrame

        """
        # 严格约束：禁止返回模拟/随机数据。
        logging.getLogger(__name__).warning(
            f"get_news_sentiment_data not implemented (no-fake policy): {symbol}",
        )
        return pd.DataFrame()

    def get_all_fundamental_data(
        self,
        symbols: list[str],
        source: str | None = None,
        **kwargs: Any,
    ) -> Any:
        """批量获取多只股票的基本面数据

        Args:
            symbols: 股票代码列表
            source: 数据源
            **kwargs: 其他参数

        Returns:
            基本面数据DataFrame

        """
        # 严格约束：禁止返回模拟/随机数据。
        logging.getLogger(__name__).warning(
            f"get_all_fundamental_data not implemented (no-fake policy): {len(symbols)}",
        )
        return pd.DataFrame()

    def get_daily_data(
        self,
        symbol: str,
        start_date: str,
        end_date: str,
        source: str | None = None,
        **kwargs: Any,
    ) -> Any:
        """获取日线数据

        Args:
            symbol: 股票代码
            start_date: 开始日期
            end_date: 结束日期
            source: 数据源
            **kwargs: 其他参数

        Returns:
            日线数据DataFrame

        """
        return self.load_stock_daily(
            symbol,
            start_date=start_date,
            end_date=end_date,
            source=source,
            **kwargs,
        )

    def get_latest_prices(self, symbols: list, source: str | None = None, **kwargs: Any) -> Any:
        """获取最新价格数据

        Args:
            symbols: 股票代码列表
            source: 数据源
            **kwargs: 其他参数

        Returns:
            最新价格数据DataFrame

        """
        import pandas as pd

        # 暂时返回空DataFrame，避免阻塞测试
        logging.getLogger(__name__).warning(
            f"get_latest_prices not implemented for {len(symbols)} stocks",
        )
        return pd.DataFrame()

    def get_fund_data(
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
        source: str | None = None,
        **kwargs: Any,
    ) -> Any:
        """获取资金数据（大单、融资融券、大宗交易、外资流向）

        Args:
            symbol: 股票代码
            start_date: 开始日期
            end_date: 结束日期
            source: 数据源
            **kwargs: 其他参数

        Returns:
            资金数据字典，包含各类型资金数据

        """
        loader = self._get_loader(source or self._default_source)
        # 注意：底层加载器的get_fund_data方法不接受symbol参数
        # 而是获取市场整体的资金数据，然后可以根据symbol进行过滤
        return loader.get_fund_data(
            start_date=start_date,
            end_date=end_date,
            **kwargs,
        )

    def get_share_capital_data(
        self,
        symbols: list[str] | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
        data_types: list[str] | None = None,
        source: str | None = None,
        **kwargs: Any,
    ) -> Any:
        """获取股本数据，包括总股本、流通股本、限售股解禁等信息

        Args:
            symbols: 股票代码列表，如果为None则获取全市场数据
            start_date: 开始日期，格式YYYYMMDD
            end_date: 结束日期，格式YYYYMMDD
            data_types: 数据类型列表，支持['daily_basic', 'share_float']
            source: 数据源
            **kwargs: 其他参数

        Returns:
            Dict[str, pd.DataFrame]: 包含不同类型股本数据的字典

        """
        loader = self._get_loader(source or self._default_source)

        # 检查加载器是否支持股本数据获取
        if not hasattr(loader, "get_share_capital_data"):
            logging.getLogger(__name__).warning(
                f"Data source '{source or self._default_source}' "
                f"does not support share capital data",
            )
            import pandas as pd

            return {"daily_basic": pd.DataFrame(), "share_float": pd.DataFrame()}

        return loader.get_share_capital_data(
            symbols=symbols,
            start_date=start_date,
            end_date=end_date,
            data_types=data_types,
            **kwargs,
        )

    def get_daily_basic_data(
        self,
        symbols: list[str] | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
        source: str | None = None,
        **kwargs: Any,
    ) -> Any:
        """获取每日基本面数据（包含股本信息）

        这是get_share_capital_data的便捷方法，专门获取daily_basic数据

        Args:
            symbols: 股票代码列表
            start_date: 开始日期，格式YYYYMMDD
            end_date: 结束日期，格式YYYYMMDD
            source: 数据源
            **kwargs: 其他参数

        Returns:
            pd.DataFrame: 每日基本面数据，包含股本、市值、估值指标等

        """
        result = self.get_share_capital_data(
            symbols=symbols,
            start_date=start_date,
            end_date=end_date,
            data_types=["daily_basic"],
            source=source,
            **kwargs,
        )
        return result.get("daily_basic", pd.DataFrame())

    def get_share_float_data(
        self,
        symbols: list[str] | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
        source: str | None = None,
        **kwargs: Any,
    ) -> Any:
        """获取限售股解禁数据

        这是get_share_capital_data的便捷方法，专门获取share_float数据

        Args:
            symbols: 股票代码列表
            start_date: 开始日期，格式YYYYMMDD
            end_date: 结束日期，格式YYYYMMDD
            source: 数据源
            **kwargs: 其他参数

        Returns:
            pd.DataFrame: 限售股解禁数据

        """
        result = self.get_share_capital_data(
            symbols=symbols,
            start_date=start_date,
            end_date=end_date,
            data_types=["share_float"],
            source=source,
            **kwargs,
        )
        return result.get("share_float", pd.DataFrame())

    def batch_load_stock_data(
        self,
        symbols: list[str],
        start_date: str | None = None,
        end_date: str | None = None,
        frequency: str = "daily",
        source: str | None = None,
        fields: Iterable[str] | None = None,
        batch_size: int = 50,
        max_workers: int = 4,
        progress_callback: Callable | None = None,
        enable_resource_monitor: bool = False,
        resource_threshold: dict[str, float] | None = None,
        auto_downgrade: bool = False,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """批量加载股票数据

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
            enable_resource_monitor: 是否启用资源监控（需要psutil）
            resource_threshold: 资源阈值，如 {'cpu': 70, 'memory': 80}
            auto_downgrade: 资源超限时自动降级为顺序加载
            **kwargs: 其他参数

        Returns:
            dict: 包含成功和失败统计的结果字典

        """
        import concurrent.futures
        from threading import Lock

        results = {
            "success_count": 0,
            "failed_count": 0,
            "failed_symbols": [],
            "total_symbols": len(symbols),
            "mode": "parallel",  # parallel or sequential
        }

        # 资源监控和自动降级（任务8整合）
        if enable_resource_monitor and auto_downgrade:
            try:
                import psutil

                cpu_percent = psutil.cpu_percent(interval=0.1)
                memory_percent = psutil.virtual_memory().percent

                threshold = resource_threshold or {"cpu": 70, "memory": 80}

                if cpu_percent > threshold.get("cpu", 70) or memory_percent > threshold.get(
                    "memory", 80
                ):
                    logging.getLogger(__name__).warning(
                        f"资源超限（CPU: {cpu_percent:.1f}%, 内存: {memory_percent:.1f}%），"
                        f"自动降级为顺序加载"
                    )
                    return self._batch_load_sequential(
                        symbols,
                        start_date,
                        end_date,
                        frequency,
                        source,
                        fields,
                        progress_callback,
                        **kwargs,
                    )
            except ImportError:
                logging.getLogger(__name__).warning("psutil未安装，跳过资源监控")

        lock = Lock()

        def load_single_stock(symbol: str) -> tuple[str, bool, str | None]:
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
            f"批量加载完成: 成功 {results['success_count']}/{results['total_symbols']} 只股票",
        )

        return results

    def _batch_load_sequential(
        self,
        symbols: list[str],
        start_date: str | None = None,
        end_date: str | None = None,
        frequency: str = "daily",
        source: str | None = None,
        fields: Iterable[str] | None = None,
        progress_callback: Callable | None = None,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """顺序批量加载（降级方案）

        Args:
            symbols: 股票代码列表
            start_date: 开始日期
            end_date: 结束日期
            frequency: 数据频率
            source: 数据源
            fields: 字段列表
            progress_callback: 进度回调函数
            **kwargs: 其他参数

        Returns:
            dict: 包含成功和失败统计的结果字典

        """
        results = {
            "success_count": 0,
            "failed_count": 0,
            "failed_symbols": [],
            "total_symbols": len(symbols),
            "mode": "sequential",  # 标记为顺序模式
        }

        for idx, symbol in enumerate(symbols, 1):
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
                results["success_count"] += 1
            except Exception as e:
                error_msg = str(e)
                logging.getLogger(__name__).warning(f"加载股票 {symbol} 数据失败: {error_msg}")
                results["failed_count"] += 1
                results["failed_symbols"].append({"symbol": symbol, "error": error_msg})

            # 调用进度回调
            if progress_callback:
                try:
                    progress_callback(idx, results["total_symbols"], symbol)
                except Exception as e:
                    logging.getLogger(__name__).warning(f"进度回调函数执行失败: {e}")

        logging.getLogger(__name__).info(
            f"顺序加载完成: 成功 {results['success_count']}/{results['total_symbols']} 只股票",
        )

        return results
