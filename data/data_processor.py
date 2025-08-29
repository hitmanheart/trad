from datetime import datetime
from typing import Any, Optional

import numpy as np
import pandas as pd

from core.logging.log_config import get_logger
from data.alerting_manager import AlertingManager
from data.clean_transform import DataCleaner
from data.missing_value_handler import MissingValueHandler
from data.outlier_detector import OutlierDetector
from data.quality_report import DataQualityReport

# DataCache will be imported lazily in __new__

logger = get_logger(__name__)


class DataProcessor:
    _instance = None
    _lock = False

    def __new__(cls, *args, **kwargs):
        if cls._instance is None and not cls._lock:
            cls._lock = True
            cls._instance = super().__new__(cls)
            cls._lock = False
        return cls._instance

    def __init__(self, data_cache: Optional[Any] = None, config_manager: Optional["ConfigManager"] = None):
        if hasattr(self, "_initialized") and self._initialized:
            return

        try:
            if config_manager and isinstance(config_manager, ConfigManager):
                self.cm = config_manager
            else:
                from config.config_manager import ConfigManager

                self.cm = ConfigManager()

            unified_config = self.cm.get_config()
            self.config = unified_config

            if data_cache:
                self.cache = data_cache
            else:
                from data.data_cache import DataCache

                self.cache = DataCache.get_instance(config=unified_config)

            # 初始化数据质量工具
            dq_config = unified_config.get("data_quality", {})
            default_policy_name = dq_config.get("default_policy", "strict")
            policy_config = dq_config.get("policies", {}).get(default_policy_name, {})

            self.missing_value_handler = MissingValueHandler(policy_config.get("missing_value", {}))
            self.outlier_detector = OutlierDetector(policy_config.get("outlier", {}))
            self.duplicate_check_config = dq_config.get("duplicate_check", {})
            self.alerting_manager = AlertingManager(dq_config.get("alerting", {}))
            self.data_cleaner = DataCleaner(dq_config)

        except Exception as e:
            logger.error(f"Failed to initialize DataProcessor components: {e}")
            # 降级：没有缓存也不影响数据清洗功能
            self.cache = None
            self.missing_value_handler = None
            self.data_cleaner = DataCleaner()  # 使用默认配置
            self.config = {}

        self._initialized = True

    def clean_data(self, df, data_type):
        """清洗和标准化数据
        data_type: 'daily', '15min', 'index_daily', 'concept', 'margin', 'block_trade', 'fina_indicator'等
        """
        if df.empty:
            return df

        # 创建数据质量报告
        report = DataQualityReport(data_type, self.config.get("data_quality", {}).get("report", {}))
        report.record_initial_state(df)

        # 数据质量验证检查
        self._validate_data_quality(df, data_type)

        # 统一日期字段格式
        if "trade_date" in df.columns:
            df["trade_date"] = pd.to_datetime(df["trade_date"], format="%Y%m%d")
        elif "ann_date" in df.columns:
            df["ann_date"] = pd.to_datetime(df["ann_date"], format="%Y%m%d")
        elif "trade_time" in df.columns:
            df["trade_time"] = pd.to_datetime(df["trade_time"])
            # 提取日期作为trade_date
            df["trade_date"] = df["trade_time"].dt.date

        # Based on the configuration, perform duplicate checks.
        before_count = len(df)
        if self.duplicate_check_config.get("enabled", False):
            unique_keys = self.duplicate_check_config.get("by_data_type", {}).get(
                data_type, self.duplicate_check_config.get("default_unique_keys", [])
            )
            if unique_keys:
                # Check if all keys are in the dataframe columns
                if all(key in df.columns for key in unique_keys):
                    df = df.drop_duplicates(subset=unique_keys, keep="first")
                else:
                    logger.warning(
                        f"Not all unique keys {unique_keys} found in columns for data_type {data_type}. Skipping duplicate check."
                    )
            else:
                df = df.drop_duplicates()
        else:
            # Fallback to the old logic if not enabled
            df = df.drop_duplicates()
        after_count = len(df)
        report.record_duplicates(before_count, after_count)

        # 使用 DataCleaner 进行类型转换和标准化
        if self.data_cleaner:
            df = self.data_cleaner.enforce_data_types(df)

        # 使用 MissingValueHandler 处理缺失值
        if self.missing_value_handler:
            df, missing_info = self.missing_value_handler.handle(df)
            report.record_missing_values(missing_info)

        # 使用 OutlierDetector 处理异常值
        if self.outlier_detector:
            df, outlier_info = self.outlier_detector.handle(df)
            report.record_outliers(outlier_info)

        # 根据数据类型进行特定清洗
        if data_type == "daily":
            # 计算复权价格(如有需要)
            if "adj_factor" in df.columns:
                df = df.sort_values(["ts_code", "trade_date"])
                df["adj_close"] = df["close"] * df["adj_factor"]
                df["adj_open"] = df["open"] * df["adj_factor"]
                df["adj_high"] = df["high"] * df["adj_factor"]
                df["adj_low"] = df["low"] * df["adj_factor"]

            # 舍弃不需要的字段
            drop_cols = ["pre_close", "change"]
            df = df.drop(columns=[col for col in drop_cols if col in df.columns])

        elif data_type == "15min":
            # 创建数据副本避免SettingWithCopyWarning
            df = df.copy()

            # 确保必要字段存在
            if "ts_code" not in df.columns:
                df["ts_code"] = "000001.SZ"  # 添加默认股票代码

            # 如果没有amount列但有volume和close，使用近似值
            if "amount" not in df.columns and "volume" in df.columns and "close" in df.columns:
                df["amount"] = df["volume"] * df["close"]

            # 确保数据按时间排序
            df = df.sort_values(["ts_code", "trade_time"])

            # 只保留主字段
            main_fields = ["ts_code", "trade_time", "trade_date", "open", "high", "low", "close", "volume", "amount"]
            df = df[[col for col in main_fields if col in df.columns]]

            # 计算每根K线的涨跌幅（按标的分组避免跨股票串联）
            if "ts_code" in df.columns:
                df["pct_chg"] = df.groupby("ts_code")["close"].pct_change() * 100
            else:
                df["pct_chg"] = df["close"].pct_change() * 100
            df["pct_chg"] = df["pct_chg"].fillna(0)

        elif data_type == "fina_indicator":
            # 财务指标数据清洗
            numeric_cols = [
                "eps",
                "roe",
                "gross_profit_margin",
                "net_profit_margin",
                "asset_liability_ratio",
                "operating_cash_flow_per_share",
            ]
            for col in numeric_cols:
                if col in df.columns:
                    df[col] = pd.to_numeric(df[col], errors="coerce")

        # 记录最终状态并保存报告
        report.record_final_state(df)
        report.save()

        # 将报告写入数据库
        if self.cache:
            self.cache.save_quality_report(report)

        # 检查告警
        if self.alerting_manager:
            self.alerting_manager.check_alerts(report)

        return df

    def _validate_data_quality(self, df, data_type):
        """数据质量验证检查"""
        # 空值率检查
        null_ratio = df.isnull().sum() / len(df)
        high_null_cols = null_ratio[null_ratio > 0.5].index.tolist()
        if high_null_cols:
            logger.warning(f"数据类型 {data_type}: 发现高空值率列 {high_null_cols}")

        # 数值范围检查
        if data_type in ["daily", "15min"]:
            price_cols = ["open", "high", "low", "close"]
            for col in price_cols:
                if col in df.columns:
                    negative_count = (df[col] <= 0).sum()
                    if negative_count > 0:
                        logger.warning(f"数据类型 {data_type}: {col} 列发现 {negative_count} 个非正值")

                    # 检查异常高值
                    if col in df.columns and not df[col].empty:
                        q99 = df[col].quantile(0.99)
                        extreme_count = (df[col] > q99 * 10).sum()
                        if extreme_count > 0:
                            logger.warning(f"数据类型 {data_type}: {col} 列发现 {extreme_count} 个极值")

        # 时间序列完整性检查（仅对时间序列数据）
        if (
            data_type in ["daily", "15min"]
            and "trade_date" in df.columns
            and not df["trade_date"].is_monotonic_increasing
        ):
            logger.warning(f"数据类型 {data_type}: 时间序列非单调递增")

    def calculate_technical_indicators(self, df, frequency="daily"):
        """计算常用技术指标
        :param df: 输入数据DataFrame
        :param frequency: 数据频率，'daily'、'30min'、'15min'或'5min'
        :return: 计算了技术指标的数据DataFrame
        """
        if "close" not in df.columns:
            return df

        # 根据频率排序数据
        df = df.sort_values("trade_date") if frequency == "daily" else df.sort_values("trade_time")

        # 移动平均线 - 针对不同频率使用不同窗口
        if frequency == "daily":
            df["sma_5"] = df["close"].rolling(window=5).mean()
            df["sma_10"] = df["close"].rolling(window=10).mean()
            df["sma_20"] = df["close"].rolling(window=20).mean()
            df["sma_60"] = df["close"].rolling(window=60).mean()
        elif frequency == "30min":
            # 30分钟线的窗口介于15分钟和日线之间
            df["sma_10_30m"] = df["close"].rolling(window=10).mean()
            df["sma_30_30m"] = df["close"].rolling(window=30).mean()
            df["sma_60_30m"] = df["close"].rolling(window=60).mean()
        elif frequency == "15min":
            # 15分钟线的窗口通常更小
            df["sma_20_15m"] = df["close"].rolling(window=20).mean()
            df["sma_60_15m"] = df["close"].rolling(window=60).mean()
            df["sma_120_15m"] = df["close"].rolling(window=120).mean()
        elif frequency == "5min":
            # 5分钟线的窗口应该比15分钟更小
            df["sma_10_5m"] = df["close"].rolling(window=10).mean()
            df["sma_30_5m"] = df["close"].rolling(window=30).mean()
            df["sma_60_5m"] = df["close"].rolling(window=60).mean()

        # 布林带
        if frequency == "daily":
            window = 20
        elif frequency == "30min":
            window = 40
        elif frequency == "15min":
            window = 60
        elif frequency == "5min":
            window = 30

        df["bb_mid"] = df["close"].rolling(window=window).mean()
        df["bb_std"] = df["close"].rolling(window=window).std()
        df["bb_upper"] = df["bb_mid"] + 2 * df["bb_std"]
        df["bb_lower"] = df["bb_mid"] - 2 * df["bb_std"]

        # MACD
        df["ema12"] = df["close"].ewm(span=12, adjust=False).mean()
        df["ema26"] = df["close"].ewm(span=26, adjust=False).mean()
        df["dif"] = df["ema12"] - df["ema26"]
        df["dea"] = df["dif"].ewm(span=9, adjust=False).mean()
        df["macd"] = (df["dif"] - df["dea"]) * 2

        # RSI
        delta = df["close"].diff(1)
        gain = delta.where(delta > 0, 0)
        loss = -delta.where(delta < 0, 0)
        avg_gain = gain.rolling(window=14).mean()
        avg_loss = loss.rolling(window=14).mean()
        rs = avg_gain / avg_loss
        df["rsi"] = 100 - (100 / (1 + rs))

        # 动量
        if frequency == "daily":
            df["momentum"] = df["close"] - df["close"].shift(10)
        elif frequency == "30min":
            df["momentum_30m"] = df["close"] - df["close"].shift(15)
        elif frequency == "15min":
            df["momentum_15m"] = df["close"] - df["close"].shift(20)
        elif frequency == "5min":
            df["momentum_5m"] = df["close"] - df["close"].shift(12)

        # 波动率
        if frequency == "daily":
            df["volatility"] = df["close"].rolling(window=20).std() / df["close"].rolling(window=20).mean()
        elif frequency == "30min":
            # 计算Parkinson波动率
            df["parkinson_vol"] = np.sqrt(1 / (4 * np.log(2))) * np.sqrt(
                df["high"].rolling(window=15).apply(lambda x: np.sum(np.log(x / x.shift(1)) ** 2), raw=False)
            )
            # 标准化处理
            df["parkinson_vol"] = df["parkinson_vol"] / df["close"].rolling(window=15).mean()
        elif frequency == "15min":
            # 计算Parkinson波动率
            df["parkinson_vol"] = np.sqrt(1 / (4 * np.log(2))) * np.sqrt(
                df["high"].rolling(window=20).apply(lambda x: np.sum(np.log(x / x.shift(1)) ** 2), raw=False)
            )
            # 标准化处理
            df["parkinson_vol"] = df["parkinson_vol"] / df["close"].rolling(window=20).mean()
        elif frequency == "5min":
            # 计算Parkinson波动率，使用更小的窗口
            df["parkinson_vol"] = np.sqrt(1 / (4 * np.log(2))) * np.sqrt(
                df["high"].rolling(window=10).apply(lambda x: np.sum(np.log(x / x.shift(1)) ** 2), raw=False)
            )
            # 标准化处理
            df["parkinson_vol"] = df["parkinson_vol"] / df["close"].rolling(window=10).mean()

        # 新增技术指标：布林带、EMA、MACD分解指标
        df = self.add_bollinger_bands(df, window=20, num_std=2)
        df = self.add_ema_indicators(df)
        df = self.add_macd_components(df)

        # 新增：ATR, KDJ, ROC, CCI
        df = self.add_atr(df)
        df = self.add_kdj(df)
        df = self.add_roc(df)
        df = self.add_cci(df)

        return df

    def add_parkinson_volatility(self, df: pd.DataFrame, window: int = 20) -> pd.DataFrame:
        """计算Parkinson波动率"""
        try:
            df = df.copy()
            log_ratio = np.log(df["high"] / df["low"])
            df["parkinson_vol"] = np.sqrt(log_ratio.rolling(window=window).mean() / (4 * np.log(2)))
            return df
        except Exception as e:
            logger.warning(f"计算Parkinson波动率失败: {e}")
            return df

    def add_moneyflow_indicators(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        计算资金流派生指标
        将细粒度资金流字段计算为统一的派生字段
        前提：df 包含 main_net_inflow, super_large_net_inflow, large_net_inflow, medium_net_inflow, small_net_inflow
        """
        try:
            df = df.copy()

            # 计算总的流入和流出（根据净流入反推）
            # 假设总净流入 = 主力净流入 + 散户净流入
            if "main_net_inflow" in df.columns:
                df["net_flow"] = df["main_net_inflow"]
            else:
                # 使用细粒度字段计算
                flow_columns = ["super_large_net_inflow", "large_net_inflow", "medium_net_inflow", "small_net_inflow"]
                available_columns = [col for col in flow_columns if col in df.columns]
                if available_columns:
                    df["net_flow"] = df[available_columns].sum(axis=1)
                else:
                    logger.warning("资金流数据缺失，使用默认值0")
                    df["net_flow"] = 0

            # 计算资金流比率（需要市值数据）
            if "market_cap" in df.columns:
                # 避免除零错误，当market_cap为0时，flow_ratio设为NaN
                df["flow_ratio"] = np.where(df["market_cap"] != 0, df["net_flow"] / df["market_cap"], np.nan)
            else:
                logger.warning("缺少市值数据，无法计算flow_ratio")
                df["flow_ratio"] = np.nan

            # 计算主力资金占比
            if all(col in df.columns for col in ["super_large_net_inflow", "large_net_inflow"]):
                # 避免除零错误，当net_flow为0时，使用小的epsilon值
                df["main_inflow_ratio"] = (df["super_large_net_inflow"] + df["large_net_inflow"]) / (
                    np.where(df["net_flow"] != 0, df["net_flow"], 1e-8).abs()
                )

            # 计算散户资金占比
            if "small_net_inflow" in df.columns:
                # 避免除零错误，当net_flow为0时，使用小的epsilon值
                df["retail_inflow_ratio"] = df["small_net_inflow"] / (
                    np.where(df["net_flow"] != 0, df["net_flow"], 1e-8).abs()
                )

            return df
        except Exception as e:
            logger.error(f"计算资金流指标失败: {e}")
            return df

    def add_bollinger_bands(self, df: pd.DataFrame, window: int = 20, num_std: int = 2) -> pd.DataFrame:
        """计算布林带指标"""
        try:
            df = df.copy()
            if "close" not in df.columns:
                logger.warning("缺少close列，无法计算布林带")
                return df

            rolling_mean = df["close"].rolling(window=window).mean()
            rolling_std = df["close"].rolling(window=window).std()

            df["bb_upper"] = rolling_mean + (rolling_std * num_std)
            df["bb_middle"] = rolling_mean
            df["bb_lower"] = rolling_mean - (rolling_std * num_std)

            return df
        except Exception as e:
            logger.error(f"计算布林带指标失败: {e}")
            return df

    def add_ema_indicators(self, df: pd.DataFrame) -> pd.DataFrame:
        """计算EMA指标"""
        try:
            df = df.copy()
            if "close" not in df.columns:
                logger.warning("缺少close列，无法计算EMA")
                return df

            df["ema_12"] = df["close"].ewm(span=12, adjust=False).mean()
            df["ema_26"] = df["close"].ewm(span=26, adjust=False).mean()

            return df
        except Exception as e:
            logger.error(f"计算EMA指标失败: {e}")
            return df

    def add_atr(self, df: pd.DataFrame, window: int = 14) -> pd.DataFrame:
        """计算ATR指标"""
        try:
            df = df.copy()
            if not all(col in df.columns for col in ["high", "low", "close"]):
                logger.warning("缺少 high, low, close 列，无法计算ATR")
                return df

            high_low = df["high"] - df["low"]
            high_close = np.abs(df["high"] - df["close"].shift())
            low_close = np.abs(df["low"] - df["close"].shift())

            tr_df = pd.DataFrame({"high_low": high_low, "high_close": high_close, "low_close": low_close})
            tr = tr_df.max(axis=1)
            # 第一个TR值是未定义的，因为它依赖于前一个收盘价
            tr.iloc[0] = np.nan
            # 使用min_periods=window确保只有在完整的TR窗口可用时才计算第一个ATR值
            df["atr"] = tr.rolling(window=window, min_periods=window).mean()

            return df
        except Exception as e:
            logger.error(f"计算ATR指标失败: {e}")
            return df

    def add_kdj(self, df: pd.DataFrame, n: int = 9, m1: int = 3, m2: int = 3) -> pd.DataFrame:
        """计算KDJ指标"""
        try:
            df = df.copy()
            if not all(col in df.columns for col in ["high", "low", "close"]):
                logger.warning("缺少 high, low, close 列，无法计算KDJ")
                return df

            low_list = df["low"].rolling(window=n).min()
            high_list = df["high"].rolling(window=n).max()
            rsv = (df["close"] - low_list) / (high_list - low_list) * 100
            df["kdj_k"] = rsv.ewm(com=m1 - 1).mean()
            df["kdj_d"] = df["kdj_k"].ewm(com=m2 - 1).mean()
            df["kdj_j"] = 3 * df["kdj_k"] - 2 * df["kdj_d"]

            return df
        except Exception as e:
            logger.error(f"计算KDJ指标失败: {e}")
            return df

    def add_roc(self, df: pd.DataFrame, n: int = 12) -> pd.DataFrame:
        """计算ROC指标"""
        try:
            df = df.copy()
            if "close" not in df.columns:
                logger.warning("缺少 close 列，无法计算ROC")
                return df

            df["roc"] = (df["close"] - df["close"].shift(n)) / df["close"].shift(n) * 100

            return df
        except Exception as e:
            logger.error(f"计算ROC指标失败: {e}")
            return df

    def add_cci(self, df: pd.DataFrame, n: int = 14) -> pd.DataFrame:
        """计算CCI指标"""
        try:
            df = df.copy()
            if not all(col in df.columns for col in ["high", "low", "close"]):
                logger.warning("缺少 high, low, close 列，无法计算CCI")
                return df

            tp = (df["high"] + df["low"] + df["close"]) / 3
            ma = tp.rolling(window=n).mean()
            md = (tp - ma).abs().rolling(window=n).mean()
            df["cci"] = (tp - ma) / (0.015 * md)

            return df
        except Exception as e:
            logger.error(f"计算CCI指标失败: {e}")
            return df

    def add_macd_components(self, df: pd.DataFrame) -> pd.DataFrame:
        """计算MACD分解指标（DIF、DEA）"""
        try:
            df = df.copy()

            # 先计算EMA如果没有的话
            if "ema_12" not in df.columns or "ema_26" not in df.columns:
                df = self.add_ema_indicators(df)

            # 计算DIF线
            df["dif"] = df["ema_12"] - df["ema_26"]

            # 计算DEA线（DIF的9日EMA）
            df["dea"] = df["dif"].ewm(span=9, adjust=False).mean()

            return df
        except Exception as e:
            logger.error(f"计算MACD分解指标失败: {e}")
            return df

    def calculate_minute_env_indicators(self, df, market_index_df, frequency="30min"):
        """计算分钟级环境指标（通用版本）
        :param df: 股票分钟级数据
        :param market_index_df: 市场指数分钟级数据
        :param frequency: 分钟频率，默认30min
        :return: 包含分钟级环境指标的数据
        """
        # 基础列健壮性检查
        if "trade_time" not in df.columns or "trade_time" not in market_index_df.columns:
            logger.warning("分钟级环境指标：缺少 trade_time 列，已跳过计算")
            return df

        # 规范化trade_time类型
        df = df.copy()
        market_index_df = market_index_df.copy()
        df["trade_time"] = pd.to_datetime(df["trade_time"], errors="coerce")
        market_index_df["trade_time"] = pd.to_datetime(market_index_df["trade_time"], errors="coerce")
        df = df.dropna(subset=["trade_time"])
        market_index_df = market_index_df.dropna(subset=["trade_time"])

        # 计算板块相对强度 RS (Relative Strength)
        if "pct_chg" in df.columns and "pct_chg" in market_index_df.columns:
            # 使用副本并设置索引
            df = df.copy().set_index("trade_time")
            market_index_df = market_index_df.copy().set_index("trade_time")

            # 对齐时间索引
            common_index = df.index.intersection(market_index_df.index)
            df = df.loc[common_index].copy()
            market_index_df = market_index_df.loc[common_index].copy()

            # 计算相对强度（对齐后按index操作避免链式赋值告警）
            df.loc[:, "rs_relative_strength"] = df["pct_chg"] - market_index_df["pct_chg"]

            # 重置索引
            df = df.reset_index()
            market_index_df = market_index_df.reset_index()

        # 计算成交额脉冲 (分位≥95%)
        if "amount" in df.columns:
            # 窗口长度根据频率调整，30min窗口取20，15min取20，5min取10
            window = 20 if frequency in ("30min", "15min") else 10
            df["amount_quantile_95"] = df["amount"].rolling(window=window).quantile(0.95)
            df["amount_pulse"] = (df["amount"] >= df["amount_quantile_95"]).astype(int)

        return df

    # 兼容旧接口
    def calculate_15min_env_indicators(self, df, market_index_df):
        return self.calculate_minute_env_indicators(df, market_index_df, frequency="15min")

    def calculate_financial_ratios(self, df):
        """计算财务比率"""
        # 盈利能力比率
        if "net_profit" in df.columns and "total_revenue" in df.columns:
            df["net_profit_margin"] = df["net_profit"] / df["total_revenue"]

        if "gross_profit" in df.columns and "total_revenue" in df.columns:
            df["gross_profit_margin"] = df["gross_profit"] / df["total_revenue"]

        # 成长能力比率
        if "revenue_growth" in df.columns:
            df["revenue_growth"] = pd.to_numeric(df["revenue_growth"], errors="coerce")

        if "net_profit_growth" in df.columns:
            df["net_profit_growth"] = pd.to_numeric(df["net_profit_growth"], errors="coerce")

        # 偿债能力比率
        if "total_assets" in df.columns and "total_liabilities" in df.columns:
            df["asset_liability_ratio"] = df["total_liabilities"] / df["total_assets"]

        return df

    def get_cached_data(self, data_type, **kwargs):
        """获取缓存数据
        data_type: 数据类型，如'daily', 'fina_indicator'等
        kwargs: 其他参数，如stock_code, start_date, end_date等
        """
        # 生成缓存键所需的参数
        stock_code = kwargs.get("stock_code", "all")
        start_date = kwargs.get("start_date", "20000101")
        end_date = kwargs.get("end_date", datetime.now().strftime("%Y%m%d"))
        source = kwargs.get("source", "tushare")
        adjust = kwargs.get("adjust", "")

        # 使用data_cache获取缓存
        return self.cache.get_cached_data(data_type, stock_code, start_date, end_date, adjust, source)

    def cache_data(self, data_type, df, **kwargs):
        """缓存数据
        data_type: 数据类型，如'daily', 'fina_indicator'等
        df: 要缓存的数据
        kwargs: 其他参数，如stock_code, start_date, end_date等
        """
        # 生成缓存键所需的参数
        stock_code = kwargs.get("stock_code", "all")
        start_date = kwargs.get("start_date", "20000101")
        end_date = kwargs.get("end_date", datetime.now().strftime("%Y%m%d"))
        source = kwargs.get("source", "tushare")
        adjust = kwargs.get("adjust", "")

        # 使用data_cache保存缓存
        self.cache.save_data_to_cache(data_type, stock_code, start_date, end_date, adjust, df, source)

    def get_market_env_data(self, index_df, concept_df, limit_list_df, start_date=None, end_date=None):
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

    def get_trading_data(self, daily_df, market_env_data=None, stock_code="all", start_date=None, end_date=None):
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
        margin_df,
        block_trade_df,
        stk_holdertrade_df,
        ggt_daily_df,
        stock_code="all",
        start_date=None,
        end_date=None,
    ):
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
        self, fina_indicator_df, top10_holders_df, stock_company_df, stock_code="all", start_date=None, end_date=None
    ):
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
        self, daily_df, margin_df, market_env_risk, fundamental_risk, stock_code="all", start_date=None, end_date=None
    ):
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
