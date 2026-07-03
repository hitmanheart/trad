"""资金数据处理器模块
将复杂的get_fund_data函数拆分为独立的处理器类，降低复杂度
"""

import time
from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

import pandas as pd

from zinfra.logging.log_config import get_logger

logger = get_logger(__name__)


class WaitCapable(Protocol):
    """支持 wait() 调用的频率限制器协议。"""

    def wait(self) -> object: ...


@dataclass
class DataFetchConfig:
    """数据获取配置"""

    data_type: str
    api_method: str
    column_mapping: dict[str, str]
    required_columns: list[str]
    default_columns: list[str]


class BaseFundDataProcessor(ABC):
    """资金数据处理器基类"""

    def __init__(self, pro_api: object, rate_limiter: WaitCapable, max_attempts: int = 3):
        self.pro_api = pro_api
        self.rate_limiter = rate_limiter
        self.max_attempts = max_attempts
        self.logger = logger

    @abstractmethod
    def get_config(self) -> DataFetchConfig:
        """获取数据获取配置"""

    def process(self, start_date: str, end_date: str, **kwargs) -> pd.DataFrame:
        """处理数据获取"""
        config = self.get_config()

        for attempt in range(self.max_attempts):
            try:
                self.logger.info(
                    "获取%s数据... (尝试 %s/%s)",
                    config.data_type,
                    attempt + 1,
                    self.max_attempts,
                )

                # 频率限制等待
                self.rate_limiter.wait()

                # 调用API
                df = self._call_api(config, start_date, end_date, **kwargs)

                if df.empty:
                    # 返回空DataFrame但包含必要列结构
                    return pd.DataFrame(columns=config.default_columns)

                # 标准化列名
                df = self._standardize_columns(df, config)

                self.logger.info("成功获取%s行%s数据", len(df), config.data_type)
                return df

            except Exception as e:
                if not self._handle_error(attempt, e):
                    break

        # 失败时返回空DataFrame
        return pd.DataFrame(columns=self.get_config().default_columns)

    def _call_api(
        self,
        config: DataFetchConfig,
        start_date: str,
        end_date: str,
        **kwargs,
    ) -> pd.DataFrame:
        """调用API获取数据"""
        api_method = getattr(self.pro_api, config.api_method)
        return api_method(start_date=start_date, end_date=end_date, **kwargs)

    def _standardize_columns(self, df: pd.DataFrame, config: DataFetchConfig) -> pd.DataFrame:
        """标准化列名"""
        return df.rename(columns=config.column_mapping)

    def _handle_error(self, attempt: int, error: Exception) -> bool:
        """处理错误，返回是否继续重试"""
        if attempt < self.max_attempts - 1:
            if "频率" in str(error) or "rate" in str(error).lower():
                self.logger.warning("频率限制错误，等待重试: %s", error)
                return True

        self.logger.error("获取%s数据失败: %s", self.get_config().data_type, error)
        return False


class MarginDataProcessor(BaseFundDataProcessor):
    """融资融券数据处理器"""

    def get_config(self) -> DataFetchConfig:
        return DataFetchConfig(
            data_type="融资融券",
            api_method="margin",
            column_mapping={
                "trade_date": "date",
                "ts_code": "symbol",
                "rzye": "margin_balance",  # 融资余额
                "rqye": "short_balance",  # 融券余额
                "rzmre": "margin_buy",  # 融资买入
                "rqmcl": "short_sell",  # 融券卖出
            },
            required_columns=["date", "symbol"],
            default_columns=[
                "date",
                "symbol",
                "margin_balance",
                "short_balance",
                "margin_buy",
                "short_sell",
            ],
        )


class BlockTradeDataProcessor(BaseFundDataProcessor):
    """大宗交易数据处理器"""

    def get_config(self) -> DataFetchConfig:
        return DataFetchConfig(
            data_type="大宗交易",
            api_method="block_trade",
            column_mapping={
                "trade_date": "date",
                "ts_code": "symbol",
                "price": "block_price",
                "vol": "block_volume",
                "amount": "block_amount",
            },
            required_columns=["date", "symbol"],
            default_columns=["date", "symbol", "block_price", "block_volume", "block_amount"],
        )


