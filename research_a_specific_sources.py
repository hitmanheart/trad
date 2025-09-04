#!/usr/bin/env python3
"""
A股相关真实数据源调研脚本

本脚本专注于测试和验证与A股市场相关的中文财经、政策及新闻数据源，包括：
1.  **网页爬取**：测试主流财经门户网站（如东方财富、新浪财经）的可爬取性。
2.  **AkShare接口**：验证A股相关的实时新闻、行业数据和财经日历功能。
3.  **Tushare接口**：验证其提供的A股新闻资讯。

最终，脚本会生成一份综合报告，总结各数据源的可用性，并给出实施建议。
"""

import time

from datetime import datetime

import requests

from bs4 import BeautifulSoup

# 尝试导入可选的库
try:
    import akshare as ak
except ImportError:
    ak = None

try:
    import tushare as ts
except ImportError:
    ts = None


def test_a_specific_web_sources():
    """测试A股相关的网页爬取数据源。"""
    print("\n=== A股相关网页数据源测试 ===")
    web_sources = [
        {"name": "东方财富网", "url": "https://finance.eastmoney.com/", "category": "A股财经"},
        {"name": "新浪财经", "url": "https://finance.sina.com.cn/", "category": "A股财经"},
        {"name": "证监会官网", "url": "http://www.csrc.gov.cn/", "category": "政策"},
        {"name": "上海证券交易所", "url": "http://www.sse.com.cn/", "category": "交易所"},
    ]

    working_sources = []
    for source in web_sources:
        print(f"\n📰 测试 {source['name']} ({source['url']})...")
        try:
            response = requests.get(source["url"], timeout=15, headers={"User-Agent": "Mozilla/5.0"})
            if response.status_code == 200:
                soup = BeautifulSoup(response.content, "html.parser", from_encoding="utf-8")
                # 简单地寻找包含新闻标题的<a>标签
                news_links = soup.find_all("a", href=True, text=True)
                news_links = [link for link in news_links if len(link.text.strip()) > 10]  # 过滤短链接

                if news_links:
                    print(f"   ✅ 可爬取 - 找到 {len(news_links)} 条潜在新闻链接")
                    working_sources.append({"name": source["name"], "status": "success", "count": len(news_links)})
                else:
                    print("   ⚠️ 页面可访问但未找到符合条件的新闻链接。")
            else:
                print(f"   ❌ HTTP错误 - 状态码: {response.status_code}")
        except Exception as e:
            print(f"   ❌ 请求或解析异常: {e}")
        time.sleep(1)
    return working_sources


def test_akshare_a_shares():
    """测试AkShare的A股相关接口。"""
    print("\n=== AkShare A股接口测试 ===")
    if not ak:
        print("   ❌ AkShare库未安装，跳过测试。")
        return []

    results = []
    # 测试接口1: A股快讯
    try:
        news_df = ak.stock_zh_a_alerts()
        if not news_df.empty:
            print(f"   ✅ A股快讯 - 获取到 {len(news_df)} 条")
            results.append({"name": "AkShare-A股快讯", "status": "success", "count": len(news_df)})
    except Exception as e:
        print(f"   ❌ A股快讯异常: {e}")

    return results


def test_tushare_a_shares():
    """测试Tushare的A股新闻接口。"""
    print("\n=== Tushare A股新闻测试 ===")
    if not ts or not os.getenv("TUSHARE_TOKEN"):
        print("   ❌ Tushare库未安装或TUSHARE_TOKEN未设置，跳过测试。")
        return []

    results = []
    try:
        pro = ts.pro_api()
        df = pro.news(src="sina", top_n=5)
        if not df.empty:
            print(f"   ✅ 新浪财经新闻 - 获取到 {len(df)} 条")
            results.append({"name": "Tushare-新浪新闻", "status": "success", "count": len(df)})
    except Exception as e:
        print(f"   ❌ Tushare API异常: {e}")

    return results


def main():
    """主函数，运行所有调研并生成报告。"""
    print("🔍 开始A股相关数据源调研")
    print("=" * 50)
    print(f"调研时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")

    web_results = test_a_specific_web_sources()
    ak_results = test_akshare_a_shares()
    ts_results = test_tushare_a_shares()

    all_successful = web_results + ak_results + ts_results

    print("\n" + "=" * 50)
    print("📊 调研结果总结")
    print("=" * 50)

    if all_successful:
        print("\n✅ 可用的数据源:")
        for source in all_successful:
            print(f"   - {source['name']} ({source.get('count', 'N/A')}条)")
    else:
        print("\n⚠️ 未找到任何可用的A股数据源。")

    print("\n🎯 推荐实现方案:")
    if any("AkShare" in s["name"] for s in all_successful):
        print("   1. **主要方案**: 使用AkShare接口，数据结构化，易于集成。")
    if web_results:
        print("   2. **补充方案**: 实现对东方财富、新浪财经等网站的网页爬虫，作为数据补充。")
    if ts_results:
        print("   3. **专业方案**: Tushare Pro接口，数据质量高，适合对数据准确性有更高要求的场景。")

    if not all_successful:
        print("   - 建议检查网络连接、API Token配置，或寻找其他数据提供商。")


if __name__ == "__main__":
    import os

    # 运行此脚本前，请确保设置了TUSHARE_TOKEN环境变量（如果需要测试Tushare）
    # export TUSHARE_TOKEN='your_token_here'
    main()
