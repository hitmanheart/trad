import argparse
import os
import sys
import time


# 在导入任何项目模块之前，先修复Python路径
from pathlib import Path

# 计算项目根目录并添加到Python路径
current_file = Path(__file__).resolve()
project_root = current_file.parent

if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

# 确保当前工作目录也在路径中
current_working_dir = os.getcwd()
if current_working_dir not in sys.path:
    sys.path.insert(0, current_working_dir)

from datetime import datetime, timedelta

import pandas as pd

from config.config_manager import get_config, get_database_config
from core.data.structures import MarketData
from core.logging.log_config import get_logger
from core.session import TradingSession
from services.service_health import wait_for_services
from strategies.strategy_evaluator_selector import StrategySelector

logger = get_logger("Main")


def load_service_config():
    """加载服务配置，避免完整QuantSystem初始化
    - 统一配置入口：优先从 ConfigManager 获取
    - 返回结构保持兼容：仅包含 mongodb 与 redis 两块
    - 在容器内时，沿用统一配置中的主机名映射（mongo/redis）
    """
    try:
        cfg_full = get_config()
        db_cfg = get_database_config()
        # 解析 mongodb_uri 获取 host/port
        mongo_uri = str(db_cfg.get("mongodb_uri", "mongodb://mongo:27017/"))
        try:
            hp = mongo_uri.split("mongodb://", 1)[1].split("/", 1)[0]  # host:port
            m_host, m_port = hp.split(":", 1)
            m_port = int(m_port)
        except Exception:
            m_host, m_port = "localhost", 27017
        redis_host = db_cfg.get("redis_host", "localhost")
        redis_port = int(db_cfg.get("redis_port", 6379))
        return {
            "mongodb": {
                "host": m_host,
                "port": m_port,
                "database": cfg_full.get("mongodb", {}).get(
                    "database", db_cfg.get("mongodb_database", "trading_system")
                ),
            },
            "redis": {"host": redis_host, "port": redis_port},
        }
    except Exception as e:
        logger.warning(f"加载统一配置失败: {e}，使用默认配置")
        return {
            "mongodb": {"host": "localhost", "port": 27017, "database": "trading_system"},
            "redis": {"host": "localhost", "port": 6379},
        }


