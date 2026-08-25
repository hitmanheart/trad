import os
import sys

import baostock as bs
import pandas as pd

from trad_data.standard_data_format import StandardDataFormat

# 导入新的基础数据加载器
from zinfra.base import BaseDataLoader
from zinfra.exception_handlers import exception_context
from zinfra.logging.log_config import get_logger

logger = get_logger(__name__)


class BaostockLoader(BaseDataLoader):
    """Baostock数据源加载器。"""

    def __init__(self, cfg: object = None) -> None:
        super().__init__(cfg)
        # 测试/离线模式下跳过网络登录，避免阻塞 pytest
        if os.getenv("PYTEST_CURRENT_TEST") or "pytest" in sys.modules:
            self.bs_connected = False
            self._skip_logout = True
            logger.info("Baostock loader test mode: skip login/logout")
            return
        self._skip_logout = False
        try:
            with exception_context("generic_operation", "data_module", "default") as ctx:
                ctx["operation_detail"] = "initialization"
                lg = bs.login()
                if lg.error_code != "0":
                    logger.error("Baostock login failed: %s", lg.error_msg)
                    self.bs_connected = False
                else:
                    logger.info("Baostock login successful")
                    self.bs_connected = True
        except (ImportError, RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("Failed to initialize Baostock: %s", e)
            self.bs_connected = False

    def _ensure_baostock_connection(self) -> bool:
        """确保Baostock连接正常"""
        if not hasattr(self, "bs_connected") or not self.bs_connected:
            if getattr(self, "_skip_logout", False):
                return False
            # 重新初始化连接
            try:
                lg = bs.login()
                if lg.error_code != "0":
                    logger.error("Baostock reconnection failed: %s", lg.error_msg)
                    self.bs_connected = False
                    return False
                logger.info("Baostock reconnection successful")
                self.bs_connected = True
                return True
            except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
                logger.error("Failed to reconnect Baostock: %s", e)
                self.bs_connected = False
                return False
        return True

    def _convert_to_baostock_symbol(self, symbol: str) -> str:
        """将股票代码转换为Baostock格式。

        Args:
            symbol (str): 股票代码，6位数字格式，如 '000001'

        Returns:
            str: Baostock格式的股票代码，如 'sz.000001' 或 'sh.600000'

        """
        if symbol.startswith(("sh.", "sz.")):
            return symbol

        if "." in symbol:
            parts = symbol.split(".")
            code = parts[0]
            market = parts[1] if len(parts) > 1 else ""
            if market == "SH":
                return f"sh.{code}"
            if market == "SZ":
                return f"sz.{code}"

        # 6开头的是上交所，其他是深交所
        if len(symbol) == 6 and symbol.isdigit() and symbol.startswith("6"):
            return f"sh.{symbol}"
        return f"sz.{symbol}"

    def load_stock_daily(
        self,
        symbol: str,
        start_date: str | None,
        end_date: str | None,
        adjust: str = "qfq",
    ) -> pd.DataFrame | None:
        """从Baostock获取A股日线行情数据。

        Args:
            symbol (str): 股票代码，6位数字格式，如 '000001'
            start_date (str): 开始日期，格式为YYYYMMDD
            end_date (str): 结束日期，格式为YYYYMMDD
            adjust (str): 复权类型，'qfq'前复权，'hfq'后复权，''不复权，默认前复权

        Returns:
            pd.DataFrame: 包含日线行情数据的DataFrame，字段包括：
                - symbol: 股票代码（6位数字）
                - date: 交易日期
                - open, high, low, close: 开高低收价格
                - volume: 成交量
                - amount: 成交额

        """
        if not self._ensure_baostock_connection():
            return None

        adjust_map = {"hfq": "1", "qfq": "2", "": "3"}
        adjustflag = adjust_map.get(adjust, "3")
        bs_symbol = self._convert_to_baostock_symbol(symbol)

        try:
            rs = bs.query_history_k_data_plus(
                bs_symbol,
                "date,open,high,low,close,volume,amount",
                start_date=start_date,
                end_date=end_date,
                frequency="d",
                adjustflag=adjustflag,
            )

            if rs is None or rs.error_code != "0":
                error_msg = rs.error_msg if rs else "Query returned None"
                logger.error("Baostock query failed for %s: %s", symbol, error_msg)
                return None

            df = rs.get_data()
            if df is None or df.empty:
                return None

            # 保持date字段名不变，但需要转换为datetime类型以通过schema验证
            # 只重命名其他字段，date字段保持原样
            stock_fields = {
                "open": "open",
                "high": "high",
                "low": "low",
                "close": "close",
                "volume": "volume",
                "amount": "amount",
            }
            df = df.rename(columns=stock_fields)

            # 转换date字段为datetime类型（Baostock返回YYYY-MM-DD格式）
            df["date"] = pd.to_datetime(df["date"], format="%Y-%m-%d", errors="coerce")

            # 添加symbol字段，转换为完整格式（包含交易所后缀）
            def convert_to_full_symbol(input_symbol: str) -> str:
                """将输入的symbol转换为完整格式"""
                if "." in input_symbol:
                    # 如果已经包含交易所后缀，直接返回
                    return input_symbol
                # 6位数字格式，根据代码判断交易所
                if input_symbol.startswith("6"):
                    return input_symbol + ".SH"
                return input_symbol + ".SZ"

            df["symbol"] = pd.Series([convert_to_full_symbol(symbol)] * len(df), dtype=object)

            # 验证数据格式 - 现在应该通过，因为包含必需的date字段且为datetime类型
            if not StandardDataFormat.validate_standard_schema(df, "stock"):
                logger.warning("BaostockLoader: schema validation failed for %s", symbol)
                return pd.DataFrame()

            return df

        except Exception as e:
            logger.error("Failed to load daily stock data for %s from Baostock: %s", symbol, e)
            return None

    def load_stock_minute(
        self,
        symbol: str,
        start_date: str | None,
        end_date: str | None,
        freq: str = "5min",
        adjust: str = "qfq",
    ) -> pd.DataFrame | None:
        """从Baostock获取A股分钟级行情数据。

        Args:
            symbol (str): 股票代码，6位数字格式，如 '000001'
            start_date (str): 开始日期，格式为YYYYMMDD
            end_date (str): 结束日期，格式为YYYYMMDD
            freq (str): 分钟频率，'5min', '15min', '30min', '60min'
            adjust (str): 复权类型，'qfq'前复权，'hfq'后复权，''不复权，默认前复权

        Returns:
            pd.DataFrame: 包含分钟行情数据的DataFrame，字段包括：
                - symbol: 股票代码（6位数字）
                - trade_time: 交易时间
                - open, high, low, close: 开高低收价格
                - volume: 成交量
                - amount: 成交额

        """
        if not self._ensure_baostock_connection():
            return None

        # Baostock分钟数据功能暂未实现
        logger.warning("Baostock minute data loading is not implemented yet")
        return None

    def load_index_daily(
        self,
        symbol: str,
        start_date: str,
        end_date: str,
        **kwargs: object,
    ) -> pd.DataFrame | None:
        """从Baostock获取指数日线数据。

        Args:
            symbol: 指数代码，支持格式：000001.SH, 399001.SZ 等
            start_date: 开始日期，格式：YYYY-MM-DD
            end_date: 结束日期，格式：YYYY-MM-DD
            **kwargs: 其他参数

        Returns:
            包含symbol字段的DataFrame或None

        """
        if not self._ensure_baostock_connection():
            return None

        # Baostock指数数据功能暂未实现
        logger.warning("Baostock index data loading is not implemented yet")
        return None

    def load_stock_basic(
        self,
        exchange: str = "",
        list_status: str = "L",
        fields: str = "",
    ) -> pd.DataFrame | None:
        """从Baostock获取A股股票基本信息列表。

        Args:
            exchange (str): 交易所代码，如上交所、深交所，默认为空表示所有交易所
            list_status (str): 上市状态，L上市，D退市，P暂停上市，默认为L
            fields (str): 指定返回字段，默认为空表示返回所有字段

        Returns:
            pd.DataFrame: 股票基本信息DataFrame，包含股票代码、名称、行业等，字段包括：
                - symbol: 股票代码（6位数字）
                - name: 股票名称
                - industry: 所属行业
                - area: 所属地区
                - market: 市场类型
                - list_date: 上市日期
                - exchange: 交易所

        """
        if not self._ensure_baostock_connection():
            return None

        try:
            logger.info("Fetching A股股票基本信息列表 from Baostock...")
            rs = bs.query_stock_basic()

            if rs.error_code != "0":
                logger.error("Baostock query stock basic failed: %s", rs.error_msg)
                return None

            df = rs.get_data()
            if df.empty:
                logger.warning("No stock basic data returned from Baostock")
                return pd.DataFrame()

            # 标准化列名和格式
            df = df.rename(
                columns={
                    "code": "symbol",  # 统一使用symbol字段
                    "code_name": "name",
                    "ipoDate": "list_date",
                    "outDate": "delist_date",
                    "type": "type",
                    "status": "status",
                },
            )

            # 过滤上市状态
            if list_status == "L":
                df = df[df["status"] == "1"]
            elif list_status == "D":
                df = df[df["status"] == "0"]

            # 过滤交易所
            if exchange and exchange.upper() == "SSE":
                df = df[df["symbol"].str.startswith("sh")]
            elif exchange and exchange.upper() == "SZSE":
                df = df[df["symbol"].str.startswith("sz")]

            # 转换symbol字段为完整格式（包含交易所后缀）
            def convert_to_full_symbol(baostock_symbol: str) -> str:
                """将Baostock格式转换为完整symbol格式"""
                if baostock_symbol.startswith("sh."):
                    return baostock_symbol.replace("sh.", "") + ".SH"
                if baostock_symbol.startswith("sz."):
                    return baostock_symbol.replace("sz.", "") + ".SZ"
                # 如果没有前缀，根据代码判断交易所
                if baostock_symbol.startswith("6"):
                    return baostock_symbol + ".SH"
                return baostock_symbol + ".SZ"

            df["symbol"] = df["symbol"].apply(convert_to_full_symbol)

            # 添加默认值
            df["industry"] = "未知"
            df["area"] = "未知"
            df["market"] = "主板"
            df["exchange"] = df["symbol"].apply(
                lambda x: "SSE" if x.endswith(".SH") else "SZSE",
            )

            logger.info("Successfully fetched %s stocks basic info from Baostock", len(df))
            return df

        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("Failed to fetch stock basic data from Baostock: %s", e)
            return None

    def _load_from_source(
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
        **kwargs,
    ) -> pd.DataFrame:
        """从Baostock数据源加载数据的抽象方法实现

        Args:
            symbol: 股票代码
            start_date: 开始日期
            end_date: 结束日期
            **kwargs: 其他参数

        Returns:
            加载的数据DataFrame

        """
        data_type = kwargs.get("data_type", "daily")

        if data_type == "daily":
            result = self.load_stock_daily(symbol, start_date, end_date, **kwargs)
            return result if isinstance(result, pd.DataFrame) else pd.DataFrame()
        if data_type == "minute":
            freq = kwargs.get("freq", "5min")
            result = self.load_stock_minute(symbol, start_date, end_date, freq, **kwargs)
            return result if isinstance(result, pd.DataFrame) else pd.DataFrame()
        if data_type == "basic":
            result = self.load_stock_basic(**kwargs)
            return result if isinstance(result, pd.DataFrame) else pd.DataFrame()
        logger.warning("Unsupported data type: %s", data_type)
        return pd.DataFrame()

    def load_stock_data(
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
        frequency: str = "daily",
        **kwargs: object,
    ) -> pd.DataFrame:
        """Expose the shared loader facade without leaking Tushare-only flags."""
        forwarded = dict(kwargs)
        forwarded.pop("with_indicators", None)
        data_type = str(forwarded.pop("data_type", "") or "").strip().lower()
        normalized_frequency = str(frequency or "daily").strip().lower()
        if data_type == "minute" or "min" in normalized_frequency or normalized_frequency in {
            "1m",
            "5m",
            "15m",
            "30m",
            "60m",
        }:
            logger.warning("Baostock minute data loading is not implemented yet")
            return pd.DataFrame()
        return self._load_from_source(symbol, start_date, end_date, **forwarded)

    def __del__(self) -> None:
        """析构函数，关闭Baostock连接"""
        if getattr(self, "_skip_logout", False):
            return
        if not hasattr(self, "bs_connected") or not self.bs_connected:
            return
        if os.getenv("PYTEST_CURRENT_TEST"):
            return
        if hasattr(self, "bs_connected") and self.bs_connected:
            try:
                # 检查Python是否正在关闭，避免ImportError
                import sys

                if sys.meta_path is not None:
                    bs.logout()
                    logger.info("Baostock connection closed")
            except (ImportError, AttributeError):
                # Python关闭时忽略错误
                pass
            except (RuntimeError, TypeError, ValueError) as e:
                try:
                    logger.error("Error closing Baostock connection: %s", e)
                except (RuntimeError, TypeError, ValueError, AttributeError):
                    # 如果logger也不可用，则静默忽略
                    pass
