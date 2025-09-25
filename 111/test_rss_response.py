#!/usr/bin/env python3

from xml.etree import ElementTree as ET

import feedparser
import requests


def test_rss_response():
    print("=== 测试RSS源响应内容 ===")
    
    rss_urls = [
        "http://finance.people.com.cn/rss/finance.xml",
        "http://www.news.cn/rss/finance.xml",
        "https://finance.sina.com.cn/rss/roll.xml",  # 修正新浪财经RSS地址
        "http://finance.qq.com/rss_finance.xml"  # 腾讯财经RSS
    ]
    
    session = requests.Session()
    session.headers.update({
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36"
    })
    
    for url in rss_urls:
        print(f"\n=== 测试RSS源: {url} ===")
        try:
            response = session.get(url, timeout=10)
            print(f"响应状态码: {response.status_code}")
            print(f"响应头Content-Type: {response.headers.get('Content-Type', 'N/A')}")
            print(f"响应内容长度: {len(response.text)}")
            
            if response.status_code == 200:
                # 显示前500字符
                print(f"响应内容前500字符:\n{response.text[:500]}")
                
                # 尝试XML解析
                try:
                    root = ET.fromstring(response.text)
                    print(f"XML根元素: {root.tag}")
                    print(f"XML子元素数量: {len(list(root))}")
                except ET.ParseError as e:
                    print(f"XML解析错误: {e}")
                
                # 尝试feedparser解析
                try:
                    feed = feedparser.parse(response.text)
                    print(f"feedparser解析结果: {len(feed.entries)} 条条目")
                    if feed.entries:
                        entry = feed.entries[0]
                        print(f"第一条标题: {entry.get('title', 'N/A')[:100]}")
                except Exception as e:
                    print(f"feedparser解析错误: {e}")
            else:
                print(f"请求失败，响应内容: {response.text[:200]}")
                
        except Exception as e:
            print(f"请求异常: {e}")

def test_alternative_rss():
    print("\n\n=== 测试替代RSS源 ===")
    
    # 一些可能有效的财经RSS源
    alternative_urls = [
        "https://rss.cnn.com/rss/money_latest.rss",
        "https://feeds.finance.yahoo.com/rss/2.0/headline",
        "http://www.ftchinese.com/rss/feed",
        "https://cn.reuters.com/rssFeed/CNTopGenNews"
    ]
    
    session = requests.Session()
    session.headers.update({
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36"
    })
    
    for url in alternative_urls:
        print(f"\n测试替代RSS源: {url}")
        try:
            response = session.get(url, timeout=10)
            print(f"状态码: {response.status_code}")
            if response.status_code == 200:
                feed = feedparser.parse(response.text)
                print(f"解析结果: {len(feed.entries)} 条条目")
                if feed.entries:
                    print(f"第一条标题: {feed.entries[0].get('title', 'N/A')[:100]}")
        except Exception as e:
            print(f"测试失败: {e}")

if __name__ == "__main__":
    test_rss_response()
    test_alternative_rss()
