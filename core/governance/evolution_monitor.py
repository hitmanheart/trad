from collections import defaultdict

import pandas as pd

from core.enums import TraderType


class EvolutionMonitor:
    """
    策略进化监察官.

    负责长期追踪和评估每个AI交易员部落（TraderType）的表现,
    建立历史档案, 计算部落的关键绩效指标（KPI）, 并为最终的策略选择提供数据支持.
    """

    def __init__(self, db_connection=None):
        """
        初始化策略进化监察官.

        :param db_connection: 用于持久化存储的数据库连接（可选）.
        """
        self.db_connection = db_connection
        self.performance_archive = defaultdict(lambda: defaultdict(list))
        self.tribe_kpis = pd.DataFrame()

    def record_generation_results(self, generation: int, best_strategies_per_tribe: dict):
        """
        记录并归档一代进化结束后, 各部落的最佳策略表现.

        :param generation: 当前的代数.
        :param best_strategies_per_tribe: 包含各部落最佳策略及其评估结果的字典.
                                          格式: {trader_type: [(strategy_config, eval_dict)]}
        """
        print(f"\n--- 策略进化监察官: 正在归档第 {generation} 代的结果 ---")
        for trader_type, best_strategies in best_strategies_per_tribe.items():
            if not best_strategies:
                continue

            best_strategy_config, best_strategy_eval = best_strategies[0]

            # 从统一的performance_metrics中提取字段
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
                "profit_loss_ratio": performance_metrics.profit_loss_ratio,
                "alpha": performance_metrics.alpha,
                "beta": performance_metrics.beta,
                "volatility": performance_metrics.volatility,
                "novelty_score": best_strategy_eval["novelty_score"],
            }
            self.performance_archive[trader_type.value][generation].append(record)
            print(f"  已归档部落 [{trader_type.name}] 的冠军策略: {record['strategy_name']}")

    def update_tribe_kpis(self):
        """
        基于完整的历史档案, 重新计算并更新所有部落的长期KPI.
        """
        print("\n--- 策略进化监察官: 正在更新部落长期KPI ---")
        all_records = []
        for tribe_records in self.performance_archive.values():
            for records in tribe_records.values():
                all_records.extend(records)

        if not all_records:
            print("  没有足够的历史数据来计算KPI. ")
            return

        df = pd.DataFrame(all_records)

        # 计算每个部落的聚合KPI
        self.tribe_kpis = (
            df.groupby("trader_type")
            .agg(
                avg_fitness=("fitness", "mean"),
                max_fitness=("fitness", "max"),
                avg_sharpe_ratio=("sharpe_ratio", "mean"),
                avg_total_return=("total_return", "mean"),
                win_rate=("win_rate", lambda x: x.mean()),
                avg_novelty=("novelty_score", "mean"),
                generations_tracked=("generation", "nunique"),
            )
            .reset_index()
        )

        print("  部落KPI更新完毕. ")

    def get_kpi_report(self) -> pd.DataFrame:
        """
        获取当前所有部落的KPI报告.

        :return: 一个包含各部落长期表现KPI的Pandas DataFrame.
        """
        return self.tribe_kpis.sort_values(by="avg_fitness", ascending=False)

    def recommend_champion(self) -> dict:
        """
        根据长期KPI, 推荐一个总冠军部落及其最佳策略.

        决策逻辑: 优先选择平均适应度最高的部落.
        未来可以引入更复杂的决策模型, 例如考虑稳定性和市场适应性.

        :return: 一个包含推荐信息的字典, 或在没有数据时返回None.
        """
        if self.tribe_kpis.empty:
            print("警告: 无法推荐冠军, 因为没有KPI数据. ")
            return None

        champion_tribe_info = self.tribe_kpis.loc[self.tribe_kpis["avg_fitness"].idxmax()]
        champion_tribe_value = champion_tribe_info["trader_type"]

        try:
            champion_tribe_enum = TraderType(champion_tribe_value)
        except ValueError:
            print(f"错误: 未知的部落类型 '{champion_tribe_value}'")
            return None

        # 找到该部落历史上适应度最高的策略
        tribe_archive = self.performance_archive[champion_tribe_value]
        best_record = max(
            [record for gen_records in tribe_archive.values() for record in gen_records],
            key=lambda r: r["fitness"],
        )

        recommendation = {
            "champion_tribe": champion_tribe_enum.name,
            "reason": (
                f"在 {champion_tribe_info['generations_tracked']} 代的追踪中, "
                f"平均适应度最高 ({champion_tribe_info['avg_fitness']:.4f}). "
            ),
            "recommended_strategy_name": best_record["strategy_name"],
            "strategy_generation": best_record["generation"],
            "strategy_details": best_record,
        }

        print("\n--- 策略进化监察官: 冠军推荐 ---")
        print(f"  推荐部落: {recommendation['champion_tribe']}")
        print(
            f"  推荐策略: {recommendation['recommended_strategy_name']} "
            f"(来自第 {recommendation['strategy_generation']} 代)"
        )
        print(f"  推荐理由: {recommendation['reason']}")

        return recommendation
