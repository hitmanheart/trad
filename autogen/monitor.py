"""
Strategy Evolution Monitor
As an independent monitoring and intervention system for the evolution ecosystem,
it addresses issues such as premature convergence, evolutionary stagnation,
and loss of population diversity.
"""

import logging
from typing import Any

from .persistence.base_adapter import BaseAdapter

logger = logging.getLogger(__name__)


class EvolutionMonitor:
    """
    进化监控器，负责监控策略进化过程中的各种指标，并在必要时提供干预建议
    """

    def __init__(self, adapter: BaseAdapter, config_path: str | None = None):
        """
        初始化进化监控器

        Args:
            adapter: 用于保存监控数据的适配器
            config_path: 配置文件路径
        """
        self.adapter = adapter
        self.config = self._load_config(config_path)
        # history structure: List[Dict[str, Any]]
        # Each Dict represents one generation's data, key is trader type,
        # value is monitoring metrics for that type
        self.history: list[dict[str, dict[str, Any]]] = []

    def _load_config(self, config_path: str | None) -> dict[str, Any]:
        """
        加载配置文件

        Args:
            config_path: 配置文件路径

        Returns:
            配置字典
        """
        # 实现配置加载逻辑
        # 这里只是一个示例实现
        return {
            "diversity_threshold": 0.3,
            "convergence_threshold": 0.8,
            "stagnation_generations": 10,
        }

    def monitor_generation(
        self, generation: int, populations: dict[str, list[Any]], fitnesses: dict[str, list[float]]
    ) -> dict[str, list[dict[str, Any]]]:
        """
        监控一代的进化过程

        Args:
            generation: 当前代数
            populations: 各种群的策略列表
            fitnesses: 各种群策略的适应度分数

        Returns:
            针对各种群的干预建议列表
        """
        # 计算各种监控指标
        metrics = self._calculate_metrics(populations, fitnesses)

        # 保存当前代的监控数据
        self.history.append({str(generation): metrics})

        # 保存到持久化存储
        self.adapter.save_monitoring_data(generation, metrics)

        # 诊断问题
        diagnoses = self._diagnose_issues(metrics)

        # 生成干预建议
        recommendations = self._generate_recommendations(diagnoses)

        return recommendations

    def _calculate_metrics(
        self, populations: dict[str, list[Any]], fitnesses: dict[str, list[float]]
    ) -> dict[str, dict[str, Any]]:
        """
        计算监控指标

        Args:
            populations: 各种群的策略列表
            fitnesses: 各种群策略的适应度分数

        Returns:
            各种群的监控指标
        """
        metrics = {}
        for trader_type, population in populations.items():
            population_fitnesses = fitnesses[trader_type]

            # 计算多样性指标（简化实现）
            diversity = self._calculate_diversity(population)

            # 计算收敛性指标（简化实现）
            convergence = self._calculate_convergence(population_fitnesses)

            # 计算 stagnation 指标（简化实现）
            stagnation = self._calculate_stagnation(trader_type, population_fitnesses)

            metrics[trader_type] = {
                "diversity": diversity,
                "convergence": convergence,
                "stagnation": stagnation,
                "avg_fitness": sum(population_fitnesses) / len(population_fitnesses),
                "max_fitness": max(population_fitnesses),
                "min_fitness": min(population_fitnesses),
            }

        return metrics

    def _calculate_diversity(self, population: list[Any]) -> float:
        """
        计算种群多样性（简化实现）

        Args:
            population: 策略种群

        Returns:
            多样性指标
        """
        # 这里只是一个示例实现
        # 实际实现可能需要比较策略的结构或参数
        return len(set(str(individual.config) for individual in population)) / len(population)

    def _calculate_convergence(self, fitnesses: list[float]) -> float:
        """
        计算种群收敛性（简化实现）

        Args:
            fitnesses: 适应度分数列表

        Returns:
            收敛性指标
        """
        # 这里只是一个示例实现
        # 实际实现可能需要更复杂的统计方法
        if not fitnesses:
            return 0.0
        max_fitness = max(fitnesses)
        min_fitness = min(fitnesses)
        if max_fitness == min_fitness:
            return 1.0
        return (max_fitness - min_fitness) / max_fitness

    def _calculate_stagnation(self, trader_type: str, fitnesses: list[float]) -> int:
        """
        计算种群停滞代数（简化实现）

        Args:
            trader_type: 交易者类型
            fitnesses: 适应度分数列表

        Returns:
            停滞代数
        """
        # 这里只是一个示例实现
        # 实际实现可能需要比较历史数据
        return 0

    def _diagnose_issues(self, metrics: dict[str, dict[str, Any]]) -> dict[str, list[str]]:
        """
        诊断问题

        Args:
            metrics: 各种群的监控指标

        Returns:
            各种群的诊断问题列表
        """
        diagnoses = {}
        for trader_type, trader_metrics in metrics.items():
            issues = []

            # 检查多样性是否过低
            if trader_metrics["diversity"] < self.config["diversity_threshold"]:
                issues.append("low_diversity")

            # 检查是否过早收敛
            if trader_metrics["convergence"] > self.config["convergence_threshold"]:
                issues.append("premature_convergence")

            # 检查是否停滞
            if trader_metrics["stagnation"] > self.config["stagnation_generations"]:
                issues.append("stagnation")

            diagnoses[trader_type] = issues

        return diagnoses

    def _generate_recommendations(
        self, diagnoses: dict[str, list[str]]
    ) -> dict[str, list[dict[str, Any]]]:
        """
        生成干预建议

        Args:
            diagnoses: 各种群的诊断问题列表

        Returns:
            各种群的干预建议列表
        """
        recommendations: dict[str, list[dict[str, Any]]] = {}
        for trader_type, issues in diagnoses.items():
            trader_recommendations = []
            for issue in issues:
                if issue == "low_diversity":
                    # 增加变异率的建议
                    increase_mutation_config = {
                        "factor": 2.0,
                        "duration": 3,  # 持续3代
                    }
                    trader_recommendations.append(
                        {"action": "increase_mutation_rate", "params": increase_mutation_config}
                    )
                elif issue == "premature_convergence":
                    # 触发灾变的建议
                    cataclysm_config = {
                        "keep_top": 0.2,  # 保留前20%
                        "random_reinitialize": 0.8,  # 80%随机重新初始化
                    }
                    trader_recommendations.append(
                        {"action": "trigger_cataclysm", "params": cataclysm_config}
                    )
                elif issue == "stagnation":
                    # 引入新血统的建议
                    injection_config = {"num_new_individuals": 5, "randomness": 0.7}
                    trader_recommendations.append(
                        {"action": "inject_new_blood", "params": injection_config}
                    )

            recommendations[trader_type] = trader_recommendations

        return recommendations
