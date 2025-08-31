#!/usr/bin/env python3
"""
A股相关真实数据源调研
专注中文财经、政策、A股相关数据源
"""

import time

import requests

from bs4 import BeautifulSoup


def test_a_specific_web_sources():
    """测试A股相关的网页爬取数据源"""
    print("=== A股相关网页数据源测试 ===")

    # A股相关的重要网站
    a_sources = [
        {"name": "东方财富网新闻", "url": "https://finance.eastmoney.com/", "type": "网页爬取", "category": "A股财经"},
        {"name": "同花顺财经", "url": "https://news.10jqka.com.cn/", "type": "网页爬取", "category": "A股财经"},
        {"name": "新浪财经", "url": "https://finance.sina.com.cn/", "type": "网页爬取", "category": "A股财经"},
        {"name": "腾讯证券", "url": "https://stock.qq.com/", "type": "网页爬取", "category": "A股财经"},
        {"name": "网易财经", "url": "https://money.163.com/", "type": "网页爬取", "category": "A股财经"},
        {"name": "雪球财经", "url": "https://xueqiu.com/", "type": "网页爬取", "category": "A股社区"},
        {"name": "证监会官网", "url": "http://www.csrc.gov.cn/", "type": "网页爬取", "category": "政策"},
        {"name": "上交所新闻", "url": "http://www.sse.com.cn/home/", "type": "网页爬取", "category": "交易所"},
        {"name": "深交所新闻", "url": "http://www.szse.cn/", "type": "网页爬取", "category": "交易所"},
    ]

    working_sources = []
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    }

    for source in a_sources:
        try:
            print(f"📰 测试 {source['name']}...")
            response = requests.get(source["url"], headers=headers, timeout=15)

            if response.status_code == 200:
                soup = BeautifulSoup(response.content, "html.parser")

                # 查找新闻链接
                news_links = []

                # 东方财富网
                if "eastmoney" in source["url"]:
                    links = soup.find_all("a", href=True)
                    news_links = [a for a in links if "/news" in a.get("href", "") and a.text.strip()]

                # 同花顺
                elif "10jqka" in source["url"]:
                    links = soup.find_all("a", href=True)
                    news_links = [a for a in links if "/art" in a.get("href", "") and a.text.strip()]

                # 新浪财经
                elif "sina" in source["url"]:
                    links = soup.find_all("a", href=True)
                    news_links = [a for a in links if "finance.sina" in a.get("href", "") and a.text.strip()]

                # 通用查找
                else:
                    links = soup.find_all("a", href=True)
                    news_links = [a for a in links if len(a.text.strip()) > 10][:10]

                if news_links:
                    print(f"   ✅ 可爬取 - 找到 {len(news_links)} 条新闻链接")

                    # 提取示例新闻
                    sample_news = []
                    for link in news_links[:3]:
                        sample_news.append(
                            {"title": link.text.strip()[:50], "url": link.get("href", ""), "source": source["name"]}
                        )

                    working_sources.append(
                        {
                            "name": source["name"],
                            "url": source["url"],
                            "type": "网页爬取",
                            "status": "working",
                            "count": len(news_links),
                            "sample_news": sample_news,
                            "category": source["category"],
                        }
                    )
                else:
                    print("   ⚠️ 页面可访问但未找到新闻链接")
            else:
                print(f"   ❌ HTTP {response.status_code}")

        except Exception as e:
            print(f"   ❌ 错误: {e}")

        time.sleep(1)

    return working_sources


def test_akshare_real_a_shares():
    """测试AkShare的A股相关接口"""
    print("\n=== AkShare A股接口测试 ===")

    try:
        import akshare as ak

        # 测试A股新闻
        working = []

        # 个股新闻
        try:
            stock_news = ak.stock_news_em(symbol="000001")
            if not stock_news.empty:
                print(f"   ✅ 个股新闻 - {len(stock_news)} 条")
                working.append(
                    {
                        "name": "个股新闻(AkShare)",
                        "type": "API",
                        "status": "working",
                        "count": len(stock_news),
                        "sample": stock_news.iloc[0]["新闻标题"][:50] + "...",
                    }
                )
        except Exception as e:
            print(f"   ❌ 个股新闻: {e}")

        # 行业新闻
        try:
            industry_news = ak.stock_sector_spot()
            if not industry_news.empty:
                print(f"   ✅ 行业数据 - {len(industry_news)} 条")
                working.append(
                    {"name": "行业数据(AkShare)", "type": "API", "status": "working", "count": len(industry_news)}
                )
        except Exception as e:
            print(f"   ❌ 行业数据: {e}")

        # 财经日历
        try:
            calendar = ak.macro_china_gdp_yearly()
            if not calendar.empty:
                print(f"   ✅ 财经日历 - {len(calendar)} 条")
                working.append(
                    {"name": "财经日历(AkShare)", "type": "API", "status": "working", "count": len(calendar)}
                )
        except Exception as e:
            print(f"   ❌ 财经日历: {e}")

        return working

    except ImportError:
        print("   ❌ AkShare未安装")
        return []


def test_tushare_a_shares():
    """测试Tushare的A股新闻"""
    print("\n=== Tushare A股新闻测试 ===")

    try:
        import tushare as ts

        # 设置token（使用免费版本）
        ts.set_token("demo")  # 测试用
        pro = ts.pro_api()

        # 测试新闻接口
        try:
            news = pro.news(src="sina", start_date="20241201", end_date="20241231")
            if not news.empty:
                print(f"   ✅ 新浪财经新闻 - {len(news)} 条")
                return [
                    {
                        "name": "新浪财经新闻(Tushare)",
                        "type": "API",
                        "status": "working",
                        "count": len(news),
                        "sample": news.iloc[0]["title"][:50] + "...",
                    }
                ]
        except Exception as e:
            print(f"   ❌ Tushare新闻: {e}")

    except ImportError:
        print("   ❌ Tushare未安装")

    return []


def generate_a_specific_recommendation():
    """生成A股相关数据源推荐"""
    print("\n" + "=" * 60)
    print("🎯 A股相关真实数据源推荐")
    print("=" * 60)

    # 收集所有测试结果
    web_sources = test_a_specific_web_sources()
    akshare_sources = test_akshare_real_a_shares()
    tushare_sources = test_tushare_a_shares()

    print("\n📊 调研结果:")
    print(f"✅ 网页爬取数据源: {len(web_sources)} 个")
    print(f"✅ AkShare接口: {len(akshare_sources)} 个")
    print(f"✅ Tushare接口: {len(tushare_sources)} 个")

    # 推荐实现方案
    print("\n🎯 推荐实现方案（按优先级）:")

    print("1️⃣ 立即实施：网页爬取方案")
    for source in web_sources[:3]:
        print(f"   • {source['name']} ({source['category']})")
        if "sample_news" in source:
            print(f"     示例: {source['sample_news'][0]['title']}")

    print("2️⃣ 备用方案：API接口")
    for source in akshare_sources + tushare_sources:
        print(f"   • {source['name']}")

    print("\n📋 实施建议:")
    print("   • 优先实现东方财富网、同花顺的网页爬取")
    print("   • 使用BeautifulSoup + requests库")
    print("   • 添加反爬机制（User-Agent、延时）")
    print("   • 实现增量更新和去重")

    return web_sources + akshare_sources + tushare_sources


if __name__ == "__main__":
    all_sources = generate_a_specific_recommendation()
