"""
权威新闻源测试脚本
测试财联社、新华社新闻获取功能
"""

import os
import sys

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


from news.loaders.cls_xinhua_loader import CLSXinhuaNewsLoader
from trad_data.loader.data_loader import DataLoader


def test_cls_xinhua_loader():
    """测试财联社+新华社权威新闻加载器"""
    print("=" * 60)
    print("测试财联社+新华社权威新闻加载器")
    print("=" * 60)

    loader = CLSXinhuaNewsLoader()

    # 测试连通性
    print("\n1. 测试新闻源连通性...")
    connectivity = loader.test_connectivity()
    for source, status in connectivity.items():
        print(f"   {source}: {'✅ 可用' if status else '❌ 不可用'}")

    # 测试财联社新闻
    print("\n2. 测试财联社新闻获取...")
    try:
        cls_news = loader.fetch_cls_news(category="finance", keywords=["央行", "A股", "政策"], limit=5)
        print(f"   获取财联社新闻: {len(cls_news)} 条")
        if cls_news:
            for i, news in enumerate(cls_news[:3], 1):
                print(f"   {i}. [{news['source']}] {news['title'][:50]}...")
    except Exception as e:
        print(f"   财联社测试失败: {e}")

    # 测试新华社新闻
    print("\n3. 测试新华社/人民网新闻获取...")
    try:
        xinhua_news = loader.fetch_xinhua_news(category="finance", keywords=["央行", "A股", "政策"], limit=5)
        print(f"   获取新华社新闻: {len(xinhua_news)} 条")
        if xinhua_news:
            for i, news in enumerate(xinhua_news[:3], 1):
                print(f"   {i}. [{news['source']}] {news['title'][:50]}...")
    except Exception as e:
        print(f"   新华社测试失败: {e}")

    # 测试实时权威新闻
    print("\n4. 测试实时权威新闻...")
    try:
        real_time_news = loader.get_real_time_news(stock_codes=["000001", "600519"], limit=10)
        print(f"   获取实时权威新闻: {len(real_time_news)} 条")
        if real_time_news:
            print("   权威新闻排序（按权重和日期）:")
            for i, news in enumerate(real_time_news[:5], 1):
                weight = news.get("source_weight", 0.7)
                source = news["source"]
                title = news["title"][:40]
                print(f"   {i}. [权重{weight:.2f}] [{source}] {title}...")
    except Exception as e:
        print(f"   实时新闻测试失败: {e}")


def test_data_loader_integration():
    """测试DataLoader集成权威新闻源"""
    print("\n" + "=" * 60)
    print("测试DataLoader集成权威新闻源")
    print("=" * 60)

    loader = DataLoader()

    # 测试包含权威新闻
    print("\n1. 测试包含权威新闻的获取...")
    try:
        df_with_authority = loader.load_news(
            stock_codes=["000001", "600519"], days_back=7, limit=10, include_authoritative=True
        )
        print(f"   获取新闻总数: {len(df_with_authority)} 条")
        if not df_with_authority.empty:
            print("   新闻源分布:")
            source_counts = df_with_authority["source"].value_counts()
            for source, count in source_counts.items():
                print(f"   - {source}: {count} 条")

            print("   权威新闻示例:")
            authoritative_mask = df_with_authority["source_weight"] >= 0.9
            authoritative_news = df_with_authority[authoritative_mask]
            if not authoritative_news.empty:
                for i, (_, news) in enumerate(authoritative_news.head(3).iterrows(), 1):
                    print(f"   {i}. [{news['source']}] {news['title'][:50]}...")
    except Exception as e:
        print(f"   权威新闻集成测试失败: {e}")

    # 测试不包含权威新闻
    print("\n2. 测试仅普通新闻的获取...")
    try:
        df_without_authority = loader.load_news(
            stock_codes=["000001"], days_back=7, limit=5, include_authoritative=False
        )
        print(f"   获取普通新闻: {len(df_without_authority)} 条")
        if not df_without_authority.empty:
            sources = df_without_authority["source"].unique()
            print(f"   新闻来源: {', '.join(sources)}")
    except Exception as e:
        print(f"   普通新闻测试失败: {e}")


def test_market_news():
    """测试市场新闻获取"""
    print("\n" + "=" * 60)
    print("测试市场新闻获取")
    print("=" * 60)

    loader = DataLoader()

    print("\n1. 测试市场权威新闻...")
    try:
        market_news = loader.load_news(stock_codes=["all"], days_back=3, limit=15, include_authoritative=True)
        print(f"   获取市场新闻: {len(market_news)} 条")
        if not market_news.empty:
            # 按重要性排序
            top_news = market_news.nlargest(5, "importance")
            print("   重要市场新闻:")
            for i, (_, news) in enumerate(top_news.iterrows(), 1):
                importance = news["importance"]
                source = news["source"]
                title = news["title"][:60]
                print(f"   {i}. [重要度{importance}] [{source}] {title}...")
    except Exception as e:
        print(f"   市场新闻测试失败: {e}")


if __name__ == "__main__":
    print("🚀 开始权威新闻源测试...")

    try:
        test_cls_xinhua_loader()
        test_data_loader_integration()
        test_market_news()

        print("\n" + "=" * 60)
        print("✅ 权威新闻源测试完成！")
        print("=" * 60)

    except Exception as e:
        print(f"❌ 测试过程中出现错误: {e}")
        import traceback

        traceback.print_exc()
