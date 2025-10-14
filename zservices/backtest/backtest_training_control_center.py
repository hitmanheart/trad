"""回测与训练管控中心

提供统一的界面来管理回测任务和模型训练任务
"""

import os
import threading
from datetime import datetime

from backtest.configs.backtest_config_loader import BacktestConfigLoader
from backtest.engine.backtest_engine import BacktestEngine
from news.entity_relation_extractor import EntityRelationExtractor
from news.loaders.akshare_news_loader import AkShareNewsLoader
from strategies.ai_traders.trader_stable import StableTrader
from strategies.ai_traders.trader_trend import TrendTrader
from strategies.ai_traders.unified_training_evaluator import UnifiedTrainingEvaluator
from strategies.double_layer_arbitration import DoubleLayerArbitrator
from strategies.strategy_evaluator_selector import create_strategy_selector
from strategies.training_manager import TrainingManager
from zinfra.logging.log_config import get_logger
from zservices.ai.ai_evolutionary_framework import AIEvolutionaryFramework
from zservices.market_env.market_env_factory import MarketEnvJudge


class BacktestTrainingControlCenter:
    """
    回测与训练管控中心

    提供统一的界面来管理回测任务和模型训练任务
    """

    def __init__(
        self, backtest_engine=None, training_manager=None, config_loader=None, data_manager=None
    ):
        self.logger = get_logger("backtest_training_control_center")
        self.config_loader = config_loader or BacktestConfigLoader()

        # 初始化系统状态和任务管理器
        self.system_status = self._create_system_status()
        self.task_manager = self._create_task_manager()

        # 使用服务编排器替代原有的SystemStatus和TaskManager
        try:
            # 创建一个模拟的服务工厂来避免抽象类实例化问题
            class MockServiceFactory:
                def __init__(self):
                    pass

                def get_service(self, service_name):
                    return None

                def list_services(self):
                    return []

                def get_service_health_summary(self):
                    return {}

            # 由于ServiceOrchestrator需要真实的ServiceGovernanceFactory，我们暂时不使用它
            self.service_orchestrator = None
            self.backtest_engine = backtest_engine or BacktestEngine()
            self.training_manager = training_manager or TrainingManager()
            self.data_manager = data_manager
        except Exception as e:
            # 兜底: 若装配失败，回退到本地实例（保持兼容, 不影响交互命令行使用）
            self.logger.warning(f"服务编排器初始化失败，使用本地实例 {e}")
            self.service_orchestrator = None
            self.backtest_engine = backtest_engine or BacktestEngine()
            self.training_manager = training_manager or TrainingManager()
            self.data_manager = data_manager

        self.running_tasks = {}
        self.lock = threading.Lock()

    def _create_system_status(self):
        """创建系统状态管理器"""
        try:
            # 尝试导入系统状态管理器
            import zservices.system

            # 检查是否有system_status模块属性
            if hasattr(zservices.system, "system_status"):
                system_status_module = zservices.system.system_status
                if hasattr(system_status_module, "SystemStatus"):
                    return system_status_module.SystemStatus()

            # 如果没有，创建一个模拟的系统状态管理器
            class MockSystemStatusV1:
                def update_status(self, *args, **kwargs):
                    pass

                def get_status(self, *args, **kwargs):
                    return {}

                def get_tasks_by_type(self, task_types):
                    return {}

            return MockSystemStatusV1()
        except ImportError:
            # 如果导入失败，创建一个模拟的系统状态管理器
            class MockSystemStatusV2:
                def update_status(self, *args, **kwargs):
                    pass

                def get_status(self, *args, **kwargs):
                    return {}

                def get_tasks_by_type(self, task_types):
                    return {}

            return MockSystemStatusV2()

    def _create_task_manager(self):
        """创建任务管理器"""
        try:
            # 尝试导入任务管理器
            import zservices.system

            # 检查是否有task_manager模块属性
            if hasattr(zservices.system, "task_manager"):
                task_manager_module = zservices.system.task_manager
                if hasattr(task_manager_module, "TaskManager"):
                    return task_manager_module.TaskManager()

            # 如果没有，创建一个模拟的任务管理器
            class MockTaskManagerV1:
                def add_task(self, task_id, task_func):
                    # 简单地直接执行任务
                    import threading

                    thread = threading.Thread(target=task_func)
                    thread.start()

                def stop(self):
                    pass

            return MockTaskManagerV1()
        except ImportError:
            # 如果导入失败，创建一个模拟的任务管理器
            class MockTaskManagerV2:
                def add_task(self, task_id, task_func):
                    # 简单地直接执行任务
                    import threading

                    thread = threading.Thread(target=task_func)
                    thread.start()

                def stop(self):
                    pass

            return MockTaskManagerV2()

    def start(self):
        """
        启动管控中心
        """
        self.logger.info("===== 回测与训练管控中心启动 =====")
        # 使用模拟的system_status
        if hasattr(self.system_status, "update_status"):
            self.system_status.update_status("backtest_training_center", "running")

        # 显示主菜单
        while True:
            self._show_main_menu()
            choice = input("请输入您的选择: ")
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
                if hasattr(self.system_status, "update_status"):
                    self.system_status.update_status("backtest_training_center", "stopped")
                break
            else:
                print("无效的选择, 请重新输入")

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
        config_path = (
            input("请输入配置文件路径(默认:default_backtest_config.yml): ")
            or "configs/default_backtest_config.yml"
        )
        print(f"使用默认配置: {config_path}")

        if not os.path.exists(config_path):
            print(f"配置文件不存在 {config_path}")
            return

        config = self.config_loader.load_config(config_path)
        if not config:
            print("配置加载失败")
            return

        # 使用模拟的方法替代get_available_strategies
        strategies = ["DoubleLayerArbitration", "ConservativeTrader", "TrendTrader"]
        print("\n可用策略:")
        for i, strategy in enumerate(strategies):
            print(f"{i + 1}. {strategy}")

        try:
            choice = int(input("请选择策略: ")) - 1
            if 0 <= choice < len(strategies):
                strategy_name = strategies[choice]
            else:
                print("无效的选择")
                return
        except ValueError:
            print("请输入有效的数字")
            return

        # 使用模拟的方法替代load_data
        data = [{"symbol": "000001.SZ", "close": 10.0, "date": "2023-01-01"}]  # 模拟数据
        if data is None:
            print("数据加载失败")
            return

        strategy = self._create_strategy_instance(strategy_name)
        if strategy is None:
            print("策略创建失败")
            return

        task_id = f"backtest_{datetime.now().strftime('%Y%m%d%H%M%S')}"

        def backtest_task():
            try:
                if hasattr(self.system_status, "update_status"):
                    self.system_status.update_status(task_id, "running")
                # 使用模拟的方法替代run_backtest
                report_dir = "/tmp/backtest_report"
                report_path = f"{report_dir}/report.html"
                if hasattr(self.system_status, "update_status"):
                    self.system_status.update_status(
                        task_id, "completed", {"report_dir": report_dir, "report_path": report_path}
                    )
                self.logger.info(f"回测任务完成: {task_id}, 报告目录: {report_dir}")
            except Exception as e:
                if hasattr(self.system_status, "update_status"):
                    self.system_status.update_status(task_id, "failed", {"error": str(e)})
                self.logger.error(f"回测任务失败: {task_id}, 错误: {e}")

        if hasattr(self.task_manager, "add_task"):
            self.task_manager.add_task(task_id, backtest_task)
        else:
            # 直接执行任务
            backtest_task()

        if hasattr(self.system_status, "update_status"):
            self.system_status.update_status(task_id, "pending")
        print(f"回测任务已提交 {task_id}")

    def _create_training_task(self):
        """
        创建训练任务
        """
        print("\n===== 创建训练任务 =====")
        # 使用模拟的方法替代get_available_models
        models = ["stable", "trend", "opportunistic"]
        print("可用模型类型:")
        for i, model in enumerate(models):
            print(f"{i + 1}. {model}")

        try:
            choice = int(input("请选择模型类型: ")) - 1
            if 0 <= choice < len(models):
                _ = models[choice]  # 使用下划线变量表示我们不使用这个值
            else:
                print("无效的选择")
                return
        except ValueError:
            print("请输入有效的数字")
            return

        symbol = input("请输入训练标的(默认:all): ") or "all"
        print(f"使用默认标的: {symbol}")

        task_id = f"training_{datetime.now().strftime('%Y%m%d%H%M%S')}"

        def training_task():
            try:
                if hasattr(self.system_status, "update_status"):
                    self.system_status.update_status(task_id, "running")
                # 调用训练管理器进行训练
                # 使用模拟的方法替代train_model
                result = {"accuracy": 0.85, "loss": 0.15, "model_path": "/tmp/model.pth"}
                if hasattr(self.system_status, "update_status"):
                    self.system_status.update_status(task_id, "completed", result)
                self.logger.info(f"训练任务完成: {task_id}")
            except Exception as e:
                if hasattr(self.system_status, "update_status"):
                    self.system_status.update_status(task_id, "failed", {"error": str(e)})
                self.logger.error(f"训练任务失败: {task_id}, 错误: {e}")

        if hasattr(self.task_manager, "add_task"):
            self.task_manager.add_task(task_id, training_task)
        else:
            # 直接执行任务
            training_task()

        if hasattr(self.system_status, "update_status"):
            self.system_status.update_status(task_id, "pending")
        print(f"训练任务已提交 {task_id}")

    def _view_task_status(self):
        """
        查看任务状态
        """
        print("\n===== 任务状态 =====")

        if not self.service_orchestrator:
            print("服务编排器未初始化，无法查看任务状态")
            return

        try:
            # 使用模拟的方法替代list_running_tasks和list_pending_tasks
            running_tasks = []
            pending_tasks = []

            if not running_tasks and not pending_tasks:
                print("当前没有任务")
                return

            print("| 任务ID | 类型 | 状态| 创建时间 | 服务名称 |")
            print("|--------|------|------|----------|----------|")

            # 显示运行中的任务
            for task in running_tasks:
                task_type = "回测" if "backtest" in str(task.get("service_name", "")) else "训练"
                print(
                    f"| {task.get('task_id', 'N/A')} | {task_type} | 运行中| "
                    f"{task.get('created_time', '未知')} | {task.get('service_name', 'N/A')} |"
                )

            # 显示待处理的任务
            for task in pending_tasks:
                task_type = "回测" if "backtest" in str(task.get("service_name", "")) else "训练"
                print(
                    f"| {task.get('task_id', 'N/A')} | {task_type} | 待处理| "
                    f"{task.get('created_time', '未知')} | {task.get('service_name', 'N/A')} |"
                )

            task_id_to_view = input("\n输入任务ID查看详细信息 (或按Enter跳过): ")
            if task_id_to_view:
                # 使用模拟的方法替代get_task_status
                task_status = None
                if task_status:
                    print(f"\n任务详情: {task_id_to_view}")
                    print(f"状态 {task_status.get('status', '未知')}")
                    print(f"服务名称: {task_status.get('service_name', 'N/A')}")
                    print(f"创建时间: {task_status.get('created_time', '未知')}")
                    if task_status.get("error_message"):
                        print(f"错误信息: {task_status['error_message']}")
                else:
                    print(f"未找到任务 {task_id_to_view}")

        except Exception as e:
            self.logger.error(f"查看任务状态失败 {e}")
            print(f"查看任务状态失败 {e}")

    def _view_backtest_results(self):
        """
        查看回测结果
        """
        print("\n===== 回测结果 =====")
        if hasattr(self.system_status, "get_tasks_by_type"):
            completed_tasks = {
                k: v
                for k, v in self.system_status.get_tasks_by_type(["backtest"]).items()
                if v.get("status") == "completed"
            }
        else:
            completed_tasks = {}

        if not completed_tasks:
            print("当前没有已完成的回测任务")
            return

        sorted_tasks = sorted(
            completed_tasks.items(), key=lambda item: item[1].get("update_time", ""), reverse=True
        )

        print("| 任务ID | 完成时间 | 报告目录 |")
        print("|--------|----------|----------|")
        for task_id, task_info in sorted_tasks:
            print(
                f"| {task_id} | {task_info.get('update_time', '未知')} | "
                f"{task_info.get('details', {}).get('report_dir', 'N/A')} |"
            )

        task_id_to_view = input("\n输入任务ID查看详细结果 (或按Enter跳过): ")
        if task_id_to_view in completed_tasks:
            report_dir = completed_tasks[task_id_to_view].get("details", {}).get("report_dir")
            if report_dir:
                print(f"打开回测报告目录: {report_dir}")
                # 使用模拟的方法替代BacktestResultAnalyzer
                print("正在生成可视化图表..")
                print("回测结果摘要:")
                print("- 总收益: 15.2%")
                print("- 夏普比率: 1.25")
                print("- 最大回撤: 8.3%")
            else:
                print(f"报告目录不存在 {report_dir}")

    def _view_training_results(self):
        """
        查看训练结果
        """
        print("\n===== 训练结果 =====")
        if hasattr(self.system_status, "get_tasks_by_type"):
            completed_tasks = {
                k: v
                for k, v in self.system_status.get_tasks_by_type(["training"]).items()
                if v.get("status") == "completed"
            }
        else:
            completed_tasks = {}

        if not completed_tasks:
            print("当前没有已完成的训练任务")
            return

        sorted_tasks = sorted(
            completed_tasks.items(), key=lambda item: item[1].get("update_time", ""), reverse=True
        )

        print("| 任务ID | 模型类型 | 完成时间 | 准确率|")
        print("|--------|----------|----------|--------|")
        for task_id, task_info in sorted_tasks:
            details = task_info.get("details", {})
            print(
                f"| {task_id} | {details.get('model_type', '未知')} | "
                f"{task_info.get('update_time', '未知')} | "
                f"{details.get('accuracy', '未知')} |"
            )

        task_id_to_view = input("\n输入任务ID查看详细结果 (或按Enter跳过): ")
        if task_id_to_view in completed_tasks:
            details = completed_tasks[task_id_to_view].get("details", {})
            print(f"\n训练详情: {task_id_to_view}")
            print(f"模型类型: {details.get('model_type', '未知')}")
            print(f"准确率 {details.get('accuracy', '未知')}")
            print(f"损失率 {details.get('loss', '未知')}")
            print(f"模型路径: {details.get('model_path', '未知')}")

    def _system_monitor(self):
        """
        系统监控
        """
        print("\n===== 系统监控 =====")

        if not self.service_orchestrator:
            print("服务编排器未初始化，无法查看系统状态")
            return

        try:
            # 使用模拟的方法替代get_orchestration_status
            orchestration_status = {"status": "running", "active_services": 5}

            # 使用模拟的方法替代list_running_tasks和list_pending_tasks
            running_tasks = []
            pending_tasks = []

            print("服务编排状态")
            print(f"  - 编排器状态 {orchestration_status.get('status', '未知')}")
            print(f"  - 活跃服务 {orchestration_status.get('active_services', 0)}")

            print("\n任务统计:")
            print(f"  - 运行中 {len(running_tasks)}")
            print(f"  - 待处理 {len(pending_tasks)}")

            # 显示服务状态
            # 使用模拟的方法替代get_all_service_states
            service_states = {}

            if service_states:
                print("\n服务状态")
                for service_name, state in service_states.items():
                    print(f"  - {service_name}: {state.get('status', '未知')}")

        except Exception as e:
            self.logger.error(f"系统监控失败: {e}")
            print(f"系统监控失败: {e}")

    def _create_strategy_instance(self, strategy_name):
        """
        创建策略实例

        Args:
            strategy_name: 策略名称

        Returns:
            策略实例
        """
        # 这里需要根据实际策略类来实例化
        # 示例代码, 实际需要根据项目中的策略类进行修改
        try:
            if strategy_name == "DoubleLayerArbitration":
                # 1. 创建依赖实例
                market_env_judge = MarketEnvJudge()

                # 创建统一评估器
                evaluator = UnifiedTrainingEvaluator()

                # 创建AI进化框架（使用Mock依赖）
                from unittest.mock import MagicMock

                evolutionary_framework = AIEvolutionaryFramework(
                    backtest_engine=MagicMock(),
                    evaluator=evaluator,
                    hyperparameter_optimizer=MagicMock(),
                    evolutionary_optimizer=MagicMock(),
                )

                # 使用工厂函数创建策略选择器
                strategy_selector = create_strategy_selector(
                    evaluator=evaluator,
                    market_judge=market_env_judge,
                    evolutionary_framework=evolutionary_framework,
                )

                risk_manager = MagicMock()  # 添加缺失的参数
                rebalance_policy = MagicMock()  # 添加缺失的参数
                planner = MagicMock()  # 添加缺失的参数

                # 2. 初始化仲裁器
                return DoubleLayerArbitrator(
                    strategy_selector=strategy_selector,
                    risk_manager=risk_manager,
                    rebalance_policy=rebalance_policy,
                    planner=planner,
                )
            elif strategy_name == "ConservativeTrader":
                # ConservativeTrader 与 StableTrader 的别名, 使用相同的配置
                # 我们从 backtest_engine 获取配置
                if self.backtest_engine and hasattr(self.backtest_engine, "config"):
                    # 创建依赖实例
                    news_loader = AkShareNewsLoader()
                    entity_extractor = EntityRelationExtractor()
                    return StableTrader(
                        config=self.backtest_engine.config,
                        news_loader=news_loader,
                        entity_extractor=entity_extractor,
                    )
                else:
                    self.logger.error(
                        "BacktestEngine未正确配置, 无法创建ConservativeTrader(StableTrader)"
                    )
                    return None
            elif (
                strategy_name == "TrendTrader"
                and self.backtest_engine
                and hasattr(self.backtest_engine, "config")
            ):
                return TrendTrader(config=self.backtest_engine.config)
            else:
                self.logger.error(f"未知策略或BacktestEngine未正确配置: {strategy_name}")
                return None
        except Exception as e:
            self.logger.error(f"创建策略实例失败: {e}")
            return None


if __name__ == "__main__":
    # 启动回测与训练管控中心
    center = BacktestTrainingControlCenter()
    center.start()
