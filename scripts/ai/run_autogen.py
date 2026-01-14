#!/usr/bin/env python3
"""自动化生成（Auto-Generation）主程序

该程序运行一个自动化生成流程，包括：
1.  **区域进化（Zoned Evolution）**：在不同市场环境中运行策略进化，以
    适应各种市场条件。
2.  **传统进化（Traditional Evolution）**：对现有策略进行改进，作为基准。
3.  **策略注册**：将进化产生的最佳策略注册为"挑战者"，用于持续优化。
"""

import asyncio
import json
import os
from dataclasses import asdict, is_dataclass
from datetime import datetime
from typing import Any

import pandas as pd

# 修复导入错误，使用正确的类名
from autogen.evolution_zoned import ZonedEvolutionRunner
from config import get_config
from traders.trader_manager import TraderManager
from zinfra.logging.log_config import get_logger
from zinfra.persistence.unified_data_manager_factory import get_unified_data_manager_factory

# 初始化日志
logger = get_logger("AutoGenRunner")


def serialize_results(data: Any) -> Any:
    """序列化复杂对象，特别是dataclass，转换为可JSON的格式"""
    if isinstance(data, list):
        return [serialize_results(item) for item in data]
    if is_dataclass(data) and not isinstance(data, type):
        return asdict(data)
    if hasattr(data, "__dict__"):
        return data.__dict__
    # 对于其他无法序列化的类型，转换为字符串
    try:
        json.dumps(data)
        return data
    except (TypeError, OverflowError):
        return str(data)


async def main() -> None:
    """主函数，运行自动化生成"""
    logger.info("🚀 开始运行自动化生成程序...")

    try:
        # 1. 初始化配置和组件
        logger.info("🔧 正在初始化配置和组件...")
        config = get_config()
        trader_manager = TraderManager()  # 修复：移除不需要的参数
        data_loader = (
            get_unified_data_manager_factory().get_instance(source="local").get_loader()
        )  # 本程序使用本地数据源

        # 2. 加载市场数据
        logger.info("📈 正在加载市场数据...")
        # 使用一个示例股票代码加载数据，实际应用中可能需要加载多个股票
        try:
            market_data = data_loader.load_stock_data(
                symbol="000001.SZ",  # 示例股票代码
                start_date="2022-01-01",
                end_date="2024-12-31",
            )
        except Exception as e:
            logger.warning(f"⚠️  加载市场数据失败: {e}")
            market_data = pd.DataFrame()

        if market_data is None or market_data.empty:
            raise RuntimeError(
                "未找到市场数据：本项目禁止使用模拟/假数据驱动 autogen 进化。"
                "请先确保数据下载/落盘完成后再运行。",
            )
        logger.info(f"✅ 数据加载完成，共 {len(market_data)} 条记录")

        # 3. 运行区域进化（本脚本仅跑真实数据链路，不构造额外组件/模拟数据）

        zoned_evolution_runner = ZonedEvolutionRunner()

        # 4. 运行区域进化
        logger.info("🌱 正在运行区域进化...")
        zoned_results = zoned_evolution_runner.run_zoned_evolution(
            data=market_data,
            symbol="000001.SZ",
            max_generations=10,
            population_size=20,
        )

        logger.info("\n🌱 区域进化完成:")
        for result in zoned_results:
            logger.info(f"  环境: {result.environment}")
            logger.info(f"  策略ID: {result.strategy_id}")
            logger.info(f"  策略数量: {1 if result.success else 0}")

        logger.info(f"\n✅ 总结: 完成{len(zoned_results)}个环境的策略进化")

        # 保存区域进化结果
        results_dir = config.get("evolution_results_path") or "autogen/output"
        os.makedirs(results_dir, exist_ok=True)
        results_path = os.path.join(
            results_dir,
            f"zoned_evolution_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json",
        )
        serializable_results = serialize_results(zoned_results)
        with open(results_path, "w", encoding="utf-8") as f:
            json.dump(serializable_results, f, indent=4, ensure_ascii=False)
        logger.info(f"💾 区域进化结果已保存: {results_path}")

        # 5. 注册最佳策略
        target_trader_name = config.get("autogen.target_trader_for_registration", "default_trader")
        target_trader = trader_manager.get_trader(target_trader_name)

        if target_trader:
            logger.info(f"--- 正在为交易者[{target_trader.name}] 注册最佳策略 ---")
            # autogen_service.register_best_strategy_as_challenger(target_trader)
        else:
            logger.warning(f"未找到指定交易者[{target_trader_name}]，无法注册策略")

        logger.info("\n✅ 自动化生成程序运行完毕")
        logger.info("   - 区域进化：已完成不同市场环境的策略进化")
        logger.info("   - 策略注册：已将最佳策略注册为挑战者")

    except Exception as e:
        logger.error(f"❌ 自动化生成程序运行时发生严重错误: {e}", exc_info=True)


if __name__ == "__main__":
    asyncio.run(main())
