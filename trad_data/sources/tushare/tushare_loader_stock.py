"""Tushare股票日线数据加载器子模块
主脚本模式：只与tushare_loader.py交互，不与其他模块直接交互
"""

from datetime import datetime, timedelta
from typing import Protocol, cast

import pandas as pd

from zinfra.logging.log_config import get_logger

logger = get_logger(__name__)


class SupportsDailyApi(Protocol):
    def daily(self, *, ts_code: str, start_date: str, end_date: str) -> pd.DataFrame: ...


class SupportsRateLimit(Protocol):
    def __call__(self) -> object: ...


class SupportsFieldMapper(Protocol):
    def map_general_fields(self, df: pd.DataFrame, source: str) -> pd.DataFrame: ...


class SupportsSchemaValidator(Protocol):
    def validate_standard_schema(self, df: pd.DataFrame, data_type: str) -> bool: ...


class SupportsSymbolConverter(Protocol):
    def __call__(self, symbol: str) -> str | None: ...


def _require_daily_api(value: object | None) -> SupportsDailyApi:
    if value is None or not hasattr(value, "daily"):
        raise TypeError("load_stock_daily_impl: pro_api must provide daily()")
    return cast(SupportsDailyApi, value)


def _require_rate_limiter(value: object | None) -> SupportsRateLimit:
    if not callable(value):
        raise TypeError("load_stock_daily_impl: rate_limiter must be callable")
    return cast(SupportsRateLimit, value)


def _require_field_mapper(value: object | None) -> SupportsFieldMapper:
    if value is None or not hasattr(value, "map_general_fields"):
        raise TypeError("load_stock_daily_impl: mapper must provide map_general_fields()")
    return cast(SupportsFieldMapper, value)


def _require_schema_validator(value: object | None) -> SupportsSchemaValidator:
    if value is None or not hasattr(value, "validate_standard_schema"):
        raise TypeError("load_stock_daily_impl: schema_validator must provide validate_standard_schema()")
    return cast(SupportsSchemaValidator, value)


def _require_symbol_converter(value: object | None) -> SupportsSymbolConverter:
    if not callable(value):
        raise TypeError("load_stock_daily_impl: symbol_converter must be callable")
    return cast(SupportsSymbolConverter, value)


class StockDataFetcher:
    """股票数据获取器 - 负责API调用和重试逻辑"""

    def __init__(
        self,
        pro_api: SupportsDailyApi,
        rate_limiter: SupportsRateLimit,
        max_attempts: int = 3,
    ) -> None:
        self.pro_api = pro_api
        self.rate_limiter = rate_limiter
        self.max_attempts = max_attempts
        self.last_empty = False

    def fetch_daily_data(self, ts_code: str, start_date: str, end_date: str) -> pd.DataFrame | None:
        """获取日线数据，包含重试逻辑

        Args:
            ts_code: Tushare格式股票代码
            start_date: 开始日期 YYYYMMDD
            end_date: 结束日期 YYYYMMDD

        Returns:
            DataFrame或None

        """
        for attempt in range(self.max_attempts):
            try:
                logger.info(
                    "Fetching daily stock data for %s from Tushare... (Attempt %s/%s)",
                    ts_code,
                    attempt + 1,
                    self.max_attempts,
                )
                logger.debug(
                    "Requesting data range: %s to %s",
                    start_date,
                    end_date,
                )

                self.rate_limiter()  # 频率控制
                df = self.pro_api.daily(
                    ts_code=ts_code,
                    start_date=start_date,
                    end_date=end_date,
                )

                if df.empty:
                    logger.warning(
                        "No daily stock data returned from Tushare for %s in range %s-%s.",
                        ts_code,
                        start_date,
                        end_date,
                    )
                    self.last_empty = True
                    return None

                logger.info(
                    "Successfully fetched %s rows of daily stock data for %s from Tushare.",
                    len(df),
                    ts_code,
                )
                self.last_empty = False
                return df

            except Exception as e:
                if not self._should_retry(attempt, str(e)):
                    logger.error(
                        "Failed to fetch daily stock data for %s from Tushare: %s",
                        ts_code,
                        e,
                    )
                    break

        return None

    def _should_retry(self, attempt: int, error_msg: str) -> bool:
        """判断是否应该重试（频率限制 + 超时/连接错误）"""
        if attempt >= self.max_attempts - 1:
            return False

        err_lower = error_msg.lower()
        retryable_keywords = ["频率", "rate", "limit", "too many", "请求过于频繁",
                              "timed out", "timeout", "connectionerror", "connection reset"]
        if any(keyword in err_lower for keyword in retryable_keywords):
            logger.warning("Retryable error detected, retrying... (%s)", error_msg)
            return True

        return False


class FallbackDataHandler:
    """回退数据处理器 - 处理空数据情况"""

    def __init__(self, fetcher: StockDataFetcher):
        self.fetcher = fetcher

    def try_recent_data(self, ts_code: str) -> bool:
        """尝试获取最近30天数据，检查股票是否存在

        Returns:
            bool: True表示股票存在但指定日期范围无数据，False表示股票不存在

        """
        logger.info("Attempting to fetch recent data to check availability.")
        recent_start = (datetime.now() - timedelta(days=30)).strftime("%Y%m%d")
        recent_end = datetime.now().strftime("%Y%m%d")

        recent_df = self.fetcher.fetch_daily_data(ts_code, recent_start, recent_end)

        if recent_df is not None and not recent_df.empty:
            logger.info(
                "Found recent data for %s, but original range was empty.",
                ts_code,
            )
            return True
        logger.warning("No recent data available for %s either.", ts_code)
        return False


