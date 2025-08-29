import os
import threading

from datetime import datetime

from backtest.configs.backtest_config_loader import BacktestConfigLoader
from backtest.engine.backtest_engine import BacktestEngine
from backtest.results.result_analyzer import BacktestResultAnalyzer
from core.evaluation.ssot_evaluator import RewardMechanism, SSOTEvaluator
from core.logging.log_config import get_logger
from core.signal_to_order import SignalConverter
from core.system_status import SystemStatus
from strategies.ai_traders.trader_opportunistic import OpportunisticTrader
from strategies.ai_traders.trader_stable import StableTrader
from strategies.ai_traders.trader_trend import TrendTrader
from strategies.double_layer_arbitration import DoubleLayerArbitrator
from strategies.market_env_judge import MarketEnvJudge
from strategies.planner import Planner
from strategies.rebalance_policy import RebalancePolicy
from strategies.risk.risk_manager import RiskManager
from strategies.strategy_evaluator_selector import StrategySelector
from strategies.training_manager import TrainingManager
from tasks.task_manager import TaskManager


class BacktestTrainingControlCenter:
    """
    回测与训练管控中心
    提供统一的界面来管理回测任务和模型训练任务
    """

    def __init__(self, backtest_engine=None, training_manager=None, config_loader=None, data_manager=None):
        self.logger = get_logger("backtest_training_control_center")
        self.config_loader = config_loader or BacktestConfigLoader()
        self.task_manager = TaskManager()
        self.system_status = SystemStatus()
        self.backtest_engine = backtest_engine or BacktestEngine()
        self.training_manager = training_manager or TrainingManager()
        self.data_manager = data_manager
        self.running_tasks = {}
        self.lock = threading.Lock()

    def start(self):
        """
        启动管控中心
        """
        self.logger.info("===== 回测与训练管控中心启动 =====")
        self.system_status.update_status("backtest_training_center", "running")

        # 显示主菜单
        while True:
            self._show_main_menu()
            choice = input("请选择操作 (1-7): ")

            if choice == "1":
                self._create_backtest_task()
            elif choice == "2":
                self._create_training_task()
            elif choice == "3":
                self._view_task_status()
            elif choice == "4":
                self._view_backtest_results()
            elif choice == "5":
                self._view_training_results()
            elif choice == "6":
                self._system_monitor()
            elif choice == "7":
                self.logger.info("===== 回测与训练管控中心关闭 =====")
                self.system_status.update_status("backtest_training_center", "stopped")
                break
            else:
                print("无效的选择，请重新输入")

    def _show_main_menu(self):
        """
        显示主菜单
        """
        print("\n===== 回测与训练管控中心 =====")
        print("1. 创建回测任务")
        print("2. 创建训练任务")
        print("3. 查看任务状态")
        print("4. 查看回测结果")
        print("5. 查看训练结果")
        print("6. 系统监控")
        print("7. 退出")
        print("============================")

    def _create_backtest_task(self):
        """
        创建回测任务
        """
        print("\n===== 创建回测任务 =====")

        # 选择配置文件
        config_path = input("请输入配置文件路径 (直接回车使用默认配置): ").strip()
        if not config_path:
            project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
            config_path = os.path.join(project_root, "backtest", "configs", "backtest_config_template.json")
            print(f"使用默认配置: {config_path}")

        # 验证配置文件
        if not os.path.exists(config_path):
            print(f"配置文件不存在: {config_path}")
            return

        # 加载配置
        config = self.config_loader.load_config(config_path)
        if config is None:
            print("配置加载失败")
            return

        # 选择策略
        print("\n可用策略:")
        strategies = ["DoubleLayerArbitration", "ConservativeTrader", "TrendTrader", "OpportunisticTrader"]
        for i, strategy in enumerate(strategies):
            print(f"{i + 1}. {strategy}")

        strategy_choice = input("请选择策略 (1-4): ").strip()
        try:
            strategy_index = int(strategy_choice) - 1
            if 0 <= strategy_index < len(strategies):
                strategy_name = strategies[strategy_index]
                print(f"选择策略: {strategy_name}")
            else:
                print("无效的选择")
                return
        except ValueError:
            print("请输入有效的数字")
            return

        # 创建回测引擎
        self.backtest_engine = BacktestEngine(config_path)

        # 加载数据
        symbol = input("请输入标的代码 (如: 000001.SZ): ").strip()
        if not symbol:
            symbol = "000001.SZ"  # 默认上证指数
            print(f"使用默认标的: {symbol}")

        data = self.backtest_engine.load_data(symbol)
        if data.empty:
            print("数据加载失败")
            return

        # 创建策略实例 (这里需要根据实际策略类来实例化)
        strategy = self._create_strategy_instance(strategy_name)
        if strategy is None:
            print("策略创建失败")
            return

        # 创建回测任务
        task_id = f"backtest_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        print(f"创建回测任务: {task_id}")

        # 提交任务到任务管理器
        def backtest_task():
            try:
                self.system_status.update_status(task_id, "running")
                self.backtest_engine.run_backtest(strategy_or_config=strategy, data=data)
                report_path = self.backtest_engine.generate_report()
                report_dir = os.path.dirname(report_path)
                self.system_status.update_status(
                    task_id, "completed", {"report_dir": report_dir, "report_path": report_path}
                )
                self.logger.info(f"回测任务完成: {task_id}, 报告目录: {report_dir}")
            except Exception as e:
                self.system_status.update_status(task_id, "failed", {"error": str(e)})
                self.logger.error(f"回测任务失败: {task_id}, 错误: {e}")

        self.task_manager.add_task(task_id, backtest_task)
        self.system_status.update_status(task_id, "pending")
        print(f"回测任务已提交: {task_id}")

    def _create_training_task(self):
        """
        创建训练任务
        """
        print("\n===== 创建训练任务 =====")

        # 选择模型类型
        print("可用模型类型:")
        models = ["LSTM", "GRU", "Transformer", "XGBoost", "LightGBM"]
        for i, model in enumerate(models):
            print(f"{i + 1}. {model}")

        model_choice = input("请选择模型类型 (1-5): ").strip()
        try:
            model_index = int(model_choice) - 1
            if 0 <= model_index < len(models):
                model_type = models[model_index]
                print(f"选择模型: {model_type}")
            else:
                print("无效的选择")
                return
        except ValueError:
            print("请输入有效的数字")
            return

        # 输入训练参数
        epochs = input("请输入训练轮数 (默认: 100): ").strip()
        epochs = int(epochs) if epochs else 100

        batch_size = input("请输入批次大小 (默认: 32): ").strip()
        batch_size = int(batch_size) if batch_size else 32

        learning_rate = input("请输入学习率 (默认: 0.001): ").strip()
        learning_rate = float(learning_rate) if learning_rate else 0.001

        # 选择训练数据
        symbol = input("请输入标的代码 (如: 000001.SZ): ").strip()
        if not symbol:
            symbol = "000001.SZ"  # 默认上证指数
            print(f"使用默认标的: {symbol}")

        # 创建训练任务
        task_id = f"training_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        print(f"创建训练任务: {task_id}")

        # 提交任务到任务管理器
        def training_task():
            try:
                self.system_status.update_status(task_id, "running")
                # 调用训练管理器进行训练
                result = self.training_manager.train_model(
                    model_type=model_type,
                    symbol=symbol,
                    epochs=epochs,
                    batch_size=batch_size,
                    learning_rate=learning_rate,
                )
                self.system_status.update_status(task_id, "completed", result)
                self.logger.info(f"训练任务完成: {task_id}")
            except Exception as e:
                self.system_status.update_status(task_id, "failed", {"error": str(e)})
                self.logger.error(f"训练任务失败: {task_id}, 错误: {e}")

        self.task_manager.add_task(task_id, training_task)
        self.system_status.update_status(task_id, "pending")
        print(f"训练任务已提交: {task_id}")

    def _view_task_status(self):
        """
        查看任务状态
        """
        print("\n===== 任务状态 =====")
        tasks = self.system_status.get_tasks_by_type(["backtest", "training"])

        if not tasks:
            print("当前没有任务")
            return

        print("| 任务ID | 类型 | 状态 | 创建时间 | 上次更新时间 |")
        print("|--------|------|------|----------|--------------|")

        for task_id, task_info in tasks.items():
            task_type = "回测" if task_id.startswith("backtest") else "训练"
            status = task_info.get("status", "未知")
            create_time = task_info.get("create_time", "未知")
            update_time = task_info.get("update_time", "未知")
            print(f"| {task_id} | {task_type} | {status} | {create_time} | {update_time} |")

        # 查看详细信息
        task_id = input("请输入要查看详细信息的任务ID (直接回车返回): ").strip()
        if task_id and task_id in tasks:
            task_info = tasks[task_id]
            print(f"\n任务详情: {task_id}")
            print(f"类型: {'回测' if task_id.startswith('backtest') else '训练'}")
            print(f"状态: {task_info.get('status', '未知')}")
            print(f"创建时间: {task_info.get('create_time', '未知')}")
            print(f"上次更新时间: {task_info.get('update_time', '未知')}")
            print(f"详细信息: {task_info.get('details', '无')}")

    def _view_backtest_results(self):
        """
        查看回测结果
        """
        print("\n===== 回测结果 =====")

        # 获取所有已完成的回测任务
        backtest_tasks = {
            k: v
            for k, v in self.system_status.get_tasks_by_type(["backtest"]).items()
            if v.get("status") == "completed"
        }

        if not backtest_tasks:
            print("当前没有已完成的回测任务")
            return

        # 按时间排序
        sorted_tasks = sorted(backtest_tasks.items(), key=lambda x: x[1].get("update_time", ""), reverse=True)

        print("| 任务ID | 完成时间 | 报告目录 |")
        print("|--------|----------|----------|")

        for task_id, task_info in sorted_tasks:
            update_time = task_info.get("update_time", "未知")
            report_dir = task_info.get("details", {}).get("report_dir", "未知")
            print(f"| {task_id} | {update_time} | {report_dir} |")

        # 选择要查看的回测结果
        task_id = input("请输入要查看的回测任务ID (直接回车返回): ").strip()
        if task_id and task_id in backtest_tasks:
            report_dir = backtest_tasks[task_id].get("details", {}).get("report_dir")
            if report_dir and os.path.exists(report_dir):
                print(f"打开回测报告目录: {report_dir}")
                # 使用结果分析器加载并显示结果
                analyzer = BacktestResultAnalyzer(report_dir)
                if analyzer.load_results():
                    analyzer.print_summary()
                    # 可视化结果
                    visualize = input("是否显示可视化图表? (y/n): ").strip().lower()
                    if visualize == "y":
                        # 这里可以调用可视化函数
                        print("正在生成可视化图表...")
            else:
                print(f"报告目录不存在: {report_dir}")

    def _view_training_results(self):
        """
        查看训练结果
        """
        print("\n===== 训练结果 =====")

        # 获取所有已完成的训练任务
        training_tasks = {
            k: v
            for k, v in self.system_status.get_tasks_by_type(["training"]).items()
            if v.get("status") == "completed"
        }

        if not training_tasks:
            print("当前没有已完成的训练任务")
            return

        # 按时间排序
        sorted_tasks = sorted(training_tasks.items(), key=lambda x: x[1].get("update_time", ""), reverse=True)

        print("| 任务ID | 模型类型 | 完成时间 | 准确率 |")
        print("|--------|----------|----------|--------|")

        for task_id, task_info in sorted_tasks:
            model_type = task_info.get("details", {}).get("model_type", "未知")
            update_time = task_info.get("update_time", "未知")
            accuracy = task_info.get("details", {}).get("accuracy", "未知")
            print(f"| {task_id} | {model_type} | {update_time} | {accuracy} |")

        # 选择要查看的训练结果
        task_id = input("请输入要查看的训练任务ID (直接回车返回): ").strip()
        if task_id and task_id in training_tasks:
            details = training_tasks[task_id].get("details", {})
            print(f"\n训练详情: {task_id}")
            print(f"模型类型: {details.get('model_type', '未知')}")
            print(f"训练轮数: {details.get('epochs', '未知')}")
            print(f"准确率: {details.get('accuracy', '未知')}")
            print(f"损失值: {details.get('loss', '未知')}")
            print(f"模型路径: {details.get('model_path', '未知')}")

    def _system_monitor(self):
        """
        系统监控
        """
        print("\n===== 系统监控 =====")

        # 获取系统状态
        status = self.system_status.get_system_status()

        print("服务状态:")
        for service, service_status in status.get("services", {}).items():
            print(f"  - {service}: {service_status}")

        print("\n资源使用:")
        resources = status.get("resources", {})
        print(f"  - CPU使用率: {resources.get('cpu_usage', '未知')}%")
        print(f"  - 内存使用率: {resources.get('memory_usage', '未知')}%")
        print(f"  - 磁盘使用率: {resources.get('disk_usage', '未知')}%")

        print("\n任务统计:")
        task_stats = status.get("task_stats", {})
        print(f"  - 总任务数: {task_stats.get('total', 0)}")
        print(f"  - 运行中: {task_stats.get('running', 0)}")
        print(f"  - 已完成: {task_stats.get('completed', 0)}")
        print(f"  - 失败: {task_stats.get('failed', 0)}")

    def _create_strategy_instance(self, strategy_name):
        """
        创建策略实例

        Args:
            strategy_name: 策略名称

        Returns:
            策略实例
        """
        # 这里需要根据实际策略类来实例化
        # 示例代码，实际需要根据项目中的策略类进行修改
        try:
            if strategy_name == "DoubleLayerArbitration":
                # 1. 创建依赖实例
                ssot_evaluator = SSOTEvaluator(reward_mechanism=RewardMechanism())
                market_judge = MarketEnvJudge()
                # TODO: data_provider 依赖缺失，暂时用 None
                strategy_selector = StrategySelector(ssot_evaluator, market_judge, None)
                risk_manager = RiskManager()
                rebalance_policy = RebalancePolicy()
                signal_converter = SignalConverter()
                planner = Planner(
                    rebalance_policy=rebalance_policy, risk_manager=risk_manager, signal_converter=signal_converter
                )

                # 2. 初始化仲裁器
                return DoubleLayerArbitrator(
                    strategy_selector=strategy_selector,
                    risk_manager=risk_manager,
                    rebalance_policy=rebalance_policy,
                    planner=planner,
                )
            elif strategy_name == "ConservativeTrader":
                # ConservativeTrader 是 StableTrader 的别名，使用相同的配置
                # 我们从 backtest_engine 获取配置
                if self.backtest_engine and self.backtest_engine.config:
                    return StableTrader(config=self.backtest_engine.config)
                else:
                    self.logger.error("BacktestEngine未正确配置，无法创建ConservativeTrader(StableTrader)")
                    return None
            elif strategy_name == "TrendTrader":
                if self.backtest_engine and self.backtest_engine.config:
                    return TrendTrader(config=self.backtest_engine.config)
                else:
                    self.logger.error("BacktestEngine未正确配置，无法创建TrendTrader")
                    return None
            elif strategy_name == "OpportunisticTrader":
                return OpportunisticTrader()
            else:
                self.logger.error(f"未知策略: {strategy_name}")
                return None
        except Exception as e:
            self.logger.error(f"创建策略实例失败: {e}")
            return None


if __name__ == "__main__":
    # 启动回测与训练管控中心
    control_center = BacktestTrainingControlCenter()
    control_center.start()
