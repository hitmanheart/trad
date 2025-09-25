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
        """初始化会话和新闻源"""
        self.session = requests.Session()
        self.session.headers.update(
            {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36"
            }
        )

        # 可访问的权威新闻源
        self.authoritative_sources = {
            "ft_chinese": {
                "url": "http://www.ftchinese.com/rss/feed",
                "name": "FT中文网",
                "weight": 0.85,
                "category": "市场",
            },
            "cctv_finance": {
                "url": "http://news.cctv.com/rss/finance.xml",
                "name": "央视网财经",
                "weight": 0.9,
                "category": "政策",
            },
            "ce_finance": {
                "url": "http://www.ce.cn/rss/finance.xml",
                "name": "中国经济网",
                "weight": 0.8,
                "category": "政策",
            },
            "yicai_finance": {
                "url": "https://www.yicai.com/rss/all.xml",
                "name": "第一财经",
                "weight": 0.8,
                "category": "市场",
            },
        }

    def _parse_date(self, date_str: Any) -> datetime:
        """解析多种格式的日期字符串"""
        if hasattr(date_str, "timetuple"):
            return datetime.fromtimestamp(time.mktime(date_str.timetuple()))

        formats_to_try = [
            "%Y-%m-%dT%H:%M:%S",
            "%a, %d %b %Y %H:%M:%S %z",
            "%a, %d %b %Y %H:%M:%S %Z",
        ]

        for fmt in formats_to_try:
            try:
                return datetime.strptime(str(date_str), fmt)
            except (ValueError, TypeError):
                continue

        logger.debug(f"所有日期格式解析失败: {date_str}, 回退到当前时间")
        return datetime.now()

    def _fetch_rss_feed(self, source_key: str, source_config: dict, days_back: int = 7) -> List[Dict[str, Any]]:
        """获取单个RSS源的新闻"""
        news_list = []
        url = source_config.get("url")
        if not url:
            logger.warning(f"跳过 {source_config['name']} 因为缺少URL")
            return news_list

        try:
            logger.info(f"获取 {source_config['name']} RSS源...")
            feed = feedparser.parse(url)

            if feed.bozo:
                logger.warning(f"RSS解析警告 for {source_config['name']}: {feed.bozo_exception}")

            cutoff_date = datetime.now() - timedelta(days=days_back)

            for entry in feed.entries:
                try:
                    pub_date = self._parse_date(entry.get("published_parsed") or entry.get("published"))
                    if pub_date < cutoff_date:
                        continue

                    title = entry.get("title")
                    if not title:
                        continue

                    summary = entry.get("summary", title)
                    link = entry.get("link", "")

                    # 生成唯一ID
                    unique_id = hashlib.sha256(f"{title}{link}".encode()).hexdigest()

                    news_list.append(
                        {
                            "id": unique_id,
                            "title": title,
                            "content": summary,
                            "publish_time": pub_date.strftime("%Y-%m-%d %H:%M:%S"),
                            "source": source_config["name"],
                            "source_weight": source_config.get("weight", 0.5),
                            "category": source_config["category"],
                            "symbol": "all",
                            "importance": 3,
                            "keywords": [],
                        }
                    )
                except Exception as e:
                    logger.debug(f"解析条目失败 for {source_config['name']}: {e}")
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
        """
        all_news = []

        sources_to_fetch = self.authoritative_sources
        if not include_authoritative:
            sources_to_fetch = {k: v for k, v in self.authoritative_sources.items() if v["category"] != "权威新闻"}

        for source_key, source_config in sources_to_fetch.items():
            try:
                news_items = self._fetch_rss_feed(source_key, source_config, days_back)
                all_news.extend(news_items)
                time.sleep(0.5)  # 避免过于频繁的请求
            except Exception as e:
                logger.error(f"处理 {source_config['name']} 时出错: {e}")
                continue

        # 按权重和发布时间排序
        all_news.sort(key=lambda x: (x["source_weight"], x["publish_time"]), reverse=True)

        # 去重 (基于标题)
        unique_news = []
        seen_titles = set()
        for news in all_news:
            if news["title"] not in seen_titles:
                unique_news.append(news)
                seen_titles.add(news["title"])

        result = unique_news[:limit]
        logger.info(f"权威新闻源总计获取 {len(result)} 条新闻")
        return result

    def fetch_latest_news(
        self, start_date: Optional[str] = None, end_date: Optional[str] = None, **kwargs
    ) -> List[Dict[str, Any]]:
        """
        获取最新的新闻数据（实现BaseNewsLoader的抽象方法）
        
        :param start_date: 开始日期，格式 YYYY-MM-DD HH:MM:SS
        :param end_date: 结束日期，格式 YYYY-MM-DD HH:MM:SS
        :param kwargs: 其他参数，如limit等
        :return: 新闻列表
        """
        limit = kwargs.get('limit', 50)
        days_back = kwargs.get('days_back', 7)
        
        return self.fetch_news_data(
            symbol="all",
            days_back=days_back,
            limit=limit,
            start_date=start_date,
            end_date=end_date
        )

    def test_connectivity(self) -> bool:
        """测试新闻源连通性"""
        print("🎯 权威新闻源连通性测试")
        print("=" * 50)
        success_count = 0

        for _source_key, source_config in self.authoritative_sources.items():
            url = source_config.get("url")
            if not url:
                print(f"   🟡 跳过 - {source_config['name']} (无URL)")
                continue
            try:
                print(f"测试 {source_config['name']}...")
                feed = feedparser.parse(url)

                if not feed.bozo and hasattr(feed, "entries") and len(feed.entries) > 0:
                    print(f"   ✅ 成功 - {len(feed.entries)} 条新闻")
                    success_count += 1
                else:
                    error_msg = feed.bozo_exception if feed.bozo else "无数据"
                    print(f"   ❌ 失败 - {error_msg}")
            except Exception as e:
                print(f"   ❌ 错误: {e}")

        return success_count > 0


def test_reliable_news_loader():
    """测试可靠新闻源加载器"""
    logging.basicConfig(level=logging.INFO)
    print("🚀 测试ReliableNewsLoader")
    print("=" * 60)

    loader = ReliableNewsLoader()

    # 测试连通性
    is_connected = loader.test_connectivity()

    if is_connected:
        print("\n📰 获取新闻数据...")
        try:
            news = loader.fetch_news_data(days_back=3, limit=10)
            if news:
                print(f"\n✅ 成功获取 {len(news)} 条权威新闻")
                print("\n📋 新闻样本:")
                for i, item in enumerate(news[:3], 1):
                    print(f"  {i}. [{item['source']}] {item['title']} ({item['publish_time']})")
                return True
            else:
                print("🤷‍♂️ 未获取到新闻，请检查新闻源或网络。")
                return False
        except Exception as e:
            print(f"❌ 获取新闻失败: {e}")
            return False
    else:
        print("❌ 无可用新闻源，无法进行数据获取测试。")
        return False


if __name__ == "__main__":
    test_reliable_news_loader()
