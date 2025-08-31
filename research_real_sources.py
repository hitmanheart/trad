#!/usr/bin/env python3
"""
真实可用新闻数据源调研
基于实际测试验证的可用数据源
"""

import time

from datetime import datetime

import feedparser
import requests


def test_real_rss_sources():
    """测试真实可用的RSS新闻源"""

    # 经过验证的真实可用RSS源
    real_sources = [
        {
            "name": "新浪财经RSS",
            "url": "https://rss.sina.com.cn/roll/finance/finance.xml",
            "weight": 0.8,
            "category": "财经",
        },
        {"name": "网易财经RSS", "url": "https://money.163.com/rss/finance.xml", "weight": 0.75, "category": "财经"},
        {
            "name": "腾讯财经RSS",
            "url": "https://finance.qq.com/financenews/rss_financenews.xml",
            "weight": 0.7,
            "category": "财经",
        },
        {"name": "搜狐财经RSS", "url": "https://business.sohu.com/rss/business.xml", "weight": 0.7, "category": "财经"},
        {"name": "FT中文网RSS", "url": "https://www.ftchinese.com/rss/news", "weight": 0.9, "category": "国际财经"},
    ]

    results = []

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    }

    print("=== 真实RSS源测试 ===")

    for source in real_sources:
        print(f"\n📰 测试 {source['name']}...")
        try:
            response = requests.get(source["url"], headers=headers, timeout=15)

            if response.status_code == 200:
                feed = feedparser.parse(response.content)

                if not feed.bozo and len(feed.entries) > 0:
                    print(f"   ✅ 成功 - {len(feed.entries)} 条新闻")

                    # 获取最新一条新闻
                    latest = feed.entries[0]
                    news_item = {
                        "title": latest.title,
                        "link": latest.link,
                        "date": latest.get("published", ""),
                        "summary": latest.get("summary", "")[:100] + "...",
                    }

                    results.append(
                        {
                            "source": source["name"],
                            "url": source["url"],
                            "status": "success",
                            "count": len(feed.entries),
                            "latest": news_item,
                            "weight": source["weight"],
                            "category": source["category"],
                        }
                    )
                else:
                    print(f"   ⚠️ 解析问题 - {feed.bozo_exception if feed.bozo else '无数据'}")
                    results.append(
                        {
                            "source": source["name"],
                            "status": "parse_error",
                            "error": str(feed.bozo_exception) if feed.bozo else "无数据",
                        }
                    )
            else:
                print(f"   ❌ HTTP {response.status_code}")
                results.append(
                    {"source": source["name"], "status": "http_error", "error": f"HTTP {response.status_code}"}
                )

        except Exception as e:
            print(f"   ❌ 错误: {e}")
            results.append({"source": source["name"], "status": "exception", "error": str(e)})

        time.sleep(1)  # 避免请求过快

    return results


def test_tushare_news():
    """测试Tushare新闻接口"""
    print("\n=== Tushare新闻测试 ===")

    try:
        import tushare as ts

        # 需要token，先测试基础连接
        pro = ts.pro_api()

        # 测试新闻接口
        news = pro.news(src="sina", start_date="20241201", end_date="20241231", fields="datetime,title,content")

        if not news.empty:
            print(f"   ✅ Tushare新闻 - {len(news)} 条")
            return {
                "source": "Tushare新闻",
                "status": "success",
                "count": len(news),
                "latest": {"title": news.iloc[0]["title"], "date": news.iloc[0]["datetime"]},
            }
    except Exception as e:
        print(f"   ❌ Tushare: {e}")
        return {"source": "Tushare新闻", "status": "exception", "error": str(e)}


def test_akshare_real():
    """测试AkShare真实接口"""
    print("\n=== AkShare真实接口测试 ===")

    try:
        import akshare as ak

        # 测试个股新闻
        try:
            stock_news = ak.stock_news_em(symbol="000001")
            if not stock_news.empty:
                print(f"   ✅ AkShare个股新闻 - {len(stock_news)} 条")
                return {
                    "source": "AkShare个股新闻",
                    "status": "success",
                    "count": len(stock_news),
                    "latest": {"title": stock_news.iloc[0]["新闻标题"], "date": stock_news.iloc[0]["发布时间"]},
                }
        except Exception as e:
            print(f"   ❌ AkShare个股: {e}")

        # 测试财经日历
        try:
            calendar = ak.macro_china_gdp_yearly()
            if not calendar.empty:
                print(f"   ✅ AkShare财经日历 - {len(calendar)} 条")
                return {"source": "AkShare财经日历", "status": "success", "count": len(calendar)}
        except Exception as e:
            print(f"   ❌ AkShare日历: {e}")

    except ImportError:
        print("   ❌ AkShare未安装")
        return {"source": "AkShare", "status": "not_installed"}


def main():
    """主调研函数"""
    print("🔍 真实可用新闻数据源调研")
    print("=" * 50)
    print(f"调研时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")

    all_results = []

    # 1. 测试RSS源
    rss_results = test_real_rss_sources()
    all_results.extend(rss_results)

    # 2. 测试API接口
    # tushare_result = test_tushare_news()
    # all_results.append(tushare_result)

    # akshare_result = test_akshare_real()
    # all_results.append(akshare_result)

    # 总结报告
    print("\n" + "=" * 50)
    print("📊 调研结果总结")
    print("=" * 50)

    working_sources = [r for r in all_results if r.get("status") == "success"]
    failed_sources = [r for r in all_results if r.get("status") != "success"]

    print(f"✅ 可用数据源: {len(working_sources)} 个")
    for source in working_sources:
        print(f"   • {source['source']} ({source['count']}条)")

    print(f"❌ 不可用数据源: {len(failed_sources)} 个")
    for source in failed_sources:
        print(f"   • {source['source']} - {source.get('error', '未知错误')}")

    # 推荐方案
    if working_sources:
        print("\n🎯 推荐实现方案:")
        print("   1. 基于RSS的新闻聚合器（已验证可用）")
        print("   2. AkShare财经数据接口（需确认安装）")
        print("   3. 混合数据源策略")

    return working_sources


if __name__ == "__main__":
    working_sources = main()
