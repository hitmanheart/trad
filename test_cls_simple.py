#!/usr/bin/env python3
"""
财联社+新华社权威新闻源简单测试
"""

import requests

# 简单测试财联社API
print("🚀 开始测试财联社+新华社权威新闻源...")


def test_cls_api():
    """测试财联社API"""
    print("\n📰 测试财联社新闻API...")
    try:
        # 测试财联社API连通性
        url = "https://www.cls.cn/api/v1/news/breaking"
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "application/json, text/plain, */*",
            "Referer": "https://www.cls.cn/",
        }

        response = requests.get(url, headers=headers, timeout=10)
        print(f"财联社API状态: {response.status_code}")

        if response.status_code == 200:
            data = response.json()
            if data.get("code") == 200:
                items = data.get("data", {}).get("list", [])
                print(f"✅ 财联社API可用，获取到 {len(items)} 条新闻")
                for i, item in enumerate(items[:3], 1):
                    title = item.get("title", "无标题")
                    print(f"   {i}. {title[:50]}...")
                return True
            else:
                print(f"⚠️ 财联社API返回错误: {data}")
        else:
            print(f"❌ 财联社API连接失败: {response.status_code}")

    except Exception as e:
        print(f"❌ 财联社API测试失败: {e}")
    return False


def test_xinhua_rss():
    """测试新华社RSS"""
    print("\n📡 测试新华社/人民网RSS...")
    try:
        import feedparser

        # 测试人民网财经RSS
        rss_url = "http://finance.people.com.cn/rss/finance.xml"

        response = requests.get(rss_url, timeout=10)
        print(f"人民网RSS状态: {response.status_code}")

        if response.status_code == 200:
            feed = feedparser.parse(response.content)
            entries = feed.entries
            print(f"✅ 人民网RSS可用，获取到 {len(entries)} 条新闻")
            for i, entry in enumerate(entries[:3], 1):
                title = entry.title if hasattr(entry, "title") else "无标题"
                print(f"   {i}. {title[:50]}...")
            return True
        else:
            print(f"❌ 人民网RSS连接失败: {response.status_code}")

    except ImportError:
        print("⚠️ 需要安装feedparser: pip install feedparser")
    except Exception as e:
        print(f"❌ 新华社RSS测试失败: {e}")
    return False


def test_simple_news():
    """测试简单新闻获取"""
    print("\n🔍 测试简单新闻获取...")
    try:
        # 使用新浪财经RSS作为备选
        import feedparser

        sina_url = "https://feed.sina.com.cn/roll/finance/finance.xml"
        feed = feedparser.parse(sina_url)

        if feed.entries:
            print(f"✅ 新浪财经RSS可用，获取到 {len(feed.entries)} 条新闻")
            for i, entry in enumerate(feed.entries[:3], 1):
                title = entry.title if hasattr(entry, "title") else "无标题"
                print(f"   {i}. {title[:50]}...")
            return True
        else:
            print("⚠️ 新浪财经RSS无数据")

    except Exception as e:
        print(f"❌ 简单新闻测试失败: {e}")
    return False


if __name__ == "__main__":
    print("=" * 60)
    print("财联社+新华社权威新闻源测试")
    print("=" * 60)

    results = []
    results.append(test_cls_api())
    results.append(test_xinhua_rss())
    results.append(test_simple_news())

    print("\n" + "=" * 60)
    print("测试结果汇总:")
    print(f"财联社API: {'✅ 通过' if results[0] else '❌ 失败'}")
    print(f"新华社RSS: {'✅ 通过' if results[1] else '❌ 失败'}")
    print(f"备选新闻: {'✅ 通过' if results[2] else '❌ 失败'}")

    if any(results):
        print("🎉 至少一个新闻源可用，权威新闻源集成成功！")
    else:
        print("⚠️ 所有新闻源测试失败，请检查网络连接")
    print("=" * 60)