class MoneyFlowDataProcessor(BaseFundDataProcessor):
    """资金流向数据处理器"""

    def get_config(self) -> DataFetchConfig:
        return DataFetchConfig(
            data_type="资金流向",
            api_method="moneyflow",
            column_mapping={
                "trade_date": "date",
                "ts_code": "symbol",
                "buy_sm_amount": "small_buy",  # 小单买入金额
                "sell_sm_amount": "small_sell",  # 小单卖出金额
                "buy_md_amount": "medium_buy",  # 中单买入金额
                "sell_md_amount": "medium_sell",  # 中单卖出金额
                "buy_lg_amount": "large_buy",  # 大单买入金额
                "sell_lg_amount": "large_sell",  # 大单卖出金额
                "buy_elg_amount": "xlarge_buy",  # 超大单买入金额
                "sell_elg_amount": "xlarge_sell",  # 超大单卖出金额
            },
            required_columns=["date", "symbol"],
            default_columns=[
                "date",
                "symbol",
                "small_buy",
                "small_sell",
                "medium_buy",
                "medium_sell",
                "large_buy",
                "large_sell",
                "xlarge_buy",
                "xlarge_sell",
            ],
        )


class DragonTigerListProcessor(BaseFundDataProcessor):
    """龙虎榜数据处理器"""

    def get_config(self) -> DataFetchConfig:
        return DataFetchConfig(
            data_type="龙虎榜",
            api_method="top_list",
            column_mapping={
                "trade_date": "date",
                "ts_code": "symbol",
                "name": "stock_name",
                "close": "close_price",
                "pct_chg": "pct_change",
                "turnover_rate": "turnover_rate",
                "amount": "total_amount",
                "l_sell": "dragon_sell",
                "l_buy": "dragon_buy",
                "l_amount": "dragon_amount",
                "net_amount": "net_amount",
                "net_rate": "net_rate",
                "amount_rate": "amount_rate",
                "float_values": "float_market_value",
                "reason": "list_reason",
            },
            required_columns=["date", "symbol"],
            default_columns=[
                "date",
                "symbol",
                "stock_name",
                "close_price",
                "pct_change",
                "turnover_rate",
                "total_amount",
                "dragon_sell",
                "dragon_buy",
                "dragon_amount",
                "net_amount",
                "net_rate",
                "amount_rate",
                "float_market_value",
                "list_reason",
            ],
        )

    def process(self, start_date: str, end_date: str, **kwargs) -> pd.DataFrame:
        """处理龙虎榜数据获取

        Args:
            start_date: 开始日期 (YYYYMMDD)
            end_date: 结束日期 (YYYYMMDD)
            **kwargs: 其他参数

        Returns:
            pd.DataFrame: 处理后的龙虎榜数据

        """
        config = self.get_config()
        all_data = []

        # 龙虎榜数据需要按日期逐日获取
        current_date = pd.to_datetime(start_date, format="%Y%m%d")
        end_date_dt = pd.to_datetime(end_date, format="%Y%m%d")

        while current_date <= end_date_dt:
            trade_date_str = current_date.strftime("%Y%m%d")

            for attempt in range(self.max_attempts):
                try:
                    self.rate_limiter.wait()

                    # 调用API获取数据
                    api_method = getattr(self.pro_api, config.api_method)
                    df = api_method(trade_date=trade_date_str)

                    if df is not None and not df.empty:
                        # 应用列映射
                        df = df.rename(columns=config.column_mapping)

                        # 确保必需列存在
                        for col in config.required_columns:
                            if col not in df.columns:
                                df[col] = None

                        # 选择默认列
                        available_columns = [
                            col for col in config.default_columns if col in df.columns
                        ]
                        df = df[available_columns]

                        all_data.append(df)
                        self.logger.info(
                            "成功获取%s数据: %s, 共%s条记录",
                            config.data_type,
                            trade_date_str,
                            len(df),
                        )
                    else:
                        self.logger.debug("%s数据为空: %s", config.data_type, trade_date_str)

                    break  # 成功获取数据，跳出重试循环

                except Exception as e:
                    if attempt < self.max_attempts - 1:
                        self.logger.warning(
                            "获取%s数据失败 (尝试 %s/%s): %s",
                            config.data_type,
                            attempt + 1,
                            self.max_attempts,
                            e,
                        )
                        time.sleep(2**attempt)  # 指数退避
                    else:
                        self.logger.error(
                            "获取%s数据最终失败: %s, %s",
                            config.data_type,
                            trade_date_str,
                            e,
                        )

            # 移动到下一个交易日
            current_date += pd.Timedelta(days=1)

        # 合并所有数据
        if all_data:
            result = pd.concat(all_data, ignore_index=True)
            self.logger.info("%s数据获取完成，总计%s条记录", config.data_type, len(result))
            return result
        self.logger.warning("未获取到任何%s数据", config.data_type)
        return pd.DataFrame()


