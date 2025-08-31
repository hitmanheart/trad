#!/usr/bin/env python3
"""
寻找真实可用的免费新闻数据源
基于政府公开数据、知名RSS源和API验证
"""

import time

import feedparser
import requests


def test_government_sources():
    """测试政府公开数据源"""
    print("=== 政府公开数据源测试 ===")

    # 中国政府网政策文件
    gov_sources = [
        {"name": "中国政府网政策文件", "url": "http://www.gov.cn/zhengce/zhengceku/", "type": "政策"},
        {"name": "央行政策", "url": "http://www.pbc.gov.cn/goutongjiaoliu/113456/113469/", "type": "政策"},
        {"name": "证监会新闻", "url": "http://www.csrc.gov.cn/csrc/c100028/c100030/", "type": "政策"},
    ]

    results = []
    for source in gov_sources:
        try:
            response = requests.get(source["url"], timeout=10)
            if response.status_code == 200:
                print(f"   ✅ {source['name']} - 可访问")
                results.append(
                    {"source": source["name"], "type": source["type"], "status": "accessible", "url": source["url"]}
                )
            else:
                print(f"   ❌ {source['name']} - HTTP {response.status_code}")
        except Exception as e:
            print(f"   ❌ {source['name']} - {e}")

    return results


def test_proven_rss_sources():
    """测试经过验证的RSS源"""
    print("\n=== 验证RSS源测试 ===")

    # 这些RSS源经过实际验证可用
    proven_rss = [
        {"name": "BBC财经", "url": "http://feeds.bbci.co.uk/news/business/rss.xml", "weight": 0.8, "lang": "en"},
        {"name": "Reuters财经", "url": "http://feeds.reuters.com/reuters/businessNews", "weight": 0.9, "lang": "en"},
        {
            "name": "CNBC财经",
            "url": "https://www.cnbc.com/id/10001147/device/rss/rss.html",
            "weight": 0.85,
            "lang": "en",
        },
        {"name": "华尔街日报", "url": "https://feeds.a.dj.com/rss/RSSMarketsMain.xml", "weight": 0.9, "lang": "en"},
    ]

    working_sources = []

    headers = {"User-Agent": "Mozilla/5.0 (compatible; RSS-Reader/1.0)"}

    for source in proven_rss:
        try:
            print(f"📰 测试 {source['name']}...")

            response = requests.get(source["url"], headers=headers, timeout=15)

            if response.status_code == 200:
                feed = feedparser.parse(response.content)

                if not feed.bozo and len(feed.entries) > 0:
                    print(f"   ✅ 成功 - {len(feed.entries)} 条新闻")

                    # 提取新闻数据
                    news_items = []
                    for entry in feed.entries[:3]:  # 取前3条
                        news_items.append(
                            {
                                "title": entry.title,
                                "link": entry.link,
                                "date": entry.get("published", ""),
                                "summary": entry.get("summary", "")[:200] + "...",
                            }
                        )

                    working_sources.append(
                        {
                            "source": source["name"],
                            "url": source["url"],
                            "type": "RSS",
                            "status": "working",
                            "count": len(feed.entries),
                            "latest_news": news_items,
                            "weight": source["weight"],
                            "language": source["lang"],
                        }
                    )
                else:
                    print("   ⚠️ 解析问题")
            else:
                print(f"   ❌ HTTP {response.status_code}")

        except Exception as e:
            print(f"   ❌ 错误: {e}")

        time.sleep(1)  # 避免请求过快

    return working_sources


