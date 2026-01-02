import json
import logging
from pathlib import Path
from typing import Any

import numpy as np

logger = logging.getLogger(__name__)
_legacy_evolution_monitor_init_calls = 0


class StrategyEvolutionMonitor:
    """策略进化监察官 (Strategy Evolution Monitor)
    作为进化生态的独立监控与干预系统，解决早熟收敛、进化停滞和种群多样性丧失等问题。
    """

    def __init__(self, config_path: str = "config/monitor_config.json"):
        """初始化监察官。
        Args:
            config_path (str): 监控配置文件的路径。
        """
        self.config = self._load_config(config_path)
        # history 结构: List[Dict[str, Any]]
        # 每个 Dict 代表一代的数据, key 为部落名, value 为该部落的监控指标
        self.history: list[dict[str, dict[str, Any]]] = []

    def _load_config(self, config_path: str) -> dict[str, Any]:
        """加载配置文件。"""
        path = Path(config_path)
        if not path.exists():
            # 如果在项目根目录找不到，尝试在当前文件目录下寻找
            alt_path = Path(__file__).parent.parent / config_path
            if not alt_path.exists():
                raise FileNotFoundError(
                    f"Monitor config file not found at: {config_path} or {alt_path}",
                )
            path = alt_path
        with open(path, encoding="utf-8") as f:
            return json.load(f)

    def _calculate_diversity(self, strategies: list[Any]) -> float:
        """计算种群多样性。
        通过计算种群中所有策略对之间参数的Jaccard距离的平均值来衡量。
        """
        if len(strategies) < 2:
            return 0.0
        # 将每个策略的参数字典扁平化为键值对元组的集合
        param_sets = []
        for s in strategies:
            params = s.parameters
            # 使用 json.dumps 将非字符串值转换为字符串，以便可以放入集合
            flat_params = {k: json.dumps(v) for k, v in params.items()}
            param_sets.append(set(flat_params.items()))

        total_distance = 0.0
        num_pairs = 0
        for i in range(len(param_sets)):
            for j in range(i + 1, len(param_sets)):
                set1 = param_sets[i]
                set2 = param_sets[j]
                intersection = len(set1.intersection(set2))
                union = len(set1.union(set2))
                jaccard_distance = 1.0 - (intersection / union) if union > 0 else 0.0
                total_distance += jaccard_distance
                num_pairs += 1
        return total_distance / num_pairs if num_pairs > 0 else 0.0

    def observe(
        self,
        generation: int,
        populations: dict[str, list[Any]],
        fitnesses: dict[str, list[float]],
    ):
        """观察并记录每个部落在当前代的状态。
        Args:
            generation (int): 当前进化的代数。
            populations (Dict[str, List[Any]]): 所有部落的种群，以交易员类型为键。
            fitnesses (Dict[str, List[float]]): 每个部落中每个策略的适应度得分。
        """
        gen_data = {}
        for trader_type, pop in populations.items():
            pop_fitnesses = fitnesses.get(trader_type, [])
            if not pop_fitnesses:
                continue
            gen_data[trader_type] = {
                "generation": generation,
                "max_fitness": np.max(pop_fitnesses),
                "avg_fitness": np.mean(pop_fitnesses),
                "min_fitness": np.min(pop_fitnesses),
                "diversity": self._calculate_diversity(pop),
            }
        self.history.append(gen_data)

    def diagnose(self) -> dict[str, list[str]]:
        """根据历史观察数据，诊断进化过程中的问题。
        Returns:
            Dict[str, List[str]]: 每个部落的诊断问题列表。
        """
        if not self.history:
            return {}

        diagnoses: dict[str, list[str]] = {}
        latest_gen_data = self.history[-1]

        for trader_type, data in latest_gen_data.items():
            diagnoses[trader_type] = []

            # 1. 诊断早熟收敛 (Premature Convergence)
            convergence_threshold = self.config.get("convergence_threshold", 0.95)
            diversity_threshold = self.config.get("diversity_threshold", 0.1)
            if (data["avg_fitness"] / data["max_fitness"]) > convergence_threshold and data[
                "diversity"
            ] < diversity_threshold:
                diagnoses[trader_type].append("premature_convergence")

            # 2. 诊断停滞 (Stagnation)
            stagnation_generations = self.config.get("stagnation_generations", 10)
            if len(self.history) >= stagnation_generations:
                recent_max_fitnesses = [
                    self.history[-i][trader_type]["max_fitness"]
                    for i in range(1, stagnation_generations + 1)
                    if trader_type in self.history[-i]
                ]
                # 如果过去N代的最大适应度没有显著提升
                if (
                    len(recent_max_fitnesses) == stagnation_generations
                    and np.std(recent_max_fitnesses) < 1e-6
                ):
                    diagnoses[trader_type].append("stagnation")
        return diagnoses

    def recommend_interventions(
        self,
        diagnoses: dict[str, list[str]],
    ) -> dict[str, list[dict[str, Any]]]:
        """根据诊断结果，推荐干预措施。
        Args:
            diagnoses (Dict[str, List[str]]): 每个部落的诊断问题列表。
        Returns:
            Dict[str, List[Dict[str, Any]]]]: 每个部落的干预建议列表。
        """
        recommendations: dict[str, list[dict[str, Any]]] = {}
        for trader_type, problems in diagnoses.items():
            recommendations[trader_type] = []
            for problem in problems:
                if problem == "premature_convergence" or problem == "stagnation":
                    # 建议增加变异率以跳出局部最优
                    increase_mutation_config = self.config.get(
                        "interventions",
                        {},
                    ).get("increase_mutation_rate", {})
                    if increase_mutation_config:
                        recommendations[trader_type].append(
                            {
                                "action": "increase_mutation_rate",
                                "params": increase_mutation_config,
                            }
                        )
                    # 如果停滞非常严重，可以考虑触发"大灾变"
                    if problem == "stagnation":
                        cataclysm_config = self.config.get(
                            "interventions",
                            {},
                        ).get("trigger_cataclysm", {})
                        if cataclysm_config:
                            recommendations[trader_type].append(
                                {"action": "trigger_cataclysm", "params": cataclysm_config},
                            )
        return recommendations


class EvolutionMonitor(StrategyEvolutionMonitor):
    """Backward-compatible wrapper for legacy scripts."""

    def __init__(self, adapter: Any | None = None, config_path: str = "config/monitor_config.json"):
        global _legacy_evolution_monitor_init_calls
        _legacy_evolution_monitor_init_calls += 1
        if _legacy_evolution_monitor_init_calls == 1:
            logger.warning(
                "autogen.monitor.EvolutionMonitor 为迁移期兼容包装类；请迁移为 StrategyEvolutionMonitor；calls=%s",
                _legacy_evolution_monitor_init_calls,
            )
        super().__init__(config_path=config_path)
        self.adapter = adapter

    # 注释：重复的_calculate_diversity方法已删除，使用第一个版本
    # 第二个版本使用了未定义的Individual类型，已移除
