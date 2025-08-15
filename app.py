#!/usr/bin/env python3
"""
AI智能炒股系统 - 统一入口点
支持CLI模式和Web界面模式
"""

import argparse
import os
import sys

# 添加项目根目录到Python路径
project_root = os.path.abspath(os.path.dirname(__file__))
if project_root not in sys.path:
    sys.path.append(project_root)

from utils.log_config import get_logger

logger = get_logger("App")


def start_web_interface():
    """启动Web界面（Streamlit）"""
    logger.info("启动Web界面模式...")
    try:
        import subprocess
        import sys

        # 使用当前Python环境启动Streamlit
        cmd = [sys.executable, "-m", "streamlit", "run", "dashboard.py",
               "--server.port=8501", "--server.address=0.0.0.0"]

        logger.info(f"执行命令: {' '.join(cmd)}")
        result = subprocess.run(cmd, cwd=project_root)
        return result.returncode

    except Exception as e:
        logger.error(f"启动Web界面失败: {e}")
        return 1


def start_cli_mode(args):
    """启动CLI模式"""
    logger.info("启动CLI模式...")
    try:
        # 导入并使用main.py的功能
        from quant_cli import QuantSystem, load_service_config
        from services.service_health import wait_for_services

        # 如果严格要求服务，则先进行服务健康检查
        if args.require_services:
            config = load_service_config()
            mongodb_host = config.get("mongodb", {}).get("host", "localhost")
            mongodb_port = config.get("mongodb", {}).get("port", 27017)
            mongodb_database = config.get("mongodb", {}).get("database", "trading_system")
            mongodb_uri = f"mongodb://{mongodb_host}:{mongodb_port}/{mongodb_database}"
            redis_host = config.get("redis", {}).get("host", "localhost")
            redis_port = config.get("redis", {}).get("port", 6379)
            wait_for_services(mongodb_uri, redis_host, redis_port, strict_mode=True)

        # 初始化量化系统
        quant_system = QuantSystem()

        # 根据模式运行
        if args.mode == "backtest":
            result = quant_system.run_backtest(args.config)
            if result:
                logger.info(f"回测完成 - 累计收益率: {result.get('total_return', 0):.2%}")
            return 0 if result else 1

        elif args.mode == "training":
            result = quant_system.run_training(args.model_type)
            return 0 if result else 1

        elif args.mode == "auto":
            result = quant_system.run_auto_trading()
            return 0 if result.get("status") == "success" else 1

        elif args.mode == "all":
            result = quant_system.run_backtest_and_training(args.config)
            return 0 if result else 1

        else:
            logger.error(f"未知的运行模式: {args.mode}")
            return 1

    except Exception as e:
        logger.error(f"CLI模式运行失败: {e}")
        return 1


def main():
    """主入口函数"""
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
        """
    )

    # 主要模式选择
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument("--web", action="store_true", help="启动Web界面（默认模式）")
    mode_group.add_argument("--cli", action="store_true", help="启动CLI命令行模式")

    # CLI模式专用参数
    cli_group = parser.add_argument_group("CLI模式参数")
    cli_group.add_argument(
        "--mode",
        type=str,
        default="backtest",
        choices=["backtest", "training", "auto", "all"],
        help="CLI运行模式: backtest(回测), training(训练), auto(自动交易), all(回测+训练)"
    )
    cli_group.add_argument("--config", type=str, help="回测配置名称")
    cli_group.add_argument(
        "--model-type",
        type=str,
        default="all",
        choices=["all", "stable", "trend", "opportunistic", "market"],
        help="训练模型类型"
    )
    cli_group.add_argument(
        "--require-services",
        action="store_true",
        help="严格模式：启动前强制检查 MongoDB/Redis 服务健康"
    )

    args = parser.parse_args()

    # 如果没有指定模式，默认启动Web界面
    if not args.cli and not args.web:
        args.web = True

    # 根据模式启动相应功能
    if args.web:
        return start_web_interface()
    elif args.cli:
        return start_cli_mode(args)
    else:
        parser.print_help()
        return 1


if __name__ == "__main__":
    exit_code = main()
    sys.exit(exit_code)
