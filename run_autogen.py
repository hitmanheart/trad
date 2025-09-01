import asyncio
import logging

from datetime import datetime

from core.logging.log_config import get_logger

# 使用统一的日志配置
logger = get_logger(__name__)

# ruff: noqa: E402
from pathlib import Path

import numpy as np
import pandas as pd

from autogen.autogen_service import AutogenService, TraderType
from autogen.evolution_zoned import ZonedEvolutionRunner
from backtest.data_handling.data_manager import BacktestDataManager
from backtest.engine.backtest_engine import BacktestEngine
from config.config_manager import ConfigManager
from core.data.market_data_provider import MarketDataProvider
from strategies.strategy_manager import StrategyManager
from trad_data.loader.data_loader import DataLoader

# 配置日志
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)


async def main():
    """主函数：运行自动策略进化"""
    print("🚀 启动自动策略进化程序...")

    # 1. 初始化配置
    config_manager = ConfigManager()
    config = config_manager.get_config()

    # 2. 初始化数据和策略管理器
    data_loader = DataLoader()
    data_manager = BacktestDataManager(data_loader=data_loader)
    market_data_provider = MarketDataProvider(data_manager=data_manager)
    strategy_manager = StrategyManager(config=config.get("strategies"), data_cache={})
    backtesting_engine = BacktestEngine(config_manager=config_manager, data_manager=data_manager)

    # 3. 创建自动进化服务
    autogen_service = AutogenService(
        backtesting_engine=backtesting_engine,
        strategy_manager=strategy_manager,
        market_data_provider=market_data_provider,
    )

    # 3. 加载历史数据
    print("📊 加载历史数据...")
    data_path = Path("trad_data/historical_data.csv")
    if data_path.exists():
        historical_data = pd.read_csv(data_path, parse_dates=["trade_date"])
        historical_data.set_index("trade_date", inplace=True)
    else:
        # 如果没有历史数据，创建模拟数据用于测试
        print("⚠️ 未找到历史数据，创建模拟数据...")
        dates = pd.date_range(start="2022-01-01", end="2024-01-01", freq="D")
        historical_data = pd.DataFrame(
            {
                "open": 100 + pd.Series(range(len(dates))).cumsum() * 0.1 + np.random.normal(0, 1, len(dates)),
                "high": 101 + pd.Series(range(len(dates))).cumsum() * 0.1 + np.random.normal(0, 1, len(dates)),
                "low": 99 + pd.Series(range(len(dates))).cumsum() * 0.1 + np.random.normal(0, 1, len(dates)),
                "close": 100 + pd.Series(range(len(dates))).cumsum() * 0.1 + np.random.normal(0, 1, len(dates)),
                "volume": np.random.randint(1000000, 10000000, len(dates)),
            },
            index=dates,
        )

    print(f"✅ 数据加载完成，共 {len(historical_data)} 条记录")

    # 4. 运行分区进化（新增功能）
    print("🔄 开始分区进化...")
    zoned_runner = ZonedEvolutionRunner()

    # 运行分区进化
    zoned_results = zoned_runner.run_zoned_evolution(
        data=historical_data,
        symbol="000001.SH",
        max_generations=30,  # 减少代数以加快测试
        population_size=20,
        parallel=True,
    )

    # 显示分区进化结果
    summary = zoned_runner.get_zoned_strategies_summary(zoned_results)
    print("\n📊 分区进化完成：")
    print(f"   总环境数: {summary['total_environments']}")
    print(f"   成功进化: {summary['successful_evolutions']}")
    print(f"   注册策略: {summary['registered_strategies']}")

    # 保存分区进化结果到文件
    output_dir = Path("autogen/output")
    output_dir.mkdir(exist_ok=True)
    results_path = output_dir / f"zoned_evolution_results_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"

    # 转换dataclass为可序列化的字典
    serializable_results = []
    from dataclasses import asdict, is_dataclass

    for r in zoned_results:
        if hasattr(r, "__dict__") or is_dataclass(r):
            # 使用 asdict 转换 dataclass 或有 __dict__ 的对象
            serializable_results.append(asdict(r) if is_dataclass(r) else r.__dict__)
        else:
            # 如果已经是字典，直接添加
            serializable_results.append(r)

    with open(results_path, "w", encoding="utf-8") as f:
        import json

        json.dump(serializable_results, f, indent=4, ensure_ascii=False)
    print(f"\n💾 分区进化结果已保存至: {results_path}")

    for env, metrics in summary["environment_breakdown"].items():
        print(f"   {env}: Sharpe={metrics['sharpe_ratio']:.2f}, Return={metrics['total_return']:.2%}")

    # 5. 运行传统进化（保持兼容性）
    print("\n🔄 开始传统进化...")
    best_strategies_by_trader = autogen_service.run_evolution(
        generations=30,  # 减少代数以加快测试
        population_size=20,
        top_k=5,
        crossover_rate=0.7,
        mutation_rate=0.1,
    )

    # 保存传统进化结果
    trad_results_path = output_dir / f"traditional_evolution_results_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    serializable_trad_results = {}
    from dataclasses import asdict, is_dataclass

    for trader_type, strategies in best_strategies_by_trader.items():
        processed_strategies = []
        for config, eval_res in strategies:
            config_dict = (
                asdict(config)
                if is_dataclass(config)
                else config.__dict__
                if hasattr(config, "__dict__")
                else str(config)
            )
            processed_strategies.append({"strategy": config_dict, "evaluation": eval_res})
        serializable_trad_results[trader_type.value] = processed_strategies

    with open(trad_results_path, "w", encoding="utf-8") as f:
        import json

        json.dump(serializable_trad_results, f, indent=4, ensure_ascii=False, default=str)
    print(f"\n💾 传统进化结果已保存至: {trad_results_path}")

    # 6. 注册最佳策略
    target_trader = TraderType.TREND
    if best_strategies_by_trader.get(target_trader):
        print(f"\n--- 正在为部落 [{target_trader.name}] 注册最佳策略 ---")
        autogen_service.register_best_strategy_as_challenger(target_trader)
    else:
        print(f"\n部落 [{target_trader.name}] 没有可注册的策略。")

    print("\n✅ 自动策略进化程序执行完毕")
    print("   - 分区进化：完成环境专家策略生成")
    print("   - 传统进化：完成通用策略优化")
    print("   - 策略注册：环境专家已加入策略池")


if __name__ == "__main__":
    asyncio.run(main())
