#!/usr/bin/env python3
"""
严格的接口预研测试脚本
逐一验证每个数据源的真实可接入性
"""

import json
import sys

from datetime import datetime

import feedparser
import requests


def test_cls_api():
    """测试财联社API"""
    print("🔍 测试财联社API...")
    try:
        url = "https://www.cls.cn/api/v1/news/breaking"
        headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
        response = requests.get(url, headers=headers, timeout=10)
        print(f"   状态码: {response.status_code}")

        if response.status_code == 200:
            try:
                data = response.json()
                items = data.get("data", {}).get("list", [])
                print(f"   数据条数: {len(items)}")
                if items:
                    print(f"   最新标题: {items[0].get('title', '无标题')[:50]}...")
                    return True
            except json.JSONDecodeError:
                print("   响应不是有效JSON")
        else:
            print(f"   失败: {response.text[:200]}")
    except Exception as e:
        print(f"   错误: {e}")
    return False


def test_xinhua_rss():
    """测试新华社RSS"""
    print("🔍 测试新华社RSS...")
    try:
        url = "http://www.news.cn/fortune/rss.xml"
        feed = feedparser.parse(url)

        if not feed.bozo:
            print("   解析状态: 成功")
            print(f"   条目数量: {len(feed.entries)}")
            if feed.entries:
                print(f"   最新标题: {feed.entries[0].title[:50]}...")
                return True
        else:
            print("   解析状态: 失败")
            print(f"   错误: {feed.bozo_exception}")
    except Exception as e:
        print(f"   错误: {e}")
    return False


def test_people_rss():
    """测试人民网RSS"""
    print("🔍 测试人民网RSS...")
    try:
        url = "http://finance.people.com.cn/rss/pf.xml"
        feed = feedparser.parse(url)

        if not feed.bozo:
            print("   解析状态: 成功")
            print(f"   条目数量: {len(feed.entries)}")
            return True
        else:
            print("   解析状态: 失败")
            print(f"   错误: {feed.bozo_exception}")
    except Exception as e:
        print(f"   错误: {e}")
    return False


def test_akshare_news():
    """测试AkShare接口"""
    print("🔍 测试AkShare接口...")
    try:
        import akshare as ak

        # 测试东方财富新闻
        try:
            news = ak.stock_news_em(symbol="000001", pageSize=5)
            print(f"   东方财富接口: 成功获取 {len(news)} 条数据")
            if len(news) > 0:
                print(f"   数据示例: {news.iloc[0]['新闻标题'][:50]}...")
                return True
        except Exception as e:
            print(f"   东方财富接口失败: {e}")

        # 测试新浪财经新闻
        try:
            news = ak.stock_news_sina(symbol="000001", page=1)
            print(f"   新浪财经接口: 成功获取 {len(news)} 条数据")
            return True
        except Exception as e:
            print(f"   新浪财经接口失败: {e}")

    except ImportError:
        print("   错误: AkShare未安装")
    return False


def test_nbs_api():
    """测试国家统计局API"""
    print("🔍 测试国家统计局API...")
    try:
        # 国家统计局实际数据接口
        url = "http://www.stats.gov.cn/tjsj/zxfb/"
        response = requests.get(url, timeout=10)
        print(f"   状态码: {response.status_code}")
        if response.status_code == 200:
            print("   网页可访问，但需解析HTML")
            return True
    except Exception as e:
        print(f"   错误: {e}")
    return False


def test_nda_api():
    """测试国家数据局API"""
    print("🔍 测试国家数据局API...")
    try:
        # 国家数据局政策解读页面
        url = "https://www.nda.gov.cn/policy-interpreters"
        response = requests.get(url, timeout=10)
        print(f"   状态码: {response.status_code}")
        if response.status_code == 200:
            print("   网页可访问，但需解析HTML")
            return True
    except Exception as e:
        print(f"   错误: {e}")
    return False


def main():
    """主测试函数"""
    print("=== 严格接口预研测试 ===")
    print(f"测试时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print()

    results = {}

    # 逐一测试每个接口
    results["财联社API"] = test_cls_api()
    print()

    results["新华社RSS"] = test_xinhua_rss()
    print()

    results["人民网RSS"] = test_people_rss()
    print()

    results["AkShare接口"] = test_akshare_news()
    print()

    results["国家统计局"] = test_nbs_api()
    print()

    results["国家数据局"] = test_nda_api()
    print()

    # 总结结果
    print("=== 预研结果总结 ===")
    print("可接入的数据源:")
    for name, success in results.items():
        status = "✅ 可接入" if success else "❌ 不可接入"
        print(f"   {status} {name}")

    working_sources = [name for name, success in results.items() if success]
    print(f"\n总计: {len(working_sources)}/{len(results)} 个数据源可真实接入")

    return len(working_sources) > 0


if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)
