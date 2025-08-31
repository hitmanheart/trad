import akshare as ak
import pandas as pd

from core.logging.log_config import get_logger
from trad_data.data_mapper import DataSourceMapper
from trad_data.loader.data_interface import DataInterface
from trad_data.standard_data_format import StandardDataFormat

logger = get_logger(__name__)


class AkshareLoader(DataInterface):
    """
    Akshare数据源加载器，用于获取股票、指数等金融数据。
    """

    def __init__(self, cfg=None):
        """
        初始化AkshareLoader。

        Args:
            cfg (dict, optional): 配置信息. Defaults to None.
        """
        super().__init__(cfg)
        self.mapper = DataSourceMapper()
        logger.info("AkshareLoader initialized with DataSourceMapper.")

    def _normalize_stock_code(self, stock_code):
        """
        标准化股票代码，移除交易所前缀（如sh, sz）。
        """
        if isinstance(stock_code, str) and (stock_code.startswith(("sh", "sz"))):
            return stock_code[2:]
        return stock_code

    def load_stock_daily(
        self, stock_code: str, start_date: str, end_date: str, adjust: str = "qfq"
    ) -> pd.DataFrame | None:
        """
        从Akshare获取A股日线行情数据。
        """
        try:
            normalized_code = self._normalize_stock_code(stock_code)
            logger.info(f"Fetching daily stock data for {normalized_code} from Akshare...")
            df = ak.stock_zh_a_hist(
                symbol=normalized_code, period="daily", start_date=start_date, end_date=end_date, adjust=adjust
            )
            if df.empty:
                logger.warning(f"No daily stock data returned from Akshare for {stock_code}")
                return None

            df = self.mapper.map_akshare_fields(df)
            stock_fields = StandardDataFormat.get_stock_fields_mapping()
            df = StandardDataFormat.standardize_data(df, stock_fields)

            if not StandardDataFormat.validate_standard_schema(df, "stock"):
                logger.warning(f"AkshareLoader: schema validation failed for {stock_code}")
                return pd.DataFrame()

            logger.info(f"Successfully fetched {len(df)} rows of daily stock data for {stock_code} from Akshare.")
            return df
        except Exception as e:
            logger.error(f"Failed to fetch daily stock data for {stock_code} from Akshare: {e}")
            return None

    def load_stock_minute(self, stock_code: str, period: str = "1", adjust: str = "qfq") -> pd.DataFrame | None:
        """
        从Akshare获取A股分钟级行情数据。
        """
        try:
            normalized_code = self._normalize_stock_code(stock_code)
            logger.info(f"Fetching {period}-minute stock data for {normalized_code} from Akshare...")
            df = ak.stock_zh_a_minute(symbol=normalized_code, period=period, adjust=adjust)
            if df.empty:
                logger.warning(f"No {period}-minute stock data returned from Akshare for {stock_code}")
                return None

            df = self.mapper.map_akshare_fields(df)
            stock_fields = StandardDataFormat.get_stock_fields_mapping()
            df = StandardDataFormat.standardize_data(df, stock_fields)

            if not StandardDataFormat.validate_standard_schema(df, "stock"):
                logger.warning(f"AkshareLoader: schema validation failed for {stock_code} minute data")
                return pd.DataFrame()

            logger.info(
                f"Successfully fetched {len(df)} rows of {period}-minute stock data for {stock_code} from Akshare."
            )
            return df
        except Exception as e:
            logger.error(f"Failed to fetch {period}-minute stock data for {stock_code} from Akshare: {e}")
            return None

    def _normalize_index_code(self, index_code):
        """
        标准化指数代码，确保格式为 'sh000001' 或 'sz399001'
        """
        if index_code.startswith(("sh", "sz")):
            return index_code
        # 默认上证指数
        return f"sh{index_code.split('.')[0]}"

    def load_index_daily(self, index_code: str, start_date: str, end_date: str) -> pd.DataFrame | None:
        """
        从Akshare获取指数日线行情数据。
        """
        try:
            normalized_code = self._normalize_index_code(index_code)
            logger.info(f"Fetching daily index data for {normalized_code} from Akshare...")

            # 尝试使用推荐的接口
            try:
                df = ak.stock_zh_index_daily(symbol=normalized_code, start_date=start_date, end_date=end_date)
            except Exception:
                # 回退到旧版接口
                logger.warning(
                    f"Failed to fetch index data with 'stock_zh_index_daily' for {normalized_code}, trying 'index_zh_a_hist'..."
                )
                df = ak.index_zh_a_hist(
                    symbol=normalized_code, period="daily", start_date=start_date, end_date=end_date
                )

            if df.empty:
                logger.warning(f"No daily index data returned from Akshare for {index_code}")
                return None

            df = self.mapper.map_akshare_index_fields(df)
            index_fields = StandardDataFormat.get_index_fields_mapping()
            df = StandardDataFormat.standardize_data(df, index_fields)

            if not StandardDataFormat.validate_standard_schema(df, "index"):
                logger.warning(f"AkshareLoader: schema validation failed for {index_code}")
                return pd.DataFrame()

            logger.info(f"Successfully fetched {len(df)} rows of daily index data for {index_code} from Akshare.")
            return df
        except Exception as e:
            logger.error(f"Failed to fetch daily index data for {index_code} from Akshare: {e}")
            return None

    def load_stock_basic(self, exchange: str = "", list_status: str = "L", fields: str = "") -> pd.DataFrame | None:
        """
        从Akshare获取A股股票基本信息列表。

        Args:
            exchange (str): 交易所代码，如上交所、深交所，默认为空表示所有交易所
            list_status (str): 上市状态，L上市，D退市，P暂停上市，默认为L
            fields (str): 指定返回字段，默认为空表示返回所有字段

        Returns:
            pd.DataFrame: 股票基本信息DataFrame，包含股票代码、名称、行业等
        """
        try:
            logger.info("Fetching A股股票基本信息列表 from Akshare...")

            # 使用Akshare获取A股基本信息
            df = ak.stock_zh_a_spot()

            if df.empty:
                logger.warning("No stock basic data returned from Akshare")
                return pd.DataFrame()

            # 标准化列名和格式
            df = df.rename(
                columns={
                    "代码": "code",
                    "名称": "name",
                    "最新价": "price",
                    "涨跌额": "change",
                    "涨跌幅": "pct_change",
                    "成交量": "volume",
                    "成交额": "amount",
                    "振幅": "amplitude",
                    "最高": "high",
                    "最低": "low",
                    "今开": "open",
                    "昨收": "close",
                }
            )

            # 获取行业信息 - 使用Akshare的股票行业分类
            try:
                industry_df = ak.stock_industry_pe(symbol="行业板块")
                if not industry_df.empty:
                    # 合并行业信息
                    df = df.merge(industry_df[["代码", "行业"]], on="代码", how="left")
                    df = df.rename(columns={"行业": "industry"})
            except Exception as e:
                logger.warning(f"Failed to fetch industry data from Akshare: {e}")
                df["industry"] = "未知"

            # 添加交易所信息
            df["exchange"] = df["code"].apply(lambda x: "SSE" if x.startswith("6") else "SZSE")
            df["market"] = "主板"  # 默认设置
            df["area"] = "未知"  # 默认设置
            df["list_date"] = ""  # 默认设置

            # 只保留需要的列
            columns_to_keep = ["code", "name", "industry", "area", "list_date", "market", "exchange"]
            df = df[[col for col in columns_to_keep if col in df.columns]]

            # 过滤退市股票（根据list_status）
            if list_status == "L":
                # 假设Akshare的实时数据都是上市股票
                pass

            # 过滤交易所
            if exchange:
                if exchange.upper() == "SSE":
                    df = df[df["exchange"] == "SSE"]
                elif exchange.upper() == "SZSE":
                    df = df[df["exchange"] == "SZSE"]

            logger.info(f"Successfully fetched {len(df)} stocks basic info from Akshare")
            return df

        except Exception as e:
            logger.error(f"Failed to fetch stock basic data from Akshare: {e}")
            return None