class QuantSystem:
    """量化分析决策系统主类"""

    def __init__(self, session: TradingSession | None = None, execution_context: dict | None = None):
        self.session = session
        self.execution_context = execution_context or {}
        self.backtest_engine = None
        self.data_cache = None
        self.data_manager = None
        self.strategy_manager = None
        self.config_loader = None
        self.result_analyzer = None
        self.control_center = None
        self.training_manager = None
        self.config_manager = None
        self.initialize_components()

    def initialize_components(self):
        """初始化系统组件（延迟导入重型依赖，避免仅调用轻量函数时失败）"""
        logger.info("开始初始化量化系统组件...")
        start_time = time.time()

        # 延迟导入：回测与数据模块
        from backtest.configs.backtest_config_loader import BacktestConfigLoader
        from backtest.data_handling.data_manager import BacktestDataManager
        from backtest.engine.backtest_engine import BacktestEngine
        from backtest.results.result_analyzer import BacktestResultAnalyzer

        # 延迟导入：回测训练管控中心
        from core.backtest_training_control_center import BacktestTrainingControlCenter
        from strategies.sector_rotation_analyzer import SectorRotationAnalyzer
        from strategies.training_manager import TrainingManager

        # 延迟导入：板块轮动分析器与训练管理器
        from trad_data.stock_pool_manager import StockPoolManager

        # 初始化配置加载器
        self.config_loader = BacktestConfigLoader()
        self.config = self.config_loader.load_config()  # 加载默认配置
        logger.info("配置加载器初始化完成")

        # 初始化数据缓存 - 使用现有的DataCache类
        from trad_data.data_cache import DataCache

        self.data_cache = DataCache.get_instance(config=self.config)
        logger.info("统一数据缓存初始化完成")

        # 初始化板块轮动分析器
        self.sector_rotation_analyzer = SectorRotationAnalyzer()
        logger.info("板块轮动分析器初始化完成")

        # 初始化配置管理器
        from config.config_manager import ConfigManager

        self.config_manager = ConfigManager()
        logger.info("配置管理器初始化完成")

        # 初始化策略管理器
        try:
            from core.utils.strategy_config_manager import StrategyConfigManager
            from strategies.strategy_manager import StrategyManager

            strategy_config_manager = StrategyConfigManager()
            strategy_config = strategy_config_manager.load_strategy_config()
            self.strategy_manager = StrategyManager(strategy_config)
            logger.info("策略管理器初始化完成")
        except Exception as e:
            logger.error(f"策略管理器初始化失败: {e}")
            self.strategy_manager = None

        # 初始化数据管理器
        from trad_data.loader.data_loader import DataLoader

        data_loader = DataLoader()
        self.data_manager = BacktestDataManager(data_loader=data_loader)
        logger.info("数据管理器初始化完成")

        # 初始化回测引擎
        self.backtest_engine = BacktestEngine(config_manager=self.config_manager, data_manager=self.data_manager)
        logger.info("回测引擎初始化完成")

        # 初始化结果分析器
        self.result_analyzer = BacktestResultAnalyzer()
        logger.info("结果分析器初始化完成")

        # 初始化训练管理器（注意：其依赖 gymnasium，若缺失将于实际使用时报错）
        self.training_manager = TrainingManager()
        # 创建StockPoolManager实例并设置DataLoader
        stock_pool_manager = StockPoolManager(self.config_manager)
        stock_pool_manager.set_data_loader(self.data_manager.data_loader)
        self.training_manager.setup(self.data_manager.data_loader, stock_pool_manager)
        logger.info("训练管理器初始化完成")

        # 初始化回测训练管控中心
        self.control_center = BacktestTrainingControlCenter(
            self.backtest_engine, self.training_manager, self.config_loader, self.data_manager
        )
        logger.info("回测训练管控中心初始化完成")

        # 初始化系统状态和任务管理器
        from core.system_status import SystemStatus, TaskManager

        self.system_status = SystemStatus()
        self.task_manager = TaskManager(self.system_status)
        logger.info("系统状态和任务管理器初始化完成")

        # 初始化风险管理器
        from strategies.risk.risk_manager import RiskManager

        self.risk_manager = RiskManager()
        logger.info("风险管理器初始化完成")

        # 初始化反馈分析器和性能分析器
        import pandas as pd

        from core.evaluation.feedback_analyzer import FeedbackAnalyzer
        from core.performance_analyzer import PerformanceAnalyzer

        # 反馈分析器，用于分析审计日志
        # TODO: 从配置中读取日志目录
        self.feedback_analyzer = FeedbackAnalyzer(log_dir="logs/audit")
        logger.info("反馈分析器初始化完成")

        # 性能分析器，在回测结束后会重新实例化并填充数据
        self.performance_analyzer = PerformanceAnalyzer(
            daily_history=pd.DataFrame(columns=["timestamp", "total_value"]),
            trade_history=[],
            initial_capital=self.config.get("backtest", {}).get("initial_capital", 1000000),
        )
        logger.info("性能分析器（初始）初始化完成")

        # 初始化策略评估器 (SSOT Evaluator)
        from core.evaluation.ssot_evaluator import SSOTEvaluator
        from strategies.evolutionary_optimizer import RewardMechanism

        # 创建奖励机制实例
        reward_mechanism = RewardMechanism()
        self.strategy_evaluator = SSOTEvaluator(
            reward_mechanism=reward_mechanism,
            feedback_analyzer=self.feedback_analyzer,
            performance_analyzer=self.performance_analyzer,
        )
        logger.info("策略评估器(SSOT)初始化完成")

        # 初始化市场环境判断器
        from strategies.market_env_judge import MarketEnvJudge

        self.market_judge = MarketEnvJudge()
        logger.info("市场环境判断器初始化完成")

        # 初始化动态参数调整器
        from core.evaluation.dynamic_parameter_adjuster import DynamicParameterAdjuster

        self.dynamic_parameter_adjuster = DynamicParameterAdjuster(
            market_judge=self.market_judge,
            evaluator=self.strategy_evaluator,
            strategy_config=self.config.get("strategy", {}),
            risk_manager=self.risk_manager,  # 传入RiskManager实例
            adjustment_rules_path="config/adjustment_rules.json",
        )
        logger.info("动态参数调整器初始化完成")

        # 初始化AI进化框架
        from strategies.ai_traders.ai_evolutionary_framework import AIEvolutionaryFramework

        # 初始化超参数优化器
        from strategies.hyperparameter_optimizer import HyperparameterOptimizer

        self.hyperparameter_optimizer = HyperparameterOptimizer(
            backtest_engine=self.backtest_engine, evaluator=self.strategy_evaluator
        )
        logger.info("超参数优化器初始化完成")

        # 初始化进化优化器
        from strategies.evolutionary_optimizer import ParameterOptimizer as EvolutionaryOptimizer

        self.evolutionary_optimizer = EvolutionaryOptimizer(
            env_creator=lambda: None,  # 需要提供正确的环境创建函数
            strategy_creator=lambda params: None,  # 需要提供正确的策略创建函数
            param_space={},  # 需要提供正确的参数空间
        )

        self.evolutionary_framework = AIEvolutionaryFramework(
            backtest_engine=self.backtest_engine,
            evaluator=self.strategy_evaluator,
            hyperparameter_optimizer=self.hyperparameter_optimizer,
            evolutionary_optimizer=self.evolutionary_optimizer,
        )
        logger.info("AI进化框架初始化完成")

        self.strategy_selector = StrategySelector(
            evaluator=self.strategy_evaluator,
            market_judge=self.market_judge,
            evolutionary_framework=self.evolutionary_framework,
        )
        logger.info("策略选择器初始化完成")

        # 初始化仲裁器
        from core.signal_to_order import SignalConverter
        from strategies.double_layer_arbitration import DoubleLayerArbitrator
        from strategies.planner import Planner
        from strategies.rebalance_policy import RebalancePolicy

        # 创建再平衡策略
        rebalance_policy = RebalancePolicy(
            rebalance_frequency="daily",
            risk_tolerance=self.config.get("risk", {}).get("tolerance", 0.5),
            max_deviation=self.config.get("risk", {}).get("max_deviation", 0.05),
        )

        # 创建信号转换器
        signal_converter = SignalConverter()

        # 创建规划器
        planner = Planner(
            rebalance_policy=rebalance_policy,
            risk_manager=self.risk_manager,
            signal_converter=signal_converter,
            transaction_cost_rate=self.config.get("trading", {}).get("transaction_cost", 0.001),
        )

        # 创建仲裁器
        self.arbitrator = DoubleLayerArbitrator(
            strategy_selector=self.strategy_selector,
            risk_manager=self.risk_manager,
            rebalance_policy=rebalance_policy,
            planner=planner,
            gating_rules_path="config/gating_rules.json",
        )
        logger.info("仲裁器初始化完成")

        end_time = time.time()
        logger.info(f"所有组件初始化完成，耗时: {end_time - start_time:.2f}秒")

    def initialize_strategy_manager(self, config):
        """
        根据配置初始化策略管理器

        :param config: 策略配置
        :return: 初始化成功的StrategyManager实例，失败返回None
        """
        try:
            from core.utils.strategy_config_manager import StrategyConfigManager
            from strategies.strategy_manager import StrategyManager

            # 使用传入的配置创建策略管理器
            strategy_config_manager = StrategyConfigManager()
            strategy_config = strategy_config_manager.load_strategy_config()

            # 如果传入的配置中有策略配置，则使用传入的配置
            if "strategies" in config:
                strategy_config["strategies"] = config["strategies"]

            self.strategy_manager = StrategyManager(strategy_config)
            logger.info("策略管理器初始化完成")
            return self.strategy_manager

        except Exception as e:
            logger.error(f"策略管理器初始化失败: {e}")
            self.strategy_manager = None
            return None

    def run_evaluation_pipeline(self, config_name=None, start_date=None, end_date=None):
        """
        运行策略自动评估工作流.
        该工作流包含四个自动流转的阶段，旨在全面、系统地评估一个策略的
        可行性、稳健性、优化潜力与最终表现。

        :param config_name: 策略配置文件名
        :param start_date: 开始日期 (YYYY-MM-DD), 可选, 用于覆盖配置
        :param end_date: 结束日期 (YYYY-MM-DD), 可选, 用于覆盖配置
        """
        log_prefix = f"EvaluationPipeline(config={config_name})"
        logger.info(f"启动策略自动评估工作流: {config_name}")
        if self.session:
            self.session.add_log(f"{log_prefix}: Starting.")

        try:
            # --- 通用设置：加载配置 ---
            config = self.config_loader.load_config(config_name) if config_name else self.config_loader.load_config()

            # 验证配置是否加载成功
            if config is None:
                logger.error("配置加载失败，评估流程终止。")
                return

            # 使用加载的特定配置初始化策略管理器
            self.strategy_manager = self.initialize_strategy_manager(config)
            if not self.strategy_manager:
                logger.error("StrategyManager 初始化失败，评估流程终止。")
                return

            if start_date:
                config["backtest"]["start_date"] = start_date
                logger.info(f"使用命令行参数覆盖评估开始日期: {start_date}")
            if end_date:
                config["backtest"]["end_date"] = end_date
                logger.info(f"使用命令行参数覆盖评估结束日期: {end_date}")

            # --- 新增阶段：动态参数调整 ---
            logger.info("--- [阶段 0/6] 开始: 动态参数自适应调整 ---")
            if self.session:
                self.session.add_log(f"{log_prefix}: Stage 0/6 - Dynamic Parameter Adjustment started.")

            # 调用 DynamicParameterAdjuster 获取建议参数
            adjusted_params = self.dynamic_parameter_adjuster.suggest_parameters(config)
            if adjusted_params:
                # 更新策略配置，兼容列表和字典格式
                strategies_config = config.get("strategies", [])
                if strategies_config and isinstance(strategies_config, list) and len(strategies_config) > 0:
                    # 列表格式：假设我们只调整第一个策略的参数
                    if "parameters" not in strategies_config[0]:
                        strategies_config[0]["parameters"] = {}
                    strategies_config[0]["parameters"].update(adjusted_params)
                    logger.info(f"动态参数调整完成，应用新参数: {adjusted_params}")
                elif strategies_config and isinstance(strategies_config, dict):
                    # 字典格式：兼容旧版
                    strategy_name = next(iter(strategies_config.keys()))
                    if "parameters" not in config["strategies"][strategy_name]:
                        config["strategies"][strategy_name]["parameters"] = {}
                    config["strategies"][strategy_name]["parameters"].update(adjusted_params)
                    logger.info(f"动态参数调整完成，应用新参数: {adjusted_params}")

                if self.session:
                    self.session.add_log(f"{log_prefix}: Stage 0/6 passed. New parameters applied: {adjusted_params}")
            else:
                logger.info("未触发参数调整规则，使用原始参数。")
                if self.session:
                    self.session.add_log(f"{log_prefix}: Stage 0/6 passed. No adjustment rules triggered.")
            logger.info("--- [阶段 0/6] 完成: 动态参数自适应调整 ---")

            # --- 阶段一：可行性快筛 (标准事件驱动回测) ---
            logger.info("--- [阶段 1/6] 开始: 可行性快筛 (标准回测) ---")
            if self.session:
                self.session.add_log(f"{log_prefix}: Stage 1/6 - Feasibility Quick-Screen started.")

            # 从StrategyManager获取所有需要的symbols
            symbols = self.strategy_manager.get_required_symbols()
            if not symbols:
                logger.error("阶段一评估失败：无法从策略管理器中获取任何交易标的。")
                return None

            # 使用统一的数据加载方式
            start_date_from_config = config.get("backtest", {}).get("start_date")
            end_date_from_config = config.get("backtest", {}).get("end_date")

            # 为所有symbols加载数据
            all_data = {}
            for symbol in symbols:
                data = self.data_manager.get_data(
                    symbol, start_date=start_date_from_config, end_date=end_date_from_config
                )
                if data.empty:
                    logger.warning(f"无法加载 {symbol} 的数据，将跳过该标的。")
                    continue
                all_data[symbol] = data

            if not all_data:
                logger.error("阶段一评估失败：无法为任何指定的交易标的加载数据。")
                return None

            # 将数据合并为一个多级索引的DataFrame
            combined_data = pd.concat(all_data.values(), keys=all_data.keys(), axis=1)
            market_data = MarketData(data=combined_data)

            results_dict = self.backtest_engine.run_backtest_event_driven(
                strategy_manager=self.strategy_manager,
                market_data=market_data,
                execution_context=self.execution_context,
            )

            # 评估标准：总回报为正
            champion_results = results_dict.get("champion")
            if champion_results is None or champion_results.empty:
                logger.warning("冠军策略回测结果为空，阶段一评估失败。")
                if self.session:
                    self.session.add_log(f"{log_prefix}: Stage 1/6 failed - Champion backtest result is empty.")
                return None

            initial_capital = self.backtest_engine.initial_capital
            final_value = champion_results["total_value"].iloc[-1]
            total_return = (final_value - initial_capital) / initial_capital

            # 评估标准：总回报为正
            if total_return <= 0:
                logger.warning(f"阶段一评估失败：策略初始回报为负或零 ({total_return:.2%})，评估流程终止。")
                if self.session:
                    self.session.add_log(
                        f"{log_prefix}: Stage 1 failed. Initial return is not positive. Pipeline stopped."
                    )
                return None
            logger.info(f"--- [阶段 1/6] 完成: 策略通过初步可行性验证 (回报率: {total_return:.2%})。 ---")
            if self.session:
                self.session.add_log(f"{log_prefix}: Stage 1/6 passed.")

            # --- 阶段二：稳健性压力测试 (多场景) ---
            logger.info("--- [阶段 2/6] 开始: 稳健性压力测试 ---")
            if self.session:
                self.session.add_log(f"{log_prefix}: Stage 2/6 - Robustness Stress Test started.")

            # 获取活跃策略用于滚动回测
            active_strategy = self.strategy_manager.get_active_strategy(self.execution_context)
            if not active_strategy:
                logger.warning("阶段二评估失败：没有找到活跃的交易策略，评估流程终止。")
                if self.session:
                    self.session.add_log(f"{log_prefix}: Stage 2 failed. No active strategy found. Pipeline stopped.")
                return None

            results_stage2 = self.backtest_engine.run_rolling_backtest(
                strategy=active_strategy, market_data=market_data
            )

            # 评估标准：滚动回测的一致性评分（假设存在）需高于阈值
            # 注意：'consistency_score' 是一个示例字段，需要根据滚动回测的实际输出来确定
            if not results_stage2 or results_stage2.get("consistency_score", 0) < 0.6:
                logger.warning("阶段二评估失败：策略在滚动回测中表现不一致，稳健性不足，评估流程终止。")
                if self.session:
                    self.session.add_log(f"{log_prefix}: Stage 2 failed. Strategy lacks robustness. Pipeline stopped.")
                return None
            logger.info("--- [阶段 2/6] 完成: 稳健性压力测试通过。---")
            if self.session:
                self.session.add_log(f"{log_prefix}: Stage 2/6 passed.")

            # --- 阶段三：潜力挖掘与参数寻优 (HPO) ---
            logger.info("--- [阶段 3/6] 开始: 潜力挖掘与参数寻优 (HPO) ---")
            if self.session:
                self.session.add_log(f"{log_prefix}: Stage 3/6 - HPO started.")

            hpo_config_name = config.get("hpo_config")
            if not hpo_config_name:
                logger.warning("阶段三评估失败：策略配置中未指定 'hpo_config'，无法进行超参数优化，评估流程终止。")
                if self.session:
                    self.session.add_log(f"{log_prefix}: Stage 3 failed. 'hpo_config' not found. Pipeline stopped.")
                return None

            try:
                best_params, best_score = self.hyperparameter_optimizer.run_optimization(
                    strategy_config_name=config_name,
                    hpo_config_name=hpo_config_name,
                    n_trials=config.get("hpo_trials", 50),  # 允许在配置中指定试验次数
                    n_jobs=config.get("hpo_n_jobs", 1),  # 允许在配置中指定并行数
                )
            except Exception as e:
                logger.error(f"阶段三 HPO 过程中发生严重错误: {e}", exc_info=True)
                if self.session:
                    self.session.add_log(
                        f"{log_prefix}: Stage 3 failed with critical error during HPO. Pipeline stopped."
                    )
                return None

            if not best_params:
                logger.warning("阶段三评估失败：未能找到优化参数，评估流程终止。")
                if self.session:
                    self.session.add_log(
                        f"{log_prefix}: Stage 3 failed. Could not find optimal parameters. Pipeline stopped."
                    )
                return None

            # 更新配置为最优参数，用于下一阶段
            config["strategy"]["parameters"].update(best_params)
            logger.info(f"已找到最优参数: {best_params}，将用于最终验证。")
            logger.info("--- [阶段 3/6] 完成: 超参数优化完成。---")
            if self.session:
                self.session.add_log(f"{log_prefix}: Stage 3/6 passed.")

            # --- 阶段四：最终验证 (标准回测) ---
            logger.info("--- [阶段 4/6] 开始: 使用最优参数进行最终验证 ---")
            if self.session:
                self.session.add_log(f"{log_prefix}: Stage 4/6 - Final Validation started.")

            # 使用更新了最优参数的 config 运行最终回测
            from strategies.strategy_manager import StrategyManager

            logger.info("使用优化后的参数为最终验证创建临时策略管理器。")
            # Assuming strategy_dir is accessible from the existing manager
            temp_strategy_manager = StrategyManager(strategy_dir=self.strategy_manager.strategy_dir, config=config)

            final_results_dict = self.backtest_engine.run_backtest_event_driven(
                strategy_manager=temp_strategy_manager,
                market_data=market_data,
                execution_context=self.execution_context,
            )
            final_results = final_results_dict.get("champion")

            if final_results is None:
                logger.error("最终验证失败: 冠军策略回测结果为空。")
                return None

            logger.info("--- [阶段 4/6] 完成: 最终验证通过。---")
            if self.session:
                self.session.add_log(f"{log_prefix}: Stage 4/6 passed.")

            # --- 阶段五：决策-性能归因分析 (SSOT评估) ---
            logger.info("--- [阶段 5/6] 开始: 决策-性能归因分析 ---")
            if self.session:
                self.session.add_log(f"{log_prefix}: Stage 5/6 - Causal Analysis started.")

            try:
                # 1. 使用本次回测的结果更新 PerformanceAnalyzer
                import json

                from core.performance_analyzer import PerformanceAnalyzer

                self.performance_analyzer = PerformanceAnalyzer(
                    daily_history=final_results,  # 使用最终阶段的回测净值曲线
                    trade_history=self.backtest_engine.get_trade_history(),  # 从引擎获取交易记录
                    initial_capital=initial_capital,
                )
                logger.info("使用当前回测结果更新 PerformanceAnalyzer。")

                # 2. 更新 SSOTEvaluator 中的 performance_analyzer 实例
                self.strategy_evaluator.performance_analyzer = self.performance_analyzer
                logger.info("SSOTEvaluator 已更新至最新的性能分析器实例。")

                # 3. 生成并保存完整报告
                full_report = self.strategy_evaluator.generate_full_report()
                report_path = os.path.join(
                    self.config.get("results_dir", "results"),
                    f"ssot_report_{config_name}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json",
                )
                os.makedirs(os.path.dirname(report_path), exist_ok=True)
                with open(report_path, "w", encoding="utf-8") as f:
                    json.dump(full_report, f, indent=4, ensure_ascii=False, default=str)

                logger.info(f"决策-性能归因报告已生成: {report_path}")
                if self.session:
                    self.session.add_log(f"{log_prefix}: Stage 5/6 passed. Causal analysis report generated.")
                logger.info("--- [阶段 5/6] 完成: 决策-性能归因分析完成。---")

            except Exception as e:
                logger.error(f"阶段五 决策-性能归因分析过程中发生错误: {e}", exc_info=True)
                if self.session:
                    self.session.add_log(f"{log_prefix}: Stage 5 failed. Error during causal analysis.")

            logger.info(f"策略自动评估工作流完成: {config_name}")
            if self.session:
                self.session.add_log(f"{log_prefix}: Completed successfully.")

            return final_results

        except Exception as e:
            logger.error(f"策略评估工作流期间发生错误: {e}", exc_info=True)
            if self.session:
                self.session.add_log(f"{log_prefix}: Failed with error: {e}")
            return None

    def run_training(self, model_type="all"):
        """运行模型训练
        :param model_type: 模型类型 ('all', 'stable', 'trend', 'opportunistic', 'market')
        """
        log_prefix = f"Training(model_type={model_type})"
        if self.session:
            self.session.add_log(f"{log_prefix}: Starting.")

        logger.info(f"开始训练{model_type}模型...")
        try:
            # 使用默认日期（过去3年）
            end_date = datetime.now().strftime("%Y-%m-%d")
            start_date = (datetime.now() - timedelta(days=3 * 365)).strftime("%Y-%m-%d")
            if self.session:
                self.session.add_log(f"{log_prefix}: Date range set from {start_date} to {end_date}.")

            # 运行训练
            if model_type == "all":
                result = self.training_manager.run_full_training(start_date, end_date)
            else:
                result = self.training_manager.train_model(model_type, start_date, end_date)

            logger.info("模型训练完成")
            if self.session:
                self.session.add_log(f"{log_prefix}: Training completed successfully.")
            return result
        except Exception as e:
            logger.error(f"模型训练失败: {e}")
            if self.session:
                self.session.add_log(f"{log_prefix}: FAILED with error: {e}")
            return None

    def run_auto_trading(self, config_name="default_live"):
        """运行自动交易（模拟）"""
        log_prefix = f"AutoTrading(config={config_name})"
        logger.info(f"启动自动交易流程: {log_prefix}")
        if self.session:
            self.session.add_log(f"{log_prefix}: Starting.")

        try:
            # 加载配置
            config = self.config_loader.load_config(config_name)
            if not config:
                logger.error(f"无法加载配置文件 '{config_name}'，自动交易终止。")
                return None

            # 初始化策略管理器
            if not self.initialize_strategy_manager(config):
                logger.error("策略管理器初始化失败，自动交易终止。")
                return None

            # 获取活跃策略（通常是冠军策略）
            active_strategy = self.strategy_manager.get_active_strategy(self.execution_context)
            if not active_strategy:
                logger.error("没有找到活跃的交易策略，自动交易终止。")
                return None

            logger.info(f"活跃策略: {active_strategy.name} (版本: {active_strategy.version})")

            # 获取所需交易标的并加载数据
            symbols = active_strategy.symbols
            logger.info(f"需要加载以下交易标的数据: {symbols}")

            # 在实盘交易中，通常只需要最近的数据来做决策
            # 此处我们模拟一个交易循环，每次获取最新的bar
            # 注意：这是一个简化的示例，实际的实盘系统会更复杂

            logger.info("进入模拟交易循环... (按 Ctrl+C 停止)")
            # 实际的交易循环会在这里，例如使用APScheduler或类似的库来定时触发
            # for new_bar in self.data_manager.stream_live_data(symbols):
            #     market_data.update(new_bar)
            #     signals = active_strategy.generate_signals(market_data)
            #     self.execution_manager.execute_signals(signals)
            #     time.sleep(60) # 等待下一个bar

            logger.info("自动交易模拟完成（占位符）。")
            return {"status": "success", "message": "自动交易模拟完成"}

        except KeyboardInterrupt:
            logger.info("接收到用户中断请求，正在优雅地关闭自动交易流程...")
            return {"status": "stopped", "message": "用户手动停止"}
        except Exception as e:
            logger.error(f"自动交易流程失败: {e}", exc_info=True)
            if self.session:
                self.session.add_log(f"{log_prefix}: FAILED with error: {e}")
            return {"status": "error", "message": str(e)}

    def run_backtest_and_training(self, config_name=None):
        """运行回测和训练一体化流程"""
        logger.info("开始回测和训练一体化流程...")
        try:
            # 阶段1: 执行回测
            logger.info("--- 阶段1: 执行回测 ---")
            if not config_name:
                logger.error("必须提供配置文件名才能运行一体化流程。")
                return None

            # 加载配置
            config = self.config_loader.load_config(config_name)
            if not config:
                logger.error(f"无法加载配置文件 '{config_name}'，一体化流程终止。")
                return None

            # 初始化策略管理器
            self.strategy_manager = self.initialize_strategy_manager(config)
            if not self.strategy_manager:
                logger.error("StrategyManager 初始化失败，一体化流程终止。")
                return None

            # 从StrategyManager获取所有需要的symbols
            symbols = self.strategy_manager.get_required_symbols()
            if not symbols:
                logger.error("无法从策略管理器中获取任何交易标的，终止一体化流程。")
                return None

            # 获取回测时间范围
            start_date = config.get("backtest", {}).get("start_date")
            end_date = config.get("backtest", {}).get("end_date")

            # 为所有symbols加载数据
            all_data = {}
            for symbol in symbols:
                data = self.data_manager.get_data(symbol, start_date=start_date, end_date=end_date)
                if data.empty:
                    logger.warning(f"无法加载 {symbol} 的数据，将跳过该标的。")
                    continue
                all_data[symbol] = data

            if not all_data:
                logger.error("无法为任何指定的交易标的加载数据，终止一体化流程。")
                return None

            # 将数据合并为一个多级索引的DataFrame
            combined_data = pd.concat(all_data.values(), keys=all_data.keys(), axis=1)
            market_data = MarketData(data=combined_data)

            # 运行事件驱动回测
            backtest_results = self.backtest_engine.run_backtest_event_driven(
                strategy_manager=self.strategy_manager,
                market_data=market_data,
                execution_context=self.execution_context,
            )

            if not backtest_results:
                logger.error("回测失败，终止一体化流程")
                return None

            # 暂时只使用冠军策略的结果进行后续处理
            backtest_result = backtest_results.get("champion")
            if backtest_result is None or backtest_result.empty:
                logger.error("冠军策略回测结果为空，终止一体化流程")
                return None

            logger.info("回测完成，准备开始模型训练。")

            # 阶段2: 执行训练
            logger.info("--- 阶段2: 执行模型训练 ---")
            training_result = self.run_training(start_date=start_date, end_date=end_date)
            if not training_result:
                logger.error("训练失败，终止一体化流程")
                return None

            logger.info("回测和训练一体化流程完成")
            return {"backtest_result": backtest_result.to_dict(), "training_result": training_result}
        except Exception as e:
            logger.error(f"回测和训练一体化流程失败: {e}", exc_info=True)
            return None

    def run_hpo(self, strategy_config_name, hpo_config_name):
        """运行超参数优化流程"""
        log_prefix = f"HPO(strategy_config={strategy_config_name}, hpo_config={hpo_config_name})"
        logger.info(f"启动超参数优化流程: {log_prefix}")
        if self.session:
            self.session.add_log(f"{log_prefix}: Starting.")

        try:
            self.hyperparameter_optimizer.run_optimization(
                strategy_config_name=strategy_config_name, hpo_config_name=hpo_config_name
            )
            logger.info("超参数优化流程完成")
            if self.session:
                self.session.add_log(f"{log_prefix}: HPO completed successfully.")
        except Exception as e:
            logger.error(f"超参数优化流程失败: {e}", exc_info=True)
            if self.session:
                self.session.add_log(f"{log_prefix}: FAILED with error: {e}")


