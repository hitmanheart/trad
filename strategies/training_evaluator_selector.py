import json
import os
from typing import Any


import numpy as np

from share.types.business_types import TraderType

# 直接导入UnifiedTrainingEvaluator，替换工厂模式
from strategies.ai_traders.unified_training_evaluator import UnifiedTrainingEvaluator
from strategies.strategy_evaluator_selector import create_strategy_selector
from strategies.training_manager import TrainingManager

# 导入新的奖励函数抽象层
from zcore.evaluation import (
    EnhancedRewardMechanism,
    RewardFunctionFactory,
    compute_trading_fitness,
)
from zinfra.logging.log_config import get_logger

logger = get_logger(__name__)


class TrainingEvaluatorSelector:
    """训练模型评估和选择器管理
    负责训练完成后自动评估模型并选择最佳模型
    """

    def __init__(self, training_manager: TrainingManager):
        """初始化训练评估选择器
        :param training_manager: 训练管理器实例
        """
        self.training_manager = training_manager
        self.data_loader = training_manager.data_loader
        self.stock_pool_manager = training_manager.stock_pool_manager
        self.market_judge = training_manager.market_judge
        self.traders = training_manager.traders
        self.models_path = training_manager.models_path

        self.evaluation_results_path = os.path.join(self.models_path, "evaluation_results.json")
        self.best_models_path = os.path.join(self.models_path, "best_models.json")

        # 使用新的增强版奖励机制，保持向后兼容
        self.reward_mechanism = EnhancedRewardMechanism()
        self._initialize_enhanced_rewards()

        if self.market_judge is None:
            raise ValueError("MarketEnvJudge is not initialized in TrainingManager")

        # 直接创建统一评估器实例，传入奖励机制配置
        self.evaluator = UnifiedTrainingEvaluator(
            config={"reward_mechanism": self.reward_mechanism},
        )

        # NOTE: 禁止在生产链路中用 MagicMock 伪装依赖（会造成“假能力”与脑裂）。
        # 若后续确需 AI 进化框架，请在 TrainingManager/DI 层注入真实实现。
        self.evolutionary_framework = None

        # 使用工厂函数创建策略选择器
        self.selector = create_strategy_selector(
            evaluator=self.evaluator,
            market_judge=self.market_judge,
            evolutionary_framework=self.evolutionary_framework,
        )

        self.best_models: dict[str, Any] = {}

    def _initialize_enhanced_rewards(self):
        """使用新的奖励函数抽象层初始化奖励函数
        支持交易者类型差异化配置
        """
        # 启用新系统，使用平衡预设和STABLE交易者类型
        self.reward_mechanism.enable_new_system(preset="balanced", trader_type=TraderType.STABLE)

        # 创建奖励函数工厂
        factory = RewardFunctionFactory()

        # 为不同交易者类型创建差异化奖励函数
        trader_types = [
            TraderType.STABLE,
            TraderType.TREND,
            TraderType.OPPORTUNISTIC,
            TraderType.EXPLORER,
        ]

        for trader_type in trader_types:
            # 使用工厂创建该交易者类型的预设奖励函数
            reward_functions = factory.create_trader_type_rewards(trader_type)

            # 注册到增强版奖励机制中
            for reward_func in reward_functions:
                self.reward_mechanism.register_reward_function(reward_func)

        # 保持向后兼容：添加传统函数式奖励函数
        def risk_adjusted_return_reward(
            returns: list[float],
            risk_free_rate: float = 0.02,
        ) -> float:
            if not returns:
                return 0.0
            mean_return = float(np.mean(returns))
            return float(mean_return - risk_free_rate)

        def sharpe_ratio_reward(returns: list[float], risk_free_rate: float = 0.02) -> float:
            if len(returns) < 2:
                return 0.0
            std_dev = np.std(returns)
            if std_dev == 0:
                return 0.0
            sharpe_ratio = (float(np.mean(returns)) - risk_free_rate) / float(std_dev)
            return float(sharpe_ratio)

        def max_drawdown_penalty(max_drawdown: float) -> float:
            return -min(max(max_drawdown, 0), 1)

        def win_rate_reward(win_trades: int, total_trades: int) -> float:
            if total_trades == 0:
                return 0.0
            return win_trades / total_trades

        def profit_factor_reward(total_profit: float, total_loss: float) -> float:
            """计算盈亏比奖励"""
            if total_loss == 0:
                return total_profit if total_profit > 0 else 0.0
            return max(0.0, total_profit / abs(total_loss))

        # 添加传统奖励函数（向后兼容）
        self.reward_mechanism.add_reward_function(risk_adjusted_return_reward, weight=0.3)
        self.reward_mechanism.add_reward_function(sharpe_ratio_reward, weight=0.25)
        self.reward_mechanism.add_reward_function(max_drawdown_penalty, weight=0.2)
        self.reward_mechanism.add_reward_function(win_rate_reward, weight=0.15)
        self.reward_mechanism.add_reward_function(profit_factor_reward, weight=0.1)

    def evaluate_training_results(self, test_start_date: str, test_end_date: str) -> dict:
        """评估训练结果
        :param test_start_date: 测试开始日期
        :param test_end_date: 测试结束日期
        :return: 评估结果字典
        """
        if not self.stock_pool_manager or not self.data_loader:
            logger.error("TrainingManager 未正确设置，缺少 data_loader 或 stock_pool_manager")
            return {}

        stock_pool = self.stock_pool_manager.get_stock_pool()
        if not stock_pool:
            logger.error("股票池为空，无法进行评估")
            return {}

        # Deterministic evaluation universe to avoid unstable "random wins".
        # Random sampling here would directly impact model evaluation/selection results.
        try:
            test_stocks = sorted(stock_pool)[: min(len(stock_pool), 20)]
        except Exception:
            # Best-effort fallback without randomness.
            test_stocks = list(stock_pool)[: min(len(stock_pool), 20)]

        test_data = {}
        for symbol in test_stocks:
            try:
                data = self.data_loader.load_stock_data(symbol, test_start_date, test_end_date)
                if not data.empty:
                    test_data[symbol] = data
            except Exception as e:
                logger.error(f"加载股票 {symbol} 数据失败: {e}")

        if not test_data:
            logger.error("无法加载测试数据，评估失败")
            return {}

        evaluation_results = {}
        for name, trader in self.traders.items():
            logger.info(f"评估 {name} 交易模型")
            try:
                model_path = os.path.join(self.models_path, f"{name}_model.pkl")
                if os.path.exists(model_path):
                    trader.load_model(model_path)

                trader.create_environment(test_data)
                metrics = trader.evaluate(test_data)
                evaluation_results[name] = metrics
                logger.info(f"{name} 交易模型评估结果: {metrics}")
            except Exception as e:
                logger.error(f"评估 {name} 交易模型失败: {e}")
                evaluation_results[name] = {"error": str(e)}

        try:
            with open(self.evaluation_results_path, "w") as f:
                json.dump(evaluation_results, f, ensure_ascii=False, indent=4)
            logger.info(f"评估结果已保存: {self.evaluation_results_path}")
        except Exception as e:
            logger.error(f"保存评估结果失败: {e}")

        return evaluation_results

    def select_best_models(self, evaluation_results: dict | None = None) -> dict:
        """选择最佳模型
        :param evaluation_results: 评估结果字典，如果为None则尝试加载
        :return: 最佳模型字典
        """
        logger.info("开始选择最佳模型")
        if evaluation_results is None:
            if os.path.exists(self.evaluation_results_path):
                try:
                    with open(self.evaluation_results_path) as f:
                        evaluation_results = json.load(f)
                except Exception as e:
                    logger.error(f"加载评估结果失败: {e}")
                    return {}
            else:
                logger.error("没有评估结果可加载")
                return {}

        if not evaluation_results:
            logger.error("评估结果为空，无法选择最佳模型")
            return {}

        valid_results = {
            name: metrics for name, metrics in evaluation_results.items() if "error" not in metrics
        }
        if not valid_results:
            logger.error("没有有效的评估结果")
            return {}

        strategy_performance = {}
        for name, metrics in valid_results.items():
            # B-line canonical scoring: FitnessPolicy (evidence-metrics -> scalar score).
            # Keep legacy reward score for diagnostics during migration window.
            fit = compute_trading_fitness(metrics)
            legacy_reward_score = self.reward_mechanism.calculate_total_reward(metrics)

            if fit.status != "ok":
                logger.error(
                    f"{name} fitness_score 不可用（status={fit.status}, reason={fit.reason}），"
                    "已跳过该策略（fail-fast，禁止用不完整证据做晋升/选择）"
                )
                continue

            strategy_performance[name] = {
                "score": float(fit.score),
                "scoring_method": "fitness_policy",
                "fitness_status": str(fit.status),
                "fitness_policy_version": str(fit.policy_version_id),
                "fitness_missing_fields": list(
                    (fit.breakdown or {}).get("missing_fields", [])
                ),
                "legacy_reward_score": float(legacy_reward_score),
                **metrics,
            }

        if not strategy_performance:
            logger.error("无法计算策略得分（fitness_policy 全部 no_data/error）")
            return {}

        sorted_strategies = sorted(
            strategy_performance.items(),
            key=lambda item: item[1]["score"],
            reverse=True,
        )

        if sorted_strategies:
            best_name, best_perf = sorted_strategies[0]
            self.best_models = {
                "overall": best_name,
                "performance": best_perf,
                "ranking": {name: perf["score"] for name, perf in sorted_strategies},
            }
            logger.info(f"最佳模型: {best_name}, 得分: {best_perf['score']:.4f}")

            try:
                with open(self.best_models_path, "w") as f:
                    json.dump(self.best_models, f, ensure_ascii=False, indent=4)
                logger.info(f"最佳模型记录已保存: {self.best_models_path}")
            except Exception as e:
                logger.error(f"保存最佳模型记录失败: {e}")
        else:
            logger.error("无法确定最佳模型")
            self.best_models = {}

        return self.best_models

    def automated_evaluation_selection(self, test_start_date: str, test_end_date: str) -> dict:
        """自动评估选择流程
        :param test_start_date: 测试开始日期
        :param test_end_date: 测试结束日期
        :return: 最佳模型字典
        """
        logger.info("启动自动评估选择流程")
        evaluation_results = self.evaluate_training_results(test_start_date, test_end_date)
        if not evaluation_results:
            logger.error("评估失败，无法进行模型选择")
            return {}

        best_models = self.select_best_models(evaluation_results)

        if best_models and "overall" in best_models:
            best_trader_name = best_models["overall"]
            if best_trader_name in self.training_manager.traders:
                self.training_manager.best_trader = self.training_manager.traders[best_trader_name]
                logger.info(f"更新训练管理器的最佳交易模型为: {best_trader_name}")
            else:
                logger.error(f"最佳交易 {best_trader_name} 不存在于交易列表中")

        logger.info("自动评估选择流程完成")
        return best_models
