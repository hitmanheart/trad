import logging
import os

from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from scipy.stats import ttest_ind, wilcoxon

from core.governance.version_control import get_current_timestamp, get_git_commit_hash

# 配置日志
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logger = logging.getLogger("SSOT-Evaluator")


class RewardMechanism:
    """
    统一奖励机制类，支持多种奖励函数的组合和动态权重调整
    """

    def __init__(self, weights: Optional[Dict[str, float]] = None):
        self.reward_functions = []
        self.weights = weights or {
            "risk_adjusted_return": 0.3,
            "sharpe_ratio": 0.25,
            "max_drawdown": 0.2,
            "win_rate": 0.15,
            "profit_loss_ratio": 0.1,
        }
        self.base_weights = self.weights.copy()
        self.market_environment = None  # 市场环境评估结果

    def add_reward_function(self, func: Callable, name: str, weight: float = 1.0):
        """
        添加自定义奖励函数
        :param func: 奖励函数
        :param name: 函数名称
        :param weight: 权重
        """
        self.reward_functions.append((name, func))
        if name not in self.weights:
            self.weights[name] = weight
            self.base_weights[name] = weight
        logger.info(f"Added custom reward function: {name} with weight {weight}")

    def set_weights(self, new_weights: Dict[str, float]):
        """
        设置奖励函数权重
        :param new_weights: 新权重字典
        """
        for name, weight in new_weights.items():
            if name in self.weights:
                self.weights[name] = weight
                logger.info(f"Updated weight for {name}: {weight}")
            else:
                logger.warning(f"Reward function {name} not found, skipping weight update")

    def reset_weights(self):
        """重置权重为初始值"""
        self.weights = self.base_weights.copy()
        logger.info("Reward weights reset to base values")

    def calculate_reward(self, **kwargs) -> float:
        """
        计算综合奖励得分
        :param kwargs: 包含各种指标的参数字典
        :return: 综合奖励得分
        """
        total_reward = 0
        weight_sum = sum(self.weights.values())

        # 风险调整后收益奖励
        if "portfolio_value" in kwargs and "initial_balance" in kwargs and "max_drawdown" in kwargs:
            portfolio_value = kwargs["portfolio_value"]
            initial_balance = kwargs["initial_balance"]
            max_drawdown = kwargs["max_drawdown"]
            risk_adjusted_return = ((portfolio_value - initial_balance) / initial_balance) / (
                max_drawdown + 0.01
            )  # 避免除零
            risk_adjusted_return = min(max(risk_adjusted_return, -1), 1)  # 标准化到[-1, 1]
            total_reward += risk_adjusted_return * self.weights.get("risk_adjusted_return", 0)

        # 夏普比率奖励
        if "sharpe_ratio" in kwargs:
            sharpe_ratio = kwargs["sharpe_ratio"]
            sharpe_reward = min(max(sharpe_ratio / 5, -1), 1)  # 标准化到[-1, 1]
            total_reward += sharpe_reward * self.weights.get("sharpe_ratio", 0)
        elif "returns" in kwargs:
            returns = kwargs["returns"]
            risk_free_rate = kwargs.get("risk_free_rate", 0.02)
            if len(returns) >= 2:
                returns = np.array(returns)
                excess_returns = returns - risk_free_rate / 252  # 假设252个交易日
                if np.std(excess_returns) > 0:
                    sharpe = np.mean(excess_returns) / np.std(excess_returns) * np.sqrt(252)
                    sharpe_reward = min(max(sharpe / 5, -1), 1)  # 标准化到[-1, 1]
                    total_reward += sharpe_reward * self.weights.get("sharpe_ratio", 0)

        # 最大回撤惩罚
        if "max_drawdown" in kwargs:
            max_drawdown = kwargs["max_drawdown"]
            max_drawdown_penalty = -min(max(max_drawdown, 0), 1)  # 限制在[0, 1]之间并取负
            total_reward += max_drawdown_penalty * self.weights.get("max_drawdown", 0)

        # 胜率奖励
        if "win_rate" in kwargs:
            win_rate = kwargs["win_rate"]
            win_rate_reward = min(max(win_rate, 0), 1)  # 限制在[0, 1]之间
            total_reward += win_rate_reward * self.weights.get("win_rate", 0)
        elif "wins" in kwargs and "total_trades" in kwargs:
            wins = kwargs["wins"]
            total_trades = kwargs["total_trades"]
            if total_trades > 0:
                win_rate = wins / total_trades
                win_rate_reward = min(max(win_rate, 0), 1)  # 限制在[0, 1]之间
                total_reward += win_rate_reward * self.weights.get("win_rate", 0)

        # 盈亏比奖励
        if "total_profit" in kwargs and "total_loss" in kwargs:
            total_profit = kwargs["total_profit"]
            total_loss = kwargs["total_loss"]
            if total_loss == 0:
                pl_ratio_reward = 1.0 if total_profit > 0 else 0
            else:
                pl_ratio = total_profit / abs(total_loss)
                pl_ratio_reward = min(max(pl_ratio / 3, 0), 1)  # 标准化到[0, 1]，假设3是优秀水平
            total_reward += pl_ratio_reward * self.weights.get("profit_loss_ratio", 0)

        # 应用市场环境调整
        if self.market_environment:
            env_adjustment = self._get_environment_adjustment()
            total_reward *= env_adjustment

        # 归一化总奖励
        if weight_sum > 0:
            total_reward = total_reward / weight_sum

        # 确保最终奖励在[-1, 1]范围内
        total_reward = min(max(total_reward, -1), 1)

        return total_reward

    def _get_environment_adjustment(self) -> float:
        """
        根据市场环境获取奖励调整因子
        :return: 调整因子
        """
        # 趋势向上环境下，增加风险调整后收益的权重
        if self.market_environment.get("trend_up", 0) > 0.5:
            return 1.1
        # 趋势向下环境下，降低整体奖励
        elif self.market_environment.get("trend_down", 0) > 0.5:
            return 0.9
        # 波动环境下，增加夏普比率的权重
        elif self.market_environment.get("volatile", 0) > 0.5:
            return 1.05
        # 区间震荡环境下，增加胜率的权重
        elif self.market_environment.get("range_bound", 0) > 0.5:
            return 0.95
        # 未知环境下，保持中性
        else:
            return 1.0

    def set_market_environment(self, market_env: Dict):
        """
        设置市场环境
        :param market_env: 市场环境字典
        """
        self.market_environment = market_env


