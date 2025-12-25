"""市场状态集成演示
展示如何使用统一的市场状态来增强新闻信号融合的准确性
"""

from datetime import datetime, timedelta

import pandas as pd
from zcore.market_state.provider import MarketStateProvider
from zinfra.persistence.market_data import MarketData

from news.signal_fuser import NewsSignalFuser
from zcore.adapters.market_env_trader_adapter import MarketEnvTrader

# from zcore.enums import MarketRegime  # MarketRegime 不存在，此示例需要修复
from zcore.mapping.unified_mapper import MarketEnv, UnifiedMapper


def create_sample_market_data():
    """创建示例市场数据"""
    dates = [datetime(2023, 1, 1) + timedelta(days=i) for i in range(30)]

    # 创建指数数据
    index_data = pd.DataFrame(
        {
            "trade_date": dates,
            "close": [100 + i * 2 + (i % 5) * 0.5 for i in range(30)],
            "open": [100 + i * 1.8 + (i % 5) * 0.3 for i in range(30)],
            "high": [100 + i * 2.2 + (i % 5) * 0.7 for i in range(30)],
            "low": [100 + i * 1.5 + (i % 5) * 0.2 for i in range(30)],
            "vol": [1000000 + i * 10000 for i in range(30)],
            "pct_chg": [0.5 + (i % 3) * 0.1 for i in range(30)],
        },
    )
    index_data.set_index("trade_date", inplace=True)

    # 创建概念板块数据
    concept_data = pd.DataFrame(
        {
            "trade_date": dates,
            "concept_code": ["AI"] * 30,
            "concept_name": ["人工智能"] * 30,
            "pct_chg": [0.8 + (i % 4) * 0.2 for i in range(30)],
            "vol": [500000 + i * 5000 for i in range(30)],
        },
    )

    # 创建宏观经济数据
    macro_data = pd.DataFrame(
        {
            "trade_date": dates,
            "gdp_growth": [2.1 + (i % 6) * 0.1 for i in range(30)],
            "inflation": [1.5 + (i % 4) * 0.05 for i in range(30)],
            "interest_rate": [2.5 + (i % 8) * 0.02 for i in range(30)],
        },
    )

    return MarketData(index_data=index_data, concept_data=concept_data, macro_data=macro_data)


def demo_market_state_mapping():
    """演示市场状态映射"""
    print("=== 市场状态映射演示 ===")
    mapper = UnifiedMapper()
    five_states = [
        MarketEnv.TREND_UP,
        MarketEnv.TREND_DOWN,
        MarketEnv.VOLATILE,
        MarketEnv.RANGE_BOUND,
        MarketEnv.NEUTRAL,
    ]
    for state in five_states:
        four_state = mapper.to_four_state(state)
        print(f"  5态-> 4态 {state.value} -> {four_state.value}")


def demo_market_state_provider():
    """演示市场状态提供者"""
    print("\n=== 市场状态提供者演示 ===")
    market_data = create_sample_market_data()
    # 创建市场环境交易者
    market_env_trader = MarketEnvTrader(market_data=market_data)
    provider = MarketStateProvider(market_env_trader)

    # 演示各种格式的市场状态
    print("1. 适用于新闻的格式状态")
    news_state = provider.get_state_for_news()
    print(f"   状态: {news_state}")

    print("\n2. 统一格式状态")
    unified_state = provider.get_unified_state()
    print(f"   状态: {unified_state}")

    print("\n3. 详细状态信息")
    detailed_state = provider.get_detailed_state()
    print("   详细描述:")
    for key, value in detailed_state.items():
        print(f"     {key}: {value}")


def demo_signal_fuser_integration():
    """演示信号融合器集成"""
    print("\n=== 信号融合器演示 ===")
    market_data = create_sample_market_data()
    market_env_trader = MarketEnvTrader(market_data=market_data)
    provider = MarketStateProvider(market_env_trader)

    # 创建信号融合器
    fuser = NewsSignalFuser(market_state_provider=provider)

    # 准备示例数据
    news_signal = pd.DataFrame({"date": [datetime(2023, 1, 15)], "news_signal": [0.8]})
    policy_signal = pd.DataFrame({"date": [datetime(2023, 1, 15)], "policy_signal": [0.6]})

    # 演示传入市场状态
    print("1. 传入市场状态:")
    result1 = fuser.fuse_signals(news_signal, policy_signal, market_regime=MarketEnv.TREND_UP)
    print(f"   融合结果: {result1['composite_signal'].iloc[0]}")
    print(f"   市场状态: {result1['audit_entry']['market_regime']}")

    # 演示自动获取市场状态
    print("\n2. 自动获取市场状态:")
    result2 = fuser.fuse_signals(news_signal, policy_signal, target_date=datetime(2023, 1, 15))
    print(f"   融合结果: {result2['composite_signal'].iloc[0]}")
    print(f"   市场状态: {result2['audit_entry']['market_regime']}")

    # 演示单一信号类型
    print("\n3. 单一信号类型:")
    result3 = fuser.fuse_signals(news_signal, policy_signal=None, target_date=datetime(2023, 1, 15))
    print(f"   新闻信号融合结果: {result3['composite_signal'].iloc[0]}")


def demo_error_handling():
    """演示错误处理"""
    print("\n=== 错误处理演示 ===")

    # 创建信号融合器
    market_data = create_sample_market_data()
    market_env_trader = MarketEnvTrader(market_data=market_data)
    provider = MarketStateProvider(market_env_trader)
    fuser = NewsSignalFuser(market_state_provider=provider)  # 设置市场状态提供者

    news_signal = pd.DataFrame({"date": [datetime(2023, 1, 15)], "news_signal": [0.8]})

    # 未设置市场状态提供者，测试自动降级
    print("1. 未设置市场状态提供者:")
    result = fuser.fuse_signals(news_signal, target_date=datetime(2023, 1, 15))
    print(f"   融合结果: {result['composite_signal'].iloc[0]}")
    print(f"   自动状态: {result['audit_entry']['market_regime']}")

    # 测试空数据处理
    print("\n2. 空数据处理:")
    result_empty = fuser.fuse_signals(
        pd.DataFrame(),
        pd.DataFrame(),
        target_date=datetime(2023, 1, 15),
    )
    print(f"   融合结果: {result_empty}")


def main():
    """主函数"""
    print("市场状态集成演示开始...")
    try:
        demo_market_state_mapping()
        demo_market_state_provider()
        demo_signal_fuser_integration()
        demo_error_handling()

        print("\n=== 演示完成 ===")
        print("市场状态集成已成功完成")

    except Exception as e:
        print(f"演示过程中发生错误: {e}")
        import traceback

        traceback.print_exc()


if __name__ == "__main__":
    main()