class EnhancedMoneyFlowProcessor(BaseFundDataProcessor):
    """增强资金流数据处理器"""

    def get_config(self) -> DataFetchConfig:
        return DataFetchConfig(
            data_type="增强资金流",
            api_method="moneyflow",
            column_mapping={
                "trade_date": "date",
                "ts_code": "symbol",
                "buy_sm_amount": "small_buy_amount",
                "sell_sm_amount": "small_sell_amount",
                "buy_md_amount": "medium_buy_amount",
                "sell_md_amount": "medium_sell_amount",
                "buy_lg_amount": "large_buy_amount",
                "sell_lg_amount": "large_sell_amount",
                "buy_elg_amount": "xlarge_buy_amount",
                "sell_elg_amount": "xlarge_sell_amount",
                "net_mf_amount": "net_money_flow",
                "net_mf_rate": "net_money_flow_rate",
            },
            required_columns=["date", "symbol"],
            default_columns=[
                "date",
                "symbol",
                "small_buy_amount",
                "small_sell_amount",
                "medium_buy_amount",
                "medium_sell_amount",
                "large_buy_amount",
                "large_sell_amount",
                "xlarge_buy_amount",
                "xlarge_sell_amount",
                "net_money_flow",
                "net_money_flow_rate",
            ],
        )

    def process(self, start_date: str, end_date: str, **kwargs) -> pd.DataFrame:
        """处理增强资金流数据获取

        Args:
            start_date: 开始日期 (YYYYMMDD)
            end_date: 结束日期 (YYYYMMDD)
            **kwargs: 其他参数，包括symbols列表

        Returns:
            pd.DataFrame: 处理后的增强资金流数据

        """
        config = self.get_config()
        symbols = kwargs.get("symbols", [])

        if not symbols:
            self.logger.warning("未提供股票代码列表，无法获取增强资金流数据")
            return pd.DataFrame()

        all_data = []

        for symbol in symbols:
            for attempt in range(self.max_attempts):
                try:
                    self.rate_limiter.wait()

                    # 调用API获取数据
                    api_method = getattr(self.pro_api, config.api_method)
                    df = api_method(ts_code=symbol, start_date=start_date, end_date=end_date)

                    if df is not None and not df.empty:
                        # 应用列映射
                        df = df.rename(columns=config.column_mapping)

                        # 确保必需列存在
                        for col in config.required_columns:
                            if col not in df.columns:
                                df[col] = None

                        # 选择默认列
                        available_columns = [
                            col for col in config.default_columns if col in df.columns
                        ]
                        df = df[available_columns]

                        all_data.append(df)
                        self.logger.info(
                            "成功获取%s数据: %s (%s-%s), 共%s条记录",
                            config.data_type,
                            symbol,
                            start_date,
                            end_date,
                            len(df),
                        )
                    else:
                        self.logger.debug(
                            "%s数据为空: %s (%s-%s)",
                            config.data_type,
                            symbol,
                            start_date,
                            end_date,
                        )

                    break  # 成功获取数据，跳出重试循环

                except Exception as e:
                    if attempt < self.max_attempts - 1:
                        self.logger.warning(
                            "获取%s数据失败 (尝试 %s/%s): %s, %s",
                            config.data_type,
                            attempt + 1,
                            self.max_attempts,
                            symbol,
                            e,
                        )
                        time.sleep(2**attempt)  # 指数退避
                    else:
                        self.logger.error(
                            "获取%s数据最终失败: %s, %s",
                            config.data_type,
                            symbol,
                            e,
                        )

        # 合并所有数据
        if all_data:
            result = pd.concat(all_data, ignore_index=True)
            self.logger.info("%s数据获取完成，总计%s条记录", config.data_type, len(result))
            return result
        self.logger.warning("未获取到任何%s数据", config.data_type)
        return pd.DataFrame()


class FundDataProcessorFactory:
    """资金数据处理器工厂"""

    _processors: dict[str, type[BaseFundDataProcessor]] = {
        "margin": MarginDataProcessor,
        "block_trade": BlockTradeDataProcessor,
        "moneyflow": MoneyFlowDataProcessor,
        "dragon_tiger_list": DragonTigerListProcessor,
        "enhanced_money_flow": EnhancedMoneyFlowProcessor,
        "institutional_flow": EnhancedMoneyFlowProcessor,  # 机构资金流使用增强资金流处理器
    }

    @classmethod
    def create_processor(
        cls,
        data_type: str,
        pro_api: object,
        rate_limiter: WaitCapable,
        max_attempts: int = 3,
    ) -> BaseFundDataProcessor:
        """创建数据处理器"""
        if data_type not in cls._processors:
            raise ValueError(f"Unsupported data type: {data_type}")

        processor_class = cls._processors[data_type]
        return processor_class(pro_api, rate_limiter, max_attempts)

    @classmethod
    def get_supported_types(cls) -> list[str]:
        """获取支持的数据类型"""
        return list(cls._processors.keys())


class RateLimiter:
    """频率限制器"""

    def __init__(self, wait_method: Callable[[], object]):
        self.wait_method = wait_method

    def wait(self) -> object:
        """等待频率限制"""
        return self.wait_method()
