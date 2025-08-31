from datetime import datetime, timedelta
from typing import Any, ClassVar, List, Optional
import contextlib

import pandas as pd

from pydantic import BaseModel


class DataLoaderSettings(BaseModel):
    """
    配置 DataLoader 的行为。
    """

    # 在此处添加具体的配置字段，例如：
    # cache_enabled: bool = True
    # api_timeout: int = 30


# 新增：提供 tushare 模块级 shim，便于 tests 对 data.data_loader.ts.pro_api 打桩
try:
    import tushare as ts  # type: ignore
except Exception:

    class _TsShim:
        def pro_api(self, *args, **kwargs):  # pragma: no cover
            # 未安装 tushare 时，单测会通过 patch 覆盖该方法；此处仅占位
            raise AttributeError("tushare not available")

    ts = _TsShim()

from config.config_manager import ConfigManager
from core.logging.log_config import get_logger
from trad_data.data_cache import DataCache
from trad_data.loader.data_interface import DataInterface as BaseDataInterface
from trad_data.loader.data_source_manager import DataSourceManager

# 使用统一日志系统
logger = get_logger(__name__)


class DataLoader(BaseDataInterface):
    """
    数据加载器，负责从多个数据源获取股票、新闻等数据，实现标准数据接口
    """

    _instances: ClassVar[dict[type, "DataLoader"]] = {}

    @classmethod
    def get_instance(cls, **kwargs) -> "DataLoader":
        """获取DataLoader的单例实例，支持传递参数给构造函数。"""
        if cls not in cls._instances:
            cls._instances[cls] = cls(**kwargs)
        return cls._instances[cls]

    @classmethod
    def reset_instance(cls):
        """重置单例实例，仅用于测试。"""
        if cls in cls._instances:
            del cls._instances[cls]

    # 类级别计数器，用于跟踪实例创建
    instance_count = 0

    def __init__(
        self,
        settings: Optional[DataLoaderSettings] = None,
        data_cache: Optional[Any] = None,
        config_manager: Optional["ConfigManager"] = None,
    ):
        """
        初始化数据加载器

        :param settings: 数据加载器配置
        :param data_cache: 数据缓存实例
        :param config_manager: 配置管理器实例
        """
        super().__init__()
        # 如果未提供settings，则使用默认配置
        if settings is None:
            settings = DataLoaderSettings()

        self.cm = config_manager or ConfigManager.get_instance()
        self.config = self.cm.get_config().get("data_loader", {})

        self.stock_pool_manager = None  # 初始化为 None，等待后续通过 set_stock_pool_manager 设置

        # 直接获取 DataSourceManager 实例
        self.data_source_manager = DataSourceManager.get_instance()

        # 根据配置初始化数据源
        self.source_loaders: dict[str, Any] = {}
        self._initialize_data_sources()

        # 初始化数据缓存（统一配置）
        self.cache = data_cache or DataCache.get_instance(config=self.cm.get_config())

    def _initialize_data_sources(self):
        """根据配置注册或预热数据源。

        该方法会读取 ``config.json`` 中 ``data_loader`` 节点下的
        ``data_sources`` 配置，并按照各数据类型的优先级预先实例化
        对应的数据源加载器。这样可以在运行时更快地响应请求，并且
        在启动阶段就能发现潜在的依赖问题。

        当配置缺失或实例化失败时，会记录日志并跳过，回退到
        ``DataSourceManager`` 的默认行为。
        """

        if not isinstance(self.config, dict):
            logger.warning("Invalid data_loader configuration; skip data source initialization")
            return

        ds_cfg = self.config.get("data_sources", {})
        if not isinstance(ds_cfg, dict) or not ds_cfg:
            logger.warning("data_loader config missing 'data_sources'; using default priorities")
            return

        priority_cfg = ds_cfg.get("source_priority", {})
        if not isinstance(priority_cfg, dict) or not priority_cfg:
            logger.warning("No 'source_priority' found in data_loader config; using default priorities")
            return

        initialized: set[str] = set()
        for data_type in priority_cfg.keys():
            try:
                priorities = self.data_source_manager.get_source_priority(data_type)
            except Exception as e:  # pragma: no cover - defensive programming
                logger.error(f"Failed to obtain source priority for {data_type}: {e}")
                continue

            for source_name in priorities:
                if source_name in initialized:
                    continue
                try:
                    loader = self.data_source_manager.get_loader(source_name)
                    if loader is None:
                        logger.warning(f"Failed to instantiate loader for {source_name}")
                        continue
                    self.source_loaders[source_name] = loader
                    if hasattr(loader, "warm_up"):
                        with contextlib.suppress(Exception):
                            loader.warm_up()
                    initialized.add(source_name)
                except Exception as e:  # pragma: no cover - defensive programming
                    logger.error(f"Error initializing data source {source_name}: {e}")

        if not initialized:
            logger.warning("No data sources were initialized; falling back to on-demand loading")
        else:
            logger.info(f"Pre-initialized data sources: {sorted(initialized)}")

    def set_stock_pool_manager(self, stock_pool_manager: Any):
        """
        设置股票池管理器实例，以解决循环依赖问题。

        Args:
            stock_pool_manager (Any): 股票池管理器实例。
        """
        self.stock_pool_manager = stock_pool_manager

    def load_stock_data(
        self,
        symbol: str,
        start_date: str,
        end_date: str,
        frequency: str = "daily",
        adjust: str = "qfq",
        source: Optional[str] = None,
        data_config=None,  # 保持与 get_stock_data 接口一致
    ) -> pd.DataFrame:
        """
        加载股票数据，实现标准数据接口，支持日线和分钟级数据。
        此方法会根据 frequency 决定具体的数据类型（daily/minute），然后通过 _load_data_from_source
        方法，依据 config.json 中配置的优先级来动态选择数据源进行加载。

        :param symbol: 股票代码
        :param start_date: 开始日期
        :param end_date: 结束日期
        :param frequency: 数据频率，支持 'daily', '5min', '15min', '30min', '60min'
        :param adjust: 复权类型，'qfq' (前复权), 'hfq' (后复权), '' (不复权)
        :param source: 指定数据源，如 'tushare', 'akshare'。为 None 时按优先级自动选择。
        :return: 符合标准格式的股票数据 DataFrame
        """
        data_type = "stock_minute" if "min" in frequency else "stock_daily"
        logger.info(f"Loading {data_type} for {symbol} from {source or 'default source'}")

        return self._load_data_from_source(
            data_type=data_type,
            symbol=symbol,
            start_date=start_date,
            end_date=end_date,
            frequency=frequency,
            adjust=adjust,
            source=source,
        )

    def load_stock_basic(self, exchange: str = "", list_status: str = "L", fields: str = "") -> pd.DataFrame:
        """
        从配置的数据源加载股票基础信息。
        此方法会通过 _load_data_from_source 方法，依据 config.json 中配置的
        'stock_basic' 优先级来动态选择数据源进行加载。
        """
        return self._load_data_from_source(
            data_type="stock_basic",
            symbol="",  # 股票基础信息通常不需要 symbol
            exchange=exchange,
            list_status=list_status,
            fields=fields,
        )

    def load_daily_basic(self, ts_codes: list[str], fields: str = "") -> pd.DataFrame:
        """
        从配置的数据源加载日线基础数据。
        此方法会通过 _load_data_from_source 方法，依据 config.json 中配置的
        'daily_basic' 优先级来动态选择数据源进行加载。
        """
        return self._load_data_from_source(
            data_type="daily_basic",
            symbol=",".join(ts_codes),  # 将列表转换为字符串
            ts_codes=ts_codes,
            fields=fields,
        )

    def load_stock_daily(self, stock_code: str, start_date: str, end_date: str, **kwargs) -> pd.DataFrame | None:
        return self.load_stock_data(
            symbol=stock_code, start_date=start_date, end_date=end_date, frequency="daily", **kwargs
        )

    def load_stock_minute(self, stock_code: str, **kwargs) -> pd.DataFrame | None:
        # The abstract method signature is missing start/end dates, so we expect them in kwargs.
        start_date = kwargs.pop("start_date")
        end_date = kwargs.pop("end_date")
        # Default frequency to 5min if not provided
        frequency = kwargs.pop("frequency", "5min")
        return self.load_stock_data(
            symbol=stock_code, start_date=start_date, end_date=end_date, frequency=frequency, **kwargs
        )

    def load_index_daily(self, index_code: str, start_date: str, end_date: str, **kwargs) -> pd.DataFrame | None:
        return self._load_data_from_source(
            data_type="index_daily", symbol=index_code, start_date=start_date, end_date=end_date, **kwargs
        )

    def _load_data_from_source(
        self, data_type: str, symbol: str, start_date: Optional[str] = None, end_date: Optional[str] = None, **kwargs
    ) -> pd.DataFrame:
        """
        核心数据加载逻辑，根据数据类型和配置的优先级，遍历数据源进行加载。
        这是所有数据加载请求的统一入口。

        :param data_type: 数据类型 (e.g., 'stock_daily', 'stock_basic', 'index_daily')
        :param symbol: 标的代码
        :param start_date: 开始日期
        :param end_date: 结束日期
        :param kwargs: 其他传递给各数据源加载器的参数 (e.g., frequency, adjust, fields, source)
        :return: 加载到的数据 DataFrame
        """
        source_override = kwargs.get("source")
        sources = [source_override] if source_override else self.data_source_manager.get_source_priority(data_type)

        logger.info(f"开始加载 {data_type} 数据 for '{symbol or 'all'}', 优先级: {sources}")

        for source_name in sources:
            loader = self.data_source_manager.get_loader(source_name)
            if not loader:
                logger.warning(f"无法获取 {source_name} 的加载器，跳过。")
                continue

            try:
                logger.info(f"尝试从 {source_name} 加载 {data_type} 数据...")
                # 约定：loader中的方法名应为 load_{data_type}
                load_method_name = f"load_{data_type}"

                # 准备参数 - 根据数据类型调整参数
                if data_type == "stock_basic":
                    # stock_basic不需要symbol参数
                    params = {k: v for k, v in kwargs.items() if v is not None}
                    params.update(
                        {
                            "exchange": kwargs.get("exchange", ""),
                            "list_status": kwargs.get("list_status", "L"),
                            "fields": kwargs.get("fields", ""),
                        }
                    )
                else:
                    # 根据数据源方法签名调整参数名
                    if source_name in ["baostock", "tushare", "akshare"]:
                        params = {"stock_code": symbol, "start_date": start_date, "end_date": end_date, **kwargs}
                    else:
                        params = {"symbol": symbol, "start_date": start_date, "end_date": end_date, **kwargs}

                # 过滤掉值为None的参数，以适配不同加载函数的签名
                final_params = {k: v for k, v in params.items() if v is not None and v != ""}

                data = pd.DataFrame()
                if hasattr(loader, load_method_name):
                    load_method = getattr(loader, load_method_name)
                    data = load_method(**final_params)
                # 兼容旧有或特殊方法名
                elif data_type == "stock_daily" and hasattr(loader, "load_daily"):
                    data = loader.load_daily(symbol, start_date, end_date, kwargs.get("adjust", ""))
                elif data_type == "stock_minute" and hasattr(loader, "load_minute"):
                    data = loader.load_minute(symbol, start_date, end_date, kwargs.get("frequency", "5min"))
                elif data_type == "index_daily" and hasattr(loader, "load_index_daily"):
                    data = loader.load_index_daily(symbol, start_date, end_date)
                elif data_type == "index_minute" and hasattr(loader, "load_index_minute"):
                    data = loader.load_index_minute(symbol, start_date, end_date, kwargs.get("frequency", "5min"))
                else:
                    logger.warning(
                        f"加载器 {source_name} 中未找到约定的加载方法 {load_method_name}，也无兼容方法，跳过。"
                    )
                    continue

                if data is not None and not data.empty:
                    logger.info(f"成功从 {source_name} 加载了 {len(data)} 条 {data_type} 数据。")
                    # TODO: 在此添加数据验证逻辑
                    return data
                else:
                    logger.warning(f"{source_name} 未返回任何 {data_type} 数据。")
            except Exception as e:
                logger.error(f"从 {source_name} 加载 {data_type} 数据时出错: {e}", exc_info=True)

        logger.error(f"尝试了所有数据源，但未能加载 {data_type} 数据 for {symbol}。")
        return pd.DataFrame()

    def load_index_data(
        self, index_code: str, start_date: str, end_date: str, frequency: str = "daily", source: str | None = None
    ) -> pd.DataFrame:
        """
        加载指数数据，实现标准数据接口，支持日线和分钟级数据
        :param index_code: 指数代码
        :param start_date: 开始日期
        :param end_date: 结束日期
        :param frequency: 数据频率，支持 'daily', '5min', '15min', '30min', '60min'
        :param source: 数据源，支持 'akshare', 'tushare', 'baostock'，为 None 时按优先级自动选择
        :return: 符合标准格式的指数数据DataFrame
        """
        data_type = "index_minute" if "min" in frequency else "index_daily"
        logger.info(f"Loading {data_type} for {index_code} from {source or 'default source'}")
        return self._load_data_from_source(
            data_type=data_type,
            symbol=index_code,
            start_date=start_date,
            end_date=end_date,
            frequency=frequency,
            source=source,
        )

    # 实现抽象方法
    def get_stock_data(self, symbol: str, start_date: str, end_date: str, data_config=None) -> pd.DataFrame:
        """获取股票数据

        Args:
            symbol: 股票代码
            start_date: 开始日期，格式'YYYY-MM-DD'
            end_date: 结束日期，格式'YYYY-MM-DD'
            data_config: 数据源配置

        Returns:
            股票数据DataFrame
        """
        return self.load_stock_data(symbol, start_date, end_date, data_config=data_config)

    def get_index_data(self, index_code: str, start_date: str, end_date: str) -> pd.DataFrame:
        """获取指数数据

        Args:
            index_code: 指数代码
            start_date: 开始日期，格式'YYYY-MM-DD'
            end_date: 结束日期，格式'YYYY-MM-DD'

        Returns:
            指数数据DataFrame
        """
        return self.load_index_data(index_code, start_date, end_date)

    def get_financial_data(self, symbol: str, start_date: str, end_date: str) -> pd.DataFrame:
        """获取财务数据 (尚未实现)"""
        raise NotImplementedError("Financial data loading is not implemented yet.")

    def load_news(
        self,
        stock_codes: List[str],
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        limit: int = 100,
        include_authoritative: bool = True,
    ) -> pd.DataFrame:
        """
        加载新闻数据（集成财联社、新华社权威新闻源）

        :param stock_codes: 股票代码列表
        :param start_date: 开始日期，格式'YYYY-MM-DD'，默认为30天前
        :param end_date: 结束日期，格式'YYYY-MM-DD'，默认为今天
        :param limit: 返回新闻数量限制
        :param include_authoritative: 是否包含财联社、新华社等权威新闻源
        :return: 标准化格式的新闻数据DataFrame
        """
        try:
            # 默认日期范围
            if not end_date:
                end_date = datetime.now().strftime("%Y-%m-%d")
            if not start_date:
                start_date = (datetime.now() - timedelta(days=30)).strftime("%Y-%m-%d")

            from news.loaders.akshare_news_loader import AkShareNewsLoader
            from news.loaders.reliable_news_loader import ReliableNewsLoader

            all_news_data = []

            # 1. 权威新闻源（财联社+新华社）
            if include_authoritative:
                try:
                    authoritative_loader = ReliableNewsLoader()

                    # 获取实时权威新闻
                    authoritative_news = authoritative_loader.fetch_news_data(
                        symbol=stock_codes[0] if stock_codes and stock_codes != ["all"] else "all",
                        start_date=start_date,
                        end_date=end_date,
                        limit=limit // 2,  # 权威新闻占一半配额
                    )

                    # 转换为统一格式
                    for news in authoritative_news:
                        all_news_data.append(
                            {
                                "date": news["date"],
                                "title": news["title"],
                                "content": news["content"],
                                "source": news["source"],
                                "symbol": news.get(
                                    "symbol", stock_codes[0] if stock_codes and stock_codes != ["all"] else "all"
                                ),
                                "source_weight": news.get("source_weight", 0.85),
                                "category": "权威新闻",
                                "importance": news.get("importance", 3),
                            }
                        )

                    logger.info(f"成功获取 {len(authoritative_news)} 条权威新闻")

                except Exception as e:
                    logger.warning(f"权威新闻源获取失败: {e}")

            # 2. 普通新闻源（AkShare）
            try:
                ak_loader = AkShareNewsLoader()

                # 支持"all"获取市场新闻
                if "all" in stock_codes:
                    ak_news = ak_loader.fetch_news_data(
                        symbol="all", start_date=start_date, end_date=end_date, limit=limit - len(all_news_data)
                    )
                else:
                    # 获取指定股票的新闻
                    ak_news = []
                    for symbol in stock_codes:
                        stock_news = ak_loader.fetch_financial_news(
                            symbol=symbol,
                            start_date=start_date,
                            end_date=end_date,
                            limit=max((limit - len(all_news_data)) // len(stock_codes), 5),
                        )
                        ak_news.extend(stock_news)

                # 转换为统一格式
                for news in ak_news:
                    all_news_data.append(
                        {
                            "date": news.get("date", datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
                            "title": news.get("title", "无标题"),
                            "content": news.get("content", ""),
                            "source": news.get("source", "未知"),
                            "symbol": news.get(
                                "symbol", stock_codes[0] if stock_codes and stock_codes != ["all"] else "all"
                            ),
                            "source_weight": 0.7,  # 普通新闻源权重较低
                            "category": "普通新闻",
                            "importance": 2,
                        }
                    )

                logger.info(f"成功获取 {len(ak_news)} 条普通新闻")

            except Exception as e:
                logger.warning(f"普通新闻源获取失败: {e}")

            # 转换为DataFrame
            if all_news_data:
                df = pd.DataFrame(all_news_data)

                # 数据标准化
                df["date"] = pd.to_datetime(df["date"])
                df["source_weight"] = pd.to_numeric(df["source_weight"], errors="coerce").fillna(0.7)
                df["importance"] = pd.to_numeric(df["importance"], errors="coerce").fillna(2)

                # 按权重和日期排序（权威新闻优先）
                df = df.sort_values(["source_weight", "date"], ascending=[False, False])

                # 去重（基于标题和来源）
                df = df.drop_duplicates(subset=["title", "source"], keep="first")

                # 限制数量
                df = df.head(limit)

                # 重置索引
                df = df.reset_index(drop=True)

                logger.info(f"总计获取 {len(df)} 条新闻数据（权威新闻优先）")
                return df
            else:
                logger.warning("未获取到任何新闻数据")
                return pd.DataFrame(
                    columns=["date", "title", "content", "source", "symbol", "source_weight", "category", "importance"]
                )

        except Exception as e:
            logger.error(f"加载新闻数据失败: {e}", exc_info=True)
            return pd.DataFrame(
                columns=["date", "title", "content", "source", "symbol", "source_weight", "category", "importance"]
            )
