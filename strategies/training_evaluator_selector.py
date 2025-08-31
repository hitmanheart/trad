import json
import os

from datetime import datetime
from typing import Dict

import numpy as np

from config.config_manager import ConfigManager
from core.logging.log_config import get_logger
from core.trading_engine_structs import SSOTEvaluator
from strategies.ai_traders.ai_evolutionary_framework import AIEvolutionaryFramework
from strategies.evolutionary_optimizer import RewardMechanism
from strategies.strategy_evaluator_selector import StrategySelector
from strategies.training_manager import TrainingManager
from trad_data.loader.data_loader import DataLoader
from trad_data.stock_pool_manager import StockPoolManager

# 统一日志
logger = get_logger(__name__)


class TrainingEvaluatorSelector:
    """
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
        strategy_classes = {name: trader.__class__ for name, trader in self.traders.items()}
        self.evolutionary_framework = AIEvolutionaryFramework(
            strategy_classes=strategy_classes,
            data_provider=self.data_loader,
            backtest_engine=None,  # 在此上下文中，回测引擎不是必需的
        )

        # 初始化策略评估器和选择器
        if self.market_judge is None:
            raise ValueError("MarketEnvJudge is not initialized in TrainingManager")

        # 初始化 SSOT 评估器
        sso_evaluator = SSOTEvaluator(reward_mechanism=self.reward_mechanism)

        # 使用 SSOT 评估器初始化策略选择器
        self.evaluator = sso_evaluator
        self.selector = StrategySelector(self.evaluator, self.market_judge, self.evolutionary_framework)

        # 评估结果存储路径
        self.evaluation_results_path = os.path.join(self.models_path, "evaluation_results.json")

        # 最佳模型记录
        self.best_models = {}

    def _initialize_default_rewards(self):
        """
        初始化默认奖励函数
        """

        # 1. 风险调整后收益奖励
        def risk_adjusted_return_reward(portfolio_value, initial_balance, max_drawdown):
            return ((portfolio_value - initial_balance) / initial_balance) / (max_drawdown + 0.01)  # 避免除零

        # 2. 夏普比率奖励
        def sharpe_ratio_reward(returns, risk_free_rate=0.02):
            if len(returns) < 2:
                return 0
            # 计算夏普比率
            returns = np.array(returns)
            excess_returns = returns - risk_free_rate / 252  # 假设252个交易日
            if np.std(excess_returns) == 0:
                return 0
            sharpe = np.mean(excess_returns) / np.std(excess_returns) * np.sqrt(252)
            return min(max(sharpe / 5, -1), 1)  # 标准化到[-1, 1]

        # 3. 最大回撤惩罚
        def max_drawdown_penalty(max_drawdown):
            return -min(max(max_drawdown, 0), 1)  # 限制在[0, 1]之间并取负

        # 4. 胜率奖励
        def win_rate_reward(wins, total_trades):
            if total_trades == 0:
                return 0
            return min(max(wins / total_trades, 0), 1)  # 限制在[0, 1]之间

        # 5. 盈亏比奖励
        def profit_loss_ratio_reward(total_profit, total_loss):
            if total_loss == 0:
                return 1.0 if total_profit > 0 else 0
            pl_ratio = total_profit / abs(total_loss)
            return min(max(pl_ratio / 3, 0), 1)  # 标准化到[0, 1]，假设3是优秀水平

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
        logger.info(f"开始评估训练结果: {test_start_date} 至 {test_end_date}")

        if not self.stock_pool_manager or not self.data_loader:
            logger.error("TrainingManager 未正确设置，缺少 data_loader 或 stock_pool_manager。")
            return {}

        # 获取测试数据
        stock_pool = self.stock_pool_manager.get_stock_pool()
        if stock_pool.empty:
            logger.error("股票池为空，无法进行评估")
            return {}

        # 随机选择一部分股票作为测试集
        test_stocks = stock_pool["ts_code"].sample(min(20, len(stock_pool))).tolist()
        logger.info(f"选择{len(test_stocks)}只股票作为测试集")

        # 加载测试数据
        test_data = {}
        for ts_code in test_stocks:
            try:
                df = self.data_loader.load_stock_data(ts_code, test_start_date, test_end_date)
                if not df.empty:
                    test_data[ts_code] = df
            except Exception as e:
                logger.error(f"加载股票{ts_code}数据失败: {e}")

        if not test_data:
            logger.error("无法加载测试数据，评估失败")
            return {}

        # 评估每个交易员模型
        evaluation_results = {}
        for name, trader in self.traders.items():
            logger.info(f"评估{name}交易员模型")
            try:
                # 加载改进后的模型
                model_path = os.path.join(self.models_path, f"{name}_improved_model")
                trader.load_model(model_path)

                # 创建测试环境
                trader.create_environment(test_data)

                # 评估模型
                metrics = trader.evaluate_strategy(episodes=10)

                # 记录评估结果
                evaluation_results[name] = metrics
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
        if evaluation_results is None:
            if os.path.exists(self.evaluation_results_path):
                try:
                    with open(self.evaluation_results_path) as f:
                        evaluation_results = json.load(f)
                    logger.info("已从文件加载评估结果")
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
        valid_results = {name: metrics for name, metrics in evaluation_results.items() if "error" not in metrics}
        if not valid_results:
            logger.error("没有有效的评估结果")
            return {}

        # 准备策略性能数据
        strategy_performance = {}
        for name, metrics in valid_results.items():
            # 计算综合得分
            total_return = metrics.get("avg_reward", 0)
            max_drawdown = metrics.get("avg_max_drawdown", 0)
            win_rate = metrics.get("avg_win_rate", 0)
            # 假设returns是可用的，如果没有则使用total_return作为近似
            returns = [total_return] * 20  # 模拟returns数据

            # 计算综合奖励
            reward = self.reward_mechanism.calculate_reward(
                portfolio_value=1 + total_return,
                initial_balance=1,
                max_drawdown=max_drawdown,
                returns=returns,
                wins=win_rate * 100,  # 假设100次交易
                total_trades=100,
                total_profit=abs(total_return) if total_return > 0 else 0,
                total_loss=abs(total_return) if total_return < 0 else 0,
            )

            strategy_performance[name] = {"score": reward, "metrics": metrics}

        # 按得分排序
        sorted_strategies = sorted(strategy_performance.items(), key=lambda x: x[1]["score"], reverse=True)

        # 选择最佳模型
        if sorted_strategies:
            best_name, best_perf = sorted_strategies[0]
            self.best_models = {
                "overall": best_name,
                "performance": best_perf,
                "ranking": {name: perf["score"] for name, perf in sorted_strategies},
            }
            logger.info(f"最佳模型: {best_name}, 得分: {best_perf['score']:.4f}")

            # 保存最佳模型记录
            best_models_path = os.path.join(self.models_path, "best_models.json")
            try:
                with open(best_models_path, "w") as f:
                    json.dump(self.best_models, f, ensure_ascii=False, indent=4)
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
        evaluation_results = self.evaluate_training_results(test_start_date, test_end_date)
        if not evaluation_results:
            logger.error("评估失败，无法进行模型选择")
            return {}

        # 2. 选择最佳模型
        best_models = self.select_best_models(evaluation_results)

        # 3. 更新训练管理器中的最佳模型
        if best_models and "overall" in best_models:
            best_trader_name = best_models["overall"]
            if best_trader_name in self.traders:
                logger.info(f"更新训练管理器的最佳交易员模型为: {best_trader_name}")
                # 这里可以添加代码来更新训练管理器或其他系统组件
            else:
                logger.error(f"最佳交易员{best_trader_name}不存在于交易员列表中")

        logger.info("自动化评估和选择流程完成")
        return best_models


# 示例用法
if __name__ == "__main__":
    # 初始化配置管理器
    config_manager = ConfigManager()
    # 初始化数据加载器
    data_loader = DataLoader.get_instance(config_manager)
    # 初始化股票池管理器
    stock_pool_manager = StockPoolManager(config_manager=config_manager)
    # 初始化训练管理器
    training_manager = TrainingManager()
    training_manager.setup(data_loader, stock_pool_manager)
    # 初始化训练评估选择器
    evaluator_selector = TrainingEvaluatorSelector(training_manager)

    # 运行自动化评估和选择流程
    # 使用最近30天的数据作为测试集
    end_date = datetime.now().strftime("%Y-%m-%d")
    start_date = (datetime.now() - np.timedelta64(30, "D")).strftime("%Y-%m-%d")
    best_models = evaluator_selector.automated_evaluation_selection(start_date, end_date)
    print(f"最佳模型: {best_models}")
