from typing import Any, ClassVar, Optional

import pandas as pd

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
from core.settings import settings
from data.data_interface import BaseDataInterface, StandardDataFormat
from data.data_mapper import DataSourceMapper
from data.data_validator import DataValidator
from data.feature_calculator import FeatureCalculator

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
        data_cache: Optional[Any] = None,
        config_manager: Optional["ConfigManager"] = None,
    ):
        """
        初始化数据加载器

        :param data_cache: 数据缓存实例
        :param config_manager: 配置管理器实例
        """
        super().__init__()
        # 增加实例计数器
        DataLoader.instance_count += 1
        self.instance_id = DataLoader.instance_count
        logger.info(f"创建DataLoader实例 #{self.instance_id}")

        # 使用全局 settings 对象
        self.settings = settings
        # 兼容旧的 self.config 字典用法
        self.config = settings.model_dump(exclude_none=True)
        self.cm = config_manager or ConfigManager.get_instance()

        # 直接获取 DataSourceManager 实例
        from data.loader.data_source_manager import DataSourceManager

        self._source_manager = DataSourceManager.get_instance(config_manager=self.cm)

        if data_cache:
            self._data_cache = data_cache
        else:
            # 依赖 source_manager 来获取或创建 cache 实例
            self._data_cache = self._source_manager.data_cache

        # 从统一配置中获取分钟级数据配置
        self.minute_cfg = self.config.get("minute_data", {})

        # 初始化标准数据格式和数据源映射
        self.standard_format = StandardDataFormat()
        self.data_mapper = DataSourceMapper()
        # 新：初始化数据质量验证器
        dq_config = self.config.get("data_quality", {})
        self.data_quality = DataValidator(data_type="default", config=dq_config)

    def get_preferred_minute_frequency(self):
        """获取首选的分钟级频率"""
        if not self.minute_cfg.get("enabled", False):
            logger.info("分钟级数据未启用，返回日线频率")
            return "daily"

        default_freq = self.minute_cfg.get("default_frequency", "30min")
        supported_freq = self.minute_cfg.get("supported_frequencies", ["30min"])

        if default_freq in supported_freq:
            return default_freq
        elif supported_freq:
            return supported_freq[0]
        else:
            logger.warning("无可用的分钟级频率，返回日线频率")
            return "daily"

    @property
    def data_cache(self):
        """通过 source_manager 访问共享的 DataCache 实例"""
        if self._data_cache is None:
            # 依赖 source_manager 来获取或创建 cache 实例
            self._data_cache = self._source_manager.data_cache
        return self._data_cache

    @property
    def ts_pro(self):
        """向后兼容性：提供 ts_pro 属性访问"""
        if hasattr(self, "_tushare_loader") and self._tushare_loader:
            return getattr(self._tushare_loader, "pro", None)
        return getattr(self, "_pending_ts_pro", None)

    @ts_pro.setter
    def ts_pro(self, value):
        """向后兼容性：允许测试或外部注入 ts_pro（不影响生产默认行为）"""
        if hasattr(self, "_tushare_loader") and self._tushare_loader:
            self._tushare_loader.pro = value
        else:
            # 如果 tushare_loader 还未初始化，先缓存，待初始化后再赋值
            self._pending_ts_pro = value

    def load_stock_data(
        self,
        symbol: str,
        start_date: str,
        end_date: str,
        frequency: str = "daily",
        adjust: str = "qfq",
        data_config: dict | None = None,
    ) -> pd.DataFrame:
        """
        加载股票行情数据，所有复杂逻辑委托给 DataSourceManager 处理。

        :param symbol: 股票代码
        :param start_date: 开始日期, 格式'YYYY-MM-DD'
        :param end_date: 结束日期, 格式'YYYY-MM-DD'
        :param frequency: 数据频率, 可选'daily', '5min', '15min', '30min'
        :param adjust: 复权类型, 'qfq' (前复权), 'hfq' (后复权), '' (不复权)
        :param data_config: 数据源配置字典
        :return: 符合标准格式的股票行情数据DataFrame
        """
        source = data_config.get("source") if data_config else None

        data = self._load_data_from_source(
            symbol=symbol,
            start_date=start_date,
            end_date=end_date,
            frequency=frequency,
            adjust=adjust,
            source=source,
            data_type="stock",
        )

        if not data.empty and data_config and "features" in data_config:
            calculator = FeatureCalculator(data)
            data = calculator.calculate_features(data_config["features"])

        return data

    def _load_data_from_source(
        self, symbol, start_date, end_date, frequency, adjust, source, data_type
    ) -> pd.DataFrame:
        """
        核心数据加载逻辑，按优先级遍历数据源。
        """
        # 确定要使用的数据源优先级
        if source:
            sources = [source]
        else:
            sources = self._source_manager.get_source_priority(data_type)

        logger.info(f"开始加载 {data_type} 数据 for {symbol}, 优先级: {sources}")

        for source_name in sources:
            loader = self._source_manager.get_loader(source_name)
            if not loader:
                logger.warning(f"无法获取 {source_name} 的加载器，跳过。")
                continue

            try:
                logger.info(f"尝试从 {source_name} 加载数据...")
                data = pd.DataFrame()
                if data_type == "stock":
                    if frequency == "daily":
                        data = loader.load_daily(symbol, start_date, end_date, adjust)
                    else:
                        # 假设分钟级加载方法为 load_minute
                        if hasattr(loader, "load_minute"):
                            data = loader.load_minute(symbol, start_date, end_date, frequency)
                        else:
                            logger.warning(f"{source_name} 加载器不支持分钟级数据。")
                elif data_type == "index":
                    if hasattr(loader, "load_index_daily"):
                        data = loader.load_index_daily(symbol, start_date, end_date)
                    else:
                        logger.warning(f"{source_name} 加载器不支持指数数据。")

                if not data.empty:
                    logger.info(f"成功从 {source_name} 加载了 {len(data)} 条数据。")
                    # (可选) 在这里可以添加数据验证的逻辑
                    return data
                else:
                    logger.warning(f"{source_name} 未返回任何数据。")
            except Exception as e:
                logger.error(f"从 {source_name} 加载数据时出错: {e}", exc_info=True)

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
        logger.info(f"Loading index data for {index_code} from {source or 'default source'}")
        return pd.DataFrame()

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
