"""
市场状态集成示例
展示如何使用统一的市场状态提供器集成新闻政策分析官与市场环境官
"""

from datetime import datetime

import pandas as pd

from core.market_state.state_mapper import MarketStateMapper
from core.market_state.state_provider import MarketStateProvider
from news.signal_fuser import SignalFuser
from strategies.market_env_judge import MarketEnv, MarketEnvJudge


def create_sample_market_data():
    """创建示例市场数据"""
    dates = pd.date_range(end=datetime.now(), periods=30, freq="D")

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
        }
    )

    # 创建概念板块数据
    concept_data = pd.DataFrame(
        {
            "trade_date": dates,
            "concept_code": ["AI"] * 30,
            "concept_name": ["人工智能"] * 30,
            "pct_chg": [0.8 + (i % 4) * 0.2 for i in range(30)],
            "vol": [500000 + i * 5000 for i in range(30)],
        }
    )

    # 创建宏观经济数据
    macro_data = pd.DataFrame(
        {
            "trade_date": dates,
            "gdp_growth": [2.1 + (i % 6) * 0.1 for i in range(30)],
            "inflation": [1.5 + (i % 4) * 0.05 for i in range(30)],
            "interest_rate": [2.5 + (i % 8) * 0.02 for i in range(30)],
        }
    )

    return index_data, concept_data, macro_data


def demo_market_state_mapping():
    """演示市场状态映射"""
    print("=== 市场状态映射演示 ===")

    # 演示5态到4态的映射
    market_env_states = [
        MarketEnv.TREND_UP,
        MarketEnv.TREND_DOWN,
        MarketEnv.VOLATILE,
        MarketEnv.RANGE_BOUND,
        MarketEnv.UNKNOWN,
    ]

    for state in market_env_states:
        unified = MarketStateMapper.marketenv_to_unified(state)
        news = MarketStateMapper.marketenv_to_news(state)
        print(f"市场环境官: {state.value} -> 统一状态: {unified.value} -> 新闻模块: {news}")


def demo_market_state_provider():
    """演示市场状态提供器"""
    print("\n=== 市场状态提供器演示 ===")

    # 创建市场环境官
    market_env_judge = MarketEnvJudge()

    # 创建统一市场状态提供器
    state_provider = MarketStateProvider(market_env_judge)

    # 获取示例数据
    index_data, concept_data, macro_data = create_sample_market_data()

    # 演示获取不同格式的市场状态
    print("1. 获取新闻模块格式状态:")
    news_state = state_provider.get_current_market_state(
        index_data=index_data, concept_data=concept_data, macro_data=macro_data
    )
    print(f"   新闻模块状态: {news_state}")

    print("\n2. 获取统一格式状态:")
    unified_state = state_provider.get_unified_market_state(
        index_data=index_data, concept_data=concept_data, macro_data=macro_data
    )
    print(f"   统一状态: {unified_state}")

    print("\n3. 获取详细状态信息:")
    details = state_provider.get_market_state_with_details(
        index_data=index_data, concept_data=concept_data, macro_data=macro_data
    )
    print("   详细信息:")
    for key, value in details.items():
        print(f"     {key}: {value}")


def demo_signal_fuser_integration():
    """演示信号融合器集成"""
    print("\n=== 信号融合器集成演示 ===")

    # 创建信号融合器
    signal_fuser = SignalFuser()

    # 创建市场环境官和状态提供器
    market_env_judge = MarketEnvJudge()
    state_provider = MarketStateProvider(market_env_judge)

    # 设置市场状态提供器
    signal_fuser.set_market_state_provider(state_provider)

    # 获取示例数据
    index_data, concept_data, macro_data = create_sample_market_data()

    # 演示传统融合（手动指定市场状态）
    print("1. 传统融合（手动指定）:")
    result1 = signal_fuser.fuse_signals(base_signal=0.5, news_signal=0.3, signal_type="news", market_regime="trending")
    print(f"   最终信号: {result1['final_signal']}")
    print(f"   市场状态: {result1['audit_entry']['market_regime']}")

    # 演示自动融合（自动获取市场状态）
    print("\n2. 自动融合（自动获取市场状态）:")
    result2 = signal_fuser.fuse_signals_auto(
        base_signal=0.5,
        news_signal=0.3,
        signal_type="news",
        index_data=index_data,
        concept_data=concept_data,
        macro_data=macro_data,
    )
    print(f"   最终信号: {result2['final_signal']}")
    print(f"   市场状态: {result2['audit_entry']['market_regime']}")

    # 演示不同信号类型的融合
    print("\n3. 不同信号类型融合:")
    signal_types = ["news", "policy", "nda", "nbs"]
    for signal_type in signal_types:
        result = signal_fuser.fuse_signals_auto(
            base_signal=0.5,
            news_signal=0.2,
            signal_type=signal_type,
            index_data=index_data,
            concept_data=concept_data,
            macro_data=macro_data,
        )
        print(
            f"   {signal_type}信号: {result['final_signal']:.4f} (市场状态: {result['audit_entry']['market_regime']})"
        )


def demo_error_handling():
    """演示错误处理"""
    print("\n=== 错误处理演示 ===")

    # 创建信号融合器
    signal_fuser = SignalFuser()

    # 不设置市场状态提供器，测试回退机制
    print("1. 未设置市场状态提供器:")
    result = signal_fuser.fuse_signals_auto(
        base_signal=0.5,
        news_signal=0.3,
        signal_type="news",
        index_data=pd.DataFrame({"close": [100, 101]}),
        fallback_regime="stable",
    )
    print(f"   使用回退状态: {result['audit_entry']['market_regime']}")

    # 测试空数据情况
    print("\n2. 空数据情况:")
    result = signal_fuser.fuse_signals_auto(
        base_signal=0.5,
        news_signal=0.3,
        signal_type="news",
        index_data=pd.DataFrame(),  # 空数据
        fallback_regime="choppy",
    )
    print(f"   使用回退状态: {result['audit_entry']['market_regime']}")


def main():
    """主函数"""
    print("市场状态集成演示开始...")

    try:
        demo_market_state_mapping()
        demo_market_state_provider()
        demo_signal_fuser_integration()
        demo_error_handling()

        print("\n=== 演示完成 ===")
        print("市场状态集成已成功实现！")

    except Exception as e:
        print(f"演示过程中出现错误: {e}")
        import traceback

        traceback.print_exc()


if __name__ == "__main__":
    main()
