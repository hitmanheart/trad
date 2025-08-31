from typing import ClassVar, Dict

import pandas as pd


class TushareMapper:
    """Tushare 字段到标准字段的映射器"""

    # 行情/指数核心字段
    price_mapping: ClassVar[Dict[str, str]] = {
        "trade_date": "date",
        "ts_code": "symbol",
        "open": "open",
        "high": "high",
        "low": "low",
        "close": "close",
        "vol": "volume",
        "amount": "amount",
    }

    # 分钟k线特有字段
    minute_extra_mapping: ClassVar[Dict[str, str]] = {
        "trade_time": "date",
        "volume": "volume",
    }

    # 财务指标映射（示例，后续补齐）
    financial_mapping: ClassVar[Dict[str, str]] = {
        "end_date": "report_date",
        "eps": "eps",
        "roe": "roe",
        "n_income_attr_p": "net_profit",
        "total_assets": "total_assets",
        "total_liab": "total_liabilities",
        "revenue": "revenue",
        # "growth_rate": 需计算或另源
    }

    @staticmethod
    def map_price(df: pd.DataFrame) -> pd.DataFrame:
        return df.rename(columns=TushareMapper.price_mapping)

    @staticmethod
    def map_index(df: pd.DataFrame) -> pd.DataFrame:
        return df.rename(columns=TushareMapper.price_mapping)

    @staticmethod
    def map_minute(df: pd.DataFrame) -> pd.DataFrame:
        mapping = {**TushareMapper.price_mapping, **TushareMapper.minute_extra_mapping}
        return df.rename(columns=mapping)

    @staticmethod
    def map_financial(df: pd.DataFrame) -> pd.DataFrame:
        return df.rename(columns=TushareMapper.financial_mapping)
