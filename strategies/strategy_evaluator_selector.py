import json

# 配置日志
import logging
import time

from typing import Any, Callable, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from scipy.stats import ttest_ind, wilcoxon

from strategies.evolutionary_optimizer import AIEvolutionaryFramework, RewardMechanism
from strategies.market_env_judge import MarketEnvJudge

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    handlers=[logging.FileHandler("strategy_evaluation.log"), logging.StreamHandler()],
)
logger = logging.getLogger("StrategyEvaluator")


class StrategyEvaluator:
    """策略评估器：负责评估不同策略在各种市场环境下的性能"""

    def __init__(self, reward_mechanism: RewardMechanism, market_judge: Optional[MarketEnvJudge] = None):
        self.reward_mechanism = reward_mechanism
        self.market_judge = market_judge
        self.metrics_history = {}
        self.cv_results = {}

    def evaluate_strategy(self, strategy_name: str, backtest_results: Dict[str, Any]) -> Dict[str, float]:
        """
        评估单个策略的性能

        参数:
            strategy_name: 策略名称
            backtest_results: 回测结果，包含收益率、最大回撤等数据

        返回:
            包含各种评估指标的字典
        """
        logger.info(f"开始评估策略: {strategy_name}")
        start_time = time.time()

        try:
            # 检查回测结果是否有效
            required_keys = ["total_return", "sharpe_ratio", "max_drawdown", "win_rate"]
            for key in required_keys:
                if key not in backtest_results:
                    raise ValueError(f"回测结果缺少必要键: {key}")

            # 计算基本指标
            total_return = backtest_results["total_return"]
            sharpe_ratio = backtest_results["sharpe_ratio"]
            max_drawdown = backtest_results["max_drawdown"]
            win_rate = backtest_results["win_rate"]

            logger.debug(
                f"策略{strategy_name}基本指标: 总回报={total_return:.4f}, 夏普比率={sharpe_ratio:.4f}, 最大回撤={max_drawdown:.4f}, 胜率={win_rate:.4f}"
            )

            # 计算额外指标
            calmar_ratio = total_return / (max_drawdown + 1e-8) if max_drawdown > 0 else 0
            turnover = backtest_results.get("turnover", 0)
            cvar = backtest_results.get("cvar", 0)
            hit_rate = backtest_results.get("hit_rate", 0)

            # 使用奖励机制计算综合得分
            reward_score = self.reward_mechanism.calculate_reward(
                total_return=total_return, sharpe_ratio=sharpe_ratio, max_drawdown=max_drawdown
            )

            logger.debug(f"策略{strategy_name}综合得分: {reward_score:.4f}")

            # 存储评估结果
            evaluation = {
                "total_return": total_return,
                "sharpe_ratio": sharpe_ratio,
                "max_drawdown": max_drawdown,
                "win_rate": win_rate,
                "calmar_ratio": calmar_ratio,
                "turnover": turnover,
                "cvar": cvar,
                "hit_rate": hit_rate,
                "reward_score": reward_score,
            }

            # 更新历史记录
            if strategy_name not in self.metrics_history:
                self.metrics_history[strategy_name] = []
            self.metrics_history[strategy_name].append(evaluation)

            elapsed_time = time.time() - start_time
            logger.info(f"策略{strategy_name}评估完成，耗时{elapsed_time:.2f}秒")
            return evaluation
        except Exception as e:
            logger.error(f"评估策略{strategy_name}失败: {e}")
            # 返回默认值
            return {
                "total_return": 0,
                "sharpe_ratio": 0,
                "max_drawdown": 0,
                "win_rate": 0,
                "calmar_ratio": 0,
                "turnover": 0,
                "cvar": 0,
                "hit_rate": 0,
                "reward_score": 0,
            }

    def get_strategy_ranking(self) -> List[Tuple[str, float]]:
        """
        获取所有策略的排名

        返回:
            按奖励得分排序的策略列表 [(策略名称, 平均奖励得分), ...]
        """
        logger.info("开始计算策略排名")
        start_time = time.time()

        try:
            if not self.metrics_history:
                logger.warning("没有策略评估历史数据，无法计算排名")
                return []

            ranking = []
            for strategy_name, metrics_list in self.metrics_history.items():
                try:
                    # 计算平均奖励得分
                    avg_reward = np.mean([m["reward_score"] for m in metrics_list])
                    ranking.append((strategy_name, avg_reward))
                    logger.debug(f"策略{strategy_name}平均奖励得分: {avg_reward:.4f}")
                except Exception as e:
                    logger.error(f"计算策略{strategy_name}平均得分失败: {e}")
                    continue

            # 按奖励得分降序排序
            ranking.sort(key=lambda x: x[1], reverse=True)

            if ranking:
                logger.info(
                    f"策略排名完成，共{len(ranking)}个策略，最佳策略: {ranking[0][0]} (得分: {ranking[0][1]:.4f})"
                )
            else:
                logger.warning("所有策略排名计算失败")

            elapsed_time = time.time() - start_time
            logger.debug(f"策略排名计算耗时{elapsed_time:.2f}秒")
            return ranking
        except Exception as e:
            logger.error(f"计算策略排名失败: {e}")
            return []

    def purged_walk_forward(
        self, strategy_name: str, strategy_func: Callable, data: pd.DataFrame, n_splits: int = 5, purge_days: int = 5
    ) -> Dict[str, Any]:
        """
        Purged Walk-Forward交叉验证

        参数:
            strategy_name: 策略名称
            strategy_func: 策略函数，接收数据并返回回测结果
            data: 完整数据集
            n_splits: 拆分数量
            purge_days: 清洗期天数

        返回:
            交叉验证结果
        """
        logger.info(f"开始{strategy_name}策略的Purged Walk-Forward交叉验证，{n_splits}折")
        start_time = time.time()

        try:
            # 检查数据是否足够
            if len(data) < n_splits * 2:
                logger.warning(
                    f"数据不足，无法进行{n_splits}折交叉验证，需要至少{n_splits * 2}个数据点，当前只有{len(data)}个"
                )
                return {}

            # 计算每个折的长度
            fold_length = len(data) // n_splits
            results = []
            successful_folds = 0

            for i in range(n_splits):
                fold_start_time = time.time()
                # 计算训练、清洗和测试区间
                train_start = 0
                train_end = i * fold_length
                purge_start = train_end
                purge_end = train_end + purge_days
                test_start = purge_end
                test_end = test_start + fold_length

                # 确保不超出数据范围
                if test_end > len(data):
                    test_end = len(data)

                # 分割数据
                train_data = data.iloc[train_start:train_end].copy()
                test_data = data.iloc[test_start:test_end].copy()

                logger.info(
                    f"折 {i + 1}/{n_splits}: 训练区间 [{train_start}, {train_end}), 清洗区间 [{purge_start}, {purge_end}), 测试区间 [{test_start}, {test_end})"
                )
                logger.debug(f"训练数据量: {len(train_data)}行, 测试数据量: {len(test_data)}行")

                # 训练并测试策略
                try:
                    # 训练策略
                    strategy = strategy_func(train_data)
                    # 测试策略
                    backtest_result = strategy.backtest(test_data)

                    # 评估结果
                    evaluation = self.evaluate_strategy(f"{strategy_name}_fold_{i + 1}", backtest_result)
                    results.append(evaluation)
                    successful_folds += 1

                    fold_elapsed_time = time.time() - fold_start_time
                    logger.info(
                        f"折 {i + 1} 验证完成，耗时{fold_elapsed_time:.2f}秒，夏普比率: {evaluation['sharpe_ratio']:.4f}"
                    )
                except Exception as e:
                    logger.error(f"折 {i + 1} 验证失败: {e}")
                    continue

            # 汇总结果
            if not results:
                logger.error("所有折验证均失败")
                return {}

            summary = {
                "mean_total_return": np.mean([r["total_return"] for r in results]),
                "mean_sharpe_ratio": np.mean([r["sharpe_ratio"] for r in results]),
                "mean_max_drawdown": np.mean([r["max_drawdown"] for r in results]),
                "mean_win_rate": np.mean([r["win_rate"] for r in results]),
                "mean_calmar_ratio": np.mean([r["calmar_ratio"] for r in results]),
                "std_total_return": np.std([r["total_return"] for r in results]),
                "std_sharpe_ratio": np.std([r["sharpe_ratio"] for r in results]),
                "success_rate": successful_folds / n_splits,
                "all_fold_results": results,
            }

            # 存储交叉验证结果
            self.cv_results[strategy_name] = summary

            elapsed_time = time.time() - start_time
            logger.info(
                f"{strategy_name}策略的Purged Walk-Forward交叉验证完成，耗时{elapsed_time:.2f}秒，成功折数: {successful_folds}/{n_splits}，平均夏普比率: {summary['mean_sharpe_ratio']:.4f}"
            )
            return summary
        except Exception as e:
            logger.error(f"{strategy_name}策略的Purged Walk-Forward交叉验证失败: {e}")
            return {}

    def statistical_validation(
        self, strategy_name1: str, strategy_name2: str, returns1: np.ndarray, returns2: np.ndarray
    ) -> Dict[str, Any]:
        """
        统计验证，比较两个策略的性能

        参数:
            strategy_name1: 第一个策略名称
            strategy_name2: 第二个策略名称
            returns1: 第一个策略的日收益率序列
            returns2: 第二个策略的日收益率序列

        返回:
            统计验证结果
        """
        logger.info(f"开始比较{strategy_name1}和{strategy_name2}策略的性能")

        # 确保收益率序列长度相同
        min_length = min(len(returns1), len(returns2))
        returns1 = returns1[:min_length]
        returns2 = returns2[:min_length]

        # 执行t检验
        t_stat, p_value = ttest_ind(returns1, returns2)

        # 执行Wilcoxon符号秩检验（非参数检验）
        try:
            wilcoxon_stat, wilcoxon_p = wilcoxon(returns1, returns2)
        except Exception as e:
            logger.error(f"Wilcoxon检验失败: {e}")
            wilcoxon_stat, wilcoxon_p = None, None

        # 计算收益率差异
        return_diff = returns1 - returns2
        mean_diff = np.mean(return_diff)
        std_diff = np.std(return_diff)

        # 计算置信区间（95%）
        conf_interval = [mean_diff - 1.96 * std_diff, mean_diff + 1.96 * std_diff]

        result = {
            "t_stat": t_stat,
            "p_value": p_value,
            "wilcoxon_stat": wilcoxon_stat,
            "wilcoxon_p": wilcoxon_p,
            "mean_diff": mean_diff,
            "std_diff": std_diff,
            "conf_interval": conf_interval,
            "significance": "显著" if p_value < 0.05 else "不显著",
        }

        logger.info(
            f"{strategy_name1}和{strategy_name2}策略的性能比较完成，p值: {p_value:.4f}，{result['significance']}"
        )
        return result

    def robustness_analysis(
        self, strategy_name: str, strategy_func: Callable, data: pd.DataFrame, market_judge: MarketEnvJudge = None
    ) -> Dict[str, Any]:
        """
        鲁棒性分析，评估策略在不同市场状态下的表现

        参数:
            strategy_name: 策略名称
            strategy_func: 策略函数，接收数据并返回回测结果
            data: 完整数据集
            market_judge: 市场环境评估器

        返回:
            鲁棒性分析结果
        """
        if market_judge is None and self.market_judge is None:
            logger.error("鲁棒性分析需要提供市场环境评估器")
            return {}

        market_judge = market_judge or self.market_judge

        logger.info(f"开始{strategy_name}策略的鲁棒性分析")

        # 分析市场环境
        market_env_prob = market_judge.analyze_market_environment(data)
        dominant_env = max(market_env_prob.items(), key=lambda x: x[1])[0]

        logger.info(f"市场环境分析结果: {market_env_prob}")

        # 按市场状态分割数据
        env_data = {}
        for env_type in market_env_prob.keys():
            # 这里简化处理，实际应用中需要更复杂的方法来识别不同市场状态的数据
            # 假设我们有一个函数来根据市场状态过滤数据
            env_data[env_type] = data  # 临时占位，实际应替换为真实的过滤逻辑

        # 在不同市场状态下测试策略
        results = {}
        for env_type, env_df in env_data.items():
            if len(env_df) < 30:  # 至少需要30个数据点
                logger.warning(f"{env_type}市场状态下数据不足，跳过")
                continue

            try:
                # 训练并测试策略
                strategy = strategy_func(env_df)
                backtest_result = strategy.backtest(env_df)
                evaluation = self.evaluate_strategy(f"{strategy_name}_{env_type}", backtest_result)
                results[env_type] = evaluation
            except Exception as e:
                logger.error(f"在{env_type}市场状态下测试失败: {e}")
                continue

        # 汇总结果
        summary = {
            "market_env_prob": market_env_prob,
            "dominant_env": dominant_env,
            "results_by_env": results,
            "avg_performance": {
                "total_return": np.mean([r["total_return"] for r in results.values()]) if results else 0,
                "sharpe_ratio": np.mean([r["sharpe_ratio"] for r in results.values()]) if results else 0,
                "max_drawdown": np.mean([r["max_drawdown"] for r in results.values()]) if results else 0,
            },
        }

        logger.info(f"{strategy_name}策略的鲁棒性分析完成")
        return summary

    def automated_model_selection(
        self, strategy_candidates: Dict[str, Callable], data: pd.DataFrame, n_splits: int = 5
    ) -> Tuple[str, Dict[str, Any]]:
        """
        自动化模型选择

        参数:
            strategy_candidates: 候选策略字典，键为策略名称，值为策略函数
            data: 完整数据集
            n_splits: 交叉验证折数

        返回:
            (最佳策略名称, 最佳策略结果)
        """
        logger.info(f"开始自动化模型选择，共{len(strategy_candidates)}个候选策略")

        # 对每个候选策略进行交叉验证
        all_results = {}
        for name, func in strategy_candidates.items():
            cv_result = self.purged_walk_forward(name, func, data, n_splits=n_splits)
            if cv_result:
                all_results[name] = cv_result

        if not all_results:
            logger.error("所有策略交叉验证均失败")
            return None, {}

        # 选择最佳策略（基于平均夏普比率）
        best_name = max(all_results.items(), key=lambda x: x[1]["mean_sharpe_ratio"])[0]
        best_result = all_results[best_name]

        logger.info(f"自动化模型选择完成，最佳策略: {best_name}，平均夏普比率: {best_result['mean_sharpe_ratio']:.4f}")
        return best_name, best_result


