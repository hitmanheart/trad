"""
文件路径：trad_data/sources/tushare/tushare_loader_heavy_mixin.py
文件名：tushare_loader_heavy_mixin.py
主要职责：TushareLoader 的重型数据拉取/落盘方法同层拆分（超大文件治理，>800）。

说明：
- 仅做同层拆分与职责聚合，不改业务语义；
- 对外 import surface 保持由 tushare_loader.py 统一提供。
"""

from __future__ import annotations

import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

import pandas as pd
import tushare as ts

from trad_data.standard_data_format import StandardDataFormat
from zinfra.logging.log_config import get_logger

try:
    import zinfra.base.base_data_loader  # noqa: F401
except ImportError as e:
    raise ImportError(
        "Missing dependency: zinfra.base.base_data_loader.BaseDataLoader. "
        "This project requires zinfra to be installed and importable.",
    ) from e

from .fund_data_processors import FundDataProcessorFactory, RateLimiter
from .unified_mapper import TushareUnifiedMapper

logger = get_logger(__name__)

# 模块级全局变量，用于所有TushareLoader实例共享
_GLOBAL_RATE_LOCK = threading.Lock()
_GLOBAL_CALL_COUNT = 0
_LAST_CALL_TIME = time.time()
_GLOBAL_CALL_INTERVAL = 60 / 450  # 450 calls per minute
_GLOBAL_MAX_CALLS_PER_MINUTE = 450
_OFFLINE_NOTICE_SENT = False
_RECOVERABLE_SAVE_EXCEPTIONS = (
    AttributeError,
    KeyError,
    OSError,
    RuntimeError,
    TypeError,
    ValueError,
)


class TushareShareCapitalApi(Protocol):
    """Tushare Pro subset used by this heavy mixin."""

    def daily_basic(self, **kwargs: object) -> pd.DataFrame: ...
    def index_daily(self, **kwargs: object) -> pd.DataFrame: ...
    def moneyflow(self, **kwargs: object) -> pd.DataFrame: ...
    def share_float(self, **kwargs: object) -> pd.DataFrame: ...
    def stk_factor(self, **kwargs: object) -> pd.DataFrame: ...
    def stk_holdertrade(self, **kwargs: object) -> pd.DataFrame: ...
    def stock_basic(self, **kwargs: object) -> pd.DataFrame: ...
    def top_list(self, **kwargs: object) -> pd.DataFrame: ...


