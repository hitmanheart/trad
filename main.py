"""
main.py - 向后兼容性文件

警告：此文件已被重构为 quant_cli.py，请使用新的统一入口：
- Web界面：python app.py --web
- CLI模式：python app.py --cli --mode [backtest|training|auto|all]

此文件保留仅为向后兼容，将直接导入并调用新实现。
"""

import warnings
from utils.log_config import get_logger

logger = get_logger("Main-Compatibility")

# 向后兼容警告
warnings.warn(
    "main.py 已被重构。请使用 'python app.py --cli' 替代直接调用 main.py。"
    "详见 CHANGELOG.md。",
    DeprecationWarning,
    stacklevel=2
)

logger.warning("⚠️  main.py 已重构为 quant_cli.py")
logger.warning("⚠️  建议使用新入口：python app.py --cli --mode backtest")
logger.warning("⚠️  当前调用将重定向到 quant_cli.py")

# 重新导入所有必要的组件以保持完全兼容性
from quant_cli import main as cli_main, QuantSystem, load_service_config


def main():
    """向后兼容的主函数，重定向到新实现"""
    logger.info("重定向到新的CLI实现...")
    return cli_main()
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
