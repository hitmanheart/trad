import pandas as pd

from core.logging.log_config import get_logger

logger = get_logger(__name__)


def analyze_concept_heat(concept_data: pd.DataFrame) -> pd.DataFrame:
    """
    分析概念板块热度
    :param concept_data: 概念板块数据
    :return: 按热度排序的概念板块DataFrame
    """
    try:
        required_columns = ["trade_date", "pct_chg"]
        volume_col = "volume" if "volume" in concept_data.columns else "vol"

        if volume_col not in ["volume", "vol"]:
            logger.error("Concept data must contain 'vol' or 'volume' column")
            return concept_data

        for col in required_columns:
            if col not in concept_data.columns:
                logger.error(f"Concept data must contain '{col}' column")
                return concept_data

        # 计算概念板块热度得分 (结合涨跌幅和成交量)
        concept_data["vol_rank"] = concept_data.groupby("trade_date")[volume_col].rank(pct=True)
        concept_data["heat_score"] = concept_data["pct_chg"] * concept_data["vol_rank"]

        # 按日期和热度得分排序
        concept_data["heat_rank"] = concept_data.groupby("trade_date")["heat_score"].rank(
            ascending=False
        )

        # 定义热度等级
        def assign_heat_level(series):
            bins = [0, series.quantile(0.2), series.quantile(0.5), series.quantile(1.0)]
            labels = ["high", "medium", "low"]
            return pd.cut(series, bins=bins, labels=labels, include_lowest=True)

        concept_data["heat_level"] = concept_data.groupby("trade_date")["heat_rank"].transform(
            assign_heat_level
        )

        latest_date = concept_data["trade_date"].max()
        n_concepts = concept_data["concept_name"].nunique()
        logger.info(f"Analyzed heat for {n_concepts} concepts on {latest_date}")
        return concept_data

    except Exception as e:
        logger.error(f"Failed to analyze concept heat: {e}")
        return concept_data


def predict_concept_trend(concept_data: pd.DataFrame, lookback_period: int = 20) -> pd.DataFrame:
    """
    预测概念板块趋势
    :param concept_data: 概念板块历史数据
    :param lookback_period: 回溯周期
    :return: 包含趋势预测的概念板块DataFrame
    """
    try:
        if "close" not in concept_data.columns or "concept_name" not in concept_data.columns:
            logger.error("Concept data must contain 'close' and 'concept_name' columns")
            return concept_data

        # 按概念和日期排序
        concept_data = concept_data.sort_values(by=["concept_name", "trade_date"])

        # 计算移动平均线
        concept_data["ma_short"] = (
            concept_data.groupby("concept_name")["close"]
            .rolling(window=5, min_periods=1)
            .mean()
            .reset_index(level=0, drop=True)
        )
        concept_data["ma_long"] = (
            concept_data.groupby("concept_name")["close"]
            .rolling(window=lookback_period, min_periods=1)
            .mean()
            .reset_index(level=0, drop=True)
        )

        # 计算MACD
        ema12 = concept_data.groupby("concept_name")["close"].ewm(span=12, adjust=False).mean()
        ema26 = concept_data.groupby("concept_name")["close"].ewm(span=26, adjust=False).mean()
        concept_data["dif"] = (ema12 - ema26).reset_index(level=0, drop=True)
        concept_data["dea"] = (
            concept_data.groupby("concept_name")["dif"]
            .ewm(span=9, adjust=False)
            .mean()
            .reset_index(level=0, drop=True)
        )
        concept_data["macd"] = (concept_data["dif"] - concept_data["dea"]) * 2

        # 综合判断趋势
        concept_data["trend"] = "neutral"
        concept_data.loc[
            (concept_data["ma_short"] > concept_data["ma_long"]) & (concept_data["macd"] > 0),
            "trend",
        ] = "up"
        concept_data.loc[
            (concept_data["ma_short"] < concept_data["ma_long"]) & (concept_data["macd"] < 0),
            "trend",
        ] = "down"

        logger.info(f"Predicted trends for {concept_data['concept_name'].nunique()} concepts")
        return concept_data
    except Exception as e:
        logger.error(f"Failed to predict concept trend: {e}")
        return concept_data


def analyze_market_environment(index_data: pd.DataFrame, concept_data: pd.DataFrame = None) -> dict:
    """
    分析市场环境类型概率分布
    :param index_data: 指数数据
    :param concept_data: 概念板块数据 (可选)
    :return: 各市场环境类型的概率分布
    """
    fallback_types = ["trend_up", "trend_down", "volatile", "range_bound", "unknown"]
    default_prob = {env: 1 / len(fallback_types) for env in fallback_types}

    try:
        if index_data.empty:
            return default_prob

        # 计算趋势强度 (例如，使用短期和长期均线的关系)
        ma5 = index_data["close"].rolling(window=5).mean().iloc[-1]
        ma20 = index_data["close"].rolling(window=20).mean().iloc[-1]
        trend_strength = (ma5 - ma20) / ma20 * 100  # 百分比形式

        # 计算波动性 (例如，使用最近N天的标准差)
        volatility = index_data["pct_chg"].rolling(window=20).std().iloc[-1]

        # 计算概念板块热度特征
        avg_heat = 0
        if concept_data is not None and not concept_data.empty:
            if "heat_score" in concept_data.columns:
                avg_heat = concept_data.groupby("trade_date")["heat_score"].mean().iloc[-1]

        # 基于规则估算概率
        env_probabilities = {
            "trend_up": max(0, min(1, (trend_strength + 1) / 4)),
            "trend_down": max(0, min(1, (-trend_strength + 1) / 4)),
            "volatile": max(0, min(1, (volatility - 0.1) / 0.2)),
            "range_bound": max(0, min(1, (0.3 - volatility) / 0.2 - avg_heat * 0.1)),
            "unknown": 0.1,  # 保留一个小的未知概率
        }

        # 归一化概率
        total_prob = sum(env_probabilities.values())
        if total_prob > 0:
            env_probabilities = {k: v / total_prob for k, v in env_probabilities.items()}
        else:
            return default_prob

        logger.info(f"Market environment probabilities: {env_probabilities}")
        return env_probabilities

    except Exception as e:
        logger.error(f"Failed to analyze market environment: {e}")
        return default_prob