class TushareLoaderHeavyMixin:
    # Type-only contract for composed class (implemented by TushareLoader).
    mapper: TushareUnifiedMapper
    rate_limit_retry_count: int
    pro: TushareShareCapitalApi
    pro_api: object

    if TYPE_CHECKING:
        def _to_ts_symbol(self, symbol: str) -> str: ...
        def _wait_rate_limit(self) -> None: ...
        def _handle_rate_limit_error(
            self,
            attempt: int,
            max_attempts: int,
            error_msg: str,
        ) -> bool: ...

    def load_stock_minute(
        self,
        symbol: str,
        start_date: str | None,
        end_date: str | None,
        freq: str = "1min",
        **kwargs: object,
    ) -> pd.DataFrame | None:
        """从Tushare获取A股分钟行情数据"""
        ts_code = self._to_ts_symbol(symbol)
        max_attempts = self.rate_limit_retry_count

        # 转换日期格式 YYYY-MM-DD -> YYYYMMDD
        if start_date is None or end_date is None:
            end_date = end_date or datetime.now().strftime("%Y%m%d")
            start_date = start_date or (datetime.now() - timedelta(days=30)).strftime("%Y%m%d")

        formatted_start_date = str(start_date).replace("-", "") if start_date else None
        formatted_end_date = str(end_date).replace("-", "") if end_date else None

        for attempt in range(max_attempts):
            try:
                logger.info(
                    "Fetching %s stock data for %s from Tushare... (Attempt %s/%s)",
                    freq,
                    ts_code,
                    attempt + 1,
                    max_attempts,
                )
                self._wait_rate_limit()
                df = ts.pro_bar(
                    ts_code=ts_code,
                    start_date=formatted_start_date,
                    end_date=formatted_end_date,
                    freq=freq,
                )

                if df.empty:
                    logger.warning("No %s stock data returned from Tushare for %s", freq, ts_code)
                    return None

                df = self.mapper.map_general_fields(df, "tushare")

                # 确保日期升序排列以通过schema验证
                if "date" in df.columns:
                    df = df.sort_values("date").reset_index(drop=True)

                if not StandardDataFormat.validate_standard_schema(df, "stock"):
                    logger.warning(
                        "TushareLoader: schema validation failed for %s minute data",
                        ts_code,
                    )
                    return pd.DataFrame()

                logger.info(
                    "Successfully fetched %s rows of %s stock data for %s from Tushare.",
                    len(df),
                    freq,
                    ts_code,
                )
                return df
            except Exception as e:
                if not self._handle_rate_limit_error(attempt, max_attempts, str(e)):
                    logger.error(
                        "Failed to fetch %s stock data for %s from Tushare: %s",
                        freq,
                        ts_code,
                        e,
                    )
                    break
        return None

    def get_fund_data(
        self,
        start_date: str,
        end_date: str,
        data_types: list[str] | None = None,
        **kwargs: object,
    ) -> dict[str, pd.DataFrame]:
        """从Tushare获取资金数据，包括融资融券、大宗交易、北向资金等
        重构后使用处理器模式，降低复杂度并提高可维护性

        Args:
            start_date (str): 开始日期，格式为YYYYMMDD
            end_date (str): 结束日期，格式为YYYYMMDD
            data_types (list): 数据类型列表，默认四种基础类型：
                - 'margin': 融资融券数据
                - 'block_trade': 大宗交易数据
                - 'moneyflow': 资金流向数据
              兼容支持的扩展类型（按需选择）：
                - 'dragon_tiger_list': 龙虎榜
                - 'enhanced_money_flow': 增强资金流（若数据源不可用将返回空集）
                - 'institutional_flow': 机构资金流（兼容增强资金流）
            **kwargs: 其他参数

        Returns:
            dict: 包含各类资金数据的字典

        """
        if isinstance(data_types, str):
            data_types = [data_types]

        # 明确下线：hsgt_flow（Tushare 停供），禁止静默跳过
        if data_types and "hsgt_flow" in data_types:
            raise ValueError("fund data type 'hsgt_flow' has been discontinued and removed")

        # 设置默认数据类型
        if data_types is None:
            data_types = FundDataProcessorFactory.get_supported_types()

        # 验证数据类型
        supported_types = FundDataProcessorFactory.get_supported_types()
        invalid_types = [dt for dt in data_types if dt not in supported_types]
        if invalid_types:
            logger.warning("不支持的数据类型将被忽略: %s", invalid_types)
            data_types = [dt for dt in data_types if dt in supported_types]

        if not data_types:
            logger.warning("没有有效的数据类型，返回空结果")
            return {}

        # 创建频率限制器
        rate_limiter = RateLimiter(self._wait_rate_limit)

        # 处理各类数据
        result = {}
        for data_type in data_types:
            try:
                processor = FundDataProcessorFactory.create_processor(
                    data_type,
                    self.pro_api,
                    rate_limiter,
                    self.rate_limit_retry_count,
                )
                result[data_type] = processor.process(start_date, end_date, **kwargs)
            except Exception as e:
                logger.error("处理%s数据时发生错误: %s", data_type, e)
                result[data_type] = pd.DataFrame()

        logger.info("资金数据获取完成，共获取%s种数据类型", len(result))
        return result

    def _fetch_daily_basic_share_capital(
        self,
        *,
        symbols: list[str] | None,
        start_date: str,
        end_date: str,
        max_attempts: int,
    ) -> pd.DataFrame:
        for attempt in range(max_attempts):
            try:
                logger.info(
                    "Fetching daily basic data from Tushare... (Attempt %s/%s)",
                    attempt + 1,
                    max_attempts,
                )
                self._wait_rate_limit()

                if symbols:
                    all_basic_data = []
                    for symbol in symbols:
                        ts_code = self._to_ts_symbol(symbol)
                        basic_df = self.pro.daily_basic(
                            ts_code=ts_code,
                            start_date=start_date,
                            end_date=end_date,
                        )
                        if not basic_df.empty:
                            all_basic_data.append(basic_df)
                        self._wait_rate_limit()

                    basic_df = pd.concat(all_basic_data, ignore_index=True) if all_basic_data else pd.DataFrame()
                else:
                    basic_df = self.pro.daily_basic(trade_date=end_date)

                if basic_df.empty:
                    logger.info("Received empty daily basic data from Tushare")
                    return pd.DataFrame()

                renamed = basic_df.rename(
                    columns={
                        "trade_date": "date",
                        "ts_code": "symbol",
                        "total_share": "total_shares",
                        "float_share": "float_shares",
                        "free_share": "free_shares",
                        "total_mv": "total_market_value",
                        "circ_mv": "float_market_value",
                        "pe": "pe_ratio",
                        "pb": "pb_ratio",
                        "ps": "ps_ratio",
                        "pcf": "pcf_ratio",
                        "turnover_rate": "turnover_rate",
                        "turnover_rate_f": "turnover_rate_free",
                        "volume_ratio": "volume_ratio",
                    },
                )
                logger.info(
                    "Successfully fetched %s rows of daily basic data from Tushare",
                    len(renamed),
                )
                return renamed
            except Exception as e:
                if not self._handle_rate_limit_error(attempt, max_attempts, str(e)):
                    logger.error("Failed to fetch daily basic data from Tushare: %s", e)
                    return pd.DataFrame()

        return pd.DataFrame()

    def _fetch_share_float_data(
        self,
        *,
        symbols: list[str] | None,
        start_date: str,
        end_date: str,
        max_attempts: int,
    ) -> pd.DataFrame:
        for attempt in range(max_attempts):
            try:
                logger.info(
                    "Fetching share float data from Tushare... (Attempt %s/%s)",
                    attempt + 1,
                    max_attempts,
                )
                self._wait_rate_limit()

                if symbols:
                    all_float_data = []
                    for symbol in symbols:
                        ts_code = self._to_ts_symbol(symbol)
                        float_df = self.pro.share_float(
                            ts_code=ts_code,
                            start_date=start_date,
                            end_date=end_date,
                        )
                        if not float_df.empty:
                            all_float_data.append(float_df)
                        self._wait_rate_limit()

                    float_df = pd.concat(all_float_data, ignore_index=True) if all_float_data else pd.DataFrame()
                else:
                    float_df = self.pro.share_float(start_date=start_date, end_date=end_date)

                if float_df.empty:
                    logger.info("Received empty share float data from Tushare")
                    return pd.DataFrame()

                renamed = float_df.rename(
                    columns={
                        "ann_date": "announce_date",
                        "float_date": "float_date",
                        "ts_code": "symbol",
                        "float_share": "float_shares",
                        "float_ratio": "float_ratio",
                        "holder_name": "holder_name",
                        "share_type": "share_type",
                    },
                )
                logger.info(
                    "Successfully fetched %s rows of share float data from Tushare",
                    len(renamed),
                )
                return renamed
            except Exception as e:
                if not self._handle_rate_limit_error(attempt, max_attempts, str(e)):
                    logger.error("Failed to fetch share float data from Tushare: %s", e)
                    return pd.DataFrame()

        return pd.DataFrame()

    def get_share_capital_data(
        self,
        symbols: list[str] | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
        data_types: list[str] | None = None,
        save_to_file: bool = True,
    ) -> dict[str, pd.DataFrame]:
        """获取股本数据，包含总股本、流通股本、限售股解禁等信息
        Args:
            symbols: 股票代码列表，如果为None则获取全市场数据
            start_date: 开始日期，格式YYYYMMDD
            end_date: 结束日期，格式YYYYMMDD
            data_types: 数据类型列表，支持['daily_basic', 'share_float']
            save_to_file: 是否保存到文件，默认True

        Returns:
            Dict[str, pd.DataFrame]: 包含不同类型股本数据的字典

        """
        if data_types is None:
            data_types = ["daily_basic"]  # 默认获取基础股本数据

        if start_date is None:
            start_date = (datetime.now() - timedelta(days=30)).strftime("%Y%m%d")
        if end_date is None:
            end_date = datetime.now().strftime("%Y%m%d")

        result = {}
        max_attempts = self.rate_limit_retry_count

        # 获取每日基本数据（包含股本信息）
        if "daily_basic" in data_types:
            result["daily_basic"] = self._fetch_daily_basic_share_capital(
                symbols=symbols,
                start_date=start_date,
                end_date=end_date,
                max_attempts=max_attempts,
            )

        # 获取限售股解禁数据（T0000级别）
        if "share_float" in data_types:
            result["share_float"] = self._fetch_share_float_data(
                symbols=symbols,
                start_date=start_date,
                end_date=end_date,
                max_attempts=max_attempts,
            )

        # 保存数据到统一存储路径
        if save_to_file and result:
            self._save_share_capital_data(result, symbols, start_date, end_date)

        logger.info(
            "Tushare share capital data fetch completed. Retrieved %s data types.",
            len(result),
        )
        return result

    def _save_share_capital_data(
        self,
        data_dict: dict[str, pd.DataFrame],
        symbols: list[str] | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> None:
        """保存股本数据到统一存储路径

        Args:
            data_dict: 包含不同类型股本数据的字典
            symbols: 股票代码列表
            start_date: 开始日期
            end_date: 结束日期

        """
        try:
            from datetime import datetime

            fundamental_path = (
                Path(__file__).resolve().parents[2] / "unified" / "raw" / "stock" / "fundamental"
            )
            fundamental_path.mkdir(parents=True, exist_ok=True)

            # 生成文件时间戳
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

            for data_type, df in data_dict.items():
                if df.empty:
                    continue

                # 将数据类型映射为清晰的文件名标识
                data_type_mapping = {
                    "daily_basic": "share_capital",  # 股本数据
                    "share_float": "float_unlock",  # 限售股解禁数据
                }
                file_data_type = data_type_mapping.get(data_type, data_type)

                # 根据数据类型和股票代码生成文件名
                if symbols and len(symbols) == 1:
                    # 单个股票
                    filename = f"{symbols[0]}_{file_data_type}_{start_date}_{end_date}.csv"
                elif symbols and len(symbols) > 1:
                    # 多个股票
                    filename = (
                        f"multi_stocks_{file_data_type}_{start_date}_{end_date}_{timestamp}.csv"
                    )
                else:
                    # 全市数据
                    filename = f"market_{file_data_type}_{start_date}_{end_date}_{timestamp}.csv"

                file_path = fundamental_path / filename

                # 保存CSV文件
                df.to_csv(file_path, index=False, encoding="utf-8")
                logger.info("Saved %s data to %s (%s rows)", data_type, file_path, len(df))

        except _RECOVERABLE_SAVE_EXCEPTIONS as e:
            logger.error("Failed to save share capital data: %s", e)
            raise RuntimeError(
                "Failed to save share capital data while save_to_file=True.",
            ) from e
