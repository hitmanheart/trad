from datetime import datetime
from typing import Any, Dict, Optional, TypeVar

import pandas as pd

# ConfigManager 导入
from config.config_manager import ConfigManager
from core.logging.log_config import get_logger
from indicators.manager import IndicatorManager

# 其他组件导入
from trad_data.alerting_manager import AlertingManager
from trad_data.data_cache import DataCache
from trad_data.data_cleaner import DataCleaner
from trad_data.data_validator_module import DataValidator
from trad_data.feature_calculator import FeatureCalculator
from trad_data.missing_value_handler import MissingValueHandler
from trad_data.outlier_detector import OutlierDetector
from trad_data.quality_report import DataQualityReport

# 预定义类型变量以提高类型提示的可读性
df_type = TypeVar("df_type", bound=pd.DataFrame)

logger = get_logger(__name__)


class DataProcessor:
    # 类变量
    _instance: Optional["DataProcessor"] = None
    _lock: bool = False

    def __new__(cls, *args, **kwargs) -> "DataProcessor":
        logger.info(f"DP.__new__: Called. Instance is {'None' if cls._instance is None else id(cls._instance)}")
        if cls._instance is None:
            logger.info("DP.__new__: No instance found, creating new one.")
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(
        self,
        data_cache: Optional[DataCache] = None,
        config_manager: Optional[ConfigManager] = None,
        indicator_config: Optional[Dict[str, Any]] = None,
    ) -> None:
        logger.info(
            f"DP.__init__: Called for instance {id(self)}. Has _initialized: {getattr(self, '_initialized', False)}"
        )
        if getattr(self, "_initialized", False):
            logger.info(f"DP.__init__: Instance {id(self)} already initialized. Skipping.")
            return

        logger.info(f"DP.__init__: Performing full initialization for instance {id(self)}.")

        # --- 初始化核心组件的实例变量，并添加类型注解 ---
        self.cm: ConfigManager | None = None
        self.config: dict[str, Any] = {}
        self.cache: DataCache | None = None
        self.missing_value_handler: MissingValueHandler | None = None
        self.outlier_detector: OutlierDetector | None = None
        self.duplicate_check_config: dict[str, Any] = {}
        self.alerting_manager: AlertingManager | None = None
        self.data_cleaner: DataCleaner = DataCleaner({})
        self.data_validator: DataValidator = DataValidator()
        self.feature_calculator: FeatureCalculator = FeatureCalculator()

        # --- 初始化核心组件 (Config, Cache, DQ) ---
        try:
            if config_manager and hasattr(config_manager, "get_config"):
                self.cm = config_manager
            else:
                self.cm = ConfigManager()

            self.config = self.cm.get_config()

            if data_cache:
                self.cache = data_cache
            else:
                self.cache = DataCache.get_instance(config=self.config)

            dq_config = self.config.get("data_quality", {})
            policy_config = dq_config.get("policies", {}).get(dq_config.get("default_policy", "strict"), {})

            self.missing_value_handler = MissingValueHandler(policy_config.get("missing_value", {}))
            self.outlier_detector = OutlierDetector(policy_config.get("outlier", {}))
            self.duplicate_check_config = dq_config.get("duplicate_check", {})
            self.alerting_manager = AlertingManager(dq_config.get("alerting", {}))
            self.data_cleaner = DataCleaner(dq_config)
        except Exception as e:
            logger.error(f"Failed to initialize core DataProcessor components: {e}")
            # Fallback for core components
            self.cache = None
            self.missing_value_handler = None
            self.outlier_detector = None
            self.alerting_manager = None
            self.config = {}
            if not hasattr(self, "cm"):
                self.cm = None
            self.duplicate_check_config = {}

        # --- Initialize IndicatorManager ---
        try:
            self.indicator_manager: Optional[IndicatorManager] = None
            config_to_use = indicator_config
            if config_to_use is None:
                config_to_use = self.config.get("technical_indicators", {})

            logger.info(f"DP.__init__: Final indicator config for instance {id(self)} is: {config_to_use}")
            self.indicator_config: dict[str, Any] = config_to_use

            if self.indicator_config and self.indicator_config.get("enabled", True):
                indicators_dir = self.indicator_config.get("indicators_dir")
                if indicators_dir:
                    self.indicator_manager = IndicatorManager(indicators_dir=indicators_dir)
                    logger.info(f"IndicatorManager initialized from {indicators_dir}.")
                else:
                    logger.warning("'indicators_dir' not found in indicators config. IndicatorManager not initialized.")
            else:
                logger.info("Indicator calculation disabled. Skipping IndicatorManager initialization.")
        except Exception as e:
            logger.error(f"Failed to initialize IndicatorManager: {e}")
            self.indicator_manager = None
            self.indicator_config = {}

        self._initialized = True
        logger.info(f"DP.__init__: Finished initialization for instance {id(self)}.")

    def clean_data(self, df: pd.DataFrame, data_type: str) -> pd.DataFrame:
        """清洗和标准化数据
        data_type: 'daily', '15min', 'index_daily', 'concept', 'margin', 'block_trade', 'fina_indicator'等
        """
        if df.empty:
            return df

        # 创建数据质量报告
        report = DataQualityReport(data_type, self.config.get("data_quality", {}).get("report", {}))
        report.record_initial_state(df)

        # 使用新的DataValidator进行数据质量验证检查
        validation_result = self.data_validator.validate_data(df, data_type)
        logger.info(f"数据验证结果: {validation_result}")

        # 使用新的DataCleaner进行数据清洗
        cleaned_df = self.data_cleaner.clean_data(df, data_type)

        # 基于配置进行重复检查
        before_count = len(cleaned_df)
        if self.duplicate_check_config.get("enabled", False):
            unique_keys = self.duplicate_check_config.get("by_data_type", {}).get(
                data_type, self.duplicate_check_config.get("default_unique_keys", [])
            )
            if unique_keys:
                # Check if all keys are in the dataframe columns
                if all(key in cleaned_df.columns for key in unique_keys):
                    cleaned_df = cleaned_df.drop_duplicates(subset=unique_keys, keep="first")
                else:
                    logger.warning(
                        f"Not all unique keys {unique_keys} found in columns for data_type {data_type}. Skipping duplicate check."
                    )
            else:
                cleaned_df = cleaned_df.drop_duplicates()
        else:
            # Fallback to the old logic if not enabled
            cleaned_df = cleaned_df.drop_duplicates()
        after_count = len(cleaned_df)
        report.record_duplicates(before_count, after_count)

        # 使用 DataCleaner 进行类型转换和标准化
        if self.data_cleaner:
            cleaned_df = self.data_cleaner.enforce_data_types(cleaned_df)

        # 使用 MissingValueHandler 处理缺失值
        if self.missing_value_handler:
            cleaned_df, missing_info = self.missing_value_handler.handle(cleaned_df)
            report.record_missing_values(missing_info)

        # 使用 OutlierDetector 处理异常值
        if self.outlier_detector:
            cleaned_df, outlier_info = self.outlier_detector.handle(cleaned_df)
            report.record_outliers(outlier_info)

        # 记录最终状态并保存报告
        report.record_final_state(cleaned_df)
        report.save()

        # 将报告写入数据库
        if self.cache:
            self.cache.save_quality_report(report)

        # 检查告警
        if self.alerting_manager:
            self.alerting_manager.check_alerts(report)

        return cleaned_df

    def _validate_data_quality(self, df: pd.DataFrame, data_type: str) -> Dict[str, Any]:
        """数据质量验证检查 - 使用新的DataValidator"""
        validation_result = self.data_validator.validate_data_quality(df)
        return validation_result

    def calculate_technical_indicators(self, df: pd.DataFrame, frequency: str = "daily") -> pd.DataFrame:
        """
        根据指定频率计算技术指标

        :param df: 输入的DataFrame
        :param frequency: 数据频率 ('daily', '15min', etc.)
        :return: 带有技术指标的DataFrame
        """
        logger.info(f"CALC_INDICATORS: Current indicator config: {self.indicator_config}")
        if not self.indicator_manager:
            logger.warning("IndicatorManager not initialized. Skipping indicator calculation.")
            return df

        # 确保 self.indicator_config 是最新的
        freq_config = self.indicator_config.get("frequencies", {}).get(frequency)
        if not freq_config or not freq_config.get("enabled", True):
            logger.info(f"No technical indicators configured for frequency '{frequency}'.")
            return df

        logger.info(f"Calculating technical indicators for frequency '{frequency}'...")

        # 使用新的FeatureCalculator进行计算
        self.feature_calculator.set_data(df)

        # 获取该频率下需要计算的指标列表
        indicators_to_calculate = freq_config.get("indicators", {})

        # 构建符合 FeatureCalculator 期望的配置列表
        indicator_configs_for_calculator = []
        for indicator_name, params in indicators_to_calculate.items():
            if params.get("enabled", True):
                # 从参数中移除 'order' 和 'enabled'，因为它们不是指标计算参数
                calc_params = params.copy()
                calc_params.pop("order", None)
                calc_params.pop("enabled", None)

                config = {"name": indicator_name, "params": calc_params}
                indicator_configs_for_calculator.append(config)

        # 如果没有启用的指标，直接返回
        if not indicator_configs_for_calculator:
            logger.info(f"No enabled indicators to calculate for frequency '{frequency}'.")
            return df

        # 使用新的FeatureCalculator进行计算
        try:
            df_with_indicators = self.feature_calculator.calculate_technical_indicators(
                indicator_configs_for_calculator
            )
            return df_with_indicators
        except Exception as e:
            logger.error(
                f"Error calculating indicators for frequency '{frequency}': {e}",
                exc_info=True,  # 添加堆栈跟踪信息
            )
            return df

    def calculate_minute_env_indicators(
        self, df: pd.DataFrame, market_index_df: pd.DataFrame, frequency: str = "30min"
    ) -> pd.DataFrame:
        """计算分钟级环境指标（通用版本）
        :param df: 股票分钟级数据
        :param market_index_df: 市场指数分钟级数据
        :param frequency: 分钟频率，默认30min
        :return: 包含分钟级环境指标的数据
        """
        # 使用新的FeatureCalculator进行计算
        return self.feature_calculator.calculate_minute_env_indicators(df, market_index_df, frequency)

    # 兼容旧接口
    def calculate_15min_env_indicators(self, df: pd.DataFrame, market_index_df: pd.DataFrame) -> pd.DataFrame:
        return self.calculate_minute_env_indicators(df, market_index_df, frequency="15min")

    def calculate_financial_ratios(self, df: pd.DataFrame) -> pd.DataFrame:
        """计算财务比率"""
        # 使用新的FeatureCalculator进行计算
        return self.feature_calculator.calculate_financial_ratios(df)

    def get_cached_data(self, data_type: str, **kwargs) -> Optional[Any]:
        """获取缓存数据
        data_type: 数据类型，如'stock', 'index'等
        kwargs: 其他参数，如stock_code, start_date, end_date等
        """
        # 生成缓存键所需的参数
        stock_code = kwargs.get("stock_code", "all")
        start_date = kwargs.get("start_date", "20000101")
        end_date = kwargs.get("end_date", datetime.now().strftime("%Y%m%d"))
        adjust = kwargs.get("adjust", "")

        # 检查self.cache是否为None
        if self.cache is None:
            logger.warning("DataCache is not initialized, cannot get cached data.")
            return None

        # 使用data_cache获取缓存
        return self.cache.get_cached_data(data_type, stock_code, start_date, end_date, adjust)

    def cache_data(self, data_type: str, df: "pd.DataFrame", **kwargs) -> None:
        """缓存数据
        data_type: 数据类型，如'stock', 'index'等
        df: 要缓存的数据
        kwargs: 其他参数，如stock_code, start_date, end_date等
        """
        # 生成缓存键所需的参数
        stock_code = kwargs.get("stock_code", "all")
        start_date = kwargs.get("start_date", "20000101")
        end_date = kwargs.get("end_date", datetime.now().strftime("%Y%m%d"))
        adjust = kwargs.get("adjust", "")

        # 检查self.cache是否为None
        if self.cache is None:
            logger.warning("DataCache is not initialized, cannot cache data.")
            return

        # 使用data_cache保存缓存
        self.cache.save_data_to_cache(df, data_type, stock_code, start_date, end_date, adjust)

    def get_market_env_data(
        self,
        index_df: pd.DataFrame,
        concept_df: pd.DataFrame,
        limit_list_df: pd.DataFrame,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> dict[str, Any]:
        """为市场环境官提供数据"""
        # 尝试从缓存获取数据
        cached_data = self.get_cached_data("market_env", start_date=start_date, end_date=end_date)

        if cached_data is not None:
            return cached_data

        # 缓存未命中，处理数据
        # 清洗数据
        index_df = self.clean_data(index_df, "index_daily")
        concept_df = self.clean_data(concept_df, "concept")
        limit_list_df = self.clean_data(limit_list_df, "limit_list")

        # 计算指数技术指标
        index_df = self.calculate_technical_indicators(index_df)

        # 分析板块热度
        if not concept_df.empty and "pct_chg" in concept_df.columns:
            concept_df["heat_score"] = concept_df["pct_chg"] * concept_df["vol"].rank(pct=True)
            concept_heat = concept_df.groupby("concept_name")["heat_score"].mean().sort_values(ascending=False)
        else:
            concept_heat = pd.Series()

        # 分析涨跌停数量
        if not limit_list_df.empty:
            limit_count = limit_list_df.groupby("trade_date").size()
            up_limit_count = limit_list_df[limit_list_df["limit_type"] == 1].groupby("trade_date").size()
            down_limit_count = limit_list_df[limit_list_df["limit_type"] == -1].groupby("trade_date").size()
        else:
            limit_count = up_limit_count = down_limit_count = pd.Series()

        result = {
            "index_data": index_df,
            "concept_heat": concept_heat,
            "limit_stats": {"total": limit_count, "up": up_limit_count, "down": down_limit_count},
        }

        # 缓存处理后的数据
        # 由于结果包含非DataFrame类型，需要特殊处理
        if index_df is not None and not index_df.empty:
            self.cache_data("market_env", index_df, start_date=start_date, end_date=end_date)

        return result

    def get_trading_data(
        self,
        daily_df: pd.DataFrame,
        market_env_data: dict[str, Any] | None = None,
        stock_code: str = "all",
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> pd.DataFrame:
        """为交易策略模块提供数据"""
        # 尝试从缓存获取数据
        cached_df = self.get_cached_data("daily", stock_code=stock_code, start_date=start_date, end_date=end_date)

        if cached_df is not None:
            return cached_df

        # 缓存未命中，处理数据
        # 清洗数据
        daily_df = self.clean_data(daily_df, "daily")

        # 计算技术指标
        daily_df = self.calculate_technical_indicators(daily_df)

        # 合并市场环境数据
        if market_env_data:
            # 这里可以根据需要合并市场环境数据
            pass

        # 缓存处理后的数据
        self.cache_data("daily", daily_df, stock_code=stock_code, start_date=start_date, end_date=end_date)

        return daily_df

    def get_fund_behavior_data(
        self,
        margin_df: pd.DataFrame,
        block_trade_df: pd.DataFrame,
        stk_holdertrade_df: pd.DataFrame,
        ggt_daily_df: pd.DataFrame,
        stock_code: str = "all",
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ) -> Dict[str, pd.DataFrame]:
        """为资金行为分析官提供数据"""
        # 尝试从缓存获取数据
        cached_data = self.get_cached_data(
            "fund_behavior", stock_code=stock_code, start_date=start_date, end_date=end_date
        )

        if cached_data is not None:
            return cached_data

        # 缓存未命中，处理数据
        # 清洗数据
        margin_df = self.clean_data(margin_df, "margin")
        block_trade_df = self.clean_data(block_trade_df, "block_trade")
        stk_holdertrade_df = self.clean_data(stk_holdertrade_df, "stk_holdertrade")
        ggt_daily_df = self.clean_data(ggt_daily_df, "ggt_daily")

        # 计算融资融券变化率
        if not margin_df.empty:
            margin_df = margin_df.sort_values(["ts_code", "trade_date"])
            margin_df["rzye_change"] = margin_df["rzye"].pct_change()
            margin_df["rqye_change"] = margin_df["rqye"].pct_change()

        # 计算大宗交易折价率
        if not block_trade_df.empty and "price" in block_trade_df.columns and "close" in block_trade_df.columns:
            block_trade_df["discount_rate"] = (block_trade_df["price"] - block_trade_df["close"]) / block_trade_df[
                "close"
            ]

        result = {
            "margin_data": margin_df,
            "block_trade_data": block_trade_df,
            "stk_holdertrade_data": stk_holdertrade_df,
            "ggt_daily_data": ggt_daily_df,
        }

        # 缓存处理后的数据
        # 由于结果包含多个DataFrame，我们选择一个主要的进行缓存
        if margin_df is not None and not margin_df.empty:
            self.cache_data("fund_behavior", margin_df, stock_code=stock_code, start_date=start_date, end_date=end_date)

        return result

    def get_fundamental_data(
        self,
        fina_indicator_df: pd.DataFrame,
        top10_holders_df: pd.DataFrame,
        stock_company_df: pd.DataFrame,
        stock_code: str = "all",
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ) -> Dict[str, pd.DataFrame]:
        """为基本面分析模块提供数据"""
        # 尝试从缓存获取数据
        cached_data = self.get_cached_data(
            "fundamental", stock_code=stock_code, start_date=start_date, end_date=end_date
        )

        if cached_data is not None:
            return cached_data

        # 缓存未命中，处理数据
        # 清洗数据
        fina_indicator_df = self.clean_data(fina_indicator_df, "fina_indicator")
        top10_holders_df = self.clean_data(top10_holders_df, "top10_holders")
        stock_company_df = self.clean_data(stock_company_df, "stock_company")

        # 计算财务比率
        fina_indicator_df = self.calculate_financial_ratios(fina_indicator_df)

        # 分析股东集中度
        if not top10_holders_df.empty and "hold_ratio" in top10_holders_df.columns:
            top10_holders_df = top10_holders_df.sort_values(["ts_code", "end_date"])
            top10_holders_df["concentration"] = top10_holders_df.groupby("ts_code")["hold_ratio"].transform("sum")

        result = {
            "fina_indicator_data": fina_indicator_df,
            "top10_holders_data": top10_holders_df,
            "stock_company_data": stock_company_df,
        }

        # 缓存处理后的数据
        # 由于结果包含多个DataFrame，我们选择一个主要的进行缓存
        if fina_indicator_df is not None and not fina_indicator_df.empty:
            self.cache_data(
                "fundamental", fina_indicator_df, stock_code=stock_code, start_date=start_date, end_date=end_date
            )

        return result

    def get_risk_data(
        self,
        daily_df: pd.DataFrame,
        margin_df: pd.DataFrame,
        market_env_risk: Dict[str, Any],
        fundamental_risk: Dict[str, Any],
        stock_code: str = "all",
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ) -> Dict[str, Any]:
        """为风险控制模块提供数据"""
        # 尝试从缓存获取数据
        cached_data = self.get_cached_data("risk", stock_code=stock_code, start_date=start_date, end_date=end_date)

        if cached_data is not None:
            return cached_data

        # 缓存未命中，处理数据
        # 清洗数据
        daily_df = self.clean_data(daily_df, "daily")
        margin_df = self.clean_data(margin_df, "margin")

        # 计算个股波动率
        if not daily_df.empty:
            daily_df = daily_df.sort_values(["ts_code", "trade_date"])
            daily_df["volatility"] = daily_df.groupby("ts_code")["pct_chg"].transform(
                lambda x: x.rolling(window=20).std()
            )

        result = {
            "stock_risk": daily_df[["ts_code", "trade_date", "volatility"]],
            "market_risk": market_env_risk,
            "margin_risk": margin_df[["ts_code", "trade_date", "rzye", "rqye"]],
            "fundamental_risk": fundamental_risk,
        }

        # 缓存处理后的数据
        # 由于结果包含多个DataFrame和非DataFrame类型，我们选择一个主要的进行缓存
        if daily_df is not None and not daily_df.empty:
            risk_df = daily_df[["ts_code", "trade_date", "volatility"]]
            self.cache_data("risk", risk_df, stock_code=stock_code, start_date=start_date, end_date=end_date)

        return result


def main():
    # 示例用法
    DataProcessor()
    logger.info("数据处理模块初始化完成")


if __name__ == "__main__":
    main()
