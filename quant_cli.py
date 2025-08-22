import argparse
import json
import os
import sys
import time

from datetime import datetime, timedelta

# 添加项目根目录到Python路径
project_root = os.path.abspath(os.path.dirname(__file__))
if project_root not in sys.path:
    sys.path.append(project_root)

# 导入自定义日志器
from utils.log_config import get_logger

logger = get_logger("Main")

# 轻量依赖可保留顶层导入
from services.service_health import wait_for_services
# 统一配置入口
from config.config_manager import get_config, get_database_config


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
        mongo_uri = str(db_cfg.get("mongodb_uri", "mongodb://localhost:27017/"))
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
                "database": cfg_full.get("mongodb", {}).get("database", db_cfg.get("mongodb_database", "trading_system")),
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

    def __init__(self):
        self.backtest_engine = None
        self.data_manager = None
        self.config_loader = None
        self.result_analyzer = None
        self.control_center = None
        self.training_manager = None
        self.initialize_components()

    def initialize_components(self):
        """初始化系统组件（延迟导入重型依赖，避免仅调用轻量函数时失败）"""
        logger.info("开始初始化量化系统组件...")
        start_time = time.time()

        # 延迟导入：回测与数据模块
        from backtest.configs.config_loader import BacktestConfigLoader
        from backtest.data.data_manager import BacktestDataManager
        from backtest.engine.backtest_engine import BacktestEngine
        from backtest.results.result_analyzer import BacktestResultAnalyzer
        # 延迟导入：板块轮动分析器与训练管理器
        from strategies.sector_rotation_analyzer import SectorRotationAnalyzer
        from strategies.training_manager import TrainingManager
        # 延迟导入：回测训练管控中心
        from core.backtest_training_control_center import BacktestTrainingControlCenter

        # 初始化配置加载器
        self.config_loader = BacktestConfigLoader()
        logger.info("配置加载器初始化完成")

        # 初始化板块轮动分析器
        self.sector_rotation_analyzer = SectorRotationAnalyzer()
        logger.info("板块轮动分析器初始化完成")

        # 初始化数据管理器
        self.data_manager = BacktestDataManager()
        logger.info("数据管理器初始化完成")

        # 初始化回测引擎
        self.backtest_engine = BacktestEngine(config_loader=self.config_loader, data_manager=self.data_manager)
        logger.info("回测引擎初始化完成")

        # 初始化结果分析器
        self.result_analyzer = BacktestResultAnalyzer()
        logger.info("结果分析器初始化完成")

        # 初始化训练管理器（注意：其依赖 gymnasium，若缺失将于实际使用时报错）
        self.training_manager = TrainingManager()
        self.training_manager.setup(self.data_manager.data_loader, self.data_manager.data_loader.stock_pool_manager)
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

        self.risk_manager = RiskManager(self.config_loader.config)
        logger.info("风险管理器初始化完成")

        # 初始化策略评估器
        from core.evaluation.ssot_evaluator import SSOTEvaluator

        self.strategy_evaluator = SSOTEvaluator()
        logger.info("策略评估器初始化完成")

        # 初始化市场环境判断器
        from strategies.market_env_judge import MarketEnvJudge

        self.market_judge = MarketEnvJudge()
        logger.info("市场环境判断器初始化完成")

        # 保存配置引用
        self.config = self.config_loader.config

        end_time = time.time()
        logger.info(f"所有组件初始化完成，耗时: {end_time - start_time:.2f}秒")

    def run_backtest(self, config_name=None):
        """运行回测
        :param config_name: 配置名称
        """
        logger.info(f"开始运行回测{' (' + config_name + ')' if config_name else ''}...")
        try:
            # 加载配置
            if config_name:
                config = self.config_loader.load_config(config_name)
            else:
                config = self.config_loader.load_default_config()

            # 运行回测
            result = self.backtest_engine.run_backtest(strategy_or_config=config)
            logger.info("回测运行完成")

            # 生成回测报告
            report_path = self.backtest_engine.generate_report()
            logger.info(f"回测报告已生成: {report_path}")

            # 返回结果包含指标和报告路径
            analysis_result = {
                "metrics": result.get("metrics", {}),
                "report_path": report_path,
                "total_return": result.get("metrics", {}).get("total_return", 0),
                "sharpe_ratio": result.get("metrics", {}).get("sharpe_ratio", 0),
                "max_drawdown": result.get("metrics", {}).get("max_drawdown", 0),
            }
            logger.info(f"回测结果分析完成: 累计收益率: {analysis_result['total_return']:.2%}")

            return analysis_result
        except Exception as e:
            logger.error(f"回测运行失败: {e}")
            return None

    def run_training(self, model_type="all"):
        """运行模型训练
        :param model_type: 模型类型 ('all', 'stable', 'trend', 'opportunistic', 'market')
        """
        logger.info(f"开始训练{model_type}模型...")
        try:
            # 使用默认日期（过去3年）
            end_date = datetime.now().strftime("%Y-%m-%d")
            start_date = (datetime.now() - timedelta(days=3 * 365)).strftime("%Y-%m-%d")

            # 运行训练
            if model_type == "all":
                result = self.training_manager.run_full_training(start_date, end_date)
            else:
                result = self.training_manager.train_model(model_type, start_date, end_date)

            logger.info("模型训练完成")
            return result
        except Exception as e:
            logger.error(f"模型训练失败: {e}")
            return None

    def run_auto_trading(self):
        """运行自动交易（模拟）"""
        logger.info("开始自动交易模拟...")
        try:
            # 在实际应用中，这里应该连接实盘或模拟交易接口
            # 本示例仅作演示
            logger.info("加载最新模型")
            logger.info("分析市场环境")
            logger.info("生成交易信号")
            logger.info("执行交易决策")
            logger.info("自动交易模拟完成")
            return {"status": "success", "message": "自动交易模拟完成"}
        except Exception as e:
            logger.error(f"自动交易模拟失败: {e}")
            return {"status": "error", "message": str(e)}

    def run_backtest_and_training(self, config_name=None):
        """运行回测和训练一体化流程"""
        logger.info("开始回测和训练一体化流程...")
        try:
            # 先运行回测
            backtest_result = self.run_backtest(config_name)
            if not backtest_result:
                logger.error("回测失败，终止一体化流程")
                return None

            # 再运行训练
            training_result = self.run_training()
            if not training_result:
                logger.error("训练失败，终止一体化流程")
                return None

            logger.info("回测和训练一体化流程完成")
            return {"backtest_result": backtest_result, "training_result": training_result}
        except Exception as e:
            logger.error(f"回测和训练一体化流程失败: {e}")
            return None


def main():
    """主函数"""
    # 创建命令行参数解析器
    parser = argparse.ArgumentParser(description="量化分析决策系统")
    parser.add_argument(
        "--mode",
        type=str,
        default="backtest",
        choices=["backtest", "training", "auto", "all"],
        help="运行模式: backtest(回测), training(训练), auto(自动交易), all(回测+训练)",
    )
    parser.add_argument("--config", type=str, help="回测配置名称")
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

    # 解析命令行参数
    args = parser.parse_args()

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
    quant_system = QuantSystem()

    # 根据模式运行
    if args.mode == "backtest":
        quant_system.run_backtest(args.config)
    elif args.mode == "training":
        quant_system.run_training(args.model_type)
    elif args.mode == "auto":
        quant_system.run_auto_trading()
    elif args.mode == "all":
        quant_system.run_backtest_and_training(args.config)
    else:
        logger.error(f"未知的运行模式: {args.mode}")


if __name__ == "__main__":
    main()
