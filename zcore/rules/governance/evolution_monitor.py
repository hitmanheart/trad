"""策略进化监控器模块

负责追踪每一代评估每个AI交易部落TraderType的表现,
建立历史档案, 计算跨代关键指标(KPI), 为最终的策略选择提供数据支撑.
"""

from collections import defaultdict
from typing import Any

import pandas as pd

from zcore.enums import TraderType


class EvolutionMonitor:
    """策略进化监控器.

    负责追踪每一代评估每个AI交易部落TraderType的表现,
    建立历史档案, 计算跨代关键指标(KPI), 为最终的策略选择提供数据支撑.
    """

    def __init__(self, db_connection=None):
        """初始化策略进化监控器.

        Args:
            db_connection: 用于持久化存储的数据库连接,可选.

        """
        self.db_connection = db_connection
        self.performance_archive = defaultdict(lambda: defaultdict(list))
        self.tribe_kpis = pd.DataFrame()

    def record_generation_results(self, generation: int, best_strategies_per_tribe: dict) -> None:
        """记录回归档案一代进化结果后, 各部落的优策略.

        Args:
            generation: 当前代数.
            best_strategies_per_tribe: 包含各部落最优策略及其评估结果的字典.
                                       格式: {trader_type: [(strategy_config, eval_dict)]}

        """
        print(f"\n--- 策略进化监控器 正在归档第{generation} 代的结果 ---")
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
            print(f"  已归档部落[{trader_type.name}] 的冠军策略 {record['strategy_name']}")

    def update_tribe_kpis(self) -> None:
        """基于完整的历史数据, 更新计算跨代部落的KPI."""
        print("\n--- 策略进化监控器 正在更新跨代KPI ---")
        all_records = []
        for tribe_records in self.performance_archive.values():
            for records in tribe_records.values():
                all_records.extend(records)
        if not all_records:
            print("  没有足够历史数据计算KPI.")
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
        print("   部落KPI 更新完成.")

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
            print("警告: 无法推荐冠军, 因为没有KPI 数据.")
            return None

        champion_tribe_info = self.tribe_kpis.loc[self.tribe_kpis["avg_fitness"].idxmax()]
        champion_tribe_value = champion_tribe_info["trader_type"]
        try:
            champion_tribe_enum = TraderType(champion_tribe_value)
        except ValueError:
            print(f" 错误: 未知部落类型 '{champion_tribe_value}'")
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

        print("\n--- 策略进化监控器 冠军推荐 ---")
        print(f"   推荐部落: {recommendation['champion_tribe']}")
        print(
            f"   推荐策略: {recommendation['recommended_strategy_name']} "
            f"(第 {recommendation['strategy_generation']} 代)",
        )
        print(f"   推荐理由: {recommendation['reason']}")

        return recommendation