def main(args, execution_context):
    """主函数"""
    # 如果严格要求服务，则先进行服务健康检查（轻量级，避免重复初始化）
    if args.require_services:
        config = load_service_config()
        mongodb_host = config.get("mongodb", {}).get("host", "localhost")
        mongodb_port = config.get("mongodb", {}).get("port", 27017)
        mongodb_database = config.get("mongodb", {}).get("database", "trading_system")
        mongodb_uri = f"mongodb://{mongodb_host}:{mongodb_port}/{mongodb_database}"
        redis_host = config.get("redis", {}).get("host", "localhost")
        redis_port = config.get("redis", {}).get("port", 6379)
        # 严格模式，失败则抛错退出
        wait_for_services(mongodb_uri, redis_host, redis_port, strict_mode=True)

    # 初始化量化系统
    quant_system = QuantSystem(session=None, execution_context=execution_context)

    # 根据模式运行
    if args.mode == "evaluate":
        quant_system.run_evaluation_pipeline(
            args.config, getattr(args, "start_date", None), getattr(args, "end_date", None)
        )
    elif args.mode == "training":
        quant_system.run_training(args.model_type)
    elif args.mode == "auto":
        quant_system.run_auto_trading()
    elif args.mode == "all":
        quant_system.run_backtest_and_training(args.config)
    elif args.mode == "hpo":
        if not args.strategy_config or not args.hpo_config:
            logger.error("在 HPO 模式下，必须同时提供 --strategy-config 和 --hpo-config 参数。")
            sys.exit(1)
        quant_system.run_hpo(args.strategy_config, args.hpo_config)
    else:
        logger.error(f"未知的运行模式: {args.mode}")


