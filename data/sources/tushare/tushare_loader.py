import time

import pandas as pd
import tushare as ts

from data.data_interface import StandardDataFormat

from .tushare_config import TushareConfig
from .tushare_mapper import TushareMapper


class TushareLoader:
    """Tushare 独立数据加载器"""

    def __init__(self, cfg: TushareConfig):
        self.cfg = cfg
        self.pro = None
        self.last_call_ts = 0.0
        self.call_interval = 0.133  # 对齐原全局节流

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

    @staticmethod
    def _to_ts_symbol(symbol: str) -> str:
        if "." in symbol:
            return symbol
        if symbol.startswith(("000", "001", "002", "003", "300")):
            return f"{symbol}.SZ"
        if symbol.startswith("6"):
            return f"{symbol}.SH"
        return symbol