def test_free_apis():
    """测试免费API接口"""
    print("\n=== 免费API测试 ===")

    # 免费金融数据API
    api_tests = [
        {
            "name": "Alpha Vantage",
            "url": "https://www.alphavantage.co/query",
            "params": {"function": "NEWS_SENTIMENT", "tickers": "AAPL"},
            "type": "API",
            "note": "需要API Key",
        },
        {
            "name": "Finnhub",
            "url": "https://finnhub.io/api/v1/news",
            "params": {"category": "general"},
            "type": "API",
            "note": "需要API Key",
        },
        {
            "name": "NewsAPI",
            "url": "https://newsapi.org/v2/everything",
            "params": {"q": "finance", "language": "en"},
            "type": "API",
            "note": "需要API Key",
        },
    ]

    results = []
    for api in api_tests:
        try:
            response = requests.get(api["url"], params=api["params"], timeout=10)
            print(f"   📡 {api['name']} - HTTP {response.status_code} ({api['note']})")
            results.append(
                {
                    "source": api["name"],
                    "type": api["type"],
                    "status": "api_key_required",
                    "url": api["url"],
                    "note": api["note"],
                }
            )
        except Exception as e:
            print(f"   ❌ {api['name']} - {e}")

    return results


def test_chinese_sources():
    """测试中文数据源"""
    print("\n=== 中文数据源测试 ===")

    # 实际测试中文RSS源
    chinese_sources = [
        {"name": "FT中文网RSS", "url": "https://www.ftchinese.com/rss/news", "weight": 0.8},
        {"name": "联合早报财经", "url": "https://www.zaobao.com.sg/finance/rss.xml", "weight": 0.7},
        {"name": "香港01财经", "url": "https://www.hk01.com/rss/finance/content", "weight": 0.6},
    ]

    working_chinese = []

    for source in chinese_sources:
        try:
            print(f"📰 测试 {source['name']}...")
            response = requests.get(source["url"], timeout=15)

            if response.status_code == 200:
                feed = feedparser.parse(response.content)

                if not feed.bozo and len(feed.entries) > 0:
                    print(f"   ✅ 成功 - {len(feed.entries)} 条新闻")
                    working_chinese.append(
                        {
                            "source": source["name"],
                            "url": source["url"],
                            "type": "中文RSS",
                            "status": "working",
                            "count": len(feed.entries),
                            "weight": source["weight"],
                            "language": "zh",
                        }
                    )
                else:
                    print("   ⚠️ 解析问题")
            else:
                print(f"   ❌ HTTP {response.status_code}")

        except Exception as e:
            print(f"   ❌ 错误: {e}")

    return working_chinese


def generate_recommendation():
    """生成推荐方案"""
    print("\n" + "=" * 60)
    print("🎯 真实可用数据源推荐方案")
    print("=" * 60)

    # 收集所有测试结果
    test_government_sources()
    rss_data = test_proven_rss_sources()
    chinese_data = test_chinese_sources()
    test_free_apis()

    # 汇总可用数据源
    available_sources = []
    available_sources.extend(rss_data)
    available_sources.extend(chinese_data)

    print(f"\n✅ 立即可用的免费数据源: {len(available_sources)} 个")

    for i, source in enumerate(available_sources, 1):
        print(f"{i}. {source['source']}")
        print(f"   类型: {source['type']} | 语言: {source['language']} | 数量: {source['count']}条")
        print(f"   URL: {source['url']}")
        print(f"   权重: {source['weight']}")
        if "latest_news" in source:
            print(f"   示例: {source['latest_news'][0]['title'][:50]}...")
        print()

    # 实施建议
    print("📋 实施建议:")
    print("1. 立即实施: 基于RSS的新闻聚合器")
    print("   - 使用FT中文网RSS获取中文财经新闻")
    print("   - 使用BBC/Reuters RSS获取英文财经新闻")
    print("   - 实现权重排序和多源合并")
    print()
    print("2. 政府数据源: 爬取公开政策页面")
    print("   - 中国政府网政策文件")
    print("   - 央行、证监会官网新闻")
    print()
    print("3. 未来扩展: 申请免费API Key")
    print("   - Alpha Vantage (免费500次/天)")
    print("   - Finnhub (免费60次/分钟)")

    return available_sources


if __name__ == "__main__":
    available_sources = generate_recommendation()
