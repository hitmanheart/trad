#!/usr/bin/env python3
"""
权威新闻源最终测试 - 使用可用RSS源
在Docker容器内运行
"""

import traceback

from datetime import datetime

import feedparser
import requests

print("🚀 开始权威新闻源最终测试（Docker环境）...")
print("=" * 70)


def test_available_rss_sources():
    """测试可用的权威新闻RSS源"""
    sources = [
        {
            "name": "新浪财经头条",
            "url": "https://feed.sina.com.cn/roll/finance/finance.xml",
            "weight": 0.85,
            "category": "财经",
        },
        {"name": "华尔街见闻", "url": "https://wallstreetcn.com/rss", "weight": 0.90, "category": "财经"},
        {"name": "财联社", "url": "https://www.cls.cn/rss", "weight": 0.95, "category": "财经"},
        {
            "name": "人民网财经",
            "url": "http://finance.people.com.cn/rss/finance.xml",
            "weight": 0.98,
            "category": "政策",
        },
    ]

    results = []

    for source in sources:
        print(f"\n📰 测试 {source['name']}...")
        try:
            # 添加User-Agent避免被拦截
            headers = {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            }

            response = requests.get(source["url"], headers=headers, timeout=15)
            print(f"   状态码: {response.status_code}")

            if response.status_code == 200:
                feed = feedparser.parse(response.content)
                entries = feed.entries

                if entries:
                    print(f"   ✅ 成功获取 {len(entries)} 条新闻")

                    # 提取并标准化新闻数据
                    news_data = []
                    for entry in entries[:5]:  # 取前5条
                        news_item = {
                            "title": entry.title if hasattr(entry, "title") else "无标题",
                            "content": entry.description if hasattr(entry, "description") else "",
                            "date": entry.published if hasattr(entry, "published") else str(datetime.now()),
                            "source": source["name"],
                            "url": entry.link if hasattr(entry, "link") else "",
                            "weight": source["weight"],
                            "category": source["category"],
                        }
                        news_data.append(news_item)
                        print(f"   {len(news_data)}. {news_item['title'][:60]}...")

                    results.append(
                        {
                            "source": source["name"],
                            "status": "success",
                            "count": len(entries),
                            "data": news_data,
                            "weight": source["weight"],
                        }
                    )
                else:
                    print("   ⚠️ RSS解析成功但无数据")
                    results.append(
                        {"source": source["name"], "status": "empty", "count": 0, "weight": source["weight"]}
                    )
            else:
                print("   ❌ 连接失败")
                results.append({"source": source["name"], "status": "failed", "count": 0, "weight": source["weight"]})

        except Exception as e:
            print(f"   ❌ 错误: {str(e)[:100]}")
            results.append({"source": source["name"], "status": "error", "count": 0, "weight": source["weight"]})

    return results


def test_weighted_news_ranking(results):
    """测试权重排序机制"""
    print("\n⚖️ 测试权重排序机制...")

    all_news = []
    for result in results:
        if result["status"] == "success" and result["data"]:
            for news in result["data"]:
                # 计算政策关键词权重加成
                policy_keywords = ["央行", "证监会", "财政部", "发改委", "银保监会", "国务院", "政策", "监管"]
                title_lower = news["title"].lower()

                policy_boost = 1.0
                for keyword in policy_keywords:
                    if keyword in title_lower:
                        policy_boost = 1.5  # 政策关键词权重加成
                        break

                news["final_weight"] = news["weight"] * policy_boost
                all_news.append(news)

    # 按权重排序
    all_news.sort(key=lambda x: x["final_weight"], reverse=True)

    print(f"✅ 权重排序完成，共 {len(all_news)} 条新闻")
    for i, news in enumerate(all_news[:10], 1):
        print(f"   {i}. [{news['final_weight']:.2f}] {news['title'][:60]}...")

    return all_news


def test_data_loader_integration():
    """测试DataLoader集成"""
    print("\n🔄 测试DataLoader集成...")

    try:
        # 模拟DataLoader调用
        from trad_data.sources.rss.cls_xinhua_loader import CLSXinhuaNewsLoader

        loader = CLSXinhuaNewsLoader()

        # 测试获取新闻
        news_data = loader.fetch_news_data(symbol="000001", days_back=7, limit=20)

        print("✅ DataLoader集成测试成功")
        print(f"   获取新闻: {len(news_data)} 条")

        if news_data:
            print("   样本数据:")
            for i, news in enumerate(news_data[:3], 1):
                print(f"   {i}. [{news.get('source', '未知')}] {news.get('title', '无标题')[:50]}...")

        return True

    except Exception as e:
        print(f"❌ DataLoader集成失败: {e}")
        traceback.print_exc()
        return False


if __name__ == "__main__":
    try:
        print("权威新闻源最终测试")
        print("时间:", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        print("环境: Docker容器内")

        # 1. 测试RSS源
        results = test_available_rss_sources()

        # 2. 测试权重排序
        weighted_news = test_weighted_news_ranking(results)

        # 3. 测试DataLoader集成
        loader_success = test_data_loader_integration()

        # 4. 总结报告
        print("\n" + "=" * 70)
        print("📊 权威新闻源测试总结")
        print("=" * 70)

        success_count = sum(1 for r in results if r["status"] == "success")
        total_count = len(results)

        print(f"RSS源成功率: {success_count}/{total_count}")
        print(f"有效新闻总数: {len(weighted_news)}")
        print(f"DataLoader集成: {'✅ 成功' if loader_success else '❌ 失败'}")

        # 输出可用源
        available_sources = [r["source"] for r in results if r["status"] == "success"]
        if available_sources:
            print(f"可用新闻源: {', '.join(available_sources)}")

        print("=" * 70)

        if success_count > 0:
            print("🎉 权威新闻源集成测试完成！系统已具备权威新闻获取能力")
        else:
            print("⚠️ 需要调整新闻源配置或检查网络连接")

    except Exception as e:
        print(f"❌ 测试执行失败: {e}")
        traceback.print_exc()
