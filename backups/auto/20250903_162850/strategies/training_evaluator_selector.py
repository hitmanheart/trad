import json
import os

from datetime import datetime
from typing import Dict

import numpy as np

from core.logging.log_config import get_logger
from core.trading_engine_structs import SSOTEvaluator
from strategies.ai_traders.ai_evolutionary_framework import AIEvolutionaryFramework
from strategies.evolutionary_optimizer import RewardMechanism
from strategies.strategy_evaluator_selector import StrategySelector

# 统一日志


class TrainingEvaluatorSelector:
"""
    pass
训练效果评估与模型选择自动化流程管理器
负责在训练完成后自动评估模型性能并选择最佳模型
"""

    def __init__(self, training_manager: TrainingManager):
"""
初始化训练评估选择器
:param training_manager: 训练管理器实例
"""
        self.training_manager = training_manager
        self.data_loader = training_manager.data_loader
        self.stock_pool_manager = training_manager.stock_pool_manager
        self.market_judge = training_manager.market_judge
        self.traders = training_manager.traders
        self.models_path = training_manager.models_path

        # 初始化奖励机制
        self.reward_mechanism = RewardMechanism()
self._initialize_default_rewards()

        # 初始化进化框架
        self.evolutionary_framework = AIEvolutionaryFramework(
)

        # 初始化策略评估器和选择器
        if self.market_judge is None:
raise ValueError("MarketEnvJudge is not initialized in TrainingManager")

            # 初始化 SSOT 评估器
            self.selector = StrategySelector(self.evaluator, self.market_judge, self.evolutionary_framework)

            # 评估结果存储路径

            # 最佳模型记录
            self.best_models = {}

            def _initialize_default_rewards(self):
"""
初始化默认奖励函数
"""

                # 1. 风险调整后收益奖励

                    # 2. 夏普比率奖励
                        if len(returns) < 2:
return 0
                            # 计算夏普比率
return 0

                                # 3. 最大回撤惩罚
                                def max_drawdown_penalty(max_drawdown):
return -min(max(max_drawdown, 0), 1)  # 限制在[0, 1]之间并取负

                                    # 4. 胜率奖励
                                        if total_trades == 0:
return 0

                                            # 5. 盈亏比奖励
                                                if total_loss == 0:
return 1.0 if total_profit > 0 else 0

                                                    # 添加奖励函数并设置权重
                                                    self.reward_mechanism.add_reward_function(risk_adjusted_return_reward, weight=0.3)
                                                    self.reward_mechanism.add_reward_function(sharpe_ratio_reward, weight=0.25)
                                                    self.reward_mechanism.add_reward_function(max_drawdown_penalty, weight=0.2)
                                                    self.reward_mechanism.add_reward_function(win_rate_reward, weight=0.15)
                                                    self.reward_mechanism.add_reward_function(profit_loss_ratio_reward, weight=0.1)

                                                    def evaluate_training_results(self, test_start_date: str, test_end_date: str) -> Dict:
"""
评估训练结果
:param test_start_date: 测试开始日期
:param test_end_date: 测试结束日期
:return: 评估结果字典
"""

                                                        if not self.stock_pool_manager or not self.data_loader:
logger.error("TrainingManager 未正确设置，缺少 data_loader 或 stock_pool_manager。")
return {}

                                                            # 获取测试数据
logger.error("股票池为空，无法进行评估")
return {}

                                                                # 随机选择一部分股票作为测试集

                                                                # 加载测试数据
                                                                for ts_code in test_stocks:
                                                                    try:
                                                                            except Exception as e:
logger.error(f"加载股票{ts_code}数据失败: {e}")

                                                                                if not test_data:
logger.error("无法加载测试数据，评估失败")
return {}

                                                                                    # 评估每个交易员模型
logger.info(f"评估{name}交易员模型")
                                                                                        try:
                                                                                            # 加载改进后的模型

                                                                                            # 创建测试环境
trader.create_environment(test_data)

                                                                                            # 评估模型
logger.info(f"{name}交易员模型评估结果: {metrics}")
                                                                                            except Exception as e:
