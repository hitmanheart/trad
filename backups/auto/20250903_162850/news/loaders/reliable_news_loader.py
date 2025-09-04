"""
可靠的权威新闻源加载器
使用可访问的RSS源提供权威财经新闻
"""

import hashlib
import logging
import time

from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

import feedparser
import requests



class ReliableNewsLoader:
"""可靠的权威新闻源加载器"""

    def __init__(self):
        self.session = requests.Session()
self.session.headers.update(
{
"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36"
}
)

        # 可访问的权威新闻源
        self.authoritative_sources = {
"people_finance": {
"url": "http://finance.people.com.cn/rss/pf.xml",
"name": "人民网财经",
"category": "权威新闻",
},
"xinhua_finance": {
"name": "新华社财经",
"weight": 0.95,
"category": "权威新闻",
},
"sina_finance": {
"url": "http://rss.sina.com.cn/finance/roll.xml",
"name": "新浪财经",
"weight": 0.7,
"category": "财经新闻",
},
"qq_finance": {
"url": "http://finance.qq.com/financenews/rss_financenews.xml",
"name": "腾讯财经",
"weight": 0.6,
"category": "财经新闻",
},
}

        def _parse_date(self, date_str: str) -> Optional[datetime]:
"""解析日期字符串"""
            try:
                if hasattr(date_str, "timetuple"):
return datetime.fromtimestamp(time.mktime(date_str.timetuple()))
return datetime.strptime(str(date_str)[:19], "%Y-%m-%dT%H:%M:%S")
                    except Exception as e:
                        try:
return datetime.strptime(str(date_str)[:19], "%Y-%m-%d %H:%M:%S")
                            except Exception as e2:
logger.debug(f"_parse_date 备用格式解析失败，回退到当前时间: {e2}")
return datetime.now()

                                def _fetch_rss_feed(self, source_key: str, source_config: dict, days_back: int = 7) -> List[Dict[str, Any]]:
"""获取单个RSS源的新闻"""
                                    try:
logger.info(f"获取 {source_config['name']} RSS源...")

                                        # 使用feedparser解析RSS
logger.warning(f"RSS解析警告: {feed.bozo_exception}")


                                            for entry in feed.entries:
                                                try:
                                                    # 解析发布时间
continue

                                                        # 提取内容
                                                        if not title:
continue

                                                            # 生成唯一ID

"title": title,
"content": summary or title,
"publish_time": pub_date.strftime("%Y-%m-%d %H:%M:%S"),
"source_weight": source_config["weight"],
"category": source_config["category"],
"symbol": "all",
"importance": 3,
"keywords": [],



                                                            except Exception as e:
logger.debug(f"解析条目失败: {e}")
continue

logger.info(f"{source_config['name']} 获取 {len(news_list)} 条新闻")

                                                                except Exception as e:
logger.error(f"获取 {source_config['name']} 失败: {e}")

return news_list

                                                                    def fetch_news_data(
self,
                                                                        symbol: str = "all",
                                                                        days_back: int = 7,
                                                                        limit: int = 50,
                                                                        include_authoritative: bool = True,
                                                                        start_date: Optional[str] = None,
                                                                        end_date: Optional[str] = None,
) -> List[Dict[str, Any]]:
"""
DataLoader统一接口方法

Args:
symbol: 股票代码 (暂时支持'all')
days_back: 回溯天数
limit: 数量限制
include_authoritative: 是否包含权威新闻
start_date: 开始日期 (YYYY-MM-DD格式，可选)
end_date: 结束日期 (YYYY-MM-DD格式，可选)

Returns:
标准化的新闻列表
"""

                                                                                    # 确定要使用的源
                                                                                        # 只使用非权威源

                                                                                        # 从每个源获取新闻
                                                                                            try:

                                                                                                # 避免过于频繁的请求
time.sleep(0.5)

                                                                                                except Exception as e:
logger.error(f"处理 {source_config['name']} 时出错: {e}")
continue

                                                                                                    # 按权重和发布时间排序
                                                                                                    all_news.sort(key=lambda x: (x["source_weight"], x["publish_time"]), reverse=True)

                                                                                                    # 去重 (基于标题相似度)

                                                                                                    for news in all_news:
seen_titles.add(title_key)

                                                                                                            # 限制数量
logger.info(f"权威新闻源总计获取 {len(result)} 条新闻")
return result

                                                                                                            def test_connectivity(self) -> bool:
"""测试新闻源连通性"""
print("🎯 权威新闻源连通性测试")
                                                                                                                print("=" * 50)

                                                                                                                for _source_key, source_config in self.authoritative_sources.items():
                                                                                                                    try:
print(f"测试 {source_config['name']}...")


                                                                                                                        if not feed.bozo and hasattr(feed, "entries") and len(feed.entries) > 0:
print(f"   ✅ 成功 - {len(feed.entries)} 条新闻")
                                                                                                                            success_count += 1
                                                                                                                        else:
print(f"   ❌ 失败 - {feed.bozo_exception if feed.bozo else '无数据'}")

                                                                                                                            except Exception as e:
print(f"   ❌ 错误: {e}")

return success_count > 0


                                                                                                                                # 测试函数


                                                                                                                                def test_reliable_news_loader():
"""测试可靠新闻源加载器"""
print("🚀 测试ReliableNewsLoader")
                                                                                                                                    print("=" * 60)


                                                                                                                                    # 测试连通性
print("\n📰 获取新闻数据...")

                                                                                                                                        try:

print(f"\n✅ 成功获取 {len(news)} 条权威新闻")

                                                                                                                                            if news:
print("\n📋 新闻样本:")
                                                                                                                                                for i, item in enumerate(news[:3], 1):

return True

                                                                                                                                                    except Exception as e:
print(f"❌ 获取新闻失败: {e}")
return False
                                                                                                                                                    else:
print("❌ 无可用新闻源")
return False


                                                                                                                                                        if __name__ == "__main__":
test_reliable_news_loader()
