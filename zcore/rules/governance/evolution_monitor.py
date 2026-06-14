"""策略进化监控器模块

负责追踪每一代评估每个AI交易部落TraderType的表现,
建立历史档案, 计算跨代关键指标(KPI), 为最终的策略选择提供数据支撑.

增强功能:
- 收敛性检测: 判断进化是否已收敛
- 多样性分析: 监控种群多样性
- 早停机制: 避免过拟合和无效进化
"""

from collections import defaultdict
from typing import Any

import numpy as np
import pandas as pd

from share.types.business_types import TraderType
from zinfra.logging import get_logger

logger = get_logger(__name__)


class EvolutionMonitor:
    """策略进化监控器.

    负责追踪每一代评估每个AI交易部落TraderType的表现,
    建立历史档案, 计算跨代关键指标(KPI), 为最终的策略选择提供数据支撑.
    """

    def __init__(
        self,
        db_connection=None,
        convergence_threshold: float = 0.01,
        plateau_generations: int = 5,
        diversity_threshold: float = 0.1,
        max_generations_without_improvement: int = 10,
    ):
        """初始化策略进化监控器.

        Args:
            db_connection: 用于持久化存储的数据库连接,可选.
            convergence_threshold: 收敛阈值，适应度方差低于此值视为收敛
            plateau_generations: 平台代数，连续此代数无改进视为平台期
            diversity_threshold: 多样性阈值，低于此值视为多样性不足
            max_generations_without_improvement: 最大无改进代数，超过则触发早停

        """
        self.db_connection = db_connection
        self.performance_archive = defaultdict(lambda: defaultdict(list))
        self.tribe_kpis = pd.DataFrame()

        # 收敛性检测配置
        self.convergence_threshold = convergence_threshold
        self.plateau_generations = plateau_generations

        # 多样性分析配置
        self.diversity_threshold = diversity_threshold

        # 早停机制配置
        self.max_generations_without_improvement = max_generations_without_improvement

        # 追踪历史最佳适应度
        self.best_fitness_history: dict[str, list[float]] = defaultdict(list)
        self.generations_without_improvement: dict[str, int] = defaultdict(int)

    def record_generation_results(self, generation: int, best_strategies_per_tribe: dict) -> None:
        """记录回归档案一代进化结果后, 各部落的优策略.

        Args:
            generation: 当前代数.
            best_strategies_per_tribe: 包含各部落最优策略及其评估结果的字典.
                                       格式: {trader_type: [(strategy_config, eval_dict)]}

        """
        logger.info("策略进化监控器正在归档第%s代的结果", generation)
        for trader_type, best_strategies in best_strategies_per_tribe.items():
            if not best_strategies:
                continue
            best_strategy_config, best_strategy_eval = best_strategies[0]
            # 从统一performance_metrics中提取字段
            performance_metrics = best_strategy_eval["performance_metrics"]
            record = {
                "generation": generation,
                "strategy_name": best_strategy_config["name"],
                "trader_type": trader_type.value,
                "fitness": best_strategy_eval["trader_fitness"][trader_type.value],
                "total_return": performance_metrics.total_return,
                "sharpe_ratio": performance_metrics.sharpe_ratio,
                "win_rate": performance_metrics.win_rate,
                "max_drawdown": performance_metrics.max_drawdown,
                "profit_factor": performance_metrics.profit_factor,
                "alpha": performance_metrics.alpha,
                "beta": performance_metrics.beta,
                "volatility": performance_metrics.volatility,
                "novelty_score": best_strategy_eval["novelty_score"],
            }
            self.performance_archive[trader_type.value][generation].append(record)
            logger.info(
                "已归档部落[%s] 的冠军策略 %s",
                trader_type.name,
                record["strategy_name"],
            )

    def update_tribe_kpis(self) -> None:
        """基于完整的历史数据, 更新计算跨代部落的KPI."""
        logger.info("策略进化监控器正在更新跨代KPI")
        all_records = []
        for tribe_records in self.performance_archive.values():
            for records in tribe_records.values():
                all_records.extend(records)
        if not all_records:
            logger.info("没有足够历史数据计算KPI")
            return

        df = pd.DataFrame(all_records)
        # 计算每个部落的跨代KPI
        self.tribe_kpis = (
            df.groupby("trader_type")
            .agg(
                avg_fitness=("fitness", "mean"),
                best_fitness=("fitness", "max"),
                avg_sharpe_ratio=("sharpe_ratio", "mean"),
                avg_total_return=("total_return", "mean"),
                avg_win_rate=("win_rate", "mean"),
                avg_novelty_score=("novelty_score", "mean"),
                generations_tracked=("generation", "nunique"),
            )
            .reset_index()
        )
        logger.info("部落KPI更新完成")

    def get_kpi_report(self) -> pd.DataFrame:
        """获取当前部落的KPI 报告.

        Returns:
            一个包含部落表现KPI 的Pandas DataFrame.

        """
        return self.tribe_kpis.sort_values("avg_fitness", ascending=False)

    def recommend_champion(self) -> dict[str, Any] | None:
        """根据跨代KPI, 推荐一个主冠军部落及其最优策略.

        决策逻辑: 优先选择平均适应度最高的部落.
        可引入更复杂的决策模式, 例如考虑稳定性和市场适应性.

        Returns:
            一个包含推荐信息的字典, 如果没有数据则返回None.

        """
        if self.tribe_kpis.empty:
            logger.warning("无法推荐冠军, 因为没有KPI数据")
            return None

        champion_tribe_info = self.tribe_kpis.loc[self.tribe_kpis["avg_fitness"].idxmax()]
        champion_tribe_value = champion_tribe_info["trader_type"]
        try:
            champion_tribe_enum = TraderType(champion_tribe_value)
        except ValueError:
            logger.error("未知部落类型 '%s'", champion_tribe_value)
            return None

        # 找到该部落历史上平均适应度最高的策略
        tribe_archive = self.performance_archive[champion_tribe_value]
        best_record = max(
            [record for gen_records in tribe_archive.values() for record in gen_records],
            key=lambda r: r["fitness"],
        )

        recommendation = {
            "champion_tribe": champion_tribe_enum.name,
            "reason": (
                f"经过{champion_tribe_info['generations_tracked']} 代的追踪, "
                f"平均适应度为 {champion_tribe_info['avg_fitness']:.4f}"
            ),
            "recommended_strategy_name": best_record["strategy_name"],
            "strategy_generation": best_record["generation"],
            "strategy_details": best_record,
        }

        logger.info("策略进化监控器冠军推荐")
        logger.info("推荐部落: %s", recommendation["champion_tribe"])
        logger.info(
            "推荐策略: %s (第 %s 代)",
            recommendation["recommended_strategy_name"],
            recommendation["strategy_generation"],
        )
        logger.info("推荐理由: %s", recommendation["reason"])

        return recommendation

    # ========== 增强功能: 收敛性检测 ==========

    def is_converged(self, trader_type: TraderType | None = None) -> bool:
        """检测进化是否已收敛.

        收敛判断标准:
        1. 最近N代的适应度方差 < convergence_threshold
        2. 最近N代的最佳适应度变化 < convergence_threshold

        Args:
            trader_type: 指定部落类型，None表示检查所有部落

        Returns:
            是否已收敛
        """
        if trader_type:
            return self._check_tribe_convergence(trader_type.value)

        # 检查所有部落
        if not self.best_fitness_history:
            return False

        convergence_status = {}
        for tribe_value in self.best_fitness_history.keys():
            convergence_status[tribe_value] = self._check_tribe_convergence(tribe_value)

        # 至少一个部落收敛即返回True
        return any(convergence_status.values())

    def _check_tribe_convergence(self, trader_type_value: str) -> bool:
        """检查单个部落的收敛状态."""
        fitness_history = self.best_fitness_history.get(trader_type_value, [])

        if len(fitness_history) < self.plateau_generations:
            return False

        # 获取最近N代的适应度
        recent_fitness = fitness_history[-self.plateau_generations :]

        # 计算方差
        fitness_variance = np.var(recent_fitness)

        # 计算改进幅度
        if len(recent_fitness) >= 2:
            improvement = abs(recent_fitness[-1] - recent_fitness[0])
        else:
            improvement = float("inf")

        is_converged = (
            fitness_variance < self.convergence_threshold
            and improvement < self.convergence_threshold
        )

        if is_converged:
            logger.info(
                "部落 [%s] 已收敛: 方差=%.6f, 改进=%.6f",
                trader_type_value,
                fitness_variance,
                improvement,
            )

        return is_converged

    def get_convergence_status(self) -> dict[str, dict[str, Any]]:
        """获取所有部落的详细收敛状态.

        Returns:
            {
                'momentum': {
                    'is_converged': False,
                    'fitness_variance': 0.025,
                    'recent_improvement': 0.03,
                    'generations_tracked': 8
                },
                ...
            }
        """
        status = {}

        for tribe_value, fitness_history in self.best_fitness_history.items():
            if len(fitness_history) < 2:
                continue

            recent_fitness = fitness_history[-self.plateau_generations :]
            fitness_variance = np.var(recent_fitness) if recent_fitness else 0.0
            recent_improvement = (
                abs(recent_fitness[-1] - recent_fitness[0]) if len(recent_fitness) >= 2 else 0.0
            )

            status[tribe_value] = {
                "is_converged": self._check_tribe_convergence(tribe_value),
                "fitness_variance": float(fitness_variance),
                "recent_improvement": float(recent_improvement),
                "generations_tracked": len(fitness_history),
                "current_fitness": float(fitness_history[-1]),
                "best_fitness": float(max(fitness_history)),
            }

        return status

    # ========== 增强功能: 多样性分析 ==========

    def calculate_population_diversity(
        self, generation: int, population_metrics: dict[str, list[dict]]
    ) -> dict[str, float]:
        """计算种群多样性.

        多样性指标:
        1. 适应度标准差 (fitness_std)
        2. 策略参数差异度 (parameter_diversity)
        3. 性能指标离散度 (metric_diversity)

        Args:
            generation: 当前代数
            population_metrics: {
                'momentum': [
                    {'fitness': 0.85, 'sharpe': 1.2, ...},
                    {'fitness': 0.82, 'sharpe': 1.1, ...},
                    ...
                ]
            }

        Returns:
            {
                'momentum': 0.15,
                'value': 0.12,
                'overall': 0.13
            }
        """
        diversity_scores = {}

        for tribe_type, metrics_list in population_metrics.items():
            if not metrics_list:
                diversity_scores[tribe_type] = 0.0
                continue

            # 提取适应度列表
            fitness_values = [m.get("fitness", 0) for m in metrics_list]

            if len(fitness_values) < 2:
                diversity_scores[tribe_type] = 0.0
                continue

            # 计算适应度标准差作为多样性度量
            fitness_std = np.std(fitness_values)

            # 归一化到0-1范围 (假设适应度范围0-1)
            diversity_score = min(fitness_std / 0.5, 1.0)

            diversity_scores[tribe_type] = float(diversity_score)

        # 计算整体多样性
        if diversity_scores:
            diversity_scores["overall"] = float(np.mean(list(diversity_scores.values())))

        return diversity_scores

    def is_diversity_sufficient(self, diversity_scores: dict[str, float]) -> bool:
        """判断种群多样性是否充足.

        Args:
            diversity_scores: calculate_population_diversity()的返回值

        Returns:
            多样性是否充足
        """
        overall_diversity = diversity_scores.get("overall", 0.0)
        is_sufficient = overall_diversity >= self.diversity_threshold

        if not is_sufficient:
            logger.warning(
                "种群多样性不足: %.4f < 阈值 %.4f",
                overall_diversity,
                self.diversity_threshold,
            )

        return is_sufficient

    # ========== 增强功能: 早停机制 ==========

    def should_stop_early(
        self, generation: int, current_best_fitness: dict[str, float]
    ) -> tuple[bool, str]:
        """判断是否应该早停.

        早停条件:
        1. 已收敛且多样性不足
        2. 连续N代无改进
        3. 达到最大代数限制 (如果设置)

        Args:
            generation: 当前代数
            current_best_fitness: {'momentum': 0.85, 'value': 0.82, ...}

        Returns:
            (should_stop, reason)
        """
        # 更新最佳适应度历史
        for tribe_type, fitness in current_best_fitness.items():
            self.best_fitness_history[tribe_type].append(fitness)

            # 检查是否有改进
            if len(self.best_fitness_history[tribe_type]) >= 2:
                prev_best = max(self.best_fitness_history[tribe_type][:-1])
                current = fitness

                if current <= prev_best + self.convergence_threshold:
                    # 无显著改进
                    self.generations_without_improvement[tribe_type] += 1
                else:
                    # 有改进，重置计数器
                    self.generations_without_improvement[tribe_type] = 0

        # 条件1: 检查收敛
        if self.is_converged():
            return True, f"进化已收敛 (方差 < {self.convergence_threshold})"

        # 条件2: 检查连续无改进代数
        for tribe_type, no_improve_gens in self.generations_without_improvement.items():
            if no_improve_gens >= self.max_generations_without_improvement:
                return (
                    True,
                    f"部落 [{tribe_type}] 连续 {no_improve_gens} 代无改进，触发早停",
                )

        return False, ""

    def get_early_stop_status(self) -> dict[str, Any]:
        """获取早停状态详情.

        Returns:
            {
                'should_stop': False,
                'reason': '',
                'generations_without_improvement': {
                    'momentum': 3,
                    'value': 2
                },
                'max_allowed': 10
            }
        """
        # 计算当前最佳适应度
        current_best = {}
        for tribe_type, fitness_history in self.best_fitness_history.items():
            if fitness_history:
                current_best[tribe_type] = max(fitness_history)

        should_stop, reason = self.should_stop_early(
            generation=len(next(iter(self.best_fitness_history.values()), [])),
            current_best_fitness=current_best,
        )

        return {
            "should_stop": should_stop,
            "reason": reason,
            "generations_without_improvement": dict(self.generations_without_improvement),
            "max_allowed": self.max_generations_without_improvement,
            "convergence_status": self.get_convergence_status(),
        }