logger.error(f"评估{name}交易员模型失败: {e}")
                                                                                                evaluation_results[name] = {"error": str(e)}

                                                                                                # 保存评估结果
                                                                                                try:
                                                                                                    with open(self.evaluation_results_path, "w") as f:
                                                                                                        json.dump(evaluation_results, f, ensure_ascii=False, indent=4)
logger.info(f"评估结果已保存至: {self.evaluation_results_path}")
                                                                                                        except Exception as e:
logger.error(f"保存评估结果失败: {e}")

return evaluation_results

                                                                                                            def select_best_models(self, evaluation_results: Dict | None = None) -> Dict:
"""
选择最佳模型
:param evaluation_results: 评估结果字典，如果为None则从文件加载
:return: 最佳模型字典
"""
logger.info("开始选择最佳模型")

                                                                                                                # 如果没有提供评估结果，尝试从文件加载
                                                                                                                if evaluation_results is None and os.path.exists(self.evaluation_results_path):
                                                                                                                    try:
                                                                                                                        with open(self.evaluation_results_path) as f:
                                                                                                                            except Exception as e:
logger.error(f"加载评估结果失败: {e}")
return {}
                                                                                                                            else:
logger.error("没有评估结果可供加载")
return {}

                                                                                                                                if evaluation_results is None:
logger.error("评估结果为 None，无法选择最佳模型")
return {}

                                                                                                                                    # 过滤掉评估失败的模型
logger.error("没有有效的评估结果")
return {}

                                                                                                                                        # 准备策略性能数据
                                                                                                                                        for name, metrics in valid_results.items():
                                                                                                                                            # 计算综合得分


                                                                                                                                            # 按得分排序

                                                                                                                                            # 选择最佳模型
                                                                                                                                                best_name, best_perf = sorted_strategies[0]
                                                                                                                                                self.best_models = {
"overall": best_name,
"performance": best_perf,
"ranking": {name: perf["score"] for name, perf in sorted_strategies},
}
logger.info(f"最佳模型: {best_name}, 得分: {best_perf['score']:.4f}")

                                                                                                                                                # 保存最佳模型记录
                                                                                                                                                try:
logger.info(f"最佳模型记录已保存至: {best_models_path}")
                                                                                                                                                        except Exception as e:
logger.error(f"保存最佳模型记录失败: {e}")
                                                                                                                                                        else:
logger.error("无法确定最佳模型")
                                                                                                                                                            self.best_models = {}

return self.best_models

                                                                                                                                                            def automated_evaluation_selection(self, test_start_date: str, test_end_date: str) -> Dict:
"""
自动化评估和选择流程
:param test_start_date: 测试开始日期
:param test_end_date: 测试结束日期
:return: 最佳模型字典
"""
logger.info("启动自动化评估和选择流程")

                                                                                                                                                                # 1. 评估训练结果
                                                                                                                                                                if not evaluation_results:
logger.error("评估失败，无法进行模型选择")
return {}

                                                                                                                                                                    # 2. 选择最佳模型
logger.info(f"更新训练管理器的最佳交易员模型为: {best_trader_name}")
                                                                                                                                                                            # 这里可以添加代码来更新训练管理器或其他系统组件
                                                                                                                                                                        else:
logger.error(f"最佳交易员{best_trader_name}不存在于交易员列表中")

logger.info("自动化评估和选择流程完成")
return best_models


                                                                                                                                                                            # 示例用法
                                                                                                                                                                            if __name__ == "__main__":
                                                                                                                                                                                # 初始化配置管理器
                                                                                                                                                                                # 初始化数据加载器
                                                                                                                                                                                # 初始化股票池管理器
                                                                                                                                                                                # 初始化训练管理器
training_manager.setup(data_loader, stock_pool_manager)
                                                                                                                                                                                # 初始化训练评估选择器

                                                                                                                                                                                # 运行自动化评估和选择流程
                                                                                                                                                                                # 使用最近30天的数据作为测试集
print(f"最佳模型: {best_models}")
