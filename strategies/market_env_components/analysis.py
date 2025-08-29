import numpy as np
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
        # 检查必要的列是否存在，支持volume和vol两种字段名
        volume_col = None
        if "vol" in concept_data.columns:
            volume_col = "vol"
        elif "volume" in concept_data.columns:
            volume_col = "volume"
        else:
            logger.error("Concept data must contain 'vol' or 'volume' column")
            return concept_data

        required_columns = ["concept_name", "pct_chg"]
        for col in required_columns:
            if col not in concept_data.columns:
                logger.error(f"Concept data must contain '{col}' column")
                return concept_data

        # 计算概念板块热度得分 (结合涨跌幅和成交量)
        concept_data["vol_rank"] = concept_data.groupby("trade_date")[volume_col].rank(pct=True)
        concept_data["heat_score"] = concept_data["pct_chg"] * concept_data["vol_rank"]

        # 按日期和热度得分排序
        concept_data = concept_data.sort_values(["trade_date", "heat_score"], ascending=[False, False])

        # 按日期添加热度排名和等级
        concept_data["heat_rank"] = concept_data.groupby("trade_date")["heat_score"].rank(
            ascending=False, method="first"
        )
        concept_data["heat_level"] = concept_data.groupby("trade_date")["heat_rank"].transform(
            lambda x: pd.cut(x, bins=[0, len(x) * 0.2, len(x) * 0.5, len(x)], labels=["high", "medium", "low"])
        )

        latest_date = concept_data["trade_date"].max()
        n_concepts = len(concept_data[concept_data["trade_date"] == latest_date])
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
        # 检查必要的列是否存在
        if "close" not in concept_data.columns:
            logger.error("Concept data must contain 'close' column")
            return concept_data

        # 按概念和日期排序
        concept_data = concept_data.sort_values(["concept_name", "trade_date"])

        # 计算移动平均线
        concept_data["ma_short"] = (
            concept_data.groupby("concept_name")["close"].rolling(window=5).mean().reset_index(level=0, drop=True)
        )
        concept_data["ma_long"] = (
            concept_data.groupby("concept_name")["close"]
            .rolling(window=lookback_period)
            .mean()
            .reset_index(level=0, drop=True)
        )

        # 计算MACD
        concept_data["ema12"] = (
            concept_data.groupby("concept_name")["close"]
            .ewm(span=12, adjust=False)
            .mean()
            .reset_index(level=0, drop=True)
        )
        concept_data["ema26"] = (
            concept_data.groupby("concept_name")["close"]
            .ewm(span=26, adjust=False)
            .mean()
            .reset_index(level=0, drop=True)
        )
        concept_data["dif"] = concept_data["ema12"] - concept_data["ema26"]
        concept_data["dea"] = (
            concept_data.groupby("concept_name")["dif"].ewm(span=9, adjust=False).mean().reset_index(level=0, drop=True)
        )
        concept_data["macd"] = (concept_data["dif"] - concept_data["dea"]) * 2

        # 综合判断趋势
        concept_data["trend"] = "neutral"
        concept_data.loc[(concept_data["ma_short"] > concept_data["ma_long"]) & (concept_data["macd"] > 0), "trend"] = (
            "up"
        )
        concept_data.loc[(concept_data["ma_short"] < concept_data["ma_long"]) & (concept_data["macd"] < 0), "trend"] = (
            "down"
        )

        logger.info(f"Predicted trends for {concept_data['concept_name'].nunique()} concepts")
        return concept_data
    except Exception as e:
        logger.error(f"Failed to predict concept trend: {e}")
        return concept_data


def analyze_market_environment(index_data: pd.DataFrame, concept_data: pd.DataFrame, environment_types=None) -> dict:
    """
    分析市场环境类型概率分布
    :param index_data: 指数数据
    :param concept_data: 概念板块数据
    :param environment_types: 环境类型列表（用于异常回退）
    :return: 各市场环境类型的概率分布
    """
    try:
        # 计算指数价格变化率
        returns = index_data["close"].pct_change().dropna()

        # 计算趋势强度
        trend_strength = np.mean(returns) / (np.std(returns) + 1e-8) * np.sqrt(len(returns))

        # 计算波动性
        volatility = np.std(returns) * np.sqrt(252)  # 年化波动率

        # 计算概念板块热度特征
        if concept_data is not None and not concept_data.empty:
            concept_heat = analyze_concept_heat(concept_data)
            latest_heat = concept_heat[concept_heat["trade_date"] == concept_heat["trade_date"].max()]
            avg_heat = latest_heat["heat_score"].mean()
            high_heat_ratio = len(latest_heat[latest_heat["heat_level"] == "high"]) / max(len(latest_heat), 1)
        else:
            avg_heat = 0
            high_heat_ratio = 0

        # 确定市场环境概率
        env_probabilities = {
            "trend_up": max(0, min(1, (trend_strength + 1) / 4 + high_heat_ratio * 0.2)),
            "trend_down": max(0, min(1, (-trend_strength + 1) / 4)),
            "volatile": max(0, min(1, (volatility - 0.1) / 0.2)),
            "range_bound": max(0, min(1, (0.3 - volatility) / 0.2 - avg_heat * 0.1)),
        }

        # 归一化概率
        total = sum(env_probabilities.values())
        if total > 0:
            env_probabilities = {k: v / total for k, v in env_probabilities.items()}
        else:
            env_probabilities = dict.fromkeys(env_probabilities, 0.25)

        # 添加未知类型概率
        env_probabilities["unknown"] = 0.1
        total = sum(env_probabilities.values())
        env_probabilities = {k: v / total for k, v in env_probabilities.items()}

        logger.info(f"Market environment probabilities: {env_probabilities}")
        return env_probabilities
    except Exception as e:
        logger.error(f"Failed to analyze market environment: {e}")
        fallback_types = environment_types or [
            "trend_up",
            "trend_down",
            "volatile",
            "range_bound",
            "unknown",
        ]
        return {env: 1 / len(fallback_types) for env in fallback_types}
