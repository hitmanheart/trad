import akshare as ak
import pandas as pd

from core.logging.log_config import get_logger
from core.mapping.unified_mapper import UnifiedMapper
from trad_data.data_interface import StandardDataFormat

# 导入新的基础数据加载器
try:
    from core.base.base_data_loader import BaseDataLoader
except ImportError:
    # 向后兼容：如果新基类不存在，使用原有接口
    from trad_data.loader.loader_interface import DataInterface as BaseDataLoader

logger = get_logger(__name__)


class AkshareLoader(BaseDataLoader):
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
        self.mapper = UnifiedMapper()

    def _load_from_source(
        self, symbol: str, start_date: str = None, end_date: str = None, **kwargs
    ) -> pd.DataFrame:
        """
        从Akshare数据源加载数据的抽象方法实现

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
            return self.load_stock_daily(symbol, start_date, end_date)
        elif data_type == "minute":
            return self.load_stock_minute(symbol, start_date, end_date)
        elif data_type == "basic":
            return self.load_stock_basic()
        elif data_type == "index_daily":
            return self.load_index_daily(symbol, start_date, end_date)
        else:
            logger.warning(f"Unsupported data type: {data_type}")
            return pd.DataFrame()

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
            symbol = self._normalize_stock_code(stock_code)
            df = ak.stock_zh_a_hist(
                symbol=symbol,
                period="daily",
                start_date=start_date,
                end_date=end_date,
                adjust=adjust,
            )
            if df.empty:
                logger.warning(f"No daily stock data returned from Akshare for {stock_code}")
                return None

            df = self.mapper.map_akshare_fields(df)

            if not StandardDataFormat.validate_standard_schema(df, "stock"):
                logger.warning(f"AkshareLoader: schema validation failed for {stock_code}")
                return pd.DataFrame()

            logger.info(
                f"Successfully fetched {len(df)} rows of daily stock data for {stock_code} from Akshare."
            )
            return df
        except Exception as e:
            logger.error(f"Failed to fetch daily stock data for {stock_code} from Akshare: {e}")
            return None

    def load_stock_minute(
        self, stock_code: str, period: str = "1", adjust: str = "qfq"
    ) -> pd.DataFrame | None:
        """
        从Akshare获取A股分钟级行情数据。
        """
        try:
            symbol = self._normalize_stock_code(stock_code)
            df = ak.stock_zh_a_minute(symbol=symbol, period=period, adjust=adjust)
            if df.empty:
                logger.warning(
                    f"No {period}-minute stock data returned from Akshare for {stock_code}"
                )
                return None

            df = self.mapper.map_akshare_fields(df)

            if not StandardDataFormat.validate_standard_schema(df, "stock"):
                logger.warning(
                    f"AkshareLoader: schema validation failed for {stock_code} minute data"
                )
                return pd.DataFrame()

            logger.info(
                f"Successfully fetched {len(df)} rows of {period}-minute stock data for {stock_code} from Akshare."
            )
            return df
        except Exception as e:
            logger.error(
                f"Failed to fetch {period}-minute stock data for {stock_code} from Akshare: {e}"
            )
            return None

    def _normalize_index_code(self, index_code):
        """
        标准化指数代码，确保格式为 'sh000001' 或 'sz399001'
        """
        if index_code.startswith(("sh", "sz")):
            return index_code
        # 默认上证指数
        return f"sh{index_code.split('.')[0]}"

    def load_index_daily(
        self, index_code: str, start_date: str, end_date: str
    ) -> pd.DataFrame | None:
        """
        从Akshare获取指数日线行情数据。
        """
        try:
            normalized_code = self._normalize_index_code(index_code)
            logger.info(f"Fetching daily index data for {normalized_code} from Akshare...")

            df = None
            # 尝试使用推荐的接口
            try:
                df = ak.stock_zh_index_daily(symbol=normalized_code)
            except Exception:
                logger.warning(
                    f"Failed to fetch index data with 'stock_zh_index_daily' for {normalized_code}, "
                    f"trying 'index_zh_a_hist'..."
                )
                df = ak.index_zh_a_hist(
                    symbol=normalized_code, period="daily", start_date=start_date, end_date=end_date
                )

            if df is None or df.empty:
                logger.warning(f"No daily index data returned from Akshare for {index_code}")
                return None

            df = self.mapper.map_akshare_index_fields(df)

            if not StandardDataFormat.validate_standard_schema(df, "index"):
                logger.warning(f"AkshareLoader: schema validation failed for {index_code}")
                return pd.DataFrame()

            logger.info(
                f"Successfully fetched {len(df)} rows of daily index data for {index_code} from Akshare."
            )
            return df
        except Exception as e:
            logger.error(f"Failed to fetch daily index data for {index_code} from Akshare: {e}")
            return None

    def load_stock_basic(
        self, exchange: str = "", list_status: str = "L", fields: str = ""
    ) -> pd.DataFrame | None:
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
            df = ak.stock_zh_a_spot_em()
            if df.empty:
                logger.warning("No stock basic data returned from Akshare")
                return pd.DataFrame()

            # 标准化列名和格式
            df = df.rename(
                columns={
                    "代码": "symbol",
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
                industry_df = ak.stock_industry_l1_em()
                industry_df = industry_df.rename(columns={"板块名称": "industry", "代码": "symbol"})
                df = pd.merge(df, industry_df[["symbol", "industry"]], on="symbol", how="left")
            except Exception as e:
                logger.warning(f"Failed to fetch industry data from Akshare: {e}")
                df["industry"] = "未知"

            # 添加交易所信息
            df["exchange"] = df["symbol"].apply(lambda x: "SSE" if x.startswith("6") else "SZSE")
            df["market"] = "主板"  # 默认设置
            df["area"] = "未知"  # 默认设置
            df["list_date"] = ""  # 默认设置

            # 过滤上市状态
            if list_status == "L":
                # 假设Akshare的实时数据都是上市股票
                pass

            # 过滤交易所
            if exchange and exchange.upper() == "SSE":
                df = df[df["exchange"] == "SSE"]
            elif exchange and exchange.upper() == "SZSE":
                df = df[df["exchange"] == "SZSE"]

            logger.info(f"Successfully fetched {len(df)} stocks basic info from Akshare")
            return df

        except Exception as e:
            logger.error(f"Failed to fetch stock basic data from Akshare: {e}")
            return pd.DataFrame()

    def get_fund_data(
        self, start_date: str, end_date: str, data_types: list = None, **kwargs
    ) -> dict:
        """
        从Akshare获取资金数据，包括融资融券、大宗交易、资金流向等。

        Args:
            start_date (str): 开始日期，格式为YYYY-MM-DD
            end_date (str): 结束日期，格式为YYYY-MM-DD
            data_types (list): 数据类型列表，可选值：
                - 'margin': 融资融券数据
                - 'block_trade': 大宗交易数据
                - 'moneyflow': 资金流向数据
                - 'north_flow': 北向资金流向
            **kwargs: 其他参数

        Returns:
            dict: 包含各类资金数据的字典
        """
        if data_types is None:
            data_types = ["margin", "block_trade", "moneyflow", "north_flow"]

        result = {}

        # 获取融资融券数据 <mcreference link="https://akshare.akfamily.xyz/data/stock/stock.html#id506" index="1">1</mcreference>
        if "margin" in data_types:
            try:
                logger.info("Fetching margin data from Akshare...")
                # 获取上交所融资融券数据
                margin_sse_df = ak.stock_margin_sse(start_date=start_date, end_date=end_date)

                # 获取深交所融资融券数据
                margin_szse_df = ak.stock_margin_szse(start_date=start_date, end_date=end_date)

                # 合并两个交易所的数据
                if not margin_sse_df.empty and not margin_szse_df.empty:
                    margin_df = pd.concat([margin_sse_df, margin_szse_df], ignore_index=True)
                elif not margin_sse_df.empty:
                    margin_df = margin_sse_df
                elif not margin_szse_df.empty:
                    margin_df = margin_szse_df
                else:
                    margin_df = pd.DataFrame()

                if not margin_df.empty:
                    # 标准化列名
                    margin_df = margin_df.rename(
                        columns={
                            "信息发布日期": "date",
                            "标的证券代码": "symbol",
                            "融资余额": "margin_balance",
                            "融券余额": "short_balance",
                            "融资买入额": "margin_buy",
                            "融券卖出量": "short_sell",
                        }
                    )
                    result["margin"] = margin_df
                    logger.info(
                        f"Successfully fetched {len(margin_df)} rows of margin data from Akshare"
                    )
                else:
                    result["margin"] = pd.DataFrame(
                        columns=[
                            "date",
                            "symbol",
                            "margin_balance",
                            "short_balance",
                            "margin_buy",
                            "short_sell",
                        ]
                    )

            except Exception as e:
                logger.error(f"Failed to fetch margin data from Akshare: {e}")
                result["margin"] = pd.DataFrame(
                    columns=[
                        "date",
                        "symbol",
                        "margin_balance",
                        "short_balance",
                        "margin_buy",
                        "short_sell",
                    ]
                )

        # 获取大宗交易数据 <mcreference link="https://blog.csdn.net/weixin_44799217/article/details/131071633" index="2">2</mcreference>
        if "block_trade" in data_types:
            try:
                logger.info("Fetching block trade data from Akshare...")
                # 获取大宗交易统计数据
                block_df = ak.stock_dzjy_sctj(start_date=start_date, end_date=end_date)

                if not block_df.empty:
                    # 标准化列名
                    block_df = block_df.rename(
                        columns={
                            "交易日期": "date",
                            "证券代码": "symbol",
                            "成交价格": "block_price",
                            "成交数量": "block_volume",
                            "成交金额": "block_amount",
                        }
                    )
                    result["block_trade"] = block_df
                    logger.info(
                        f"Successfully fetched {len(block_df)} rows of block trade data from Akshare"
                    )
                else:
                    result["block_trade"] = pd.DataFrame(
                        columns=["date", "symbol", "block_price", "block_volume", "block_amount"]
                    )

            except Exception as e:
                logger.error(f"Failed to fetch block trade data from Akshare: {e}")
                result["block_trade"] = pd.DataFrame(
                    columns=["date", "symbol", "block_price", "block_volume", "block_amount"]
                )

        # 获取资金流向数据
        if "moneyflow" in data_types:
            try:
                logger.info("Fetching money flow data from Akshare...")
                # 获取个股资金流向数据
                flow_df = ak.stock_individual_fund_flow(start_date=start_date, end_date=end_date)

                if not flow_df.empty:
                    # 标准化列名
                    flow_df = flow_df.rename(
                        columns={
                            "日期": "date",
                            "代码": "symbol",
                            "小单净流入": "small_net_inflow",
                            "中单净流入": "medium_net_inflow",
                            "大单净流入": "large_net_inflow",
                            "超大单净流入": "xlarge_net_inflow",
                        }
                    )
                    result["moneyflow"] = flow_df
                    logger.info(
                        f"Successfully fetched {len(flow_df)} rows of money flow data from Akshare"
                    )
                else:
                    result["moneyflow"] = pd.DataFrame(
                        columns=[
                            "date",
                            "symbol",
                            "small_net_inflow",
                            "medium_net_inflow",
                            "large_net_inflow",
                            "xlarge_net_inflow",
                        ]
                    )

            except Exception as e:
                logger.error(f"Failed to fetch money flow data from Akshare: {e}")
                result["moneyflow"] = pd.DataFrame(
                    columns=[
                        "date",
                        "symbol",
                        "small_net_inflow",
                        "medium_net_inflow",
                        "large_net_inflow",
                        "xlarge_net_inflow",
                    ]
                )

        # 获取北向资金流向数据
        if "north_flow" in data_types:
            try:
                logger.info("Fetching north flow data from Akshare...")
                # 获取沪深港通北向资金流向
                north_df = ak.stock_hsgt_fund_flow_summary_em()

                if not north_df.empty:
                    # 标准化列名
                    north_df = north_df.rename(
                        columns={
                            "日期": "date",
                            "沪股通净流入": "sh_net_inflow",
                            "深股通净流入": "sz_net_inflow",
                            "北向资金净流入": "north_net_inflow",
                        }
                    )
                    result["north_flow"] = north_df
                    logger.info(
                        f"Successfully fetched {len(north_df)} rows of north flow data from Akshare"
                    )
                else:
                    result["north_flow"] = pd.DataFrame(
                        columns=["date", "sh_net_inflow", "sz_net_inflow", "north_net_inflow"]
                    )

            except Exception as e:
                logger.error(f"Failed to fetch north flow data from Akshare: {e}")
                result["north_flow"] = pd.DataFrame(
                    columns=["date", "sh_net_inflow", "sz_net_inflow", "north_net_inflow"]
                )

        logger.info(f"Akshare fund data fetch completed. Retrieved {len(result)} data types.")
        return result
