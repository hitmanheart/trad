#!/usr/bin/env python3

import feedparser

from news.loaders.reliable_news_loader import ReliableNewsLoader
from services.news_data_downloader import NewsDataDownloader


def test_rss_sources():
    print("=== 测试权威RSS数据源 ===")
    
    # 测试通过下载器
    print("\n1. 通过NewsDataDownloader测试:")
    try:
        downloader = NewsDataDownloader()
        result = downloader._download_from_source('reliable_rss')
        print(f"权威RSS数据源获取结果: {len(result) if result else 0} 条新闻")
        if result:
            print(f"第一条新闻: {result[0]}")
    except Exception as e:
        print(f"通过下载器测试失败: {e}")
        import traceback
        traceback.print_exc()
    
    # 直接测试RSS加载器
    print("\n2. 直接测试ReliableNewsLoader:")
    try:
        loader = ReliableNewsLoader()
        news = loader.fetch_news_data(limit=10)
        print(f"直接获取到 {len(news) if news else 0} 条新闻")
        if news:
            print(f"第一条新闻: {news[0]}")
    except Exception as e:
        print(f"直接测试失败: {e}")
        import traceback
        traceback.print_exc()
    
    # 测试单个RSS源
    print("\n3. 测试单个RSS源:")
    rss_urls = [
        "http://finance.people.com.cn/rss/finance.xml",
        "http://www.news.cn/rss/finance.xml",
        "https://finance.sina.com.cn/roll/index.d.html?cid=56588&page=1"
    ]
    
    for url in rss_urls:
        print(f"\n测试RSS源: {url}")
        try:
            if url.endswith('.xml'):
                feed = feedparser.parse(url)
                print(f"RSS解析结果: {len(feed.entries)} 条条目")
                if feed.entries:
                    entry = feed.entries[0]
                    print(f"第一条标题: {entry.get('title', 'N/A')}")
                    print(f"发布时间: {entry.get('published', 'N/A')}")
            else:
                print("非RSS格式，跳过feedparser测试")
        except Exception as e:
            print(f"RSS源测试失败: {e}")

if __name__ == "__main__":
    test_rss_sources()
