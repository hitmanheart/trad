"""
Akshare Data Loader
"""

import akshare as ak
import pandas as pd

from utils.logger import get_logger

logger = get_logger(__name__)


class AkshareLoader:
    """Data loader using Akshare library."""

    def __init__(self):
        self.is_initialized = False

    def initialize(self) -> bool:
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
        except Exception as e:
            logger.error(f"Failed to initialize Akshare loader: {e}")
            return False

    def fetch_stock_list(self) -> pd.DataFrame:
        """Fetch the list of all stocks.

        Returns:
            DataFrame with stock information
        """
        try:
            # Get stock list
            stock_list = ak.stock_zh_a_spot_em()

            # Select relevant columns
            columns_needed = ["代码", "名称", "最新价", "涨跌幅", "成交量", "成交额"]
            if all(col in stock_list.columns for col in columns_needed):
                stock_list = stock_list[columns_needed]

            logger.info(f"Fetched {len(stock_list)} stocks from Akshare")
            return stock_list
        except Exception as e:
            logger.error(f"Failed to fetch stock list: {e}")
            return pd.DataFrame()

    def fetch_stock_data(self, symbol: str, period: str = "daily") -> pd.DataFrame:
        """Fetch historical stock data.

        Args:
            symbol: Stock symbol
            period: Data period (daily, weekly, monthly)

        Returns:
            DataFrame with historical stock data
        """
        try:
            # Fetch historical data
            if period == "daily":
                data = ak.stock_zh_a_hist(symbol=symbol, period="daily")
            else:
                data = ak.stock_zh_a_hist(symbol=symbol, period=period)

            logger.info(f"Fetched {len(data)} records for stock {symbol}")
            return data
        except Exception as e:
            logger.error(f"Failed to fetch stock data for {symbol}: {e}")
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
                }
            )

            logger.info(
                f"Akshare north flow data fetch completed. " f"Retrieved {len(result)} records"
            )
            return result
        except Exception as e:
            logger.error(f"Failed to fetch north flow data: {e}")
            return pd.DataFrame()

    def fetch_fund_data(self) -> Dict[str, pd.DataFrame]:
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
                f"Akshare fund data fetch completed. " f"Retrieved data for {len(fund_list)} funds"
            )
            return result
        except Exception as e:
            logger.error(f"Failed to fetch fund data: {e}")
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
        except Exception as e:
            logger.error(f"Failed to fetch economic data: {e}")
            return {}


# Example usage
if __name__ == "__main__":
    loader = AkshareLoader()
    if loader.initialize():
        # Test fetching stock list
        stocks = loader.fetch_stock_list()
        print(f"Retrieved {len(stocks)} stocks")

        # Test fetching north flow data
        north_flow = loader.fetch_north_flow_data()
        print(f"Retrieved {len(north_flow)} north flow records")
