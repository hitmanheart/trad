#!/usr/bin/env python3
"""AI智能炒股系统 - 统一入口点

支持CLI模式和Web界面模式
"""

import argparse
import sys

from core.logging.log_config import get_logger
from core.utils.random_utils import set_global_seed

logger = get_logger(__name__)


def start_web_interface():
    """启动Web界面（Streamlit）"""
    logger.info("正在启动Web界面...")
    try:
        import subprocess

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
        result = subprocess.run(cmd, check=True)

        if result.returncode == 0:
            logger.info("Web界面启动成功")
            return 0
        else:
            logger.error(f"Web界面启动失败，返回码: {result.returncode}")
            return 1
    except subprocess.CalledProcessError as e:
        logger.error(f"启动Web界面失败: {e}")
        return 1
    except Exception as e:
        logger.error(f"启动Web界面时发生未知错误: {e}")
        return 1


def start_cli_mode(args):
    """启动CLI模式"""
    logger.info("正在启动CLI模式...")
    success = False  # 初始化success标志
    session = None  # 初始化session变量

    try:
        from core.session_manager import session_manager
        from quant_cli import run_cli

        # 创建新的交易会话
        session = session_manager.create_session(
            session_type="cli", description=f"CLI模式 - {args.mode}"
        )

        try:
            # 调用CLI核心函数
            success = run_cli(args, session)
            return 0 if success else 1
        except Exception as e:
            logger.error(f"CLI模式运行失败: {e}")
            if session:
                session.add_log(f"Error: {e}")
            return 1
        finally:
            # 健壮的finally块：即使执行失败也能正确完成会话
            if session:
                try:
                    session.complete(success=success)
                    logger.info(f"CLI会话 {session.session_id} 已结束")
                except Exception as e:
                    logger.error(f"完成会话时出错: {e}")
    except Exception as e:
        logger.error(f"启动CLI模式失败: {e}")
        return 1


def start_strategy_generation(args):
    """启动策略生成流程"""
    logger.info("正在启动策略生成流程...")
    try:
        from core.app_config import get_app_config
        from core.interfaces import IStrategyService

        # 获取应用配置和依赖注入容器
        app_config = get_app_config()
        container = app_config.get_container()

        # 通过依赖注入获取策略服务
        service = container.resolve(IStrategyService)

        # 配置服务参数
        service.strategy_config_name = args.strategy_config
        service.hpo_config_name = args.hpo_config
        service.population_size = args.population_size
        service.top_k = args.top_k

        service.run()
        logger.info("策略生成流程执行完毕")
        return 0
    except Exception as e:
        logger.error(f"策略生成流程失败: {e}")
        return 1


def main():
    """主入口函数"""
    # 设置全局随机种子
    set_global_seed()
    parser = argparse.ArgumentParser(
        description="AI智能炒股系统",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""使用示例:
    %(prog)s                          # 启动Web界面（默认）
    %(prog)s --web                    # 明确启动Web界面
    %(prog)s --cli                    # 启动CLI模式
    %(prog)s --cli --mode backtest    # 运行回测
    %(prog)s --cli --mode training    # 运行模型训练
    %(prog)s --cli --mode auto        # 运行自动交易
    %(prog)s --generate-strategy --strategy-config default --hpo-config default
        """,
    )
    # 主要模式选择
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument("--web", action="store_true", help="启动Web界面")
    mode_group.add_argument("--cli", action="store_true", help="启动CLI命令行模式")
    mode_group.add_argument("--generate-strategy", action="store_true", help="启动策略自动生成")

    # CLI模式参数
    cli_group = parser.add_argument_group("CLI模式选项")
    cli_group.add_argument(
        "--mode",
        choices=["backtest", "training", "auto", "all"],
        default="backtest",
        help="CLI运行模式",
    )
    cli_group.add_argument("--config", type=str, help="配置文件名称")
    cli_group.add_argument("--start_date", type=str, help="开始日期 (YYYY-MM-DD)")
    cli_group.add_argument("--end_date", type=str, help="结束日期 (YYYY-MM-DD)")
    cli_group.add_argument("--symbols", type=str, help="股票代码列表，用逗号分隔")
    cli_group.add_argument("--require-services", action="store_true", help="强制检查服务健康状态")

    # 策略生成参数
    gen_group = parser.add_argument_group("策略生成选项")
    gen_group.add_argument("--strategy-config", type=str, default="default", help="策略配置文件")
    gen_group.add_argument("--hpo-config", type=str, default="default", help="超参数优化配置")
    gen_group.add_argument("--population-size", type=int, default=20, help="每代策略数量")
    gen_group.add_argument("--top-k", type=int, default=3, help="最优策略数量")

    # 解析参数
    args = parser.parse_args()

    # 默认启动Web界面
    if not any([args.web, args.cli, args.generate_strategy]):
        args.web = True

    # 根据模式启动
    if args.web:
        return start_web_interface()
    elif args.cli:
        return start_cli_mode(args)
    elif args.generate_strategy:
        return start_strategy_generation(args)
    else:
        logger.error("未指定有效的运行模式")
        return 1


if __name__ == "__main__":
    exit_code = main()
    sys.exit(exit_code)