if __name__ == "__main__":
    # 创建命令行参数解析器
    parser = argparse.ArgumentParser(description="量化分析决策系统")
    parser.add_argument(
        "--mode",
        type=str,
        default="evaluate",
        choices=["evaluate", "training", "auto", "all", "hpo"],
        help="运行模式: evaluate(策略评估), training(训练), auto(自动交易), all(评估+训练), hpo(超参数优化)",
    )
    parser.add_argument("--config", type=str, help="策略评估的配置名称")
    parser.add_argument("--start_date", type=str, help="评估开始日期 (YYYY-MM-DD)")
    parser.add_argument("--end_date", type=str, help="评估结束日期 (YYYY-MM-DD)")
    parser.add_argument(
        "--model-type",
        type=str,
        default="all",
        choices=["all", "stable", "trend", "opportunistic", "market"],
        help="训练模型类型",
    )
    parser.add_argument(
        "--require-services", action="store_true", help="严格模式：启动前强制检查 MongoDB/Redis 服务健康，不通过则退出"
    )
    parser.add_argument("--strategy-config", type=str, help="HPO模式下待优化策略的基础配置文件名")
    parser.add_argument("--hpo-config", type=str, help="HPO模式下的优化器配置文件名")
    parser.add_argument(
        "--account-tag",
        type=str,
        default="champion",
        choices=["champion", "challenger"],
        help="灰度发布模式下的账户标识",
    )

    # 解析命令行参数
    cli_args = parser.parse_args()

    # 创建执行上下文
    execution_context = {"account_tag": cli_args.account_tag}

    # The second argument to main is the execution_context, not a session object.
    main(cli_args, execution_context=execution_context)
