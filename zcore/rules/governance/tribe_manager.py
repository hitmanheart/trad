"""部落管理器 (Tribe Manager)
负责管理AI交易员部落的环境分区和性能追踪
"""

import logging
from collections import defaultdict
from datetime import datetime
from typing import Any

import pandas as pd

from config.unified_config_v2 import UnifiedConfigManagerV2
from share.types.business_types import TraderType
from share.types.market_environment_types import MarketEnvironment
from zinfra.base.unified_base_manager import UnifiedManager as UnifiedBaseManager

logger = logging.getLogger(__name__)
TRIBE_MANAGER_RECOVERABLE_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)


class TribeManager(UnifiedBaseManager):
    """部落管理器

    职责：
    1. 管理不同TraderType的部落
    2. 支持环境分区的部落创建和管理
    3. 追踪部落在不同环境下的性能表现
    4. 提供部落性能分析和优化建议
    """

    def __init__(self, config_manager: UnifiedConfigManagerV2 | None = None):
        """初始化部落管理器"""
        super().__init__("tribe_manager", config_manager=config_manager)

        # 部落数据结构
        self._tribes: dict[str, dict[str, Any]] = {}  # tribe_id -> tribe_info
        # (trader_type, env) -> tribe_id
        self._environment_tribes: dict[tuple[TraderType, MarketEnvironment], str] = {}
        # tribe_id -> performance_data
        self._tribe_performance: dict[str, dict[str, Any]] = defaultdict(dict)
        self._tribe_strategies: dict[str, list[Any]] = defaultdict(list)  # tribe_id -> strategies

        # 性能历史记录
        self._performance_history: dict[str, list[dict[str, Any]]] = defaultdict(
            list,
        )  # tribe_id -> history

        # 环境性能统计
        self._env_performance_cache: dict[
            TraderType,
            dict[MarketEnvironment, dict[str, Any]],
        ] = defaultdict(dict)
        self._cache_timestamp: datetime | None = None

        self.logger.info("部落管理器初始化完成: %s", self._name)

    def _on_config_updated(self, config_updates: dict[str, Any]) -> None:
        """配置更新回调

        当配置发生变化时，更新部落管理器的相关设置

        Args:
            config_updates: 更新的配置项

        """
        self.logger.info("部落管理器配置已更新: %s", config_updates)

        # 清除性能缓存，强制重新计算
        if any(key.startswith("performance") for key in config_updates):
            self._env_performance_cache.clear()
            self._cache_timestamp = None
            self.logger.info("性能缓存已清除，将重新计算")

    def _perform_health_check(self) -> dict[str, Any]:
        """执行部落管理器特定的健康检查

        Returns:
            健康检查结果字典

        """
        try:
            health_info = {
                "total_tribes": len(self._tribes),
                "environment_tribes": len(self._environment_tribes),
                "performance_records": len(self._tribe_performance),
                "cache_status": "valid" if self._cache_timestamp else "empty",
            }

            # 检查数据一致性
            if len(self._tribes) != len(self._environment_tribes):
                health_info["warning"] = "部落数据不一致"

            return health_info
        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            return {"error": f"健康检查失败: {e!s}"}

    def _validate_config_impl(self) -> None:
        """配置验证的具体实现

        验证部落管理器的配置参数是否有效
        """
        config = self.get_config()

        # 验证缓存超时时间
        cache_timeout = config.get("cache_timeout", 300)
        if not isinstance(cache_timeout, int) or cache_timeout <= 0:
            raise ValueError(f"cache_timeout必须是正整数，当前值: {cache_timeout}")

        # 验证性能计算配置
        perf_config = config.get("performance_calculation", {})
        if not isinstance(perf_config, dict):
            raise ValueError("performance_calculation必须是字典类型")

        # 验证窗口大小参数
        for window_key in ["stability_window", "trend_window"]:
            window_value = perf_config.get(window_key, 5)
            if not isinstance(window_value, int) or window_value <= 0:
                raise ValueError(f"{window_key}必须是正整数，当前值: {window_value}")

    def _get_default_config(self) -> dict[str, Any]:
        """获取默认配置"""
        return {
            "cache_timeout": 300,  # 缓存超时时间（秒）
            "max_fitness_history": 100,  # 最大适应度历史记录数
            "performance_calculation": {
                "stability_window": 10,  # 稳定性计算窗口
                "trend_window": 5,  # 趋势计算窗口
            },
        }

    def _initialize(self, **kwargs) -> None:
        """执行子类特定的初始化"""
        # 初始化完成，所有数据结构已在__init__中设置

    def create_environment_specific_tribe(
        self, trader_type: TraderType, env_tag: MarketEnvironment
    ) -> str:
        """创建环境特定部落

        Args:
            trader_type: 交易员类型
            env_tag: 市场环境标签

        Returns:
            str: 部落ID

        """
        try:
            # 生成部落ID
            tribe_id = (
                f"{trader_type.value}_{env_tag.value}_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
            )

            # 检查是否已存在相同的环境特定部落
            existing_tribe_id = self._environment_tribes.get((trader_type, env_tag))
            if existing_tribe_id and existing_tribe_id in self._tribes:
                self.logger.info("环境特定部落已存在: %s", existing_tribe_id)
                return existing_tribe_id

            # 创建部落信息
            tribe_info = {
                "tribe_id": tribe_id,
                "trader_type": trader_type,
                "environment": env_tag,
                "created_at": datetime.now(),
                "status": "active",
                "population_size": 0,
                "generation": 0,
                "metadata": {
                    "description": f"{trader_type.value}交易员在{env_tag.value}环境下的专门部落",
                    "specialization": f"针对{env_tag.value}环境优化",
                    "adaptation_level": "environment_specific",
                },
            }

            # 注册部落
            self._tribes[tribe_id] = tribe_info
            self._environment_tribes[(trader_type, env_tag)] = tribe_id

            # 初始化性能数据
            self._tribe_performance[tribe_id] = {
                "fitness_history": [],
                "best_fitness": 0.0,
                "average_fitness": 0.0,
                "stability_score": 0.0,
                "adaptation_score": 0.0,
                "environment_match_score": 0.0,
            }

            self.logger.info(
                "创建环境特定部落成功: %s (%s -> %s)",
                tribe_id,
                trader_type.value,
                env_tag.value,
            )
            return tribe_id

        except TRIBE_MANAGER_RECOVERABLE_EXCEPTIONS as e:
            self.logger.error("创建环境特定部落失败: %s", e)
            raise

    def get_tribe_performance_by_environment(
        self,
        trader_type: TraderType,
    ) -> dict[MarketEnvironment, dict[str, Any]]:
        """获取按环境分类的部落性能

        Args:
            trader_type: 交易员类型

        Returns:
            Dict[MarketEnvironment, Dict[str, Any]]: 环境 -> 性能数据的映射

        """
        try:
            # 检查缓存是否有效
            if self._is_performance_cache_valid(trader_type):
                return self._env_performance_cache[trader_type]

            # 重新计算环境性能
            env_performance = {}

            for env_tag in MarketEnvironment:
                tribe_id = self._environment_tribes.get((trader_type, env_tag))

                if tribe_id and tribe_id in self._tribes:
                    # 获取部落性能数据
                    performance_data = self._tribe_performance.get(tribe_id, {})
                    tribe_info = self._tribes[tribe_id]

                    env_performance[env_tag] = {
                        "tribe_id": tribe_id,
                        "tribe_status": tribe_info.get("status", "unknown"),
                        "population_size": tribe_info.get("population_size", 0),
                        "generation": tribe_info.get("generation", 0),
                        "created_at": tribe_info.get("created_at"),
                        "performance_metrics": {
                            "best_fitness": performance_data.get("best_fitness", 0.0),
                            "average_fitness": performance_data.get("average_fitness", 0.0),
                            "stability_score": performance_data.get("stability_score", 0.0),
                            "adaptation_score": performance_data.get("adaptation_score", 0.0),
                            "environment_match_score": performance_data.get(
                                "environment_match_score",
                                0.0,
                            ),
                            "fitness_trend": self._calculate_fitness_trend(
                                performance_data.get("fitness_history", []),
                            ),
                            "performance_rank": self._calculate_performance_rank(
                                trader_type,
                                env_tag,
                            ),
                        },
                        "strategy_count": len(self._tribe_strategies.get(tribe_id, [])),
                        "last_updated": datetime.now(),
                    }
                else:
                    # 环境下没有对应部落
                    env_performance[env_tag] = {
                        "tribe_id": None,
                        "tribe_status": "not_created",
                        "population_size": 0,
                        "generation": 0,
                        "created_at": None,
                        "performance_metrics": {
                            "best_fitness": 0.0,
                            "average_fitness": 0.0,
                            "stability_score": 0.0,
                            "adaptation_score": 0.0,
                            "environment_match_score": 0.0,
                            "fitness_trend": "no_data",
                            "performance_rank": "unranked",
                        },
                        "strategy_count": 0,
                        "last_updated": datetime.now(),
                    }

            # 更新缓存
            self._env_performance_cache[trader_type] = env_performance
            self._cache_timestamp = datetime.now()

            self.logger.info(
                "获取部落环境性能完成: %s (%s 个环境)",
                trader_type.value,
                len(env_performance),
            )
            return env_performance

        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.error("获取部落环境性能失败: %s", e)
            return {}

    def update_tribe_fitness_performance(
        self,
        tribe_id: str,
        fitness_scores: list[float],
        generation: int,
        additional_metrics: dict[str, Any] | None = None,
    ) -> bool:
        """更新部落适应度性能数据

        Args:
            tribe_id: 部落ID
            fitness_scores: 适应度分数列表
            generation: 当前代数
            additional_metrics: 额外的性能指标

        Returns:
            bool: 更新是否成功

        """
        try:
            if tribe_id not in self._tribes:
                self.logger.warning("部落不存在: %s", tribe_id)
                return False

            if not fitness_scores:
                self.logger.warning("适应度分数为空: %s", tribe_id)
                return False

            # 计算基础性能指标
            best_fitness = max(fitness_scores)
            average_fitness = sum(fitness_scores) / len(fitness_scores)
            fitness_std = pd.Series(fitness_scores).std() if len(fitness_scores) > 1 else 0.0

            # 更新性能数据
            performance_data = self._tribe_performance[tribe_id]
            performance_data["fitness_history"].append(
                {
                    "generation": generation,
                    "best_fitness": best_fitness,
                    "average_fitness": average_fitness,
                    "fitness_std": fitness_std,
                    "timestamp": datetime.now(),
                }
            )

            performance_data["best_fitness"] = max(performance_data["best_fitness"], best_fitness)
            performance_data["average_fitness"] = average_fitness
            performance_data["stability_score"] = self._calculate_stability_score(
                performance_data["fitness_history"],
            )

            # 添加额外指标
            if additional_metrics:
                performance_data.update(additional_metrics)

            # 更新部落代数
            self._tribes[tribe_id]["generation"] = generation

            # 清理缓存
            self._invalidate_performance_cache()

            self.logger.debug(
                "更新部落性能成功: %s (代数: %s, 最佳适应度: %.4f)",
                tribe_id,
                generation,
                best_fitness,
            )
            return True

        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.error("更新部落性能失败: %s", e)
            return False

    def list_tribes_by_trader_type(self, trader_type: TraderType) -> list[str]:
        """获取指定交易员类型的所有部落ID"""
        return [
            tribe_id
            for tribe_id, tribe_info in self._tribes.items()
            if tribe_info.get("trader_type") == trader_type
        ]

    def _is_performance_cache_valid(self, trader_type: TraderType) -> bool:
        """检查性能缓存是否有效"""
        if not self._cache_timestamp:
            return False

        # 缓存有效期5分钟
        cache_age = (datetime.now() - self._cache_timestamp).total_seconds()
        return cache_age < 300 and trader_type in self._env_performance_cache

    def _invalidate_performance_cache(self):
        """使性能缓存失效"""
        self._env_performance_cache.clear()
        self._cache_timestamp = None

    def _calculate_fitness_trend(self, fitness_history: list[dict[str, Any]]) -> str:
        """计算适应度趋势"""
        if len(fitness_history) < 2:
            return "insufficient_data"

        recent_fitness = [h["average_fitness"] for h in fitness_history[-5:]]
        if len(recent_fitness) < 2:
            return "insufficient_data"

        # 简单的趋势计算
        trend_slope = (recent_fitness[-1] - recent_fitness[0]) / len(recent_fitness)

        if trend_slope > 0.01:
            return "improving"
        if trend_slope < -0.01:
            return "declining"
        return "stable"

    def _calculate_performance_rank(
        self, trader_type: TraderType, env_tag: MarketEnvironment
    ) -> str:
        """计算性能排名"""
        try:
            # 获取同类型所有部落的性能
            all_tribes = self.list_tribes_by_trader_type(trader_type)
            if len(all_tribes) <= 1:
                return "only_tribe"

            tribe_id = self._environment_tribes.get((trader_type, env_tag))
            if not tribe_id:
                return "unranked"

            current_fitness = self._tribe_performance.get(tribe_id, {}).get("best_fitness", 0.0)

            # 计算排名
            better_tribes = sum(
                1
                for tid in all_tribes
                if self._tribe_performance.get(tid, {}).get("best_fitness", 0.0) > current_fitness
            )

            total_tribes = len(all_tribes)
            rank_percentage = (total_tribes - better_tribes) / total_tribes

            if rank_percentage >= 0.8:
                return "top_20%"
            if rank_percentage >= 0.6:
                return "top_40%"
            if rank_percentage >= 0.4:
                return "middle"
            if rank_percentage >= 0.2:
                return "bottom_40%"
            return "bottom_20%"

        except (RuntimeError, TypeError, ValueError, KeyError, ZeroDivisionError) as e:
            self.logger.error("计算性能排名失败: %s", e)
            return "unknown"

    def _calculate_stability_score(self, fitness_history: list[dict[str, Any]]) -> float:
        """计算稳定性分数"""
        if len(fitness_history) < 3:
            return 0.0

        try:
            # 计算适应度的变异系数
            fitness_values = [h["average_fitness"] for h in fitness_history[-10:]]  # 最近10代
            if not fitness_values:
                return 0.0

            mean_fitness = sum(fitness_values) / len(fitness_values)
            if mean_fitness == 0:
                return 0.0

            variance = sum((f - mean_fitness) ** 2 for f in fitness_values) / len(fitness_values)
            std_dev = variance**0.5

            # 变异系数越小，稳定性越高
            cv = std_dev / mean_fitness
            stability_score = max(0.0, 1.0 - cv)

            return min(1.0, stability_score)

        except (TypeError, ValueError, KeyError, ZeroDivisionError) as e:
            self.logger.error("计算稳定性分数失败: %s", e)
            return 0.0

    def create_environment_tribe(
        self,
        trader_type: TraderType,
        environment: MarketEnvironment,
    ) -> str:
        """为特定环境创建部落

        Args:
            trader_type: 交易员类型
            environment: 市场环境

        Returns:
            创建的部落ID

        """
        try:
            # 检查是否已存在该环境的部落
            env_key = (trader_type, environment)
            if env_key in self._environment_tribes:
                existing_tribe_id = self._environment_tribes[env_key]
                self.logger.info("环境部落已存在: %s", existing_tribe_id)
                return existing_tribe_id

            # 生成新的部落ID
            tribe_id = (
                f"{trader_type.value}_{environment.value}_"
                f"{datetime.now().strftime('%Y%m%d_%H%M%S')}"
            )

            # 创建部落信息
            tribe_info = {
                "tribe_id": tribe_id,
                "trader_type": trader_type,
                "environment": environment,
                "created_at": datetime.now(),
                "member_count": 0,
                "status": "active",
            }

            # 存储部落信息
            self._tribes[tribe_id] = tribe_info
            self._environment_tribes[env_key] = tribe_id

            # 初始化性能记录
            self._tribe_performance[tribe_id] = {
                "total_trades": 0,
                "win_rate": 0.0,
                "avg_return": 0.0,
                "sharpe_ratio": 0.0,
                "max_drawdown": 0.0,
                "last_updated": datetime.now(),
            }

            self.logger.info("成功创建环境部落: %s", tribe_id)
            return tribe_id

        except TRIBE_MANAGER_RECOVERABLE_EXCEPTIONS as e:
            self.logger.error("创建环境部落失败: %s", e)
            raise

    def get_environment_performance(
        self,
        trader_type: TraderType,
    ) -> dict[MarketEnvironment, dict[str, Any]]:
        """获取特定交易员类型在所有环境下的性能

        Args:
            trader_type: 交易员类型

        Returns:
            环境性能数据字典，键为MarketEnvironment，值为性能数据

        """
        try:
            # 检查缓存
            if trader_type in self._env_performance_cache:
                cached_data = self._env_performance_cache[trader_type]
                if self._is_cache_valid():
                    return cached_data

            env_performance = {}

            # 遍历所有环境，查找该交易员类型的部落
            for (t_type, environment), tribe_id in self._environment_tribes.items():
                if t_type == trader_type:
                    performance_data = self._tribe_performance.get(tribe_id, {})
                    env_performance[environment] = {
                        "tribe_id": tribe_id,
                        "performance": performance_data,
                        "last_updated": performance_data.get("last_updated"),
                    }

            # 缓存结果
            self._env_performance_cache[trader_type] = env_performance
            self._cache_timestamp = datetime.now()

            return env_performance

        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.error("获取环境性能失败: %s", e)
            return {}

    def register_tribe_strategy(self, tribe_id: str, strategy: Any) -> bool:
        """为部落注册策略

        Args:
            tribe_id: 部落ID
            strategy: 策略对象

        Returns:
            注册是否成功

        """
        try:
            if tribe_id not in self._tribes:
                self.logger.error("部落不存在: %s", tribe_id)
                return False

            # 添加策略到部落
            self._tribe_strategies[tribe_id].append(strategy)

            # 更新部落信息
            self._tribes[tribe_id]["strategy_count"] = len(self._tribe_strategies[tribe_id])
            self._tribes[tribe_id]["last_strategy_update"] = datetime.now()

            self.logger.info("成功为部落 %s 注册策略", tribe_id)
            return True

        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.error("注册部落策略失败: %s", e)
            return False

    def update_tribe_performance(
        self,
        tribe_id: str,
        returns: list[float],
        metrics: dict[str, Any] | None = None,
    ) -> bool:
        """更新部落性能数据

        Args:
            tribe_id: 部落ID
            returns: 收益率列表
            metrics: 性能指标

        Returns:
            更新是否成功

        """
        try:
            if tribe_id not in self._tribes:
                self.logger.error("部落不存在: %s", tribe_id)
                return False

            # 更新性能数据
            performance_data = {
                "returns": returns,
                "metrics": metrics or {},
            }

            if tribe_id not in self._tribe_performance:
                self._tribe_performance[tribe_id] = {}

            current_performance = self._tribe_performance[tribe_id]
            current_performance.update(performance_data)
            current_performance["last_updated"] = datetime.now()

            # 添加到历史记录
            history_record = {
                "timestamp": datetime.now(),
                "returns": returns,
                "metrics": metrics or {},
            }

            if tribe_id not in self._performance_history:
                self._performance_history[tribe_id] = []

            self._performance_history[tribe_id].append(history_record)

            # 限制历史记录数量
            max_history = self._get_default_config().get("max_fitness_history", 100)
            if len(self._performance_history[tribe_id]) > max_history:
                self._performance_history[tribe_id] = self._performance_history[tribe_id][
                    -max_history:
                ]

            # 清除相关缓存
            self._env_performance_cache.clear()

            self.logger.info("部落性能已更新: %s", tribe_id)
            return True

        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.error("更新部落性能失败: %s, 错误: %s", tribe_id, e)
            return False

    def get_tribe_info(self, tribe_id: str) -> dict[str, Any] | None:
        """获取部落详细信息

        Args:
            tribe_id: 部落ID

        Returns:
            部落信息字典，如果部落不存在则返回None

        """
        try:
            if tribe_id not in self._tribes:
                return None

            tribe_info = self._tribes[tribe_id].copy()
            tribe_info["performance"] = self._tribe_performance.get(tribe_id, {})
            tribe_info["strategies"] = self._tribe_strategies.get(tribe_id, [])
            tribe_info["performance_history_count"] = len(
                self._performance_history.get(tribe_id, []),
            )

            return tribe_info

        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.error("获取部落信息失败: %s", e)
            return None

    def list_tribes_by_type(self, trader_type: TraderType) -> list[str]:
        """按交易员类型列出部落ID

        Args:
            trader_type: 交易员类型

        Returns:
            部落ID列表

        """
        try:
            matching_tribe_ids = []

            for tribe_id, tribe_info in self._tribes.items():
                if tribe_info["trader_type"] == trader_type:
                    matching_tribe_ids.append(tribe_id)

            return matching_tribe_ids

        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.error("按类型列出部落失败: %s", e)
            return []

    def get_best_performing_tribe(
        self,
        trader_type: TraderType | None = None,
        environment: MarketEnvironment | None = None,
        metric: str = "sharpe_ratio",
    ) -> dict[str, Any] | None:
        """获取表现最佳的部落

        Args:
            trader_type: 可选的交易员类型过滤
            environment: 可选的环境过滤
            metric: 评估指标 (默认: sharpe_ratio)

        Returns:
            最佳部落信息，包含tribe_id和performance_score

        """
        try:
            best_tribe_id = None
            best_score = float("-inf")

            for tribe_id, tribe_info in self._tribes.items():
                # 应用过滤条件
                if trader_type and tribe_info["trader_type"] != trader_type:
                    continue
                if environment and tribe_info["environment"] != environment:
                    continue

                # 获取性能数据
                performance = self._tribe_performance.get(tribe_id, {})
                metrics = performance.get("metrics", {})
                score = metrics.get(metric, 0.0)

                if score > best_score:
                    best_score = score
                    best_tribe_id = tribe_id

            if best_tribe_id is None:
                return None

            return {
                "tribe_id": best_tribe_id,
                "performance_score": best_score,
                "metric": metric,
            }

        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.error("获取最佳部落失败: %s", e)
            return None

    def _is_cache_valid(self) -> bool:
        """检查缓存是否有效

        Returns:
            缓存是否有效

        """
        if self._cache_timestamp is None:
            return False

        # 获取缓存超时配置
        config = self._get_default_config()
        cache_timeout = config.get("cache_timeout", 300)  # 默认5分钟

        # 检查缓存是否过期
        cache_age = (datetime.now() - self._cache_timestamp).total_seconds()
        return cache_age < cache_timeout
