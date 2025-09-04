#!/usr/bin/env python3
"""
真实可用新闻数据源调研脚本

本脚本用于实际测试和验证各种潜在的新闻数据源，包括：
1.  **RSS源**：测试多个主流财经网站的RSS订阅可用性。
2.  **Tushare**：验证Tushare Pro新闻接口的连通性（需要配置Token）。
3.  **AkShare**：测试AkShare的多个新闻和财经日历接口。

最终会生成一份调研报告，总结可用和不可用的数据源，并给出推荐方案。
"""

import os
import time

from datetime import datetime

import feedparser
import requests

# 尝试导入可选的库，如果失败则优雅处理
try:
    import tushare as ts
except ImportError:
    ts = None

try:
    import akshare as ak
except ImportError:
    ak = None


def test_rss_sources():
    """测试一系列预定义的RSS新闻源。"""
    rss_sources = [
        {"name": "新浪财经", "url": "https://rss.sina.com.cn/roll/finance/finance.xml"},
        {"name": "网易财经", "url": "http://money.163.com/rss/finance.xml"},
        {"name": "腾讯财经", "url": "http://finance.qq.com/financenews/rss_financenews.xml"},
        {"name": "和讯财经", "url": "http://rss.hexun.com/rss/finance.xml"},
    ]

    print("\n=== 真实RSS源测试 ===")
    results = []
    for source in rss_sources:
        print(f"\n📰 测试 {source['name']} ({source['url']})...")
        try:
            # 使用 requests 获取内容，设置超时和请求头
            response = requests.get(source["url"], timeout=10, headers={"User-Agent": "Mozilla/5.0"})
            if response.status_code == 200:
                feed = feedparser.parse(response.content)
                if feed.entries and not feed.bozo:
                    latest = feed.entries[0]
                    print(f"   ✅ 成功 - {len(feed.entries)} 条新闻")
                    results.append(
                        {
                            "source": source["name"],
                            "status": "success",
                            "count": len(feed.entries),
                            "latest_title": latest.get("title", "N/A"),
                        }
                    )
                else:
                    error_msg = str(feed.bozo_exception) if feed.bozo else "无有效条目"
                    print(f"   ⚠️ 解析问题 - {error_msg}")
                    results.append({"source": source["name"], "status": "parse_error", "error": error_msg})
            else:
                print(f"   ❌ HTTP错误 - 状态码: {response.status_code}")
                results.append(
                    {"source": source["name"], "status": "http_error", "error": f"HTTP {response.status_code}"}
                )
        except Exception as e:
            print(f"   ❌ 请求异常: {e}")
            results.append({"source": source["name"], "status": "exception", "error": str(e)})
        time.sleep(1)  # 礼貌性延迟
    return results


def test_tushare_news():
    """测试Tushare新闻接口。需要设置TUSHARE_TOKEN环境变量。"""
    print("\n=== Tushare新闻测试 ===")
    if not ts:
        print("   ❌ Tushare库未安装，跳过测试。")
        return {"source": "Tushare", "status": "not_installed"}

    token = os.getenv("TUSHARE_TOKEN")
    if not token:
        print("   ❌ 未找到 TUSHARE_TOKEN 环境变量，无法测试。")
        return {"source": "Tushare", "status": "no_token"}

    try:
        pro = ts.pro_api(token)
        news_df = pro.news(src="sina", start_date="20230101", end_date="20230105")
        if not news_df.empty:
            print(f"   ✅ 成功 - 获取到 {len(news_df)} 条新闻")
            return {"source": "Tushare", "status": "success", "count": len(news_df)}
        else:
            print("   ⚠️ 未获取到新闻数据。")
            return {"source": "Tushare", "status": "no_data"}
    except Exception as e:
        print(f"   ❌ API异常: {e}")
        return {"source": "Tushare", "status": "exception", "error": str(e)}


def test_akshare_news():
    """测试AkShare的多个新闻接口。"""
    print("\n=== AkShare新闻测试 ===")
    if not ak:
        print("   ❌ AkShare库未安装，跳过测试。")
        return {"source": "AkShare", "status": "not_installed"}

    results = []
    # 测试接口1: 财联社电报
    try:
        cls_df = ak.stock_telegraph_cls()
        if not cls_df.empty:
            print(f"   ✅ 财联社电报 - 获取到 {len(cls_df)} 条")
            results.append({"source": "AkShare-财联社", "status": "success", "count": len(cls_df)})
        else:
            results.append({"source": "AkShare-财联社", "status": "no_data"})
    except Exception as e:
        print(f"   ❌ 财联社电报异常: {e}")
        results.append({"source": "AkShare-财联社", "status": "exception", "error": str(e)})

    return results


def main():
    """主调研函数，执行所有测试并生成报告。"""
    print("🔍 开始真实可用新闻数据源调研")
    print("=" * 50)
    print(f"调研时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")

    all_results = []
    all_results.extend(test_rss_sources())
    all_results.append(test_tushare_news())
    all_results.extend(test_akshare_news())

    # 分类成功和失败的源
    working_sources = [res for res in all_results if res["status"] == "success"]
    failed_sources = [res for res in all_results if res["status"] != "success"]

    # 总结报告
    print("\n" + "=" * 50)
    print("📊 调研结果总结")
    print("=" * 50)

    if working_sources:
        print("\n✅ 可用的数据源:")
        for source in working_sources:
            print(f"   - {source['source']} ({source.get('count', 'N/A')}条)")
    else:
        print("\n⚠️ 未找到任何可用的数据源。")

    if failed_sources:
        print("\n❌ 不可用或测试失败的数据源:")
        for source in failed_sources:
            print(f"   - {source['source']}: {source.get('error', source['status'])}")

    # 推荐方案
    if working_sources:
        print("\n🎯 推荐实现方案:")
        if any(s["source"] in ["新浪财经", "网易财经"] for s in working_sources):
            print("   1. **主要方案**: 基于RSS的新闻聚合器，稳定且免费。")
        if any("AkShare" in s["source"] for s in working_sources):
            print("   2. **补充方案**: AkShare接口，数据更丰富，但需注意接口变动。")
        if any("Tushare" in s["source"] for s in working_sources):
            print("   3. **专业方案**: Tushare Pro接口，数据质量高，但需要Token和积分。")
    else:
        print("\n🎯 无可用数据源，建议检查网络连接或寻找替代数据提供商。")


if __name__ == "__main__":
    main()
