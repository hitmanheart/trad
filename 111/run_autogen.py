#!/usr/bin/env python3
"""
自动策略进化（Auto-Generation）主运行脚本

该脚本协调整个策略进化流程，包括：
1.  **分区进化 (Zoned Evolution)**：在不同的市场环境（如牛市、熊市、震荡市）中独立进化策略，培养“环境专家”。
2.  **传统进化 (Traditional Evolution)**：对通用策略进行优化，作为基准。
3.  **策略注册**：将分区进化产生的最佳策略注册为“挑战者”，供后续实盘或回测使用。
"""

import asyncio
import json
import os

from dataclasses import asdict, is_dataclass
from datetime import datetime

import numpy as np
import pandas as pd

from autogen.autogen_service import AutogenService
from autogen.evolution_zoned import ZonedEvolutionRunner
from config import get_config
from core.data_manager_factory import get_loader
from core.logging.log_config import get_logger
from strategies.strategy_manager import StrategyManager
from traders.trader_manager import TraderManager

# 初始化日志
logger = get_logger("AutoGenRunner")


def serialize_results(data):
    """将复杂的结果对象（特别是dataclass）序列化为可写JSON的格式。"""
    if isinstance(data, list):
        return [serialize_results(item) for item in data]
    if is_dataclass(data):
        return asdict(data)
    if hasattr(data, "__dict__"):
        return data.__dict__
    # 对于无法序列化的类型，转换为字符串
    try:
        json.dumps(data)
        return data
    except (TypeError, OverflowError):
        return str(data)


async def main():
    """主函数：运行自动策略进化"""
    logger.info("🚀 启动自动策略进化程序...")

    try:
        # 1. 初始化配置和管理器
        logger.info("🔧 初始化配置和管理器...")
        config = get_config()
        trader_manager = TraderManager(config)
        strategy_manager = StrategyManager(config, trader_manager)
        data_loader = get_loader(singleton=True, source='local')  # 使用本地数据源

        # 2. 加载历史数据
        logger.info("📊 加载历史数据...")
        # 使用一个示例股票代码加载数据，实际应用中可能需要加载多只股票
        try:
            market_data = data_loader.load_stock_data(
                symbol="000001.SZ",  # 示例股票代码
                start_date="2022-01-01",
                end_date="2024-12-31"
            )
        except Exception as e:
            logger.warning(f"⚠️ 加载历史数据失败: {e}")
            market_data = pd.DataFrame()
        
        if market_data is None or market_data.empty:
            logger.warning("⚠️ 未找到历史数据，将使用模拟数据进行测试。")
            dates = pd.to_datetime(pd.date_range(start="2022-01-01", periods=500))
            market_data = pd.DataFrame(
                {
                    "open": 100 + pd.Series(range(len(dates))).cumsum() * 0.1 + np.random.normal(0, 1, len(dates)),
                    "high": 101 + pd.Series(range(len(dates))).cumsum() * 0.1 + np.random.normal(0, 1, len(dates)),
                    "low": 99 + pd.Series(range(len(dates))).cumsum() * 0.1 + np.random.normal(0, 1, len(dates)),
                    "close": 100 + pd.Series(range(len(dates))).cumsum() * 0.1 + np.random.normal(0, 1, len(dates)),
                    "volume": np.random.randint(1000000, 10000000, len(dates)),
                },
                index=dates,
            )
        logger.info(f"✅ 数据加载完成，共 {len(market_data)} 条记录")

        # 3. 创建自动进化服务所需的组件
        from autogen.evaluator import StrategyEvaluator as Evaluator
        from autogen.generator import StrategyGenerator
        from autogen.persistence.mongo_adapter import MongoPersistenceAdapter

        # 创建各个组件
        from autogen.search_space import get_default_search_space
        from backtest.engine.backtest_engine import BacktestEngine
        from core.governance.evolution_monitor import EvolutionMonitor
        
        search_space = get_default_search_space()
        generator = StrategyGenerator(search_space)
        
        # 创建回测引擎和适应度权重
        backtest_engine = BacktestEngine()
        fitness_weights = {
            "trend": {"return": 0.4, "sharpe": 0.3, "max_drawdown": 0.2, "win_rate": 0.1},
            "opportunistic": {"return": 0.3, "sharpe": 0.4, "max_drawdown": 0.2, "win_rate": 0.1}
        }
        evaluator = Evaluator(backtest_engine, fitness_weights)
        persistence = MongoPersistenceAdapter()
        monitor = EvolutionMonitor()
        
        # 创建自动进化服务
        autogen_service = AutogenService(generator, evaluator, persistence, monitor)
        zoned_evolution_runner = ZonedEvolutionRunner()

        # 4. 运行分区进化
        logger.info("🔄 开始分区进化...")
        zoned_results = zoned_evolution_runner.run_zoned_evolution(
            data=market_data,
            symbol="000001.SZ",
            max_generations=10,
            population_size=20
        )

        logger.info("\n📊 分区进化完成：")
        for result in zoned_results:
            logger.info(f"  环境: {result.environment}")
            if result.success and result.performance_metrics:
                fitness = result.performance_metrics.get('fitness', 0.0)
                logger.info(f"  适应度: {fitness:.4f}")
            else:
                logger.info(f"  状态: 失败 - {result.error_message}")
            logger.info(f"  策略ID: {result.strategy_id}")

        logger.info(f"\n📈 总结: 成功完成{len(zoned_results)}个环境的策略进化")

        # 保存分区进化结果
        results_dir = config.get("evolution_results_path") or "autogen/output"
        os.makedirs(results_dir, exist_ok=True)
        results_path = os.path.join(
            results_dir, f"zoned_evolution_{datetime.now():%Y%m%d_%H%M%S}.json"
        )
        serializable_results = serialize_results(zoned_results)
        with open(results_path, "w", encoding="utf-8") as f:
            json.dump(serializable_results, f, indent=4, ensure_ascii=False)
        logger.info(f"💾 分区进化结果已保存至: {results_path}")

        # 5. 注册最佳策略
        target_trader_name = config.get("autogen.target_trader_for_registration", "default_trader")
        target_trader = trader_manager.get_trader(target_trader_name)

        if target_trader:
            logger.info(f"--- 正在为部落 [{target_trader.name}] 注册最佳策略 ---")
            autogen_service.register_best_strategy_as_challenger(target_trader)
        else:
            logger.warning(f"未找到目标部落 [{target_trader_name}]，无法注册策略。")

        logger.info("\n✅ 自动策略进化程序执行完毕")
        logger.info("   - 分区进化：完成环境专家策略生成")
        logger.info("   - 策略注册：环境专家已加入策略池")

    except Exception as e:
        logger.error(f"❌ 自动策略进化程序发生严重错误: {e}", exc_info=True)


if __name__ == "__main__":
    asyncio.run(main())
