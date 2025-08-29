import logging
import time

import pandas as pd
import tushare as ts

from data.data_interface import StandardDataFormat

from .tushare_config import TushareConfig
from .tushare_mapper import TushareMapper

logger = logging.getLogger(__name__)


class TushareLoader:
    """Tushare 独立数据加载器"""

    def __init__(self, cfg: TushareConfig, data_mapper=None, data_quality=None):
        self.cfg = cfg
        self.pro = None
        self.last_call_ts = 0.0
        self.call_interval = 0.133  # 对齐原全局节流
        self.data_mapper = data_mapper
        self.data_quality = data_quality

    def _ensure_pro_api(self):
        if self.pro is None and self.cfg.token:
            try:
                self.pro = ts.pro_api(token=self.cfg.token)
                # 简单探测
                _ = self.pro.stock_basic(ts_code="000001.SZ", fields="ts_code,symbol,name")
            except Exception:
                self.pro = None

    def _wait_rate_limit(self):
        now = time.time()
        if now - self.last_call_ts < self.call_interval:
            time.sleep(self.call_interval - (now - self.last_call_ts))
        self.last_call_ts = time.time()

    def load_stock_basic(self, **kwargs) -> pd.DataFrame:
        self._ensure_pro_api()
        if not self.pro:
            return pd.DataFrame()
        self._wait_rate_limit()
        df = self.pro.stock_basic(**kwargs)
        return df

    def load_daily(self, symbol: str, start_date: str, end_date: str, adjust: str = "qfq") -> pd.DataFrame:
        self._ensure_pro_api()
        if not self.pro:
            return pd.DataFrame()
        ts_symbol = self._to_ts_symbol(symbol)
        self._wait_rate_limit()
        # Tushare pro.daily的adj参数映射：'qfq' -> 'qfq', 'hfq' -> 'hfq', None -> None
        df = self.pro.daily(
            ts_code=ts_symbol, start_date=start_date.replace("-", ""), end_date=end_date.replace("-", ""), adj=adjust
        )
        df = TushareMapper.map_price(df)
        return StandardDataFormat.standardize_data(df, StandardDataFormat.get_stock_fields_mapping())

    def load_index_daily(self, index_code: str, start_date: str, end_date: str) -> pd.DataFrame:
        self._ensure_pro_api()
        if not self.pro:
            return pd.DataFrame()
        ts_symbol = self._to_ts_symbol(index_code)
        self._wait_rate_limit()
        df = self.pro.index_daily(
            ts_code=ts_symbol, start_date=start_date.replace("-", ""), end_date=end_date.replace("-", "")
        )
        df = TushareMapper.map_index(df)
        return StandardDataFormat.standardize_data(df, StandardDataFormat.get_index_fields_mapping())

    def load_minute(self, symbol: str, start_date: str, end_date: str, frequency: str) -> pd.DataFrame:
        self._ensure_pro_api()
        if not self.pro or not self.cfg.minute_enabled:
            return pd.DataFrame()
        if frequency not in self.cfg.supported_frequencies:
            return pd.DataFrame()
        ts_symbol = self._to_ts_symbol(symbol)
        self._wait_rate_limit()
        df = self.pro.minute_bar(
            ts_code=ts_symbol,
            freq=frequency,
            start_date=start_date.replace("-", ""),
            end_date=end_date.replace("-", ""),
        )
        if df is None or df.empty:
            return pd.DataFrame()
        # 过滤交易时段
        if "trade_time" in df.columns:
            dt = pd.to_datetime(df["trade_time"])  # 原字段名
        elif "trade_date" in df.columns:
            dt = pd.to_datetime(df["trade_date"])  # 兜底
        else:
            return pd.DataFrame()
        df = df.assign(_dt=dt)
        df = df[
            (
                ((df._dt.dt.hour == 9) & (df._dt.dt.minute >= 30))
                | (df._dt.dt.hour == 10)
                | ((df._dt.dt.hour == 11) & (df._dt.dt.minute <= 30))
                | (df._dt.dt.hour >= 13) & (df._dt.dt.hour < 15)
                | ((df._dt.dt.hour == 15) & (df._dt.dt.minute == 0))
            )
        ]
        df = df.drop(columns=["_dt"])
        df = TushareMapper.map_minute(df)
        # 使用与日线一致的标准化（minute与stock字段一致）
        return StandardDataFormat.standardize_data(df, StandardDataFormat.get_stock_fields_mapping())

    def load_index_minute(self, index_code: str, start_date: str, end_date: str, frequency: str) -> pd.DataFrame:
        """
        加载指数分钟级数据，复用 load_minute 实现，确保与股票一致的字段格式
        """
        # 直接复用 load_minute 方法，Tushare 对股票和指数的分钟级接口基本一致
        return self.load_minute(index_code, start_date, end_date, frequency)

    def load_data_by_trade_date(self, start_date: str, end_date: str) -> pd.DataFrame:
        """
        按照交易日获取所有股票数据，效率更高
        :param start_date: 开始日期
        :param end_date: 结束日期
        :return: 包含所有股票数据的DataFrame
        """
        self._ensure_pro_api()
        if not self.pro:
            return pd.DataFrame()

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
                self._wait_rate_limit()

                max_retries = 3
                retry_count = 0
                success = False

                while retry_count < max_retries and not success:
                    try:
                        # 调用Tushare API，按日期获取所有股票数据
                        df = self.pro.daily(trade_date=date_str)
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
                        else:
                            retry_count += 1
                            if retry_count < max_retries:
                                wait_time = min(2**retry_count, 120)
                                logger.info(f"Retrying in {wait_time} seconds (attempt {retry_count}/{max_retries})")
                                time.sleep(wait_time)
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

    def load_moneyflow_data(self, symbol: str, start_date: str, end_date: str) -> pd.DataFrame:
        """
        获取A股的资金流向数据
        :param symbol: 股票代码
        :param start_date: 开始日期
        :param end_date: 结束日期
        :return: 包含资金流向数据的DataFrame
        """
        self._ensure_pro_api()
        if not self.pro:
            return pd.DataFrame()

        logger.info(f"Loading moneyflow data for {symbol} from {start_date} to {end_date}")
        try:
            # 标准化股票代码为Tushare格式
            ts_code = self._to_ts_symbol(symbol)
            # 调用Tushare API
            self._wait_rate_limit()
            df = self.pro.moneyflow(ts_code=ts_code, start_date=start_date, end_date=end_date)

            if df.empty:
                logger.warning(f"No moneyflow data returned for {symbol}")
                return pd.DataFrame()

            # 标准化数据格式
            df = self.data_mapper.map_moneyflow(df)
            # 验证数据质量
            if self.data_quality:
                df, _ = self.data_quality.validate(df, "moneyflow")
            return df
        except Exception as e:
            logger.error(f"Failed to load moneyflow data for {symbol}: {e}")
            return pd.DataFrame()

    def load_top10_holders(self, symbol: str, period: str | None = None) -> pd.DataFrame:
        """
        加载十大股东信息
        :param symbol: 股票代码
        :param period: 报告期，格式YYYYMMDD，e.g. 20231231
        :return: 十大股东数据DataFrame
        """
        self._ensure_pro_api()
        if not self.pro:
            return pd.DataFrame()

        logger.info(f"Loading top 10 holders for {symbol} with period {period}")
        try:
            self._wait_rate_limit()
            ts_code = self._to_ts_symbol(symbol)
            params = {"ts_code": ts_code}
            if period:
                params["period"] = period

            df = self.pro.top10_holders(**params)

            if df is None or df.empty:
                logger.warning(f"No top 10 holders data returned for {symbol} with period {period}")
                return pd.DataFrame()

            # 字段映射与标准化
            df = self.data_mapper.map_tushare_top10_holders_fields(df)
            holders_fields = StandardDataFormat.get_top10_holders_fields_mapping()
            df = StandardDataFormat.standardize_data(df, holders_fields)

            # 数据质量校验
            if self.data_quality and not StandardDataFormat.validate_standard_schema(df, kind="top10_holders"):
                logger.warning(f"Top 10 holders data schema validation failed for {symbol}")
                df, _ = self.data_quality.validate(df, "top10_holders")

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
        self._ensure_pro_api()
        if not self.pro:
            return pd.DataFrame()

        logger.info(f"Loading stock company info for {symbol}")
        try:
            self._wait_rate_limit()
            ts_code = self._to_ts_symbol(symbol)
            df = self.pro.stock_company(ts_code=ts_code)

            if df is None or df.empty:
                logger.warning(f"No stock company data returned for {symbol}")
                return pd.DataFrame()

            # 字段映射与标准化
            df = self.data_mapper.map_tushare_stock_company_fields(df)
            company_fields = StandardDataFormat.get_stock_company_fields_mapping()
            df = StandardDataFormat.standardize_data(df, company_fields)

            # 数据质量校验
            if self.data_quality and not StandardDataFormat.validate_standard_schema(df, kind="stock_company"):
                logger.warning(f"Stock company data schema validation failed for {symbol}")
                df, _ = self.data_quality.validate(df, "stock_company")

            return df
        except Exception as e:
            logger.error(f"Failed to load stock company info for {symbol}: {e}")
            return pd.DataFrame()

    def get_financial_data(self, symbol: str, report_type: str = "annual") -> pd.DataFrame:
        """获取财务数据

        Args:
            symbol: 股票代码
            report_type: 报告类型, 'annual'或'quarterly'

        Returns:
            财务数据DataFrame
        """
        self._ensure_pro_api()
        if not self.pro:
            return pd.DataFrame()

        try:
            ts_code = self._to_ts_symbol(symbol)
            # 调用Tushare API获取财务数据
            if report_type == "annual":
                df = self.pro.fina_indicator(ts_code=ts_code, type="ANN")
            else:
                df = self.pro.fina_indicator(ts_code=ts_code, type="Q")

            if df.empty:
                logger.warning(f"No financial data returned for {symbol}")
                return pd.DataFrame()

            # 使用数据源映射进行字段转换
            df = self.data_mapper.map_tushare_financial_fields(df)

            # 使用标准字段列表裁剪/排序，不设置索引
            financial_fields = StandardDataFormat.get_financial_fields_mapping()
            df = StandardDataFormat.standardize_data(df, financial_fields)

            # 轻量 schema 校验与清洗
            if self.data_quality and not StandardDataFormat.validate_standard_schema(df, kind="financial"):
                logger.warning(f"Financial data schema validation failed for {symbol}, attempting clean")
                df, _ = self.data_quality.validate(df, "financial")

            return df
        except Exception as e:
            logger.error(f"Failed to load financial report for {symbol}: {e}")
            return pd.DataFrame()

    def _load_minute_data(self, symbol, start_date, end_date, frequency):
        """
        从Tushare加载分钟级数据（核心实现）。
        """
        ts_code = self.data_mapper.symbol_to_ts_code(symbol)

        df = self.pro.query("stk_mins", ts_code=ts_code, start_date=start_date, end_date=end_date, freq=frequency)

        if df is None or df.empty:
            return pd.DataFrame()

        # 字段映射与标准化
        df = self.data_mapper.map_dataframe(df, "tushare.stk_mins")

        # 数据质量校验
        if self.data_quality:
            df = self.data_quality.validate(df, "tushare.stk_mins")

        return df

    def _load_index_minute_data(self, symbol, start_date, end_date, frequency):
        """
        从Tushare加载指数分钟级数据（核心实现）。
        """
        ts_code = self.data_mapper.symbol_to_ts_code(symbol, is_index=True)

        df = self.pro.query("index_mins", ts_code=ts_code, start_date=start_date, end_date=end_date, freq=frequency)

        if df is None or df.empty:
            return pd.DataFrame()

        # 字段映射与标准化
        df = self.data_mapper.map_dataframe(df, "tushare.index_mins")

        # 数据质量校验
        if self.data_quality:
            df = self.data_quality.validate(df, "tushare.index_mins")

        return df

    def load_daily_data(self, symbol, start_date, end_date, adj="qfq"):
        """
        从Tushare加载日线数据。
        """
        ts_code = self.data_mapper.symbol_to_ts_code(symbol)

        df = self.pro.daily(ts_code=ts_code, start_date=start_date, end_date=end_date, adj=adj)

        if df is None or df.empty:
            return pd.DataFrame()

        # 字段映射与标准化
        df = self.data_mapper.map_dataframe(df, "tushare.daily")

        # 数据质量校验
        if self.data_quality:
            df = self.data_quality.validate(df, "tushare.daily")

        return df

    def load_index_daily(self, symbol: str, start_date: str, end_date: str) -> pd.DataFrame:
        """
        从Tushare加载指数日线数据。
        """
        ts_code = self._to_ts_symbol(symbol)

        df = self.pro.index_daily(
            ts_code=ts_code, start_date=start_date.replace("-", ""), end_date=end_date.replace("-", "")
        )

        if df is None or df.empty:
            return pd.DataFrame()

        # 字段映射与标准化
        df = self.data_mapper.map_dataframe(df, "tushare_index_daily")

        # 数据质量校验
        if self.data_quality:
            df = self.data_quality.validate(df, "index_daily")

        return df

    @staticmethod
    def _to_ts_symbol(symbol: str) -> str:
        if "." in symbol:
            return symbol
        if symbol.startswith(("000", "001", "002", "003", "300")):
            return f"{symbol}.SZ"
        if symbol.startswith("6"):
            return f"{symbol}.SH"
        return symbol
