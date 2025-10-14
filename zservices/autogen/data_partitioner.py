"""
数据分区器 - 基于市场环境对历史数据进行分区
功能：
1. 使用MarketEnvJudge对历史数据进行市场环境打标
2. 按环境类型创建数据子集
3. 支持增量数据更新
"""

import logging

import numpy as np
import pandas as pd

# 修复导入错误，使用延迟导入
from zservices.utils.mapping.unified_mapper import MarketEnv

logger = logging.getLogger(__name__)


class EnvironmentDataPartitioner:
    """基于市场环境的数据分区器"""

    def __init__(self, market_env_judge=None):
        """
        初始化分区器
        Args:
            market_env_judge: 市场环境判断实例,如果为None则创建默认实例
        """
        self.env_judge = market_env_judge or self._create_default_judge()
        self.partition_cache: dict[str, pd.DataFrame | dict[str, pd.DataFrame]] = {}

    def _create_default_judge(self):
        """创建默认的市场环境判断器"""
        try:
            from zcore.rules.market_state.market_env_judge import MarketEnvJudge

            return MarketEnvJudge()
        except ImportError:
            # 如果无法导入，返回None或创建模拟实例
            return None

    def partition_by_environment(
        self,
        data: pd.DataFrame,
        symbol: str = "000001.SH",
        cache_enabled: bool = True,
    ) -> dict[str, pd.DataFrame]:
        """
        按市场环境对数据进行分区
        Args:
            data: 历史行情数据,需包含OHLCV
            symbol: 股票代码,用于市场环境判断
            cache_enabled: 是否启用缓存
        Returns:
            Dict[str, pd.DataFrame]: 按环境类型分区的数据映射
                键为环境类型字符串,值为对应的数据子集
        """
        if data.empty:
            logger.warning("输入数据为空,返回空分区")
            return {}

        # 检查缓存
        cache_key = f"{symbol}_{len(data)}_{hash(str(data.index[-1]))}"
        if cache_enabled and cache_key in self.partition_cache:
            logger.info(f"使用缓存的环境分区数据: {cache_key}")
            cached_result = self.partition_cache[cache_key]
            # 确保返回类型正确
            if isinstance(cached_result, dict):
                # 检查字典中的值是否都是DataFrame
                if all(isinstance(v, pd.DataFrame) for v in cached_result.values()):
                    return cached_result  # type: ignore
            return {}

        try:
            # 为数据添加市场环境标签
            labeled_data = self._add_environment_labels(data, symbol)

            # 按环境类型分区
            partitions: dict[str, pd.DataFrame] = {}
            for env_type in MarketEnv:
                env_data = labeled_data[labeled_data["market_env"] == env_type.value]
                if not env_data.empty:
                    # 确保返回的是DataFrame而不是Series
                    cleaned_data = env_data.drop(columns=["market_env"])
                    if isinstance(cleaned_data, pd.DataFrame):
                        partitions[env_type.value] = cleaned_data
                        logger.debug(f"环境 {env_type.value}: {len(env_data)} 条记录")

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
            # 构建当前时间点的历史市场环境数据
            current_data = data[data.index <= idx]
            if len(current_data) >= 20:  # 确保有足够的历史数据
                try:
                    # 使用MarketEnvJudge判断当前环境
                    # 将DataFrame转换为numpy数组并取OHLC
                    if self.env_judge is not None:
                        # 使用numpy.asarray替代.values和.to_numpy()来避免类型错误
                        market_array = np.asarray(current_data[["open", "high", "low", "close"]])
                        result = self.env_judge.predict_state(market_array)
                        market_state = result["state"]
                        env_labels.append(market_state)
                    else:
                        env_labels.append(MarketEnv.NEUTRAL.value)
                except Exception as e:
                    logger.warning(f"环境判断失败 {idx}: {e}")
                    env_labels.append(MarketEnv.NEUTRAL.value)
            else:
                env_labels.append(MarketEnv.NEUTRAL.value)

        labeled_data["market_env"] = env_labels
        return labeled_data

    def get_partition_summary(self, partitions: dict[str, pd.DataFrame]) -> dict[str, int]:
        """获取分区统计信息"""
        return {env: len(data) for env, data in partitions.items()}

    def validate_partitions(self, partitions: dict[str, pd.DataFrame]) -> bool:
        """验证分区有效性"""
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

        logger.info(f"分区验证通过,总记录数: {total_records}")
        return True
