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
    sources = [
        {"name": "中国政府网政策文件", "url": "http://www.gov.cn/zhengce/zhengceku/", "type": "政策"},
        {"name": "央行政策", "url": "http://www.pbc.gov.cn/goutongjiaoliu/113456/113469/", "type": "政策"},
        {"name": "证监会新闻", "url": "http://www.csrc.gov.cn/csrc/c100028/c100030/", "type": "政策"},
    ]
    results = []
    for source in sources:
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
    rss_sources = [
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
    results = []
    for source in rss_sources:
        try:
            feed = feedparser.parse(source["url"])
            if feed.entries:
                print(f"   ✅ {source['name']} - {len(feed.entries)} 条新闻")
                results.append(
                    {"source": source["name"], "status": "valid", "entries": len(feed.entries), "url": source["url"]}
                )
            else:
                print(f"   ❌ {source['name']} - RSS源为空或解析失败")
        except Exception as e:
            print(f"   ❌ {source['name']} - {e}")
        time.sleep(1)  # 避免请求过于频繁
    return results


if __name__ == "__main__":
    gov_results = test_government_sources()
    rss_results = test_proven_rss_sources()

    print("\n--- 总结 ---")
    print(f"政府数据源可用: {len(gov_results)} 个")
    print(f"RSS源可用: {len(rss_results)} 个")
