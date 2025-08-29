#!/usr/bin/env python3
"""
AI智能炒股系统 - 统一入口点
支持CLI模式和Web界面模式
"""

import argparse
import os
import sys
from core.logging.log_config import get_logger  # noqa: E402
from core.utils.random_utils import set_global_seed

# 添加项目根目录到Python路径
# HACK: This is to make sure that the project root is in the path
# so that we can import from the project modules.
# This should be done before any project-specific imports.
project_root = os.path.abspath(os.path.dirname(__file__))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

logger = get_logger("App")


def start_web_interface():
    """启动Web界面（Streamlit）"""
    logger.info("启动Web界面模式...")

    # 启动后台服务
    try:
        from config.config_manager import get_config
        from services.canary_analysis_service import CanaryAnalysisService

        logger.info("正在初始化后台服务...")
        # 加载主配置
        config = get_config()  # 使用统一的配置加载函数

        # 启动灰度分析服务
        canary_service = CanaryAnalysisService(config)
        canary_service.start()
        logger.info("灰度分析服务已在后台启动。")

        # 启动增量更新服务
        from config.config_manager import ConfigManager
        from core.system_status import SystemStatus
        from data.data_cache import DataCache
        from data.loader.data_source_manager import DataSourceManager
        from core.data.data_update_service import DataUpdateService

        config_manager = ConfigManager()
        config = config_manager.get_config()

        # 使用配置初始化所有依赖项
        data_source_manager = DataSourceManager(config_manager=config_manager)
        data_cache = DataCache(config=config)
        system_status = SystemStatus()

        incremental_update_service = DataUpdateService(
            config_manager=config_manager,
            data_source_manager=data_source_manager,
            data_cache=data_cache,
            system_status=system_status,
        )
        incremental_update_service.schedule_incremental_updates()
        logger.info("增量更新服务已在后台启动。")

        # 根据指示，初始化并注入TaskManager
        from core.system_status import SystemStatus, TaskManager

        system_status = SystemStatus()  # 确保 system_status 可用
        task_manager = TaskManager(system_status=system_status, incremental_update_service=incremental_update_service)
        logger.info("任务管理器已初始化并注入了增量更新服务。")

    except Exception as e:
        logger.error(f"启动后台服务失败: {e}")
        # 根据策略，可以选择在这里退出或继续（即使后台服务失败）

    try:
        import subprocess
        import sys

        # 使用当前Python环境启动Streamlit
        cmd = [
            sys.executable,
            "-m",
            "streamlit",
            "run",
            "dashboard.py",
            "--server.port=8501",
            "--server.address=0.0.0.0",
        ]

        logger.info(f"执行命令: {' '.join(cmd)}")
        result = subprocess.run(cmd, cwd=project_root)
        return result.returncode

    except Exception as e:
        logger.error(f"启动Web界面失败: {e}")
        return 1


def start_cli_mode(args):
    """启动CLI模式"""
    from core.session_manager import session_manager
    from quant_cli import main as quant_cli_main

    # 创建一个新的交易会话
    session = session_manager.create_session(mode=args.mode, cli_args=vars(args))
    logger.info(f"启动CLI模式，会话ID: {session.session_id}")
    success = False  # 默认为失败
    try:
        # 直接调用quant_cli的主函数，并传递参数和会话
        result = quant_cli_main(args, session)

        # 根据返回结果判断成功状态
        if result is not None:
            if args.mode == "auto":
                success = result.get("status") == "success"
            else:
                success = True  # 对于 backtest/training，有结果就视为成功
        else:
            success = False

        return 0 if success else 1

    except Exception as e:
        logger.error(f"CLI模式运行失败: {e}")
        session.add_log(f"Error: {e}")
        success = False
        return 1
    finally:
        session.complete(success=success)
        logger.info(f"CLI会话 {session.session_id} 已结束，状态: {session.status}")


