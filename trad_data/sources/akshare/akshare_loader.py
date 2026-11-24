"""Akshare Data Loader"""

import akshare as ak
import pandas as pd

from zinfra.base import BaseDataLoader
from zinfra.logging.log_config import get_logger

logger = get_logger(__name__)

# AkShare renamed the same Eastmoney history endpoint in newer releases.
_stock_history = getattr(ak, "stock_zh_a_hist_em", None) or getattr(ak, "stock_zh_a_hist", None)


class AkshareLoader(BaseDataLoader):
    """Data loader using Akshare library."""

    def __init__(self) -> None:
        super().__init__(name=self.__class__.__name__)
        self.is_initialized = False

    def _load_from_source(
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
        **kwargs: object,
    ) -> pd.DataFrame:
        _ = start_date, end_date
        period = kwargs.get("period")
        return self.fetch_stock_data(symbol, period=str(period or "daily"))

    def initialize(self, **_kwargs: object) -> bool:
        """Initialize the Akshare loader.

        Returns:
            True if initialization was successful

        """
        try:
            # Test connection
            ak.stock_zh_a_spot_em()
            logger.info("Akshare loader initialized successfully")
            self.is_initialized = True
            return True
        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("Failed to initialize Akshare loader: %s", e)
            return False

    def fetch_stock_list(self) -> pd.DataFrame:
        """Fetch the list of all stocks.

        Returns:
            DataFrame with stock information

        """
        try:
            # Get stock list
            stock_list = ak.stock_zh_a_spot_em()

            # Select relevant columns and rename for consistency
            columns_needed = ["代码", "名称", "最新价", "涨跌幅", "成交量", "成交额"]
            if all(col in stock_list.columns for col in columns_needed):
                stock_list = stock_list[columns_needed]

                # 标准化列名并转换symbol格式
                stock_list = stock_list.rename(columns={"代码": "symbol", "名称": "name"})

                # 转换symbol为完整格式（包含交易所后缀）
                def convert_to_full_symbol(symbol_code: str) -> str:
                    """将6位数字代码转换为完整symbol格式"""
                    if "." in symbol_code:
                        # 如果已经包含交易所后缀，直接返回
                        return symbol_code
                    # 6位数字格式，根据代码判断交易所
                    if symbol_code.startswith("6"):
                        return symbol_code + ".SH"
                    return symbol_code + ".SZ"

                stock_list["symbol"] = stock_list["symbol"].apply(convert_to_full_symbol)

            logger.info("Fetched %s stocks from Akshare", len(stock_list))
            return stock_list
        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("Failed to fetch stock list: %s", e)
            return pd.DataFrame()

    def fetch_stock_data(self, symbol: str, period: str = "daily") -> pd.DataFrame:
        """Fetch historical stock data.

        Args:
            symbol: Stock symbol (complete format like '000001.SZ')
            period: Data period (daily, weekly, monthly)

        Returns:
            DataFrame with historical stock data

        """
        try:
            # 转换symbol为akshare所需的6位数字格式
            akshare_symbol = symbol.split(".")[0] if "." in symbol else symbol

            if not callable(_stock_history):
                raise AttributeError("AkShare Eastmoney stock history endpoint is unavailable")
            data = _stock_history(symbol=akshare_symbol, period=period)

            # 添加完整格式的symbol字段到返回数据中
            if not data.empty:
                data["symbol"] = symbol

            logger.info("Fetched %s records for stock %s", len(data), symbol)
            return data
        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("Failed to fetch stock data for %s: %s", symbol, e)
            return pd.DataFrame()

    def fetch_north_flow_data(self) -> pd.DataFrame:
        """Fetch north flow data (foreign investment).

        Returns:
            DataFrame with north flow data

        """
        try:
            # Fetch north flow data
            north_flow = ak.stock_hk_ggt_components_em()

            # Process the data into the expected format
            result = pd.DataFrame(
                {
                    "date": (north_flow["日期"] if "日期" in north_flow.columns else pd.Series()),
                    "sh_net_inflow": (
                        north_flow["沪股通-净流入"]
                        if "沪股通-净流入" in north_flow.columns
                        else pd.Series()
                    ),
                    "sz_net_inflow": (
                        north_flow["深股通-净流入"]
                        if "深股通-净流入" in north_flow.columns
                        else pd.Series()
                    ),
                    "north_net_inflow": (
                        north_flow["北向-净流入"]
                        if "北向-净流入" in north_flow.columns
                        else pd.Series()
                    ),
                },
            )

            logger.info(
                "Akshare north flow data fetch completed. Retrieved %s records",
                len(result),
            )
            return result
        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("Failed to fetch north flow data: %s", e)
            return pd.DataFrame()

    def fetch_fund_data(self) -> dict[str, pd.DataFrame]:
        """Fetch fund related data.

        Returns:
            Dictionary with fund data

        """
        try:
            result = {}

            # Fetch fund list
            fund_list = ak.fund_em_etf_fund_daily()
            result["fund_list"] = fund_list

            # Fetch fund portfolio
            fund_portfolio = ak.fund_em_portfolio_hold()
            result["fund_portfolio"] = fund_portfolio

            logger.info(
                "Akshare fund data fetch completed. Retrieved data for %s funds",
                len(fund_list),
            )
            return result
        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("Failed to fetch fund data: %s", e)
            return {}

    def fetch_economic_data(self) -> dict[str, pd.DataFrame]:
        """Fetch economic indicator data.

        Returns:
            Dictionary with economic data

        """
        try:
            result = {}

            # Fetch CPI data
            cpi_data = ak.macro_china_cpi()
            result["cpi"] = cpi_data

            # Fetch PMI data
            pmi_data = ak.macro_china_pmi()
            result["pmi"] = pmi_data

            logger.info("Akshare economic data fetch completed")
            return result
        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("Failed to fetch economic data: %s", e)
            return {}


# Example usage
if __name__ == "__main__":
    loader = AkshareLoader()
    if loader.initialize():
        # Test fetching stock list
        stocks = loader.fetch_stock_list()
        logger.info("Retrieved %s stocks", len(stocks))

        # Test fetching north flow data
        north_flow = loader.fetch_north_flow_data()
        logger.info("Retrieved %s north flow records", len(north_flow))
