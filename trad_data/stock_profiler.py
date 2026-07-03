import pandas as pd
from loguru import logger


def _numeric_rule(value: object, default: float) -> float:
    """配置阈值只接受数值；异常配置沿用原内置默认值。"""
    if isinstance(value, int | float):
        return float(value)
    return default


class StockProfiler:
    """负责根据多维度因子，为单只股票生成动态画像。
    画像将以标签形式呈现，例如“高波动”、“趋势强”、“资金流入”等。
    """

    def __init__(self, config_manager: object | None = None) -> None:
        """初始化股票画像生成器。
        :param config_manager: 配置管理器实例，用于获取画像定义的阈值等。
        """
        self.config_manager = config_manager
        # 定义画像规则，未来可以移到配置文件中
        self.profiling_rules = {
            "volatility": {
                "indicator": "atr",
                "high_threshold_q": 0.8,  # 80分位数以上为高波动
                "low_threshold_q": 0.2,  # 20分位数以下为低波动
                "high_tag": "高波动",
                "low_tag": "低波动",
            },
            "trend_strength": {
                "k_indicator": "kdj_k",
                "d_indicator": "kdj_d",
                "j_indicator": "kdj_j",
                "overbought_threshold": 80,
                "oversold_threshold": 20,
                "strong_trend_tag": "趋势强劲",
                "weak_trend_tag": "趋势减弱",
                "overbought_tag": "超买",
                "oversold_tag": "超卖",
            },
            "momentum": {
                "indicator": "roc",
                "strong_threshold": 10,  # ROC > 10% 为强势
                "weak_threshold": -5,  # ROC < -5% 为弱势
                "strong_tag": "动能强劲",
                "weak_tag": "动能衰退",
            },
            "market_sentiment": {
                "indicator": "cci",
                "overbought_threshold": 100,
                "oversold_threshold": -100,
                "overbought_tag": "市场过热",
                "oversold_tag": "市场过冷",
            },
        }
        logger.info("股票画像生成器 (StockProfiler) 初始化完成。")

    def _profile_volatility(self, stock_data: pd.DataFrame, profile: dict) -> dict:
        """根据ATR指标分析波动性画像"""
        rule = self.profiling_rules["volatility"]
        indicator = rule["indicator"]
        if indicator not in stock_data.columns or stock_data[indicator].dropna().empty:
            logger.warning(f"缺少或全为NaN的指标: {indicator}，无法进行波动性画像分析。")
            return profile

        latest_value = stock_data[indicator].iloc[-1]
        high_threshold = stock_data[indicator].quantile(
            _numeric_rule(rule["high_threshold_q"], 0.8)
        )
        low_threshold = stock_data[indicator].quantile(_numeric_rule(rule["low_threshold_q"], 0.2))

        if pd.notna(latest_value):
            if latest_value > high_threshold:
                profile["tags"].append(rule["high_tag"])
                profile["scores"]["volatility"] = "high"
            elif latest_value < low_threshold:
                profile["tags"].append(rule["low_tag"])
                profile["scores"]["volatility"] = "low"
            else:
                profile["scores"]["volatility"] = "medium"

        return profile

    def _profile_trend_strength(self, stock_data: pd.DataFrame, profile: dict) -> dict:
        """根据KDJ指标分析趋势强度画像"""
        rule = self.profiling_rules["trend_strength"]
        k_col, d_col, j_col = rule["k_indicator"], rule["d_indicator"], rule["j_indicator"]

        if (
            not all(c in stock_data.columns for c in [k_col, d_col, j_col])
            or stock_data[k_col].dropna().empty
        ):
            logger.warning("缺少或全为NaN的KDJ指标，无法进行趋势强度画像分析。")
            return profile

        latest_k, latest_d, latest_j = (
            stock_data[k_col].iloc[-1],
            stock_data[d_col].iloc[-1],
            stock_data[j_col].iloc[-1],
        )

        if pd.notna(latest_k) and pd.notna(latest_d):
            # 趋势强度判断 (J值 > K值 > D值，且K值在70以上，为强势多头)
            if latest_j > latest_k > latest_d and latest_k > 70:
                profile["tags"].append(rule["strong_trend_tag"])
                profile["scores"]["trend"] = "strong_up"
            # (J值 < K值 < D值，且K值在30以下，为强势空头)
            elif latest_j < latest_k < latest_d and latest_k < 30:
                profile["tags"].append(rule["strong_trend_tag"])
                profile["scores"]["trend"] = "strong_down"
            else:
                profile["scores"]["trend"] = "shock"

            # 超买超卖判断
            if latest_j > rule["overbought_threshold"]:
                profile["tags"].append(rule["overbought_tag"])
            elif latest_j < rule["oversold_threshold"]:
                profile["tags"].append(rule["oversold_tag"])

        return profile

    def _profile_momentum(self, stock_data: pd.DataFrame, profile: dict) -> dict:
        """根据ROC指标分析动量画像"""
        rule = self.profiling_rules["momentum"]
        indicator = rule["indicator"]
        if indicator not in stock_data.columns or stock_data[indicator].dropna().empty:
            logger.warning(f"缺少或全为NaN的指标: {indicator}，无法进行动量画像分析。")
            return profile

        latest_value = stock_data[indicator].iloc[-1]

        if pd.notna(latest_value) and latest_value > rule["strong_threshold"]:
            profile["tags"].append(rule["strong_tag"])
            profile["scores"]["momentum"] = "strong"
        elif latest_value < rule["weak_threshold"]:
            profile["tags"].append(rule["weak_tag"])
            profile["scores"]["momentum"] = "weak"
        else:
            profile["scores"]["momentum"] = "neutral"

        return profile

    def _profile_market_sentiment(self, stock_data: pd.DataFrame, profile: dict) -> dict:
        """根据CCI指标分析市场情绪画像"""
        rule = self.profiling_rules["market_sentiment"]
        indicator = rule["indicator"]
        if indicator not in stock_data.columns or stock_data[indicator].dropna().empty:
            logger.warning(f"缺少或全为NaN的指标: {indicator}，无法进行市场情绪画像分析。")
            return profile

        latest_value = stock_data[indicator].iloc[-1]

        if pd.notna(latest_value) and latest_value > rule["overbought_threshold"]:
            profile["tags"].append(rule["overbought_tag"])
            profile["scores"]["sentiment"] = "overbought"
        elif latest_value < rule["oversold_threshold"]:
            profile["tags"].append(rule["oversold_tag"])
            profile["scores"]["sentiment"] = "oversold"
        else:
            profile["scores"]["sentiment"] = "neutral"

        return profile

    def generate_profile(self, stock_data: pd.DataFrame) -> dict:
        """为单个股票生成动态画像。

        :param stock_data: 包含该股票所有已计算因子的DataFrame。
        :return: 一个包含画像标签和分数的字典。
        """
        if stock_data.empty:
            logger.warning("输入数据为空，无法生成股票画像。")
            return {}

        profile: dict[str, list[str] | dict[str, float]] = {"tags": [], "scores": {}}
        profile = self._profile_volatility(stock_data, profile)
        profile = self._profile_trend_strength(stock_data, profile)
        profile = self._profile_momentum(stock_data, profile)
        profile = self._profile_market_sentiment(stock_data, profile)

        logger.info(f"成功为股票生成画像，标签: {profile['tags']}")
        return profile
