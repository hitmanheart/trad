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

logger = logging.getLogger(__name__)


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
                "weight": 0.9,
                "category": "权威新闻",
            },
            "xinhua_finance": {
                "url": "http://www.news.cn/fortune/rss.xml",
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
        except:
            try:
                return datetime.strptime(str(date_str)[:19], "%Y-%m-%d %H:%M:%S")
            except:
                return datetime.now()

    def _fetch_rss_feed(self, source_key: str, source_config: dict, days_back: int = 7) -> List[Dict[str, Any]]:
        """获取单个RSS源的新闻"""
        news_list = []

        try:
            logger.info(f"获取 {source_config['name']} RSS源...")

            # 使用feedparser解析RSS
            feed = feedparser.parse(source_config["url"])

            if feed.bozo:
                logger.warning(f"RSS解析警告: {feed.bozo_exception}")

            cutoff_date = datetime.now() - timedelta(days=days_back)

            for entry in feed.entries:
                try:
                    # 解析发布时间
                    pub_date = self._parse_date(entry.get("published", entry.get("updated", "")))

                    # 检查时间范围
                    if pub_date < cutoff_date:
                        continue

                    # 提取内容
                    title = entry.get("title", "").strip()
                    summary = entry.get("summary", "").strip()
                    link = entry.get("link", "")

                    if not title:
                        continue

                    # 生成唯一ID
                    news_id = hashlib.md5(f"{title}{link}".encode()).hexdigest()[:16]

                    news_item = {
                        "id": news_id,
                        "title": title,
                        "content": summary or title,
                        "url": link,
                        "publish_time": pub_date.strftime("%Y-%m-%d %H:%M:%S"),
                        "source": source_config["name"],
                        "source_weight": source_config["weight"],
                        "category": source_config["category"],
                        "symbol": "all",
                        "importance": 3,
                        "keywords": [],
                    }

                    news_list.append(news_item)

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
        all_news = []

        # 确定要使用的源
        sources_to_use = {}
        if include_authoritative:
            sources_to_use = self.authoritative_sources.copy()
        else:
            # 只使用非权威源
            sources_to_use = {k: v for k, v in self.authoritative_sources.items() if v["weight"] < 0.8}

        # 从每个源获取新闻
        for source_key, source_config in sources_to_use.items():
            try:
                news = self._fetch_rss_feed(source_key, source_config, days_back)
                all_news.extend(news)

                # 避免过于频繁的请求
                time.sleep(0.5)

            except Exception as e:
                logger.error(f"处理 {source_config['name']} 时出错: {e}")
                continue

        # 按权重和发布时间排序
        all_news.sort(key=lambda x: (x["source_weight"], x["publish_time"]), reverse=True)

        # 去重 (基于标题相似度)
        seen_titles = set()
        unique_news = []

        for news in all_news:
            title_key = news["title"][:50].lower()
            if title_key not in seen_titles:
                seen_titles.add(title_key)
                unique_news.append(news)

        # 限制数量
        result = unique_news[:limit]

        logger.info(f"权威新闻源总计获取 {len(result)} 条新闻")
        return result

    def test_connectivity(self) -> bool:
        """测试新闻源连通性"""
        print("🎯 权威新闻源连通性测试")
        print("=" * 50)

        success_count = 0
        total_sources = len(self.authoritative_sources)

        for _source_key, source_config in self.authoritative_sources.items():
            try:
                print(f"测试 {source_config['name']}...")

                feed = feedparser.parse(source_config["url"])

                if not feed.bozo and hasattr(feed, "entries") and len(feed.entries) > 0:
                    print(f"   ✅ 成功 - {len(feed.entries)} 条新闻")
                    success_count += 1
                else:
                    print(f"   ❌ 失败 - {feed.bozo_exception if feed.bozo else '无数据'}")

            except Exception as e:
                print(f"   ❌ 错误: {e}")

        print(f"\\n📊 测试结果: {success_count}/{total_sources} 个源可用")
        return success_count > 0


# 测试函数
def test_reliable_news_loader():
    """测试可靠新闻源加载器"""
    print("🚀 测试ReliableNewsLoader")
    print("=" * 60)

    loader = ReliableNewsLoader()

    # 测试连通性
    if loader.test_connectivity():
        print("\\n📰 获取新闻数据...")

        try:
            news = loader.fetch_news_data(symbol="000001", days_back=3, limit=5, include_authoritative=True)

            print(f"\\n✅ 成功获取 {len(news)} 条权威新闻")

            if news:
                print("\\n📋 新闻样本:")
                for i, item in enumerate(news[:3], 1):
                    source = item["source"]
                    title = item["title"][:60]
                    weight = item["source_weight"]
                    time_str = item["publish_time"]
                    print(f"   {i}. [{weight:.2f}] {source}: {title}... ({time_str})")

            return True

        except Exception as e:
            print(f"❌ 获取新闻失败: {e}")
            return False
    else:
        print("❌ 无可用新闻源")
        return False


if __name__ == "__main__":
    test_reliable_news_loader()