class StrategySelector:
    """策略选择器：根据市场环境和策略性能选择最优策略"""

    def __init__(
        self,
        evaluator: StrategyEvaluator,
        market_judge: MarketEnvJudge,
        evolutionary_framework: AIEvolutionaryFramework,
    ):
        self.evaluator = evaluator
        self.market_judge = market_judge
        self.evolutionary_framework = evolutionary_framework
        self.strategy_environment_fitness = {}
        self.best_strategy_history = []

    def update_strategy_fitness(self, strategy_name: str, market_env: str, performance: float):
        """更新策略在特定市场环境下的适应度"""
        if strategy_name not in self.strategy_environment_fitness:
            self.strategy_environment_fitness[strategy_name] = {}

        if market_env not in self.strategy_environment_fitness[strategy_name]:
            self.strategy_environment_fitness[strategy_name][market_env] = []

        self.strategy_environment_fitness[strategy_name][market_env].append(performance)

    def select_best_strategy(self, market_data: pd.DataFrame) -> Tuple[str, Dict[str, Any]]:
        """选择当前市场环境下的最优策略

        参数:
            market_data: 当前市场数据

        返回:
            (最佳策略名称, 策略参数)
        """
        # 分析市场环境
        market_env_prob = self.market_judge.analyze_market_environment(market_data)
        dominant_env = max(market_env_prob.items(), key=lambda x: x[1])[0]

        # 获取策略排名
        strategy_ranking = self.evaluator.get_strategy_ranking()

        # 结合市场环境和策略排名选择最佳策略
        best_strategy = None
        best_score = -np.inf

        for strategy_name, avg_reward in strategy_ranking:
            # 计算策略在当前市场环境下的适应度
            if (
                strategy_name in self.strategy_environment_fitness
                and dominant_env in self.strategy_environment_fitness[strategy_name]
            ):
                env_fitness = np.mean(self.strategy_environment_fitness[strategy_name][dominant_env])
            else:
                env_fitness = 0.5  # 默认适应度

            # 综合得分 = 平均奖励 * 市场环境概率 + 环境适应度 * 市场环境概率
            combined_score = avg_reward * market_env_prob[dominant_env] + env_fitness * market_env_prob[dominant_env]

            if combined_score > best_score:
                best_score = combined_score
                best_strategy = strategy_name

        # 如果没有最佳策略，选择排名第一的策略
        if best_strategy is None and strategy_ranking:
            best_strategy = strategy_ranking[0][0]

        # 获取最佳策略的参数
        if best_strategy:
            strategy_params = self.evolutionary_framework.get_best_parameters(best_strategy)
            self.best_strategy_history.append((best_strategy, dominant_env, best_score))
            return best_strategy, strategy_params
        else:
            return None, {}

    def save_selection_history(self, file_path: str):
        """保存策略选择历史"""
        with open(file_path, "w") as f:
            json.dump(self.best_strategy_history, f)

    def validate_strategies(
        self, strategy_candidates: Dict[str, Callable], data: pd.DataFrame, n_splits: int = 5
    ) -> Dict[str, Any]:
        """
        验证多个候选策略的性能

        参数:
            strategy_candidates: 候选策略字典
            data: 数据集
            n_splits: 交叉验证折数

        返回:
            验证结果
        """
        logger.info(f"开始验证{len(strategy_candidates)}个候选策略")

        # 使用自动化模型选择
        best_name, best_result = self.evaluator.automated_model_selection(strategy_candidates, data, n_splits=n_splits)

        # 对最佳策略进行鲁棒性分析
        if best_name:
            logger.info(f"对最佳策略{best_name}进行鲁棒性分析")
            robustness_result = self.evaluator.robustness_analysis(
                best_name, strategy_candidates[best_name], data, market_judge=self.market_judge
            )
        else:
            robustness_result = {}

        result = {
            "best_strategy": best_name,
            "best_strategy_result": best_result,
            "robustness_analysis": robustness_result,
        }

        logger.info(f"策略验证完成，最佳策略: {best_name}")
        return result

    def compare_strategies(
        self,
        strategy_name1: str,
        strategy_name2: str,
        strategy_func1: Callable,
        strategy_func2: Callable,
        data: pd.DataFrame,
    ) -> Dict[str, Any]:
        """
        比较两个策略的性能

        参数:
            strategy_name1: 第一个策略名称
            strategy_name2: 第二个策略名称
            strategy_func1: 第一个策略函数
            strategy_func2: 第二个策略函数
            data: 数据集

        返回:
            比较结果
        """
        logger.info(f"开始比较{strategy_name1}和{strategy_name2}策略")

        # 对两个策略进行交叉验证
        cv_result1 = self.evaluator.purged_walk_forward(strategy_name1, strategy_func1, data)
        cv_result2 = self.evaluator.purged_walk_forward(strategy_name2, strategy_func2, data)

        # 如果交叉验证失败，尝试使用完整数据回测
        if not cv_result1 or not cv_result2:
            logger.warning("交叉验证失败，使用完整数据回测")
            try:
                # 回测两个策略
                strategy1 = strategy_func1(data)
                strategy2 = strategy_func2(data)
                backtest1 = strategy1.backtest(data)
                backtest2 = strategy2.backtest(data)

                # 获取收益率序列
                returns1 = np.array(backtest1["daily_returns"])
                returns2 = np.array(backtest2["daily_returns"])
            except Exception as e:
                logger.error(f"回测失败: {e}")
                return {}
        else:
            # 从交叉验证结果中提取平均收益率序列
            # 这里简化处理，实际应该更复杂
            returns1 = np.array([r["total_return"] for r in cv_result1["all_fold_results"]])
            returns2 = np.array([r["total_return"] for r in cv_result2["all_fold_results"]])

        # 执行统计验证
        stat_result = self.evaluator.statistical_validation(strategy_name1, strategy_name2, returns1, returns2)

        result = {
            "cv_result1": cv_result1,
            "cv_result2": cv_result2,
            "statistical_validation": stat_result,
            "better_strategy": strategy_name1 if stat_result["mean_diff"] > 0 else strategy_name2,
        }

        logger.info(f"策略比较完成，{result['better_strategy']}表现更优")
        return result

    def adapt_to_market_changes(
        self, strategy_candidates: Dict[str, Callable], data: pd.DataFrame, lookback_period: int = 60
    ) -> Dict[str, Any]:
        """
        适应市场变化，动态调整策略

        参数:
            strategy_candidates: 候选策略字典
            data: 最新市场数据
            lookback_period: 回溯期长度

        返回:
            适应结果
        """
        logger.info("开始适应市场变化")

        # 分析当前市场环境
        market_env_prob = self.market_judge.analyze_market_environment(data)
        dominant_env = max(market_env_prob.items(), key=lambda x: x[1])[0]
        logger.info(f"当前市场环境: {dominant_env}")

        # 使用最近数据进行策略验证
        recent_data = data.tail(lookback_period)

        # 验证候选策略
        validation_result = self.validate_strategies(strategy_candidates, recent_data)

        # 选择最佳策略
        best_strategy = validation_result.get("best_strategy")

        # 更新策略适应度
        if best_strategy and validation_result["best_strategy_result"]:
            best_score = validation_result["best_strategy_result"]["mean_sharpe_ratio"]
            self.update_strategy_fitness(best_strategy, dominant_env, best_score)

        result = {
            "current_market_env": dominant_env,
            "validation_result": validation_result,
            "selected_strategy": best_strategy,
        }

        logger.info(f"适应市场变化完成，选择策略: {best_strategy}")
        return result


# 示例用法
if __name__ == "__main__":
    # 创建奖励机制
    reward_mechanism = RewardMechanism(weights={"total_return": 0.4, "sharpe_ratio": 0.3, "max_drawdown": 0.3})

    # 创建策略评估器
    evaluator = StrategyEvaluator(reward_mechanism)

    # 创建市场环境官
    market_judge = MarketEnvJudge()

    # 创建进化框架
    evolutionary_framework = AIEvolutionaryFramework(
        reward_mechanism=reward_mechanism, population_size=10, mutation_rate=0.1, crossover_rate=0.8
    )

    # 创建策略选择器
    selector = StrategySelector(
        evaluator=evaluator, market_judge=market_judge, evolutionary_framework=evolutionary_framework
    )

    print("策略评估选择模块初始化完成")