class DataProcessor:
    """数据处理器 - 负责数据映射和验证"""

    def __init__(
        self,
        mapper: SupportsFieldMapper,
        schema_validator: SupportsSchemaValidator,
    ) -> None:
        self.mapper = mapper
        self.schema_validator = schema_validator

    def process_data(self, df: pd.DataFrame, ts_code: str) -> pd.DataFrame | None:
        """处理原始数据：映射字段、排序、验证

        Args:
            df: 原始DataFrame
            ts_code: 股票代码

        Returns:
            处理后的DataFrame或None

        """
        if df.empty:
            return None

        # 字段映射
        df = self.mapper.map_general_fields(df, "tushare")

        # 确保日期升序排列以通过schema验证
        if "date" in df.columns:
            df = df.sort_values("date").reset_index(drop=True)

        # Schema验证
        if not self.schema_validator.validate_standard_schema(df, "stock"):
            logger.warning("TushareLoader: schema validation failed for %s", ts_code)
            return pd.DataFrame()

        return df


def load_stock_daily_impl(*args, **kwargs) -> pd.DataFrame | None:
    """股票日线数据加载实现（兼容 wrapper）。

    兼容两种调用方式：
        1) 生产/脚本：关键字参数（symbol/start_date/end_date/adjust/pro_api/...）
        2) 旧测试/旧调用：位置参数（pro_api, rate_limiter, mapper, schema_validator,
           symbol_converter, symbol, start_date, end_date, ...）

    """
    if kwargs:
        # 关键字调用（主路径）
        return _load_stock_daily_impl_kwargs(
            symbol=str(kwargs.get("symbol") or ""),
            start_date=str(kwargs.get("start_date") or ""),
            end_date=str(kwargs.get("end_date") or ""),
            adjust=kwargs.get("adjust", "qfq"),
            pro_api=_require_daily_api(kwargs.get("pro_api")),
            rate_limiter=_require_rate_limiter(kwargs.get("rate_limiter")),
            mapper=_require_field_mapper(kwargs.get("mapper")),
            schema_validator=_require_schema_validator(kwargs.get("schema_validator")),
            symbol_converter=_require_symbol_converter(kwargs.get("symbol_converter")),
            rate_limit_retry_count=int(kwargs.get("rate_limit_retry_count", 3)),
            **{
                k: v
                for k, v in kwargs.items()
                if k
                not in {
                    "symbol",
                    "start_date",
                    "end_date",
                    "adjust",
                    "pro_api",
                    "rate_limiter",
                    "mapper",
                    "schema_validator",
                    "symbol_converter",
                    "rate_limit_retry_count",
                }
            },
        )

    # 旧位置参数兼容
    if len(args) >= 8 and hasattr(args[0], "daily"):
        (
            pro_api,
            rate_limiter,
            mapper,
            schema_validator,
            symbol_converter,
            symbol,
            start_date,
            end_date,
            *rest,
        ) = args
        adjust = rest[0] if len(rest) >= 1 else "qfq"
        rate_limit_retry_count = int(rest[1]) if len(rest) >= 2 else 3
        return _load_stock_daily_impl_kwargs(
            symbol=symbol,
            start_date=start_date,
            end_date=end_date,
            adjust=adjust,
            pro_api=pro_api,
            rate_limiter=rate_limiter,
            mapper=mapper,
            schema_validator=schema_validator,
            symbol_converter=symbol_converter,
            rate_limit_retry_count=rate_limit_retry_count,
        )

    raise TypeError("load_stock_daily_impl: unsupported call signature")


def _load_stock_daily_impl_kwargs(
    symbol: str,
    start_date: str,
    end_date: str,
    adjust: str,
    pro_api: SupportsDailyApi,
    rate_limiter: SupportsRateLimit,
    mapper: SupportsFieldMapper,
    schema_validator: SupportsSchemaValidator,
    symbol_converter: SupportsSymbolConverter,
    rate_limit_retry_count: int,
    **kwargs,
) -> pd.DataFrame | None:
    """股票日线数据加载实现

    这是主脚本模式的核心函数，只被tushare_loader.py调用

    Args:
        symbol: 6位数字格式股票代码
        start_date: 开始日期 YYYYMMDD 或 YYYY-MM-DD
        end_date: 结束日期 YYYYMMDD 或 YYYY-MM-DD
        adjust: 复权类型
        pro_api: Tushare API对象
        rate_limiter: 频率限制函数
        mapper: 字段映射器
        schema_validator: Schema验证器
        symbol_converter: 代码转换函数
        rate_limit_retry_count: 重试次数
        **kwargs: 其他参数

    Returns:
        DataFrame或None

    """
    # 转换股票代码格式
    ts_code = symbol_converter(symbol)
    if ts_code is None:
        logger.warning("TushareLoader: unable to convert symbol %s", symbol)
        return pd.DataFrame()

    # 标准化日期格式
    formatted_start_date = start_date.replace("-", "") if start_date else start_date
    formatted_end_date = end_date.replace("-", "") if end_date else end_date

    # 创建组件
    fetcher = StockDataFetcher(pro_api, rate_limiter, rate_limit_retry_count)
    fallback_handler = FallbackDataHandler(fetcher)
    processor = DataProcessor(mapper, schema_validator)

    # 获取数据
    df = fetcher.fetch_daily_data(ts_code, formatted_start_date, formatted_end_date)

    # 处理空数据情况
    if df is None:
        if fetcher.last_empty:
            # 尝试获取最近数据验证股票是否存在
            fallback_handler.try_recent_data(ts_code)
            return pd.DataFrame()
        return None

    # 处理和验证数据
    result = processor.process_data(df, ts_code)

    return result