def start_strategy_generation(args):
    """启动策略生成流程"""
    logger.info("启动策略自动生成流程...")

    try:
        from config.config_manager import ConfigManager
        from data.data_cache import DataCache
        from services.strategy_generation_service import StrategyGenerationService
        from strategies.strategy_manager import StrategyManager

        # 1. 初始化核心组件
        cm = ConfigManager.get_instance()
        config = cm.get_config()
        data_cache = DataCache.get_instance(config=config)
        strategy_manager = StrategyManager(
            strategy_dir=config.get("strategy_dir", "strategies"),
            config=config,
            data_cache=data_cache,
            load_strategies=True,
        )

        # 2. 实例化并运行服务
        generation_service = StrategyGenerationService(config_manager=cm, strategy_manager=strategy_manager)
        generation_service.run_generation_cycle(
            generations=args.generations, population_size=args.population_size, top_k=args.top_k
        )
        logger.info("策略生成流程执行完毕。")
        return 0
    except Exception as e:
        logger.error(f"策略生成流程失败: {e}", exc_info=True)
        return 1


def main():
    """主入口函数"""
    # 在所有操作之前设置全局随机种子
    set_global_seed()

    parser = argparse.ArgumentParser(
        description="AI智能炒股系统 - 统一入口点",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
使用示例:
  %(prog)s                          # 启动Web界面（默认）
  %(prog)s --web                    # 明确启动Web界面
  %(prog)s --cli                    # 启动CLI模式（需要额外参数）
  %(prog)s --cli --mode backtest    # 运行回测
  %(prog)s --cli --mode training    # 运行模型训练
  %(prog)s --cli --mode auto        # 运行自动交易
  %(prog)s --cli --mode all         # 运行回测+训练
  %(prog)s --generate-strategy --strategy-config <name> --hpo-config <name> # 启动策略生成
        """,
    )

    # 主要模式选择
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument("--web", action="store_true", help="启动Web界面（默认模式）")
    mode_group.add_argument("--cli", action="store_true", help="启动CLI命令行模式")
    mode_group.add_argument("--generate-strategy", action="store_true", help="启动策略自动生成流程")

    # CLI模式专用参数
    cli_group = parser.add_argument_group("CLI模式参数")
    cli_group.add_argument(
        "--mode",
        type=str,
        default="backtest",
        choices=["backtest", "training", "auto", "all"],
        help="CLI运行模式: backtest(回测), training(训练), auto(自动交易), all(回测+训练)",
    )
    cli_group.add_argument("--config", type=str, help="回测配置名称")
    cli_group.add_argument("--start_date", type=str, help="回测开始日期 (YYYY-MM-DD)")
    cli_group.add_argument("--end_date", type=str, help="回测结束日期 (YYYY-MM-DD)")
    cli_group.add_argument(
        "--model-type",
        type=str,
        default="all",
        choices=["all", "stable", "trend", "opportunistic", "market"],
        help="训练模型类型",
    )
    cli_group.add_argument(
        "--require-services", action="store_true", help="严格模式：启动前强制检查 MongoDB/Redis 服务健康"
    )

    # 策略生成专用参数
    gen_group = parser.add_argument_group("策略生成参数")
    gen_group.add_argument("--generations", type=int, default=5, help="生成策略的代数")
    gen_group.add_argument("--population-size", type=int, default=20, help="每代生成的策略数量")
    gen_group.add_argument("--top-k", type=int, default=3, help="每代选出的最优策略数量")

    args = parser.parse_args()

    # 如果没有指定模式，默认启动Web界面
    if not args.cli and not args.web and not args.generate_strategy:
        args.web = True

    # 根据模式启动相应功能
    if args.web:
        return start_web_interface()
    elif args.cli:
        return start_cli_mode(args)
    elif args.generate_strategy:
        return start_strategy_generation(args)
    else:
        parser.print_help()
        return 1


if __name__ == "__main__":
    exit_code = main()
    sys.exit(exit_code)
