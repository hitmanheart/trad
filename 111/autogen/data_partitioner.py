"""
环境数据分区器 - 基于MarketEnvJudge的历史数据分区功能

功能：
1. 利用MarketEnvJudge对历史数据进行市场环境打标
2. 按环境类型创建数据子集
3. 支持增量数据更新
"""

import logging

from typing import Dict, Optional

import pandas as pd

from core.market_env_judge import MarketEnvJudge
from strategies.market_env_judge import MarketEnv

logger = logging.getLogger(__name__)


class EnvironmentDataPartitioner:
    """基于市场环境的数据分区器"""

    def __init__(self, market_env_judge: Optional[MarketEnvJudge] = None):
        """
        初始化分区器

        Args:
            market_env_judge: 市场环境判断器实例，如为None则创建默认实例
        """
        self.env_judge = market_env_judge or MarketEnvJudge()
        self.partition_cache: Dict[str, pd.DataFrame] = {}

    def partition_by_environment(
        self,
        data: pd.DataFrame,
        symbol: str = "000001.SH",
        cache_enabled: bool = True,
    ) -> Dict[str, pd.DataFrame]:
        """
        按市场环境对数据进行分区

        Args:
            data: 历史行情数据，需包含OHLCV列
            symbol: 股票代码，用于市场环境判断
            cache_enabled: 是否启用缓存

        Returns:
            Dict[str, pd.DataFrame]: 按环境类型分区的数据映射
            键为环境类型字符串，值为对应的数据子集
        """
        if data.empty:
            logger.warning("输入数据为空，返回空分区")
            return {}

        # 检查缓存
        cache_key = f"{symbol}_{len(data)}_{hash(str(data.index[-1]))}"
        if cache_enabled and cache_key in self.partition_cache:
            logger.info(f"使用缓存的环境分区数据: {cache_key}")
            return self.partition_cache[cache_key]

        try:
            # 为数据添加市场环境标签
            labeled_data = self._add_environment_labels(data, symbol)

            # 按环境类型分区
            partitions = {}
            for env_type in MarketEnv:
                env_data = labeled_data[labeled_data["market_env"] == env_type.value]
                if not env_data.empty:
                    partitions[env_type.value] = env_data.drop(columns=["market_env"])
                    logger.info(f"环境 {env_type.value}: {len(env_data)} 条记录")

            # 缓存结果
            if cache_enabled:
                self.partition_cache[cache_key] = partitions

            return partitions
        except Exception as e:
            logger.error(f"数据分区失败: {e}")
            raise

    def _add_environment_labels(self, data: pd.DataFrame, symbol: str) -> pd.DataFrame:
        """为数据添加市场环境标签"""
        labeled_data = data.copy()
        env_labels = []
        for idx, _row in data.iterrows():
            # 构建当前日期的市场环境数据
            current_data = data[data.index <= idx]
            if len(current_data) >= 20:  # 确保有足够的历史数据
                try:
                    # 使用MarketEnvJudge判断当前环境
                    # 将DataFrame转换为numpy数组，取OHLC列
                    market_array = current_data[['open', 'high', 'low', 'close']].values
                    result = self.env_judge.predict_state(market_array)
                    market_state = result['state']
                    env_labels.append(market_state)
                except Exception as e:
                    logger.warning(f"环境判断失败于 {idx}: {e}")
                    env_labels.append(MarketEnv.NEUTRAL.value)
            else:
                env_labels.append(MarketEnv.NEUTRAL.value)

        labeled_data["market_env"] = env_labels
        return labeled_data

    def get_partition_summary(self, partitions: Dict[str, pd.DataFrame]) -> Dict[str, int]:
        """获取分区统计摘要"""
        return {env: len(data) for env, data in partitions.items()}

    def validate_partitions(self, partitions: Dict[str, pd.DataFrame]) -> bool:
        """验证分区的有效性"""
        if not partitions:
            logger.error("分区结果为空")
            return False

        total_records = sum(len(data) for data in partitions.values())
        if total_records == 0:
            logger.error("所有分区均无数据")
            return False

        # 检查数据完整性
        for env, data in partitions.items():
            if data.empty:
                logger.warning(f"环境 {env} 分区为空")

        logger.info(f"分区验证通过，总记录数: {total_records}")
        return True
