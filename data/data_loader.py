import threading
import time

from datetime import datetime, timedelta
from typing import Any, ClassVar, Dict, List, Optional

import akshare as ak
import baostock as bs
import numpy as np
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
from data.data_interface import BaseDataInterface, StandardDataFormat
from data.data_mapper import DataSourceMapper
from data.data_validator import DataValidator
from data.sources.akshare.akshare_loader import AkshareLoader
from data.sources.baostock.baostock_loader import BaostockLoader
from data.sources.tushare.tushare_config import TushareConfig
from data.sources.tushare.tushare_loader import TushareLoader
from data.stock_pool_manager import StockPoolManager
from utils.log_config import get_logger
from utils.settings import settings

# 使用统一日志系统
logger = get_logger(__name__)


class DataLoader(BaseDataInterface):
    """
    数据加载器，负责从多个数据源获取股票、新闻等数据，实现标准数据接口
    """

    _instances: ClassVar[dict[type, "DataLoader"]] = {}

    @classmethod
    def get_instance(cls) -> "DataLoader":
        """获取DataLoader的单例实例。"""
        # 使用调用者的类作为键，支持子类化
        if cls not in cls._instances:
            cls._instances[cls] = cls()
        return cls._instances[cls]

    @classmethod
    def reset_instance(cls):
        """重置单例实例，仅用于测试。"""
        if cls in cls._instances:
            del cls._instances[cls]

    # 类级别计数器，用于跟踪实例创建
    instance_count = 0

    def __init__(self, data_cache: Optional[Any] = None, config_manager: Optional['ConfigManager'] = None, start_incremental_update: bool = True):
        """
        初始化数据加载器

        :param data_cache: 数据缓存实例
        :param config_manager: 配置管理器实例
        :param start_incremental_update: 是否启动增量更新线程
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

        if data_cache:
            self._data_cache = data_cache
        else:
            from data.data_cache import DataCache
            self._data_cache = DataCache(config=self.cm.get_config())

        # 从统一配置中获取分钟级数据配置
        self.minute_cfg = self.config.get("minute_data", {})

        # 初始化数据源
        self._init_sources()
        # 添加Tushare API调用频率控制
        self.last_tushare_call = 0
        # 5000积分档次：500次/分钟，设为450次/分钟留安全余量 = 60/450 = 0.133秒
        self.tushare_call_interval = 0.133  # 根据5000积分档次调整：450次/分钟
        # 延迟加载对象
        self._source_manager = None
        self._stock_pool_manager = StockPoolManager(config_manager=self.cm)
        self._stock_pool_manager.set_data_loader(self)  # 注入DataLoader实例并完成初始化
        # 启动增量更新
        if start_incremental_update:
            self._start_incremental_update()

        # 初始化标准数据格式和数据源映射
        self.standard_format = StandardDataFormat()
        self.data_mapper = DataSourceMapper()
        # 新：初始化数据质量验证器
        dq_config = self.config.get("data_quality", {})
        self.data_quality = DataValidator(data_type="default", config=dq_config)
        # 新：初始化独立的Tushare加载器，pro API将在其内部首次使用时按需初始化
        self._tushare_loader = TushareLoader(TushareConfig.from_unified_config(self.config))
        # 新：初始化独立的 Akshare 与 Baostock 加载器，用于委托
        try:
            # 将 ak 模块注入 AkshareLoader，便于 tests 对 data.data_loader.ak 的打桩能生效
            self._akshare_loader = AkshareLoader(self.config.get("akshare", {}), ak_module=ak)
        except Exception as e:
            logger.error(f"实例 #{self.instance_id} - 初始化 AkshareLoader 失败: {e}")
            self._akshare_loader = None
        try:
            self._baostock_loader = BaostockLoader(self.config.get("baostock", {}))
        except Exception as e:
            logger.error(f"实例 #{self.instance_id} - 初始化 BaostockLoader 失败: {e}")
            self._baostock_loader = None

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

    def _init_sources(self):
        """初始化数据源连接"""
        # 调试信息：打印config内容
        logger.info(f"实例 #{self.instance_id} - Config contents: {self.config}")
        # 不再单独维护 ts_pro，统一通过 _tushare_loader 管理
        logger.info(
            f"实例 #{self.instance_id} - 'tushare_token' in config: {'Yes' if 'tushare_token' in self.config else 'No'}"
        )

        # 初始化Baostock
        try:
            lg = bs.login()
            if lg.error_code != "0":
                logger.error(f"实例 #{self.instance_id} - Baostock login failed: {lg.error_msg}")
                self.bs_connected = False
            else:
                logger.info(f"实例 #{self.instance_id} - Baostock login successful")
                self.bs_connected = True
        except Exception as e:
            logger.error(f"实例 #{self.instance_id} - Failed to initialize Baostock: {e}")
            self.bs_connected = False

    @property
    def source_manager(self):
        if self._source_manager is None:
            # 动态导入以避免循环依赖
            from data.data_source_manager import DataSourceManager

            self._source_manager = DataSourceManager(self.config)
        return self._source_manager

    @property
    def stock_pool_manager(self):
        if self._stock_pool_manager is None:
            # 动态导入以避免循环依赖
            from data.stock_pool_manager import StockPoolManager

            self._stock_pool_manager = StockPoolManager(config_manager=self.cm)
            self._stock_pool_manager.set_data_loader(self)  # 注入DataLoader实例并完成初始化
        return self._stock_pool_manager

    @property
    def data_cache(self):
        """通过 source_manager 访问共享的 DataCache 实例"""
        if self._data_cache is None:
            # 依赖 source_manager 来获取或创建 cache 实例
            self._data_cache = self.source_manager.data_cache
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

    def _start_incremental_update(self):
        """启动增量更新线程"""

        def update_periodically():
            while True:
                try:
                    # 检查是否需要更新
                    config = self.source_manager.incremental_update_config
                    update_time = config["update_time"]
                    hour, minute = map(int, update_time.split(":"))
                    now = datetime.now()
                    next_update = datetime(now.year, now.month, now.day, hour, minute)
                    if now >= next_update:
                        next_update += timedelta(days=1)
                    wait_time = (next_update - now).total_seconds()
                    logger.info(f"Next incremental update scheduled at {next_update}, waiting {wait_time:.2f} seconds")
                    time.sleep(wait_time)
                    # 执行增量更新
                    logger.info("Starting incremental data update...")
                    self.source_manager.perform_incremental_update()
                    logger.info("Incremental data update completed")
                except Exception as e:
                    logger.error(f"Incremental update failed: {e}")
                    time.sleep(3600)  # 发生错误时，1小时后重试

        update_thread = threading.Thread(target=update_periodically, daemon=True)
        update_thread.start()
        logger.info("Started incremental data update thread")

    def _wait_for_tushare_rate_limit(self):
        """等待直到可以安全调用Tushare API"""
        import time

        current_time = time.time()
        elapsed = current_time - self.last_tushare_call
        if elapsed < self.tushare_call_interval:
            wait_time = self.tushare_call_interval - elapsed
            logger.info(f"Waiting {wait_time:.2f} seconds due to Tushare rate limit")
            time.sleep(wait_time)
        self.last_tushare_call = time.time()

    def _postprocess_and_validate(self, df: pd.DataFrame, data_type: str, symbol: str) -> pd.DataFrame:
        """
        统一的数据后置处理和校验钩子
        """
        if df.empty:
            logger.warning(f"Skipping validation for empty dataframe of {data_type} {symbol}")
            return df

        # 获取数据质量总开关和配置
        dq_config = self.config.get("data_quality", {})
        is_enabled = dq_config.get("enabled", False)

        if not is_enabled:
            logger.info(f"Data validation is disabled for {data_type} {symbol}. Skipping.")
            return df

        # 实例化 Validator
        validator = DataValidator(data_type, dq_config)

        logger.info(f"Running data validation for {data_type} {symbol}...")
        validated_df, report = validator.validate(df, symbol)

        # 打印报告摘要
        logger.info(f"Data validation report for {symbol}:\n{report.get_summary()}")

        return validated_df

    def _ensure_baostock_connection(self):
        """确保 Baostock 连接状态，必要时重连"""
        try:
            # 检查当前连接状态
            if not hasattr(self, "bs_connected") or not self.bs_connected:
                logger.info("Attempting to connect to Baostock...")
                lg = bs.login()
                if lg.error_code == "0":
                    self.bs_connected = True
                    logger.info("Baostock connection successful")
                    return True
                else:
                    logger.error(f"Baostock login failed: {lg.error_msg}")
                    self.bs_connected = False
                    return False
            else:
                # 连接存在，测试是否有效
                try:
                    # 用简单查询测试连接
                    test_rs = bs.query_history_k_data_plus(
                        "sh.000001",
                        "date,close",
                        start_date="2024-01-01",
                        end_date="2024-01-02",
                        frequency="d",
                        adjustflag="3",
                    )
                    if test_rs.error_code == "0":
                        logger.debug("Baostock connection verified")
                        return True
                    else:
                        logger.warning(f"Baostock connection test failed: {test_rs.error_msg}, reconnecting...")
                        # 重连
                        lg = bs.login()
                        if lg.error_code == "0":
                            self.bs_connected = True
                            logger.info("Baostock reconnected successfully")
                            return True
                        else:
                            logger.error(f"Baostock reconnection failed: {lg.error_msg}")
                            self.bs_connected = False
                            return False
                except Exception as e:
                    logger.warning(f"Baostock connection test error: {e}, reconnecting...")
                    # 重连
                    lg = bs.login()
                    if lg.error_code == "0":
                        self.bs_connected = True
                        logger.info("Baostock reconnected successfully")
                        return True
                    else:
                        logger.error(f"Baostock reconnection failed: {lg.error_msg}")
                        self.bs_connected = False
                        return False
        except Exception as e:
            logger.error(f"Baostock connection check failed: {e}")
            self.bs_connected = False
            return False

    def _convert_to_baostock_symbol(self, symbol: str) -> str:
        """
        将股票代码或指数代码转换为 Baostock 标准格式
        :param symbol: 原始代码（如 '000001', '600000', 'sh.600000', '000001.SH'）
        :return: Baostock 格式的代码（如 'sz.000001', 'sh.600000', 'sh.000001'）
        """
        # 如果已经是 Baostock 格式，直接返回
        if symbol.startswith(("sh.", "sz.")):
            return symbol

        # 处理带点的格式（如 000001.SH, 000001.SZ）
        if "." in symbol:
            parts = symbol.split(".")
            code = parts[0]
            market = parts[1].upper()
            if market == "SH":
                return f"sh.{code}"
            elif market == "SZ":
                return f"sz.{code}"
            else:
                logger.warning(f"Unknown market suffix: {market}, defaulting to sh.{code}")
                return f"sh.{code}"

        # 6位数字代码，需要添加市场前缀
        if len(symbol) == 6 and symbol.isdigit():
            # 指数代码逻辑
            if symbol.startswith("000"):
                # 沪市主要指数：000001(上证指数), 000002(A股指数), 000003(B股指数),
                # 000008(综合指数), 000009(上证380), 000010(上证180), 000016(上证50),
                # 000300(沪深300), 000905(中证500), 000852(中证1000)
                major_sh_indices = [
                    "000001",
                    "000002",
                    "000003",
                    "000008",
                    "000009",
                    "000010",
                    "000016",
                    "000300",
                    "000905",
                    "000852",
                ]
                if symbol in major_sh_indices:
                    return f"sh.{symbol}"
                else:
                    return f"sz.{symbol}"  # 其他000开头的默认为深市
            elif symbol.startswith("399"):
                # 深市指数：399001(深证成指), 399006(创业板指), 399005(中小板指) 等
                return f"sz.{symbol}"
            # 股票代码逻辑
            elif symbol.startswith("6"):
                # 沪市股票：以6开头
                return f"sh.{symbol}"
            elif symbol.startswith(("0", "2", "3")):
                # 深市股票：以0、2、3开头
                return f"sz.{symbol}"
            else:
                logger.warning(f"Unknown code format: {symbol}, defaulting to sh.{symbol}")
                return f"sh.{symbol}"

        # 其他格式，尝试提取数字部分
        import re

        numbers = re.findall(r"\d+", symbol)
        if numbers:
            code = numbers[0]
            if len(code) == 6:
                # 递归调用自己处理提取的代码
                return self._convert_to_baostock_symbol(code)

        logger.error(f"Unable to convert symbol to Baostock format: {symbol}")
        return symbol

    def _normalize_symbol_format(self, symbol: str, target_format: str = "standard") -> str:
        """
        标准化股票代码格式，增强不同数据源的兼容性

        Args:
            symbol: 原始股票代码
            target_format: 目标格式 ('standard', 'tushare', 'akshare', 'baostock')

        Returns:
            标准化后的股票代码
        """
        try:
            # 如果已经是标准格式，可能不需要转换
            if "." in symbol and len(symbol.split(".")[0]) == 6:
                code, exchange = symbol.split(".")

                if target_format == "standard" or target_format == "tushare":
                    # 标准格式: 600519.SH, 000001.SZ
                    return f"{code}.{exchange.upper()}"
                elif target_format == "akshare":
                    # AkShare格式: sh600519, sz000001
                    return f"{exchange.lower()}{code}"
                elif target_format == "baostock":
                    # Baostock格式: sh.600519, sz.000001
                    return f"{exchange.lower()}.{code}"

            # 处理6位数字代码
            if len(symbol) == 6 and symbol.isdigit():
                # 根据代码判断交易所
                if symbol.startswith("6"):
                    exchange_std = "SH"
                    exchange_lower = "sh"
                elif symbol.startswith(("0", "2", "3")):
                    exchange_std = "SZ"
                    exchange_lower = "sz"
                else:
                    # 默认为沪市
                    exchange_std = "SH"
                    exchange_lower = "sh"

                if target_format == "standard" or target_format == "tushare":
                    return f"{symbol}.{exchange_std}"
                elif target_format == "akshare":
                    return f"{exchange_lower}{symbol}"
                elif target_format == "baostock":
                    return f"{exchange_lower}.{symbol}"

            # 如果是其他格式，尝试提取代码部分
            import re
            code_match = re.search(r'\d{6}', symbol)
            if code_match:
                return self._normalize_symbol_format(code_match.group(), target_format)

            logger.warning(f"无法标准化股票代码: {symbol}，返回原始值")
            return symbol

        except Exception as e:
            logger.error(f"股票代码格式标准化失败: {symbol} -> {target_format}, 错误: {e}")
            return symbol

    def _load_minute_data(
        self, symbol: str, start_date: str, end_date: str, source: str, frequency: str
    ) -> pd.DataFrame:
        """
        加载分钟级K线数据（通用方法）
        :param symbol: 股票代码
        :param start_date: 开始日期, 格式'YYYY-MM-DD'
        :param end_date: 结束日期, 格式'YYYY-MM-DD'
        :param source: 数据源
        :param frequency: 分钟频率，如'15min', '30min'等
        :return: 分钟级K线数据DataFrame
        """
        logger.info(f"Loading {frequency} K-line data for {symbol} from {start_date} to {end_date} using {source}")

        if source == "tushare" and getattr(self._tushare_loader, "pro", None):
            return self._load_tushare_minute_data(symbol, start_date, end_date, frequency)
        elif source == "akshare":
            return self._load_akshare_minute_data(symbol, start_date, end_date, frequency)
        elif source == "baostock":
            return self._load_baostock_minute_data(symbol, start_date, end_date, frequency)
        else:
            logger.error(f"Unsupported source for {frequency} data: {source}")
            return pd.DataFrame()

    def _load_15min_data(self, symbol: str, start_date: str, end_date: str, source: str) -> pd.DataFrame:
        """加载15分钟K线数据（兼容性方法）"""
        return self._load_minute_data(symbol, start_date, end_date, source, "15min")

    def _load_5min_data(self, symbol: str, start_date: str, end_date: str, source: str) -> pd.DataFrame:
        """
        加载5分钟K线数据
        :param symbol: 股票代码
        :param start_date: 开始日期, 格式'YYYY-MM-DD'
        :param end_date: 结束日期, 格式'YYYY-MM-DD'
        :param source: 数据源
        :return: 5分钟K线数据DataFrame
        """
        logger.info(f"Loading 5min K-line data for {symbol} from {start_date} to {end_date} using {source}")

        if source == "tushare" and getattr(self._tushare_loader, "pro", None) is not None:
            return self._load_tushare_minute_data(symbol, start_date, end_date, "5min")
        elif source == "akshare":
            return self._load_akshare_minute_data(symbol, start_date, end_date, "5min")
        else:
            logger.error(f"Unsupported source for 5min data: {source}")
            return pd.DataFrame()

    def _load_tushare_minute_data(self, symbol: str, start_date: str, end_date: str, frequency: str) -> pd.DataFrame:
        """
        从Tushare加载分钟级K线数据（受功能开关控制）
        :param frequency: 分钟频率，支持'5min', '15min', '30min', '60min'
        """
        # 功能开关：如果未启用，直接返回空并提示
        if not self.minute_cfg.get("minute_data_settings", {}).get("enabled", False):
            logger.warning(
                f"分钟级数据功能未启用（config/minute_data_config.json -> enabled=false），跳过Tushare {frequency} 拉取"
            )
            return pd.DataFrame()

        # 检查是否支持该频率
        supported_frequencies = self.minute_cfg.get("minute_data_settings", {}).get("supported_frequencies", [])
        if frequency not in supported_frequencies:
            logger.warning(f"频率 {frequency} 不在支持列表中 {supported_frequencies}，跳过")
            return pd.DataFrame()

        # 委托给 TushareLoader（优先）
        if hasattr(self, "_tushare_loader") and self._tushare_loader and self._tushare_loader.pro:
            logger.info(f"Using TushareLoader delegation for {symbol} {frequency}")
            std_df = self._tushare_loader.load_minute(symbol, start_date, end_date, frequency)
            if not std_df.empty:
                logger.info(
                    f"TushareLoader delegation successful for {symbol} {frequency}, {len(std_df)} rows in standard format"
                )
                return std_df
            else:
                logger.warning(
                    f"TushareLoader returned empty data for {symbol} {frequency}, falling back to legacy implementation"
                )

        # 继续原逻辑
        try:
            # 转换股票代码格式为 Tushare 标准格式
            if "." not in symbol:
                if symbol.startswith(("000", "001", "002", "003", "300")):
                    ts_symbol = f"{symbol}.SZ"
                elif symbol.startswith("6"):
                    ts_symbol = f"{symbol}.SH"
                else:
                    ts_symbol = symbol
            else:
                ts_symbol = symbol

            # 优先委托给 TushareLoader（上方已尝试委托并回退，这里兜底使用其 pro）
            if hasattr(self, "_tushare_loader") and self._tushare_loader and self._tushare_loader.pro:
                self._wait_for_tushare_rate_limit()
                df = self._tushare_loader.pro.minute_bar(
                    ts_code=ts_symbol,
                    freq=frequency,
                    start_date=start_date.replace("-", ""),
                    end_date=end_date.replace("-", ""),
                )
                logger.info(f"Successfully fetched {frequency} data from Tushare for {ts_symbol} (original: {symbol})")
            else:
                logger.error("TushareLoader not available for minute fetch")
                return pd.DataFrame()

            main_fields = ["ts_code", "trade_time", "open", "high", "low", "close", "volume", "amount"]
            df = df[main_fields]
            df["trade_time"] = pd.to_datetime(df["trade_time"])
            df["hour"] = df["trade_time"].dt.hour
            df["minute"] = df["trade_time"].dt.minute

            # 过滤交易时间
            morning_mask = (
                ((df["hour"] == 9) & (df["minute"] >= 30))
                | (df["hour"] == 10)
                | ((df["hour"] == 11) & (df["minute"] <= 30))
            )
            afternoon_mask = ((df["hour"] >= 13) & (df["hour"] < 15)) | ((df["hour"] == 15) & (df["minute"] == 0))
            df = df[morning_mask | afternoon_mask].copy()
            df = df.drop(columns=["hour", "minute"]).reset_index(drop=True)
            logger.info(f"Filtered {frequency} data to trading hours, remaining rows: {len(df)}")
            return df
        except Exception as e:
            logger.error(f"Failed to fetch {frequency} data from Tushare for {symbol}: {e}")
            return pd.DataFrame()

    def _load_baostock_minute_data(self, symbol: str, start_date: str, end_date: str, frequency: str) -> pd.DataFrame:
        """
        从Baostock加载分钟级K线数据
        :param frequency: 分钟频率，支持'5min', '15min', '30min', '60min'
        """
        try:
            # 功能开关：如果未启用，直接返回空并提示
            if not self.minute_cfg.get("minute_data_settings", {}).get("enabled", False):
                logger.warning(
                    f"分钟级数据功能未启用（config/minute_data_config.json -> enabled=false），跳过Baostock {frequency} 拉取"
                )
                return pd.DataFrame()

            # 检查是否支持该频率
            supported_frequencies = self.minute_cfg.get("minute_data_settings", {}).get("supported_frequencies", [])
            if frequency not in supported_frequencies:
                logger.warning(f"频率 {frequency} 不在支持列表中 {supported_frequencies}，跳过")
                return pd.DataFrame()

            # 检查Baostock连接状态
            if not self.bs_connected:
                logger.error("Baostock not connected")
                return pd.DataFrame()

            # 转换股票代码格式为Baostock标准格式
            if not symbol.startswith(("sh.", "sz.")):
                bs_symbol = f"sh.{symbol}" if symbol.startswith("6") else f"sz.{symbol}"
            else:
                bs_symbol = symbol

            # 将系统频率格式转换为Baostock格式
            frequency_map = {"5min": "5", "15min": "15", "30min": "30", "60min": "60"}

            bs_frequency = frequency_map.get(frequency)
            if not bs_frequency:
                logger.error(f"Unsupported frequency for Baostock: {frequency}")
                return pd.DataFrame()

            logger.info(f"Fetching {frequency} data from Baostock for {bs_symbol} (period={bs_frequency})")

            # 调用Baostock API获取分钟数据
            rs = bs.query_history_k_data_plus(
                bs_symbol,
                "date,time,open,high,low,close,volume,amount",
                start_date=start_date,
                end_date=end_date,
                frequency=bs_frequency,
                adjustflag="3",  # 3表示不复权
            )

            df = rs.get_data()
            if df.empty:
                logger.warning(f"No {frequency} data returned from Baostock for {symbol}")
                return pd.DataFrame()

            logger.info(f"Original Baostock minute columns: {list(df.columns)}")
            logger.info(f"Baostock minute data shape: {df.shape}")

            # 处理Baostock分钟数据的日期时间格式
            # date格式: '2025-05-15', time格式: '20250515100000000' (长整数)
            def parse_baostock_datetime(row):
                try:
                    date_str = row["date"]  # '2025-05-15'
                    time_str = str(row["time"])  # '20250515100000000'

                    # 从time字符串中提取时分秒：YYYYMMDDHHMMSSXXX
                    if len(time_str) >= 14:
                        hour = time_str[8:10]
                        minute = time_str[10:12]
                        second = time_str[12:14]
                        time_part = f"{hour}:{minute}:{second}"
                    else:
                        # 备用处理：如果格式异常，默认使用00:00:00
                        time_part = "00:00:00"

                    datetime_str = f"{date_str} {time_part}"
                    return pd.to_datetime(datetime_str)
                except Exception as e:
                    logger.warning(f"Failed to parse datetime from {row['date']} and {row['time']}: {e}")
                    return pd.NaT

            df["datetime"] = df.apply(parse_baostock_datetime, axis=1)
            df = df.drop(columns=["date", "time"])
            df = df.rename(columns={"datetime": "date"})

            # 过滤掉无效的日期时间
            df = df.dropna(subset=["date"])

            # 转换数据类型
            numeric_columns = ["open", "high", "low", "close", "volume", "amount"]
            for col in numeric_columns:
                df[col] = pd.to_numeric(df[col], errors="coerce")

            # 使用数据源映射进行字段转换
            df = self.data_mapper.map_baostock_fields(df)

            # 添加symbol列
            df["symbol"] = symbol

            # 过滤交易时间（分钟数据特有）
            df["hour"] = df["date"].dt.hour
            df["minute"] = df["date"].dt.minute

            # 过滤交易时间：上午9:30-11:30，下午13:00-15:00
            morning_mask = (
                ((df["hour"] == 9) & (df["minute"] >= 30))
                | (df["hour"] == 10)
                | ((df["hour"] == 11) & (df["minute"] <= 30))
            )
            afternoon_mask = ((df["hour"] >= 13) & (df["hour"] < 15)) | ((df["hour"] == 15) & (df["minute"] == 0))

            df = df[morning_mask | afternoon_mask].copy()
            df = df.drop(columns=["hour", "minute"]).reset_index(drop=True)

            # 检查必需的列
            required_columns = ["date", "open", "close", "high", "low", "volume", "amount"]
            missing_columns = [col for col in required_columns if col not in df.columns]
            if missing_columns:
                logger.warning(f"Missing columns in Baostock minute data: {missing_columns}")
                for col in missing_columns:
                    df[col] = 0

            # 按日期排序，保持 date 作为列
            df = df.sort_values("date").reset_index(drop=True)

            logger.info(f"Successfully processed {frequency} data from Baostock for {symbol}, shape: {df.shape}")
            return df

        except Exception as e:
            logger.error(f"Failed to fetch {frequency} data from Baostock for {symbol}: {e}")
            return pd.DataFrame()

    def _load_akshare_minute_data(self, symbol: str, start_date: str, end_date: str, frequency: str) -> pd.DataFrame:
        """
        从Akshare加载分钟级K线数据
        :param frequency: 分钟频率，支持'5min', '15min'等
        """
        try:
            # 首先检查分钟级数据是否启用
            if not self.minute_cfg.get("minute_data_settings", {}).get("enabled", False):
                logger.warning(
                    f"分钟级数据功能未启用（config/minute_data_config.json -> enabled=false），跳过Akshare {frequency} 拉取"
                )
                return pd.DataFrame()

            # 检查是否支持该频率
            supported_frequencies = self.minute_cfg.get("minute_data_settings", {}).get("supported_frequencies", [])
            if frequency not in supported_frequencies:
                logger.warning(f"频率 {frequency} 不在支持列表中 {supported_frequencies}，跳过")
                return pd.DataFrame()

            # 将 frequency 转换为 AKShare 支持的格式
            # frequency_map: 系统格式 -> AKShare 格式
            frequency_map = {"5min": "5", "15min": "15", "30min": "30", "60min": "60"}

            akshare_period = frequency_map.get(frequency)
            if not akshare_period:
                logger.error(f"Unsupported frequency for AKShare: {frequency}")
                return pd.DataFrame()

            # 转换股票代码格式：tushare format -> akshare format
            # 从 "000001.SZ" -> "sz000001" 或 "600000.SH" -> "sh600000"
            if "." in symbol:
                code, exchange = symbol.split(".")
                if exchange.upper() == "SZ":
                    akshare_symbol = f"sz{code}"
                elif exchange.upper() == "SH":
                    akshare_symbol = f"sh{code}"
                else:
                    akshare_symbol = symbol
            else:
                # 如果没有后缀，尝试智能判断
                if symbol.startswith(("000", "001", "002", "003", "300")):
                    akshare_symbol = f"sz{symbol}"
                elif symbol.startswith("6"):
                    akshare_symbol = f"sh{symbol}"
                else:
                    akshare_symbol = symbol

            # 转换日期格式：从 'YYYY-MM-DD' -> 'YYYY-MM-DD HH:MM:SS'
            start_datetime = f"{start_date} 09:30:00"
            end_datetime = f"{end_date} 15:00:00"

            logger.info(f"Fetching {frequency} data from AKShare for {akshare_symbol} (period={akshare_period})")

            # 使用 AKShare 东方财富分钟数据接口
            df = ak.stock_zh_a_hist_min_em(
                symbol=akshare_symbol.replace("sh", "").replace("sz", ""),  # AKShare 只需要6位代码
                start_date=start_datetime,
                end_date=end_datetime,
                period=akshare_period,
                adjust="",  # 不复权
            )

            if df.empty:
                logger.warning(f"No {frequency} data returned from AKShare for {symbol}")
                return pd.DataFrame()

            logger.info(f"Original AKShare minute columns: {list(df.columns)}")
            logger.info(f"AKShare minute data shape: {df.shape}")

            # AKShare 分钟数据的标准列名映射
            # 基于网络搜索结果，AKShare 分钟数据列名通常是：时间、开盘、收盘、最高、最低、成交量、成交额
            akshare_minute_mapping = {
                "时间": "date",
                "开盘": "open",
                "收盘": "close",
                "最高": "high",
                "最低": "low",
                "成交量": "volume",
                "成交额": "amount",
            }

            # 执行字段映射
            df = df.rename(columns=akshare_minute_mapping)

            # 处理时间列
            if "date" in df.columns:
                try:
                    df["date"] = pd.to_datetime(df["date"])
                except Exception as e:
                    logger.error(f"Failed to convert 'date' column: {e}")
                    return pd.DataFrame()
            else:
                logger.error("Missing 'date' column after mapping")
                return pd.DataFrame()

            # 添加 symbol 列
            df["symbol"] = symbol

            # 过滤交易时间（9:30-11:30, 13:00-15:00）
            df["hour"] = df["date"].dt.hour
            df["minute"] = df["date"].dt.minute

            morning_mask = (
                ((df["hour"] == 9) & (df["minute"] >= 30))
                | (df["hour"] == 10)
                | ((df["hour"] == 11) & (df["minute"] <= 30))
            )
            afternoon_mask = ((df["hour"] >= 13) & (df["hour"] < 15)) | ((df["hour"] == 15) & (df["minute"] == 0))

            df = df[morning_mask | afternoon_mask].copy()
            df = df.drop(columns=["hour", "minute"]).reset_index(drop=True)

            # 检查必需的列
            required_columns = ["date", "open", "close", "high", "low", "volume", "amount", "symbol"]
            missing_columns = [col for col in required_columns if col not in df.columns]
            if missing_columns:
                logger.warning(f"Missing columns in AKShare minute data: {missing_columns}")
                # 为缺失的列填充默认值
                for col in missing_columns:
                    if col == "symbol":
                        df[col] = symbol
                    else:
                        df[col] = 0

            # 按时间排序
            df = df.sort_values("date").reset_index(drop=True)

            logger.info(f"Successfully processed {frequency} data from AKShare for {symbol}, shape: {df.shape}")
            return df

        except Exception as e:
            logger.error(f"Failed to fetch {frequency} data from AKShare for {symbol}: {e}")
            return pd.DataFrame()

    def _load_index_minute_data(
        self, index_code: str, start_date: str, end_date: str, frequency: str, source: str | None = None
    ) -> pd.DataFrame:
        """
        加载指数分钟级K线数据，纯委托模式，优先级 Tushare > Akshare（当前仅实际提供30分钟，其他频率预留由配置控制）。
        仅在 minute_data_config.json 启用且频率受支持时拉取。
        """
        try:
            # 检查分钟数据开关
            if not self.minute_cfg.get("minute_data_settings", {}).get("enabled", False):
                logger.warning(
                    f"分钟级数据功能未启用（config/minute_data_config.json -> enabled=false），跳过Index {frequency} 拉取"
                )
                return pd.DataFrame()

            supported_frequencies = self.minute_cfg.get("minute_data_settings", {}).get("supported_frequencies", [])
            if frequency not in supported_frequencies:
                logger.warning(f"频率 {frequency} 不在支持列表中 {supported_frequencies}，跳过")
                return pd.DataFrame()

            # 目前项目仅有30分钟数据，其他频率留作扩展
            if frequency != "30min":
                logger.warning(f"当前仅实现指数30分钟数据加载，收到频率: {frequency}")

            # 组装尝试顺序
            if source is None:
                try_order = ["tushare", "akshare"]
            else:
                if source not in ["tushare", "akshare"]:
                    logger.error(f"Unsupported source for index minute: {source}")
                    return pd.DataFrame()
                try_order = [source]

            df = pd.DataFrame()

            for src in try_order:
                if src == "tushare":
                    if (
                        hasattr(self, "_tushare_loader")
                        and self._tushare_loader
                        and getattr(self._tushare_loader, "pro", None)
                    ):
                        try:
                            logger.info(f"使用 TushareLoader 加载指数 {frequency} 数据：{index_code}")
                            df = self._tushare_loader.load_index_minute(index_code, start_date, end_date, frequency)
                            if not df.empty:
                                logger.info(f"TushareLoader 返回 {index_code} 的 {frequency} 数据，形状：{df.shape}")
                                break
                            else:
                                logger.warning("TushareLoader 返回空数据，尝试下一数据源")
                        except Exception as e:
                            logger.error(f"TushareLoader 加载指数 {frequency} 数据失败：{e}")
                    else:
                        logger.warning("TushareLoader 不可用或未初始化，跳过")

                elif src == "akshare":
                    try:
                        # 频率映射到AKShare period
                        frequency_map = {"5min": "5", "15min": "15", "30min": "30", "60min": "60"}
                        ak_period = frequency_map.get(frequency)
                        if not ak_period:
                            logger.error(f"Unsupported frequency for AKShare index: {frequency}")
                            continue

                        # 将指数代码转换为东方财富需要的6位数字，不带交易所前缀
                        # 输入可能是 "000001.SH" 或 "399001.SZ"
                        raw_code = index_code.split(".")[0] if "." in index_code else index_code

                        start_datetime = f"{start_date} 09:30:00"
                        end_datetime = f"{end_date} 15:00:00"

                        logger.info(
                            f"Fetching index {frequency} data from AKShare for {index_code} (code={raw_code}, period={ak_period})"
                        )

                        # 尝试AKShare指数分钟接口，如果不可用则使用股票接口作为回退
                        ak_df = pd.DataFrame()
                        try:
                            if hasattr(ak, "index_zh_a_hist_min_em"):
                                ak_df = ak.index_zh_a_hist_min_em(
                                    symbol=raw_code, start_date=start_datetime, end_date=end_datetime, period=ak_period
                                )
                            else:
                                logger.warning(
                                    "index_zh_a_hist_min_em not available, using stock minute API as fallback"
                                )
                                ak_df = ak.stock_zh_a_hist_min_em(
                                    symbol=raw_code,
                                    start_date=start_datetime,
                                    end_date=end_datetime,
                                    period=ak_period,
                                    adjust="",
                                )
                        except Exception as e:
                            logger.warning(f"AKShare index/stock minute API failed: {e}")
                            ak_df = pd.DataFrame()

                        if ak_df is None or ak_df.empty:
                            logger.warning(f"No {frequency} minute index data returned from AKShare for {index_code}")
                            continue

                        # 字段映射
                        mapping = {
                            "时间": "date",
                            "开盘": "open",
                            "收盘": "close",
                            "最高": "high",
                            "最低": "low",
                            "成交量": "volume",
                            "成交额": "amount",
                        }
                        ak_df = ak_df.rename(columns=mapping)

                        # 规范日期
                        if "date" not in ak_df.columns:
                            logger.error("Missing 'date' column for index minute data")
                            continue
                        try:
                            ak_df["date"] = pd.to_datetime(ak_df["date"])
                        except Exception as e:
                            logger.error(f"Failed to convert 'date' for index minute data: {e}")
                            continue

                        # 添加 symbol 列
                        ak_df["symbol"] = index_code

                        # 过滤交易时段
                        ak_df["hour"] = ak_df["date"].dt.hour
                        ak_df["minute"] = ak_df["date"].dt.minute
                        morning_mask = (
                            ((ak_df["hour"] == 9) & (ak_df["minute"] >= 30))
                            | (ak_df["hour"] == 10)
                            | ((ak_df["hour"] == 11) & (ak_df["minute"] <= 30))
                        )
                        afternoon_mask = ((ak_df["hour"] >= 13) & (ak_df["hour"] < 15)) | (
                            (ak_df["hour"] == 15) & (ak_df["minute"] == 0)
                        )
                        ak_df = ak_df[morning_mask | afternoon_mask].copy()
                        ak_df = ak_df.drop(columns=["hour", "minute"]).reset_index(drop=True)

                        # 确保必需列
                        required_columns = ["date", "open", "close", "high", "low", "volume", "amount", "symbol"]
                        missing_columns = [col for col in required_columns if col not in ak_df.columns]
                        if missing_columns:
                            logger.warning(f"Missing columns in index minute data: {missing_columns}")
                            for col in missing_columns:
                                if col == "symbol":
                                    ak_df[col] = index_code
                                else:
                                    ak_df[col] = 0

                        # 排序
                        df = ak_df.sort_values("date").reset_index(drop=True)
                        logger.info(
                            f"Processed index minute {frequency} data for {index_code} via AKShare, shape={df.shape}"
                        )
                        break
                    except Exception as e:
                        logger.error(f"AKShare 加载指数 {frequency} 数据失败：{e}")
                        continue

            if df.empty:
                logger.warning(f"所有数据源均未能成功加载指数 {frequency} 数据：{index_code}")
                return pd.DataFrame()

            # 统一后处理与校验
            df = self._postprocess_and_validate(df, "index", index_code)
            return df

        except Exception as e:
            logger.error(f"Failed to fetch index minute {frequency} data for {index_code}: {e}")
            return pd.DataFrame()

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
        加载股票行情数据，实现标准数据接口，并集成缓存与回退机制。
        1.  如果提供了 `data_config` 且 source 为 `local_csv`，则直接从本地文件加载。
        2.  否则，优先从缓存读取（仅当未指定source时）。
        3.  若缓存未命中，则根据数据源优先级依次尝试加载。
        4.  若指定了数据源，则直接从该数据源加载，不使用回退，不读写缓存。
        5.  成功从数据源加载后，将数据写入缓存（仅当未指定source时）。

        :param symbol: 股票代码
        :param start_date: 开始日期, 格式'YYYY-MM-DD'
        :param end_date: 结束日期, 格式'YYYY-MM-DD'
        :param frequency: 数据频率, 可选'daily', '5min', '15min', '30min'
        :param adjust: 复权类型, 'qfq' (前复权), 'hfq' (后复权), '' (不复权)
        :param data_config: 数据源配置字典
        :return: 符合标准格式的股票行情数据DataFrame
        """
        # 步骤1: 标准化股票代码格式，增强兼容性
        original_symbol = symbol
        symbol = self._normalize_symbol_format(symbol, "standard")
        if symbol != original_symbol:
            logger.info(f"股票代码已标准化: {original_symbol} -> {symbol}")

        source = data_config.get("source") if data_config else None
        # 仅在未指定特定数据源时，才启用缓存逻辑
        if source is None:
            cache_key = f"stock_{symbol}_{start_date}_{end_date}_{frequency}_{adjust}"
            cached_data = self.data_cache.get_business_cache(cache_key)
            if cached_data is not None:
                logger.info(f"Cache hit for stock data: {cache_key}")
                return cached_data
            logger.info(f"Cache miss for stock data: {cache_key}")

        # 分钟级数据加载逻辑 (当前实现不包含完整回退和缓存，可后续增强)
        if frequency != "daily":
            # 强制指定source，否则走默认
            effective_source = source if source else "tushare"
            logger.warning(
                f"Minute data loading for {frequency} does not support full fallback. Using {effective_source}."
            )
            if frequency == "15min":
                return self._load_15min_data(symbol, start_date, end_date, effective_source)
            elif frequency == "30min":
                return self._load_minute_data(symbol, start_date, end_date, effective_source, "30min")
            elif frequency == "5min":
                return self._load_5min_data(symbol, start_date, end_date, effective_source)
            else:
                logger.error(f"Unsupported frequency: {frequency}")
                return pd.DataFrame()

        # --- 日线数据加载与回退逻辑 ---

        # 如果指定了source，直接加载
        if source:
            logger.info(f"Loading daily data for {symbol} from specified source: {source}")

            if source == "local_csv":
                file_path = data_config.get("path") if data_config else None
                if not file_path:
                    logger.error("`file_path` must be provided in data_config for `local_csv` source.")
                    return pd.DataFrame()
                return self._load_local_csv_data(file_path, start_date, end_date)

            loader_map = {
                "tushare": self._load_tushare_daily_data,
                "akshare": self._load_akshare_daily_data,
                "baostock": self._load_baostock_daily_data,
            }
            loader_func = loader_map.get(source)
            if loader_func:
                return loader_func(symbol, start_date, end_date, adjust)
            else:
                logger.error(f"Unsupported data source: {source}")
                return pd.DataFrame()

        # 未指定source，执行回退逻辑
        source_priority = self._source_manager.source_priority
        logger.info(f"No source specified, using fallback priority for daily data: {source_priority}")

        df = pd.DataFrame()
        for src in source_priority:
            try:
                logger.info(f"Attempting to load daily data for {symbol} from {src}")
                loader_map = {
                    "tushare": self._load_tushare_daily_data,
                    "akshare": self._load_akshare_daily_data,
                    "baostock": self._load_baostock_daily_data,
                }
                loader_func = loader_map.get(src)

                if not loader_func:
                    logger.warning(f"No loader function found for source: {src}, skipping.")
                    continue

                df = loader_func(symbol, start_date, end_date, adjust)

                if not df.empty:
                    logger.info(f"Successfully loaded data for {symbol} from {src}")

                    # 成功后写入缓存
                    cache_key = f"stock_{symbol}_{start_date}_{end_date}_{frequency}_{adjust}"
                    self.data_cache.save_business_cache(df, cache_key)
                    logger.info(f"Saved data to cache: {cache_key}")

                    return df
                else:
                    logger.warning(f"Source {src} returned empty data for {symbol}. Trying next source.")

            except Exception as e:
                logger.warning(f"Failed to load data from {src} for {symbol}: {e}. Trying next source.")
                continue

        logger.error(f"Failed to load daily data for {symbol} from all available sources: {source_priority}")
        return pd.DataFrame()

    def _load_baostock_daily_data(
        self, symbol: str, start_date: str, end_date: str, adjust: str = "qfq"
    ) -> pd.DataFrame:
        """使用 Baostock 获取日线数据 - 纯委托给 BaostockLoader"""
        try:
            # 完全委托给 BaostockLoader（已包含连接、标准化与校验）
            if hasattr(self, "_baostock_loader") and self._baostock_loader is not None:
                logger.info(f"Delegating to BaostockLoader for {symbol} with adjust={adjust}")
                df = self._baostock_loader.load_daily(symbol, start_date, end_date, adjust)
                return self._postprocess_and_validate(df, "stock", symbol)
            else:
                logger.error("BaostockLoader not available")
                return pd.DataFrame()
        except Exception as e:
            logger.error(f"Failed to load data from BaostockLoader: {e}")
            return pd.DataFrame()

    def _load_akshare_daily_data(
        self, symbol: str, start_date: str, end_date: str, adjust: str = "qfq"
    ) -> pd.DataFrame:
        """使用 AkShare 获取日线数据 - 纯委托给 AkshareLoader"""
        try:
            # 完全委托给 AkshareLoader（已包含标准化与校验）
            if hasattr(self, "_akshare_loader") and self._akshare_loader is not None:
                logger.info(f"Delegating to AkshareLoader for {symbol} with adjust={adjust}")
                df = self._akshare_loader.load_daily(symbol, start_date, end_date, adjust)
                return self._postprocess_and_validate(df, "stock", symbol)
            else:
                logger.error("AkshareLoader not available")
                return pd.DataFrame()
        except Exception as e:
            logger.error(f"Failed to load data from AkshareLoader: {e}")
            return pd.DataFrame()

    def _load_tushare_daily_data(
        self, symbol: str, start_date: str, end_date: str, adjust: str = "qfq"
    ) -> pd.DataFrame:
        """使用 Tushare 获取日线数据 - 纯委托给 TushareLoader"""
        try:
            if hasattr(self, "_tushare_loader") and self._tushare_loader and self._tushare_loader.pro:
                logger.info(f"Delegating to TushareLoader for {symbol} with adjust={adjust}")
                df = self._tushare_loader.load_daily(symbol, start_date, end_date, adjust)
                return self._postprocess_and_validate(df, "stock", symbol)
            else:
                logger.error("TushareLoader not available or not initialized")
                return pd.DataFrame()
        except Exception as e:
            logger.error(f"Failed to load data from TushareLoader: {e}")
            return pd.DataFrame()

    def _load_local_csv_data(self, file_path: str, start_date: str, end_date: str) -> pd.DataFrame:
        """从本地CSV文件加载数据"""
        try:
            df = pd.read_csv(file_path)
            df['date'] = pd.to_datetime(df['date'])
            df = df[(df['date'] >= start_date) & (df['date'] <= end_date)]
            df.set_index('date', inplace=True)
            return self._postprocess_and_validate(df, "stock", file_path)
        except Exception as e:
            logger.error(f"Failed to load data from local CSV file {file_path}: {e}")
            return pd.DataFrame()

    def _fallback_to_other_sources(
        self, symbol: str, start_date: str, end_date: str, data_source_info: dict
    ) -> pd.DataFrame:
        """
        切换到候补数据源
        :param symbol: 股票代码
        :param start_date: 开始日期
        :param end_date: 结束日期
        :param data_source_info: 数据源信息字典
        :return: 股票数据DataFrame
        """
        logger.info(f"Falling back to other data sources for {symbol}")
        # 尝试akshare
        data_source_info["source"] = "akshare"
        df = self.load_stock_data(symbol, start_date, end_date, "akshare")
        if not df.empty:
            return df
        # akshare失败，尝试baostock
        data_source_info["source"] = "baostock"
        df = self.load_stock_data(symbol, start_date, end_date, "baostock")
        return df

    def _save_fallback_data(self, symbol: str, df: pd.DataFrame, start_date: str, end_date: str) -> None:
        """
        保存使用候补数据源获取的数据
        :param symbol: 股票代码
        :param df: 数据DataFrame
        :param start_date: 开始日期
        :param end_date: 结束日期
        """
        # 实现数据保存逻辑，可以保存到临时文件或数据库
        # 这里简化处理，仅记录日志
        logger.info(f"Saving fallback data for {symbol} from {start_date} to {end_date}")
        # 实际应用中，可能需要将数据保存到文件系统或数据库
        # 例如: df.to_csv(f"fallback_data/{symbol}_{start_date}_{end_date}.csv")

    def _check_and_supplement_fallback_data(
        self, symbol: str, tushare_df: pd.DataFrame, start_date: str, end_date: str
    ) -> None:
        """
        检查并补充之前使用候补数据源获取的数据
        :param symbol: 股票代码
        :param tushare_df: Tushare获取的数据
        :param start_date: 开始日期
        :param end_date: 结束日期
        """
        logger.info(f"Checking for fallback data to supplement for {symbol}")
        # 检查是否有候补数据需要补充
        # 这里简化处理，实际应用中需要检查是否存在候补数据
        # 如果存在，则使用tushare数据覆盖
        logger.info(f"Supplemented fallback data with Tushare data for {symbol}")
        # 实际应用中，可能需要从文件系统或数据库读取候补数据
        # 然后使用tushare数据进行覆盖，并更新存储

    def load_data_by_trade_date(self, start_date: str, end_date: str) -> pd.DataFrame:
        """
        按照交易日获取所有股票数据，效率更高
        :param start_date: 开始日期
        :param end_date: 结束日期
        :return: 包含所有股票数据的DataFrame
        """
        logger.info(f"Loading data by trade_date from {start_date} to {end_date}")
        try:
            # 创建日期范围
            date_range = pd.date_range(start=start_date, end=end_date, freq="B")  # B表示工作日
            all_data = []
            success_count = 0
            fail_count = 0

            for trade_date in date_range:
                # 格式化为YYYYMMDD
                date_str = trade_date.strftime("%Y%m%d")
                logger.info(f"Fetching data for date: {date_str}")

                # 遵守API调用频率限制
                self._wait_for_tushare_rate_limit()

                max_retries = 3
                retry_count = 0
                success = False

                while retry_count < max_retries and not success:
                    try:
                        # 调用Tushare API，按日期获取所有股票数据
                        if not getattr(self._tushare_loader, "pro", None):
                            logger.error("TushareLoader.pro not initialized, cannot load by trade_date")
                            break
                        df = self._tushare_loader.pro.daily(trade_date=date_str)
                        # 立即更新最后调用时间戳
                        self.last_tushare_call = time.time()
                        logger.info(f"Tushare API returned {len(df)} rows for date {date_str}")

                        if not df.empty:
                            # 重命名列以保持一致性
                            df = df.rename(columns={"trade_date": "date", "ts_code": "symbol"})

                            # 确保date列存在
                            if "date" in df.columns:
                                df["date"] = pd.to_datetime(df["date"])
                                # 保持 date 为普通列，并按日期排序
                                all_data.append(df.sort_values("date").reset_index(drop=True))
                                success_count += 1
                                success = True
                            else:
                                logger.error("'date' column not found in Tushare data")
                                fail_count += 1
                                success = True  # 避免重试
                        else:
                            logger.warning(f"No data returned from Tushare for date {date_str}")
                            fail_count += 1
                            success = True  # 避免重试
                    except Exception as e:
                        error_msg = str(e)
                        logger.error(f"Tushare API error for date {date_str}: {error_msg}")

                        # 检查是否是频率限制错误
                        if "每分钟最多访问该接口1次" in error_msg or "每小时最多访问该接口1次" in error_msg:
                            retry_count += 1
                            wait_time = min(2**retry_count, 120)  # 指数退避，最多等待120秒
                            logger.info(
                                f"Rate limit hit, retrying in {wait_time} seconds (attempt {retry_count}/{max_retries})"
                            )
                            time.sleep(wait_time)
                            self.last_tushare_call = time.time()
                        else:
                            retry_count += 1
                            if retry_count < max_retries:
                                wait_time = min(2**retry_count, 120)
                                logger.info(f"Retrying in {wait_time} seconds (attempt {retry_count}/{max_retries})")
                                time.sleep(wait_time)
                                self.last_tushare_call = time.time()
                            else:
                                logger.error(f"Max retries ({max_retries}) reached for date {date_str}")
                                fail_count += 1
                                success = True

            logger.info(
                f"Data loading by trade_date completed: {success_count} successful dates, {fail_count} failed dates"
            )

            if all_data:
                # 合并所有数据
                result = pd.concat(all_data, ignore_index=True)
                # 按日期和股票代码排序
                if "symbol" in result.columns:
                    result = result.sort_values(by=["date", "symbol"]).reset_index(drop=True)
                else:
                    result = result.sort_values(by=["date"]).reset_index(drop=True)
                return result
            else:
                logger.warning("No data loaded by trade_date")
                return pd.DataFrame()
        except Exception as e:
            logger.error(f"Failed to load data by trade_date: {e}")
            return pd.DataFrame()

    def _load_tushare_index_daily_data(self, index_code: str, start_date: str, end_date: str) -> pd.DataFrame:
        """使用 Tushare 获取指数日线数据 - 纯委托给 TushareLoader"""
        try:
            if hasattr(self, "_tushare_loader") and self._tushare_loader and self._tushare_loader.pro:
                logger.info(f"Delegating to TushareLoader for index {index_code}")
                df = self._tushare_loader.load_index_daily(index_code, start_date, end_date)
                return self._postprocess_and_validate(df, "index", index_code)
            else:
                logger.error("TushareLoader not available or not initialized")
                return pd.DataFrame()
        except Exception as e:
            logger.error(f"Failed to load index data from TushareLoader: {e}")
            return pd.DataFrame()

    def _load_baostock_index_daily_data(self, index_code: str, start_date: str, end_date: str) -> pd.DataFrame:
        """使用 Baostock 获取指数日线数据 - 纯委托给 BaostockLoader"""
        try:
            if hasattr(self, "_baostock_loader") and self._baostock_loader is not None:
                logger.info(f"Delegating to BaostockLoader for index {index_code}")
                df = self._baostock_loader.load_index_daily(index_code, start_date, end_date)
                return self._postprocess_and_validate(df, "index", index_code)
            else:
                logger.error("BaostockLoader not available")
                return pd.DataFrame()
        except Exception as e:
            logger.error(f"Failed to load index data from BaostockLoader: {e}")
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
        try:
            df = pd.DataFrame()

            # 分钟级数据：纯委托模式，优先级 Tushare > Akshare（Baostock 不支持分钟级）
            if frequency in ["5min", "15min", "30min", "60min"]:
                df = self._load_index_minute_data(index_code, start_date, end_date, frequency, source)
                return df

            elif frequency == "daily":
                if source == "tushare":
                    df = self._load_tushare_index_daily_data(index_code, start_date, end_date)
                elif source == "akshare":
                    if hasattr(self, "_akshare_loader") and self._akshare_loader is not None:
                        df = self._akshare_loader.load_index_daily(index_code, start_date, end_date)
                        df = self._postprocess_and_validate(df, "index", index_code)
                    else:
                        logger.error("AkshareLoader not available")
                        return pd.DataFrame()
                elif source == "baostock":
                    df = self._load_baostock_index_daily_data(index_code, start_date, end_date)
                elif source is None:
                    # 统一优先级：Tushare -> Akshare -> Baostock（纯委托，不跨源API回退）
                    df = self._load_tushare_index_daily_data(index_code, start_date, end_date)
                    if df.empty:
                        logger.info(f"Tushare returned empty for index {index_code}, trying AkshareLoader")
                        if hasattr(self, "_akshare_loader") and self._akshare_loader is not None:
                            df = self._akshare_loader.load_index_daily(index_code, start_date, end_date)
                            df = self._postprocess_and_validate(df, "index", index_code)
                        else:
                            logger.warning("AkshareLoader not available when trying index data")
                        if df.empty:
                            logger.info(f"AkshareLoader returned empty for index {index_code}, trying BaostockLoader")
                            df = self._load_baostock_index_daily_data(index_code, start_date, end_date)
                else:
                    logger.error(f"Unsupported data source for index data: {source}")
                    return pd.DataFrame()
            else:
                logger.error(f"Unsupported frequency for index data: {frequency}")
                return pd.DataFrame()

            if df.empty:
                logger.warning(f"No {frequency} data returned for index {index_code} from source {source}")
                return pd.DataFrame()

            # 统一的数据质量校验与清洗由 Loader + _postprocess_and_validate 处理
            return df
        except Exception as e:
            logger.error(f"Failed to load {frequency} index data for {index_code}: {e}")
            return pd.DataFrame()

    def load_news_data(self, keywords: List[str], start_date: str, end_date: str) -> pd.DataFrame:
        """
        加载新闻数据
        :param keywords: 关键词列表
        :param start_date: 开始日期
        :param end_date: 结束日期
        :return: 新闻数据DataFrame
        """
        # 这里只是一个示例实现，实际应用中可能需要对接新闻API
        logger.warning("News data loading is a placeholder, need to connect to actual news API")
        # 创建示例数据
        dates = pd.date_range(start=start_date, end=end_date, freq="D")
        data = []
        for date in dates:
            for keyword in keywords:
                data.append(
                    {
                        "date": date,
                        "keyword": keyword,
                        "title": f"{keyword}相关新闻 - {date.strftime('%Y-%m-%d')}",
                        "content": f"这是一条关于{keyword}的示例新闻内容...",
                        "source": "example_news_source",
                    }
                )
        return pd.DataFrame(data)

    def load_financial_report(self, symbol: str, report_type: str = "annual") -> pd.DataFrame:
        """
        加载财务报告数据，实现标准数据接口
        :param symbol: 股票代码
        :param report_type: 报告类型, 'annual'或'quarterly'
        :return: 符合标准格式的财务报告数据DataFrame
        """
        return self.get_financial_data(symbol, report_type)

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

    def get_financial_data(self, symbol: str, report_type: str = "annual") -> pd.DataFrame:
        """获取财务数据

        Args:
            symbol: 股票代码
            report_type: 报告类型, 'annual'或'quarterly'

        Returns:
            财务数据DataFrame
        """
        if not getattr(self._tushare_loader, "pro", None):
            logger.error("Tushare not initialized, cannot load financial report")
            return pd.DataFrame()

        try:
            # 调用Tushare API获取财务数据
            if report_type == "annual":
                df = self._tushare_loader.pro.fina_indicator(ts_code=symbol, type="ANN")
            else:
                df = self._tushare_loader.pro.fina_indicator(ts_code=symbol, type="Q")

            if df.empty:
                logger.warning(f"No financial data returned for {symbol}")
                return pd.DataFrame()

            # 使用数据源映射进行字段转换
            df = self.data_mapper.map_tushare_financial_fields(df)

            # 使用标准字段列表裁剪/排序，不设置索引
            financial_fields = StandardDataFormat.get_financial_fields_mapping()
            df = StandardDataFormat.standardize_data(df, financial_fields)

            # 轻量 schema 校验与清洗
            if not StandardDataFormat.validate_standard_schema(df, kind="financial"):
                logger.warning(f"Financial data schema validation failed for {symbol}, attempting clean")
                df = DataQualityStandards.clean_financial_data(df)
                if not StandardDataFormat.validate_standard_schema(df, kind="financial"):
                    logger.error(f"Financial data still fails schema validation for {symbol}")
                    return pd.DataFrame()

            # 应用数据质量标准
            if "report_date" not in df.columns:
                logger.error("'report_date' column not found in financial data")
                return pd.DataFrame()

            # 应用数据质量标准
            df, _ = self.data_quality.validate(df, symbol)

            return df
        except Exception as e:
            logger.error(f"Failed to load financial report for {symbol}: {e}")
            return pd.DataFrame()

    def load_top10_holders(self, symbol: str, period: str | None = None) -> pd.DataFrame:
        """
        加载十大股东信息
        :param symbol: 股票代码
        :param period: 报告期，格式YYYYMMDD，e.g. 20231231
        :return: 十大股东数据DataFrame
        """
        if not getattr(self._tushare_loader, "pro", None):
            logger.error("Tushare not initialized, cannot load top 10 holders")
            return pd.DataFrame()

        try:
            self._wait_for_tushare_rate_limit()
            params = {'ts_code': symbol}
            if period:
                params['period'] = period

            df = self._tushare_loader.pro.top10_holders(**params)

            if df.empty:
                logger.warning(f"No top 10 holders data returned for {symbol} with period {period}")
                return pd.DataFrame()

            # 字段映射与标准化
            df = self.data_mapper.map_tushare_top10_holders_fields(df)
            holders_fields = StandardDataFormat.get_top10_holders_fields_mapping()
            df = StandardDataFormat.standardize_data(df, holders_fields)

            # 数据质量校验
            if not StandardDataFormat.validate_standard_schema(df, kind="top10_holders"):
                logger.warning(f"Top 10 holders data schema validation failed for {symbol}")

            return df
        except Exception as e:
            logger.error(f"Failed to load top 10 holders for {symbol}: {e}")
            return pd.DataFrame()

    def load_stock_company(self, symbol: str) -> pd.DataFrame:
        """
        加载上市公司基本信息
        :param symbol: 股票代码
        :return: 公司基本信息DataFrame
        """
        if not getattr(self._tushare_loader, "pro", None):
            logger.error("Tushare not initialized, cannot load stock company info")
            return pd.DataFrame()

        try:
            self._wait_for_tushare_rate_limit()
            df = self._tushare_loader.pro.stock_company(ts_code=symbol)

            if df.empty:
                logger.warning(f"No stock company data returned for {symbol}")
                return pd.DataFrame()

            # 字段映射与标准化
            df = self.data_mapper.map_tushare_stock_company_fields(df)
            company_fields = StandardDataFormat.get_stock_company_fields_mapping()
            df = StandardDataFormat.standardize_data(df, company_fields)

            # 数据质量校验
            if not StandardDataFormat.validate_standard_schema(df, kind="stock_company"):
                logger.warning(f"Stock company data schema validation failed for {symbol}")

            return df
        except Exception as e:
            logger.error(f"Failed to load stock company info for {symbol}: {e}")
            return pd.DataFrame()

    def load_moneyflow_data(self, symbol: str | None = None, start_date: str | None = None, end_date: str | None = None) -> pd.DataFrame:
        """
        加载资金流向数据
        :param symbol: 股票代码，格式如'000001.SZ'
        :param start_date: 开始日期, 格式'YYYYMMDD'
        :param end_date: 结束日期, 格式'YYYYMMDD'
        :return: 资金流向数据DataFrame
        """
        if not getattr(self._tushare_loader, "pro", None):
            logger.error("Tushare not initialized, cannot load moneyflow data")
            return pd.DataFrame()

        try:
            # 检查参数有效性
            if not symbol and not start_date:
                raise ValueError("股票代码和日期至少输入一个参数")

            # 如果是6位代码，转换为Tushare格式
            if symbol and len(symbol) == 6 and symbol.isdigit():
                original_symbol = symbol
                if symbol.startswith("6"):
                    symbol = f"{symbol}.SH"
                elif symbol.startswith(("0", "3")):
                    symbol = f"{symbol}.SZ"
                else:
                    # 其他开头的代码保持原样
                    pass
                logger.info(f"股票代码转换: {original_symbol} -> {symbol}")

            # 遵守API调用频率限制
            self._wait_for_tushare_rate_limit()

            # 调用Tushare moneyflow API
            params = {}
            if symbol:
                params["ts_code"] = symbol
            if start_date:
                params["start_date"] = start_date
            if end_date:
                params["end_date"] = end_date

            df = self._tushare_loader.pro.moneyflow(**params)
            logger.info(f"Tushare moneyflow API returned {len(df)} rows")

            # 处理数据
            if not df.empty:
                df["trade_date"] = pd.to_datetime(df["trade_date"])
                df = df.rename(columns={"trade_date": "date"})
                df = df.sort_values("date").reset_index(drop=True)

                # 映射 Tushare 细粒度资金流字段为标准字段池中的 MONEY_FLOW_FIELDS
                # Tushare moneyflow字段：buy_sm_amount（小单买入）, sell_sm_amount（小单卖出）等
                # 标准字段池：super_large_net_inflow, large_net_inflow, medium_net_inflow, small_net_inflow

                # 计算各级别净流入
                if "buy_elg_amount" in df.columns and "sell_elg_amount" in df.columns:
                    df["super_large_net_inflow"] = df.get("buy_elg_amount", 0) - df.get("sell_elg_amount", 0)
                else:
                    df["super_large_net_inflow"] = 0

                if "buy_lg_amount" in df.columns and "sell_lg_amount" in df.columns:
                    df["large_net_inflow"] = df.get("buy_lg_amount", 0) - df.get("sell_lg_amount", 0)
                else:
                    df["large_net_inflow"] = 0

                if "buy_md_amount" in df.columns and "sell_md_amount" in df.columns:
                    df["medium_net_inflow"] = df.get("buy_md_amount", 0) - df.get("sell_md_amount", 0)
                else:
                    df["medium_net_inflow"] = 0

                if "buy_sm_amount" in df.columns and "sell_sm_amount" in df.columns:
                    df["small_net_inflow"] = df.get("buy_sm_amount", 0) - df.get("sell_sm_amount", 0)
                else:
                    df["small_net_inflow"] = 0

                # 计算主力净流入（超大单+大单）
                df["main_net_inflow"] = df["super_large_net_inflow"] + df["large_net_inflow"]

                # 单位统一：将资金流从万元转换为亿元，与市值单位保持一致
                money_flow_fields = [
                    "super_large_net_inflow",
                    "large_net_inflow",
                    "medium_net_inflow",
                    "small_net_inflow",
                    "main_net_inflow",
                ]
                for field in money_flow_fields:
                    if field in df.columns:
                        df[field] = df[field] / 10000  # 万元转亿元

                # 为兼容性保留旧字段（派生字段将在数据处理阶段计算）
                if "buy_sm_amount" in df.columns and "sell_sm_amount" in df.columns:
                    df["in_flow"] = (
                        df.get("buy_sm_amount", 0)
                        + df.get("buy_md_amount", 0)
                        + df.get("buy_lg_amount", 0)
                        + df.get("buy_elg_amount", 0)
                    ) / 10000  # 万元转亿元
                    df["out_flow"] = (
                        df.get("sell_sm_amount", 0)
                        + df.get("sell_md_amount", 0)
                        + df.get("sell_lg_amount", 0)
                        + df.get("sell_elg_amount", 0)
                    ) / 10000  # 万元转亿元
                else:
                    # 如果没有详细的资金流数据，创建基础列
                    df["in_flow"] = df.get("net_amount", 0).where(df.get("net_amount", 0) > 0, 0) / 10000  # 万元转亿元
                    df["out_flow"] = (-df.get("net_amount", 0)).where(
                        df.get("net_amount", 0) < 0, 0
                    ) / 10000  # 万元转亿元

                # market_cap 可以从其他API获取，这里先用估算值
                if "market_cap" not in df.columns:
                    df["market_cap"] = 100  # 临时值（单位：亿元），实际应该从其他API获取

            return df
        except Exception as e:
            error_msg = str(e)
            logger.error(f"Failed to load moneyflow data: {error_msg}")
            return pd.DataFrame()

    def load_fund_flow_data(self, symbol: str | None = None, start_date: str | None = None, end_date: str | None = None) -> pd.DataFrame:
        """
        加载资金流向数据 - load_moneyflow_data的别名，为了保持向后兼容性
        :param symbol: 股票代码，支持6位代码或完整格式
        :param start_date: 开始日期, 格式'YYYYMMDD'
        :param end_date: 结束日期, 格式'YYYYMMDD'
        :return: 资金流向数据DataFrame
        """
        return self.load_moneyflow_data(symbol, start_date, end_date)

    def validate_and_resolve_conflicts(
        self, data_sources: Dict[str, pd.DataFrame], source_weights: Optional[Dict[str, float]] = None
    ) -> pd.DataFrame:
        """
        验证并解决不同数据源之间的数据冲突
        :param data_sources: 数据源数据字典, 格式为 {source_name: data_df}
        :param source_weights: 数据源权重字典, 格式为 {source_name: weight}
        :return: 经过冲突解决后的一致数据集
        """
        if not data_sources:
            return pd.DataFrame()

        # 默认权重
        if source_weights is None:
            source_weights = dict.fromkeys(data_sources.keys(), 1.0)
            # 归一化权重
            total_weight = sum(source_weights.values())
            source_weights = {source: weight / total_weight for source, weight in source_weights.items()}

        # 获取所有日期的并集
        all_dates = pd.DatetimeIndex([])
        for df in data_sources.values():
            all_dates = all_dates.union(df.index)
        all_dates = all_dates.sort_values()

        # 创建结果DataFrame
        result_df = pd.DataFrame(index=all_dates)

        # 对每个指标进行处理
        for col in ["open", "high", "low", "close", "volume", "amount"]:
            # 检查所有数据源是否都有该列
            has_col = {source: col in df.columns for source, df in data_sources.items()}
            valid_sources = [source for source, has in has_col.items() if has]

            if not valid_sources:
                continue  # 没有数据源包含该列

            # 对每个日期计算加权平均值
            weighted_values = []
            for date in all_dates:
                values = []
                weights = []
                for source in valid_sources:
                    if date in data_sources[source].index:
                        values.append(data_sources[source].loc[date, col])
                        weights.append(source_weights[source])

                if values:
                    # 计算加权平均
                    weighted_avg = np.average(values, weights=weights)
                    weighted_values.append(weighted_avg)
                else:
                    weighted_values.append(np.nan)

            result_df[col] = weighted_values

        # 填充缺失值（使用前向填充）
        result_df = result_df.ffill()

        # 记录数据冲突信息
        for date in all_dates:
            for col in ["open", "high", "low", "close"]:
                values = []
                for _source, df in data_sources.items():
                    if date in df.index and col in df.columns:
                        values.append(df.loc[date, col])

                if len(values) > 1:
                    # 计算最大值和最小值的差异百分比
                    max_val = max(values)
                    min_val = min(values)
                    if max_val > 0:
                        diff_percent = (max_val - min_val) / max_val * 100
                        if diff_percent > 1.0:  # 差异超过1%视为冲突
                            logger.warning(
                                f"Data conflict on {date} for {col}: values={values}, sources={[s for s in data_sources if date in data_sources[s].index]}"
                            )

        return result_df

    def load_data_with_fallback(
        self, symbol: str, start_date: str, end_date: str, preferred_sources: list[str] | None = None
    ) -> pd.DataFrame:
        """
        加载数据并带有数据源 fallback 机制
        :param symbol: 股票代码
        :param start_date: 开始日期
        :param end_date: 结束日期
        :param preferred_sources: 首选数据源列表，默认为None(使用数据源管理器推荐的优先级)
        :return: 加载的数据
        """
        # 如果未指定首选数据源，使用数据源管理器推荐的优先级
        if preferred_sources is None:
            # 用户指定Tushare为主要数据源
            preferred_sources = ["tushare", "akshare", "baostock"]
            logger.info(f"Using user-preferred source priority: {preferred_sources}")
        """
        加载数据并带有数据源 fallback 机制
        :param symbol: 股票代码
        :param start_date: 开始日期
        :param end_date: 结束日期
        :param preferred_sources: 首选数据源列表
        :return: 加载的数据
        """
        if preferred_sources is None:
            # 默认将Tushare设为最高优先级
            preferred_sources = ["tushare", "akshare", "baostock"]

        data_sources = {}

        # 尝试从每个数据源加载数据
        for source in preferred_sources:
            try:
                logger.info(f"Trying to load data from {source} for {symbol}")
                df = self.load_stock_data(symbol, start_date, end_date, source)
                if not df.empty:
                    data_sources[source] = df
                    logger.info(f"Successfully loaded data from {source} for {symbol}")
            except Exception as e:
                logger.error(f"Failed to load data from {source} for {symbol}: {e}")

        if not data_sources:
            logger.error(f"Failed to load data from all sources for {symbol}")
            return pd.DataFrame()
        elif len(data_sources) == 1:
            # 只有一个数据源，直接返回
            return next(iter(data_sources.values()))
        else:
            # 多个数据源，需要解决冲突
            logger.info(f"Resolving conflicts between {len(data_sources)} data sources for {symbol}")
            # 基于数据源顺序设置权重（越靠前权重越高）
            source_weights = {}
            for i, source in enumerate(preferred_sources):
                if source in data_sources:
                    # 权重随着顺序递减
                    source_weights[source] = len(preferred_sources) - i

            return self.validate_and_resolve_conflicts(data_sources, source_weights)

    def load_stock_pool_data(self, start_date: str, end_date: str) -> Dict[str, pd.DataFrame]:
        """
        加载股票池中的所有股票数据
        :param start_date: 开始日期
        :param end_date: 结束日期
        :return: 股票数据字典 {股票代码: 数据DataFrame}
        """
        return self.stock_pool_manager.load_stock_pool_data(start_date, end_date)

    def get_stock_pool(self) -> pd.DataFrame:
        """
        获取股票池
        :return: 股票池DataFrame
        """
        return self.stock_pool_manager.get_stock_pool()

    def update_stock_pool(self) -> pd.DataFrame:
        """
        更新股票池
        :return: 更新后的股票池DataFrame
        """
        return self.stock_pool_manager.update_stock_pool()


if __name__ == "__main__":
    # 测试数据加载器
    loader = DataLoader()

    # 测试获取股票池
    stock_pool = loader.get_stock_pool()
    print(f"Stock pool size: {len(stock_pool)}")
    print(stock_pool.head())

    # 测试加载股票池数据
    # stock_data = loader.load_stock_pool_data('2023-01-01', '2023-12-31')
    # print(f"Loaded data for {len(stock_data)} stocks")

    # 测试加载单只股票数据
    # stock_data = loader.load_stock_data('600000.SH', '2023-01-01', '2023-12-31')
    # print(f"Stock data shape: {stock_data.shape}")
    # print(stock_data.head())

    # 测试加载指数数据
    # index_data = loader.load_index_data('000001.SH', '2023-01-01', '2023-12-31')
    # print(f"Index data shape: {index_data.shape}")
    # print(index_data.head())