class SSOTEvaluator:
    """
    统一评估器类，负责评估策略、模型和交易员的性能
    实现SSOT-Evaluation规范，提供一致的评估接口
    """

    def __init__(self, reward_mechanism: Optional[RewardMechanism] = None):
        self.reward_mechanism = reward_mechanism or RewardMechanism()
        self.metrics_history = {}
        self.cv_results = {}
        self.significance_tests = {}

    def evaluate_strategy(self, strategy_name: str, backtest_results: Dict[str, Any]) -> Dict[str, float]:
        """
        评估单个策略的性能
        :param strategy_name: 策略名称
        :param backtest_results: 回测结果，包含收益率、最大回撤等数据
        :return: 包含各种评估指标的字典
        """
        logger.info(f"开始评估策略: {strategy_name}")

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

            # 准备奖励机制参数
            reward_params = backtest_results.copy()
            reward_params.update(
                {
                    "total_return": total_return,
                    "sharpe_ratio": sharpe_ratio,
                    "max_drawdown": max_drawdown,
                    "win_rate": win_rate,
                    "turnover": turnover,
                    "cvar": cvar,
                    "hit_rate": hit_rate,
                }
            )

            # 使用奖励机制计算综合得分
            reward_score = self.reward_mechanism.calculate_reward(**reward_params)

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

    def evaluate_model(self, model_name: str, model_performance: Dict[str, Any]) -> Dict[str, float]:
        """
        评估单个模型的性能
        :param model_name: 模型名称
        :param model_performance: 模型性能数据
        :return: 包含各种评估指标的字典
        """
        # 模型评估与策略评估类似，但可能关注不同的指标
        # 这里简化处理，实际应用中可能需要添加特定的模型评估逻辑
        return self.evaluate_strategy(model_name, model_performance)

    def evaluate_trader(self, trader_id: str, performance_history: List[Dict[str, Any]]) -> Dict[str, float]:
        """
        评估交易员的长期性能，包括稳定性和趋势。
        :param trader_id: 交易员ID
        :param performance_history: 交易员一段时间内的表现数据列表
        :return: 包含各种聚合评估指标的字典
        """
        logger.info(f"开始评估交易员: {trader_id}")

        if not performance_history:
            logger.warning(f"交易员 {trader_id} 没有表现历史数据，无法评估。")
            return {}

        # 提取每期的奖励分数
        reward_scores = [self.reward_mechanism.calculate_reward(**perf) for perf in performance_history]

        if not reward_scores:
            logger.warning(f"无法为交易员 {trader_id} 计算任何奖励得分。")
            return {}

        # --- 计算聚合指标 ---
        # 1. 平均奖励得分
        avg_reward_score = np.mean(reward_scores)

        # 2. 奖励得分稳定性 (标准差)
        reward_stability = np.std(reward_scores)

        # 3. 表现趋势 (简单线性回归斜率)
        x = np.arange(len(reward_scores))
        if len(x) > 1:
            # y = mx + c
            m, c = np.polyfit(x, reward_scores, 1)
            performance_trend = m
        else:
            performance_trend = 0.0

        # 4. 其他聚合指标 (例如，平均胜率、最大回撤的均值等)
        avg_win_rate = np.mean([p.get("win_rate", 0) for p in performance_history])
        avg_max_drawdown = np.mean([p.get("max_drawdown", 0) for p in performance_history])

        evaluation = {
            "trader_id": trader_id,
            "avg_reward_score": avg_reward_score,
            "reward_stability": reward_stability,  # 越低越稳定
            "performance_trend": performance_trend,  # 正数表示进步
            "avg_win_rate": avg_win_rate,
            "avg_max_drawdown": avg_max_drawdown,
            "num_evaluations": len(performance_history)
        }

        # 更新历史记录
        if trader_id not in self.metrics_history:
            self.metrics_history[trader_id] = []
        self.metrics_history[trader_id].append(evaluation)

        logger.info(f"交易员 {trader_id} 评估完成: 平均分={avg_reward_score:.4f}, 稳定性={reward_stability:.4f}, 趋势={performance_trend:.4f}")

        return evaluation

    def get_strategy_ranking(self) -> List[Tuple[str, float]]:
        """
        获取所有策略的排名
        :return: 按奖励得分排序的策略列表 [(策略名称, 平均奖励得分), ...]
        """
        logger.info("开始计算策略排名")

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
            logger.info(f"策略排名完成，共{len(ranking)}个策略，最佳策略: {ranking[0][0]} (得分: {ranking[0][1]:.4f})")
        else:
            logger.warning("所有策略排名计算失败")

        return ranking

    def purged_walk_forward(
        self, strategy_name: str, strategy_func: Callable, data: pd.DataFrame, n_splits: int = 5, purge_days: int = 5
    ) -> Dict[str, Any]:
        """
        Purged Walk-Forward交叉验证
        :param strategy_name: 策略名称
        :param strategy_func: 策略函数，接收数据并返回回测结果
        :param data: 完整数据集
        :param n_splits: 拆分数量
        :param purge_days: 清洗期天数
        :return: 交叉验证结果
        """
        logger.info(f"开始{strategy_name}策略的Purged Walk-Forward交叉验证，{n_splits}折")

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
                # 计算训练、清洗和测试区间
                train_start = 0
                train_end = i * fold_length
                purge_end = train_end + purge_days
                test_start = purge_end
                test_end = test_start + fold_length

                # 确保不超出数据范围
                if test_end > len(data):
                    test_end = len(data)

                # 分割数据
                train_data = data.iloc[train_start:train_end].copy()
                test_data = data.iloc[test_start:test_end].copy()

                # 跳过如果训练或测试数据为空
                if train_data.empty or test_data.empty:
                    logger.warning(f"折{i + 1}的训练或测试数据为空，跳过")
                    continue

                try:
                    # 在训练数据上拟合策略
                    # 注意：这里假设strategy_func会处理训练过程
                    # 实际应用中可能需要更复杂的训练逻辑
                    backtest_results = strategy_func(train_data, test_data)

                    # 评估策略
                    evaluation = self.evaluate_strategy(f"{strategy_name}_fold_{i + 1}", backtest_results)
                    results.append(evaluation)
                    successful_folds += 1
                except Exception as e:
                    logger.error(f"折{i + 1}验证失败: {e}")
                    continue

            if not results:
                logger.error("所有折验证失败")
                return {}

            # 计算平均结果
            avg_results = {
                "avg_total_return": np.mean([r["total_return"] for r in results]),
                "avg_sharpe_ratio": np.mean([r["sharpe_ratio"] for r in results]),
                "avg_max_drawdown": np.mean([r["max_drawdown"] for r in results]),
                "avg_win_rate": np.mean([r["win_rate"] for r in results]),
                "avg_calmar_ratio": np.mean([r["calmar_ratio"] for r in results]),
                "avg_reward_score": np.mean([r["reward_score"] for r in results]),
                "std_total_return": np.std([r["total_return"] for r in results]),
                "std_sharpe_ratio": np.std([r["sharpe_ratio"] for r in results]),
                "std_max_drawdown": np.std([r["max_drawdown"] for r in results]),
                "n_successful_folds": successful_folds,
            }

            # 保存交叉验证结果
            self.cv_results[strategy_name] = avg_results
            logger.info(f"Purged Walk-Forward交叉验证完成，成功{successful_folds}/{n_splits}折")

            return avg_results
        except Exception as e:
            logger.error(f"Purged Walk-Forward交叉验证失败: {e}")
            return {}

    def perform_significance_test(
        self, strategy_group_a: List[str], strategy_group_b: List[str], metric: str = "total_return"
    ) -> Dict[str, float]:
        """
        执行策略间显著性检验
        :param strategy_group_a: 策略A组名称列表
        :param strategy_group_b: 策略B组名称列表
        :param metric: 要比较的指标
        :return: 检验结果
        """
        logger.info(
            f"执行策略显著性检验: 组A({len(strategy_group_a)}个策略) vs 组B({len(strategy_group_b)}个策略), 指标: {metric}"
        )

        try:
            # 检查策略历史数据是否存在
            a_metrics = []
            for strategy_name in strategy_group_a:
                if strategy_name not in self.metrics_history:
                    logger.warning(f"策略历史数据不存在: {strategy_name}")
                    continue
                a_metrics.extend([m[metric] for m in self.metrics_history[strategy_name]])

            b_metrics = []
            for strategy_name in strategy_group_b:
                if strategy_name not in self.metrics_history:
                    logger.warning(f"策略历史数据不存在: {strategy_name}")
                    continue
                b_metrics.extend([m[metric] for m in self.metrics_history[strategy_name]])

            # 确保有足够的数据点
            if len(a_metrics) < 2 or len(b_metrics) < 2:
                logger.error(f"数据点不足，无法进行显著性检验 (组A: {len(a_metrics)}个, 组B: {len(b_metrics)}个)")
                return {}

            # 执行t检验
            t_stat, p_value = ttest_ind(a_metrics, b_metrics)

            # 执行Wilcoxon符号秩检验 (非参数检验)
            try:
                wilcoxon_stat, wilcoxon_p = wilcoxon(a_metrics, b_metrics)
            except Exception as e:
                logger.warning(f"Wilcoxon检验失败: {e}")
                wilcoxon_stat, wilcoxon_p = None, None

            # 计算效应量 (Cohen's d)
            pooled_std = np.sqrt((np.var(a_metrics) + np.var(b_metrics)) / 2)
            cohen_d = (np.mean(b_metrics) - np.mean(a_metrics)) / pooled_std if pooled_std > 0 else 0

            # 存储结果
            result = {
                "t_stat": t_stat,
                "p_value": p_value,
                "wilcoxon_stat": wilcoxon_stat,
                "wilcoxon_p": wilcoxon_p,
                "cohen_d": cohen_d,
                "a_mean": np.mean(a_metrics),
                "b_mean": np.mean(b_metrics),
                "a_std": np.std(a_metrics),
                "b_std": np.std(b_metrics),
                "a_sample_size": len(a_metrics),
                "b_sample_size": len(b_metrics),
            }

            # 记录结果
            test_id = f"groupA_vs_groupB_{metric}"
            self.significance_tests[test_id] = result

            logger.info(f"显著性检验结果: p值={p_value:.4f}, Cohen's d={cohen_d:.4f}")

            return result
        except Exception as e:
            logger.error(f"显著性检验失败: {e}")
            return {}

    def generate_report(self, report_path: str, strategies: Optional[List[str]] = None) -> bool:
        """
        生成评估报告
        :param report_path: 报告保存路径
        :param strategies: 要包含在报告中的策略列表，None表示所有策略
        :return: 是否生成成功
        """
        logger.info(f"开始生成评估报告: {report_path}")

        try:
            # 确定要包含的策略
            if strategies is None:
                strategies = list(self.metrics_history.keys())

            # 过滤掉没有历史数据的策略
            valid_strategies = [s for s in strategies if s in self.metrics_history]

            if not valid_strategies:
                logger.error("没有有效的策略数据可生成报告")
                return False

            # 创建报告目录
            os.makedirs(os.path.dirname(report_path), exist_ok=True)

            # 生成Markdown报告
            with open(report_path, "w", encoding="utf-8") as f:
                f.write("# 策略评估报告\n\n")
                f.write(f"生成时间: {get_current_timestamp()}\n")
                f.write(f"Git Commit: {get_git_commit_hash()}\n\n")

                # 策略排名
                ranking = self.get_strategy_ranking()
                if ranking:
                    f.write("## 策略排名\n\n")
                    f.write("| 排名 | 策略名称 | 平均奖励得分 |\n")
                    f.write("|------|----------|--------------|\n")
                    for i, (name, score) in enumerate(ranking[:10], 1):  # 只显示前10名
                        f.write(f"| {i} | {name} | {score:.4f} |\n")
                    f.write("\n")

                # 详细评估结果
                f.write("## 详细评估结果\n\n")
                for strategy in valid_strategies:
                    metrics_list = self.metrics_history[strategy]
                    if not metrics_list:
                        continue

                    # 计算平均指标
                    avg_metrics = {
                        "total_return": np.mean([m["total_return"] for m in metrics_list]),
                        "sharpe_ratio": np.mean([m["sharpe_ratio"] for m in metrics_list]),
                        "max_drawdown": np.mean([m["max_drawdown"] for m in metrics_list]),
                        "win_rate": np.mean([m["win_rate"] for m in metrics_list]),
                        "calmar_ratio": np.mean([m["calmar_ratio"] for m in metrics_list]),
                        "reward_score": np.mean([m["reward_score"] for m in metrics_list]),
                    }

                    f.write(f"### {strategy}\n\n")
                    f.write("| 指标 | 平均值 |\n")
                    f.write("|------|--------|\n")
                    for metric, value in avg_metrics.items():
                        f.write(f"| {metric} | {value:.4f} |\n")
                    f.write("\n")

                # 交叉验证结果
                if self.cv_results:
                    f.write("## 交叉验证结果\n\n")
                    for strategy, results in self.cv_results.items():
                        f.write(f"### {strategy}\n\n")
                        f.write("| 指标 | 值 |\n")
                        f.write("|------|-----|\n")
                        for metric, value in results.items():
                            f.write(f"| {metric} | {value:.4f} |\n")
                        f.write("\n")

                # 显著性检验结果
                if self.significance_tests:
                    f.write("## 显著性检验结果\n\n")
                    for test_id, result in self.significance_tests.items():
                        f.write(f"### {test_id}\n\n")
                        f.write("| 指标 | 值 |\n")
                        f.write("|------|-----|\n")
                        for metric, value in result.items():
                            if value is not None:
                                f.write(f"| {metric} | {value:.4f} |\n")
                            else:
                                f.write(f"| {metric} | N/A |\n")
                        f.write("\n")

            logger.info(f"评估报告已生成: {report_path}")
            return True
        except Exception as e:
            logger.error(f"生成评估报告失败: {e}")
            return False

    def set_market_environment(self, market_env: Dict):
        """
        设置市场环境，用于调整奖励计算
        :param market_env: 市场环境字典
        """
        self.reward_mechanism.set_market_environment(market_env)
        logger.info("市场环境已更新，将影响奖励计算")


# 示例用法
if __name__ == "__main__":
    # 初始化奖励机制
    reward_mechanism = RewardMechanism()

    # 初始化评估器
    evaluator = SSOTEvaluator(reward_mechanism)

    # 模拟策略回测结果
    backtest_results = {
        "total_return": 0.25,
        "sharpe_ratio": 1.5,
        "max_drawdown": 0.1,
        "win_rate": 0.6,
        "turnover": 0.8,
        "cvar": 0.05,
        "hit_rate": 0.55,
    }

    # 评估策略
    evaluation = evaluator.evaluate_strategy("test_strategy", backtest_results)
    print(f"策略评估结果: {evaluation}")

    # 生成报告
    report_path = os.path.join("results", "evaluation_report.md")
    evaluator.generate_report(report_path)
    print(f"评估报告已生成: {report_path}")
