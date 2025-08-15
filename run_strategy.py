import argparse
import logging
import os
import sys

# 配置日志
logging.basicConfig(level=logging.DEBUG, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logger = logging.getLogger("run_strategy")

from strategies.market_env_judge import MarketEnvJudge
from strategies.model_tester import ModelTester
from strategies.trader_stable import ConservativeTrader

# 添加项目根目录到Python路径
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

import json

from services.service_health import wait_for_services


def run_test(duration_hours):
    """运行模型测试"""
    try:
        logger.info(f"开始{duration_hours}小时模型测试...")
        # 初始化交易员
        config = {"risk_params": {"max_drawdown": 0.1, "max_position": 0.2, "stop_loss": 0.05, "take_profit": 0.1}}
        trader = ConservativeTrader(config)
        # 加载最佳模型
        try:
            # 假设最佳模型是CLST-PPO类型
            trader.load_model("clst_ppo", "conservative_trader_best_model.zip")
            trader.best_model = trader.models["clst_ppo"]
            print("成功加载最佳模型")
        except Exception as e:
            print(f"加载模型失败: {e!s}")
            print("使用未训练的模型进行测试")
        # 初始化测试器
        tester = ModelTester(trader)
        # 运行测试
        results = tester.run_quick_test(duration_hours)
        # 打印测试结果
        print("测试结果总结:")
        print(f"收益率: {results['return_rate']:.2%}")
        print(f"夏普比率: {results['sharpe_ratio']:.2f}")
        print(f"最大回撤: {results['max_drawdown']:.2%}")
        print(f"总交易次数: {results['total_trades']}")
        print(f"胜率: {results['win_rate']:.2%}")
    except Exception as e:
        logger.error(f"测试过程中发生错误: {e!s}", exc_info=True)
        raise


if __name__ == "__main__":
    # 解析命令行参数
    parser = argparse.ArgumentParser(description="智能股票交易决策系统")
    parser.add_argument("--test", action="store_true", help="运行模型测试")
    parser.add_argument("--duration", type=int, default=5, help="测试时长(小时)")
    parser.add_argument(
        "--require-services", action="store_true", help="严格模式：启动前强制检查 MongoDB/Redis 服务健康，不通过则退出"
    )
    args = parser.parse_args()

    # 在严格模式下，启动前进行服务健康检查
    if args.require_services:
        config_path = os.path.join(os.path.dirname(__file__), "config", "config.json")
        try:
            with open(config_path, encoding="utf-8") as f:
                cfg = json.load(f)
        except Exception as e:
            logger.error(f"读取配置文件失败: {e}")
            sys.exit(1)
        mongodb_host = cfg.get("mongodb", {}).get("host", "localhost")
        mongodb_port = cfg.get("mongodb", {}).get("port", 27017)
        mongodb_database = cfg.get("mongodb", {}).get("database", "trading_system")
        mongodb_uri = f"mongodb://{mongodb_host}:{mongodb_port}/{mongodb_database}"
        redis_host = cfg.get("redis", {}).get("host", "localhost")
        redis_port = cfg.get("redis", {}).get("port", 6379)
        wait_for_services(mongodb_uri, redis_host, redis_port, strict_mode=True)

    if args.test:
        run_test(args.duration)
    else:
        # 原始功能
        judge = MarketEnvJudge()
        print("Market environment judge initialized successfully!")
