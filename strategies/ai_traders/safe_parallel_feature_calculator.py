"""安全的并行特征计算器（稳健版）

文件路径: strategies/ai_traders/safe_parallel_feature_calculator.py
文件名: safe_parallel_feature_calculator.py
主要功能/职责: 为 strategies.ai_traders 内部特征工程提供稳健的并行计算工具（可降级为顺序执行）。
约束: 不导入 zinfra/zcore/zservices/config 等上层包（满足 import-linter Training Layer Boundaries）。

特点：
- 2进程并行计算，降低资源压力
- 使用loky后端（比multiprocessing更稳定）
- 分块处理，避免内存峰值
- 失败时优雅降级到顺序执行
- 完整的错误处理和进度监控
"""

import json
import logging
import multiprocessing
import time
from pathlib import Path
from typing import Any, Callable, Dict, List

import pandas as pd

try:
    from joblib import Parallel, delayed

    HAS_JOBLIB = True
except ImportError:
    HAS_JOBLIB = False
    logging.warning("joblib未安装，并行特征计算功能将被禁用。建议: pip install joblib")

try:
    import psutil

    HAS_PSUTIL = True
except ImportError:
    HAS_PSUTIL = False

logger = logging.getLogger(__name__)


class SafeParallelFeatureCalculator:
    """安全的并行特征计算器（稳健版）

    示例用法：
    ```python
    calculator = SafeParallelFeatureCalculator()
    feature_configs = [
        {'type': 'rolling', 'params': {'columns': ['close'], 'windows': [5, 20]}},
        {'type': 'lag', 'params': {'columns': ['volume'], 'lags': [1, 5]}}
    ]
    results = calculator.calculate_features_parallel(
        data_list=list_of_dataframes,
        feature_configs=feature_configs,
        feature_func=your_feature_function
    )
    ```
    """

    def __init__(self, config_path: str | None = None):
        """初始化并行特征计算器

        Args:
            config_path: 配置文件路径，默认使用 config/training_performance_config.json
        """
        # 加载配置
        if config_path is None:
            # strategies.ai_traders 禁止 import config；这里用工作目录相对路径读取配置文件。
            # 容器内默认工作目录为 /app（仓库根目录），因此该路径稳定。
            config_path = str(Path("config") / "training_performance_config.json")

        self.config = self._load_config(config_path)

        # 特征计算配置
        self.parallel_enabled = self.config.get("feature_engineering", {}).get(
            "parallel_enabled", True
        )

        # 获取CPU核心数，取最小值（配置值, CPU核心数/2）
        available_cores = multiprocessing.cpu_count()
        config_workers = self.config.get("feature_engineering", {}).get("max_workers", 2)
        self.max_workers = min(config_workers, max(1, available_cores // 2))

        self.backend = self.config.get("feature_engineering", {}).get("backend", "loky")
        self.chunk_size = self.config.get("feature_engineering", {}).get("chunk_size", 10)
        self.timeout = self.config.get("feature_engineering", {}).get("timeout_seconds", 120)
        self.fallback = self.config.get("feature_engineering", {}).get(
            "fallback_to_sequential", True
        )
        self.verbose = self.config.get("feature_engineering", {}).get("verbose_level", 10)

        # 资源限制配置
        self.cpu_limit = self.config.get("resource_limits", {}).get("max_cpu_percent", 70)
        self.mem_limit = self.config.get("resource_limits", {}).get("max_memory_percent", 60)

        # 统计信息
        self.stats = {
            "total_calculated": 0,
            "success_count": 0,
            "failed_count": 0,
            "parallel_chunks": 0,
            "sequential_fallbacks": 0,
            "total_time_seconds": 0,
        }

        logger.info(
            f"初始化并行特征计算器：{self.max_workers}进程"
            f"（总核心数：{available_cores}），后端：{self.backend}"
        )

    def _load_config(self, config_path: Path) -> dict:
        """加载配置文件"""
        try:
            if config_path.exists():
                with open(config_path, "r", encoding="utf-8") as f:
                    return json.load(f)
            else:
                logger.warning(f"配置文件不存在: {config_path}，使用默认配置")
                return {}
        except Exception as e:
            logger.error(f"加载配置文件失败: {e}，使用默认配置")
            return {}

    def calculate_features_parallel(
        self, data_list: List[pd.DataFrame], feature_configs: List[Dict], feature_func: Callable
    ) -> List[pd.DataFrame]:
        """并行计算特征（主入口）

        Args:
            data_list: DataFrame列表（每个代表一只股票）
            feature_configs: 特征配置列表
            feature_func: 特征计算函数，签名为 func(data, configs) -> pd.DataFrame

        Returns:
            计算完特征的DataFrame列表
        """
        if not HAS_JOBLIB:
            logger.warning("joblib未安装，使用顺序计算")
            return self._calculate_sequential(data_list, feature_configs, feature_func)

        start_time = time.time()
        logger.info(
            f"开始特征计算：{len(data_list)}个数据集，"
            f"并行模式={'启用' if self.parallel_enabled else '禁用'}"
        )

        # 检查是否启用并行
        if not self.parallel_enabled:
            logger.info("并行已禁用，使用顺序计算")
            results = self._calculate_sequential(data_list, feature_configs, feature_func)
            self._update_stats(time.time() - start_time, len(results), 0)
            return results

        # 检查资源是否允许并行
        if not self._can_run_parallel():
            logger.warning("资源不足，回退到顺序计算")
            self.stats["sequential_fallbacks"] += 1
            results = self._calculate_sequential(data_list, feature_configs, feature_func)
            self._update_stats(time.time() - start_time, len(results), 0)
            return results

        # 分块并行计算
        all_results = []
        failed_count = 0

        for i in range(0, len(data_list), self.chunk_size):
            chunk_data = data_list[i : i + self.chunk_size]
            chunk_num = i // self.chunk_size + 1
            total_chunks = (len(data_list) + self.chunk_size - 1) // self.chunk_size

            logger.info(f"处理分块 {chunk_num}/{total_chunks}：{len(chunk_data)}个数据集")

            chunk_results, chunk_failed = self._calculate_chunk(
                chunk_data, feature_configs, feature_func
            )
            all_results.extend(chunk_results)
            failed_count += chunk_failed

        # 更新统计
        elapsed_time = time.time() - start_time
        self._update_stats(elapsed_time, len(all_results), failed_count)

        logger.info(
            f"特征计算完成：成功{len(all_results)}个，失败{failed_count}个，"
            f"耗时{elapsed_time:.2f}秒"
        )

        return all_results

    def _can_run_parallel(self) -> bool:
        """检查是否可以运行并行（资源保护）"""
        if not HAS_PSUTIL:
            return True

        try:
            cpu_percent = psutil.cpu_percent(interval=1)
            mem_percent = psutil.virtual_memory().percent

            if cpu_percent > self.cpu_limit:
                logger.warning(f"CPU使用率过高 {cpu_percent:.1f}% > {self.cpu_limit}%")
                return False

            if mem_percent > self.mem_limit:
                logger.warning(f"内存使用率过高 {mem_percent:.1f}% > {self.mem_limit}%")
                return False

            return True
        except Exception as e:
            logger.warning(f"资源检查失败: {e}，默认允许并行")
            return True

    def _calculate_chunk(
        self, data_list: List[pd.DataFrame], feature_configs: List[Dict], feature_func: Callable
    ) -> tuple[List[pd.DataFrame], int]:
        """计算单个分块（2进程并行）

        Args:
            data_list: DataFrame列表
            feature_configs: 特征配置列表
            feature_func: 特征计算函数

        Returns:
            (成功计算的DataFrame列表, 失败数量)
        """
        results = []
        failed_count = 0

        try:
            # 使用joblib并行计算（loky后端更稳定）
            computed_results = Parallel(
                n_jobs=self.max_workers,
                backend=self.backend,
                timeout=self.timeout,
                verbose=self.verbose,
            )(
                delayed(self._calculate_single)(data, feature_configs, feature_func)
                for data in data_list
            )

            # 收集结果
            for result in computed_results:
                if result is not None and not result.empty:
                    results.append(result)
                else:
                    failed_count += 1

            self.stats["parallel_chunks"] += 1

        except Exception as e:
            logger.error(f"并行特征计算失败: {e}")
            if self.fallback:
                logger.info("回退到顺序计算")
                self.stats["sequential_fallbacks"] += 1
                return self._calculate_sequential(data_list, feature_configs, feature_func), 0
            else:
                raise

        return results, failed_count

    def _calculate_single(
        self, data: pd.DataFrame, feature_configs: List[Dict], feature_func: Callable
    ) -> pd.DataFrame:
        """计算单个数据集的特征（在子进程中执行）

        Args:
            data: 单个股票的DataFrame
            feature_configs: 特征配置列表
            feature_func: 特征计算函数

        Returns:
            计算完特征的DataFrame
        """
        try:
            # 调用特征计算函数
            result = feature_func(data, feature_configs)
            return result
        except Exception as e:
            logger.debug(f"单个特征计算异常: {e}")
            raise

    def _calculate_sequential(
        self, data_list: List[pd.DataFrame], feature_configs: List[Dict], feature_func: Callable
    ) -> List[pd.DataFrame]:
        """顺序计算（降级方案）

        Args:
            data_list: DataFrame列表
            feature_configs: 特征配置列表
            feature_func: 特征计算函数

        Returns:
            计算完特征的DataFrame列表
        """
        results = []

        for i, data in enumerate(data_list):
            if i % 10 == 0:
                logger.info(f"顺序计算进度: {i}/{len(data_list)}")

            try:
                result = self._calculate_single(data, feature_configs, feature_func)
                if result is not None and not result.empty:
                    results.append(result)
            except Exception as e:
                logger.warning(f"第{i}个数据集计算失败: {e}")
                continue

        return results

    def _update_stats(self, elapsed_time: float, success: int, failed: int):
        """更新统计信息"""
        self.stats["total_calculated"] += success + failed
        self.stats["success_count"] += success
        self.stats["failed_count"] += failed
        self.stats["total_time_seconds"] += elapsed_time

    def get_stats(self) -> dict:
        """获取计算统计信息"""
        total = self.stats["total_calculated"]
        if total > 0:
            avg_time = self.stats["total_time_seconds"] / total
            success_rate = self.stats["success_count"] / total
        else:
            avg_time = 0
            success_rate = 0

        return {
            **self.stats,
            "avg_time_per_dataset": avg_time,
            "success_rate": success_rate,
        }

    def reset_stats(self):
        """重置统计信息"""
        self.stats = {
            "total_calculated": 0,
            "success_count": 0,
            "failed_count": 0,
            "parallel_chunks": 0,
            "sequential_fallbacks": 0,
            "total_time_seconds": 0,
        }


def calculate_features_for_single_stock(
    data: pd.DataFrame, feature_configs: List[Dict]
) -> pd.DataFrame:
    """为单只股票计算特征（示例函数）

    这是一个示例函数，展示如何使用FeatureEngineering工具类。
    实际使用时，可以替换为具体的特征计算逻辑。

    Args:
        data: 单只股票的DataFrame
        feature_configs: 特征配置列表

    Returns:
        计算完特征的DataFrame
    """
    from indicators import FeatureEngineering, TechnicalIndicators

    result = data.copy()

    for config in feature_configs:
        feature_type = config.get("type")
        params = config.get("params", {})

        try:
            if feature_type == "rolling":
                result = FeatureEngineering.create_rolling_features(result, **params)
            elif feature_type == "lag":
                result = FeatureEngineering.create_lag_features(result, **params)
            elif feature_type == "interaction":
                result = FeatureEngineering.create_interaction_features(result, **params)
            else:
                logger.warning(f"未知特征类型: {feature_type}")
        except Exception as e:
            logger.warning(f"特征计算失败: {feature_type}, {e}")

    return result
