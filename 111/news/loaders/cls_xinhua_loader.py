# g:\gp\trad\news\loaders\cls_xinhua_loader.py

import datetime
import logging

from typing import Any, Dict, List, Optional

import feedparser
import requests

from bs4 import BeautifulSoup

from news.analyzers.news_policy_baseloader import BaseNewsLoader

logger = logging.getLogger(__name__)

# 财联社API配置 - 使用备用RSS源
CLS_RSS_CONFIG = {
    "cls_main": {
        "url": "https://www.cls.cn/rss",
        "name": "财联社主要新闻",
        "weight": 0.8,
    },
    "cls_telegraph": {
        "url": "https://www.cls.cn/telegraph/rss",
        "name": "财联社电报",
        "weight": 0.85,
    },
}

# 备用API配置（如果RSS不可用）
CLS_API_CONFIG = {
    "public_api": {
        "url": "https://www.cls.cn/api/sw",
        "params": {"app": "web", "lastTime": 0, "refresh_type": 1},
    },
}

XINHUA_CONFIG = {
    "rss_urls": [
        "http://www.news.cn/rss/finance.xml",
        "http://www.news.cn/rss/fortune.xml",
    ]
}


class CLSXinhuaNewsLoader(BaseNewsLoader):
    """财联社和新华社权威新闻获取"""

    def __init__(self, cache_ttl: int = 180):
        try:
            # 使用容器内的Redis地址
            from cache.redis_cache import RedisCache
            self.cache = RedisCache(host='redis', port=6379, default_ttl=cache_ttl)
        except Exception as e:
            logger.warning(f"Redis缓存初始化失败，将使用内存缓存: {e}")
            self.cache = None
            # 使用简单的内存缓存作为备选
            self._memory_cache = {}
        self.session = requests.Session()
        self.session.headers.update(
            {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36"
            }
        )

    def fetch_news_data(
        self,
        stock_codes: Optional[List[str]] = None,
        keywords: Optional[List[str]] = None,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        limit: int = 50,
    ) -> List[Dict[str, Any]]:
        """
        获取财联社和新华社新闻.
        由于这两个是实时性源，start_date和end_date可能不适用.
        """
        news_list = []
        try:
            cls_news = self.fetch_cls_news(stock_codes, keywords, limit // 2)
            news_list.extend(cls_news)
        except Exception as e:
            logger.error(f"获取财联社新闻失败: {e}")

        try:
            xinhua_news = self.fetch_xinhua_news(stock_codes, keywords, limit // 2)
            news_list.extend(xinhua_news)
        except Exception as e:
            logger.error(f"获取新华社新闻失败: {e}")

        # 按日期排序
        news_list.sort(key=lambda x: x.get("date", datetime.datetime.now()), reverse=True)
        return news_list[:limit]

    def fetch_cls_news(
        self,
        stock_codes: Optional[List[str]] = None,
        keywords: Optional[List[str]] = None,
        limit: int = 25,
    ) -> List[Dict[str, Any]]:
        """获取财联社新闻 - 优先使用RSS源"""
        cache_key = f"cls_news_{stock_codes}_{keywords}_{limit}"
        cached_news = None
        if self.cache:
            try:
                cached_news = self.cache.get(cache_key)
                if cached_news:
                    return cached_news
            except Exception as e:
                logger.warning(f"缓存读取失败: {e}")
        elif hasattr(self, '_memory_cache') and cache_key in self._memory_cache:
            cached_news = self._memory_cache[cache_key]
            if cached_news:
                return cached_news

        news_list = []
        
        # 首先尝试RSS源
        for source_key, config in CLS_RSS_CONFIG.items():
            try:
                logger.info(f"尝试获取财联社RSS源: {config['name']}")
                feed = feedparser.parse(config["url"])
                logger.info(f"财联社RSS({source_key})解析到 {len(feed.entries)} 条条目")
                
                for entry in feed.entries:
                    parsed_item = self._parse_rss_entry(entry, stock_codes, keywords)
                    if parsed_item:
                        parsed_item["source"] = config["name"]
                        parsed_item["weight"] = config["weight"]
                        news_list.append(parsed_item)
                        
            except Exception as e:
                logger.warning(f"财联社RSS源({source_key})获取失败: {e}")
        
        # 如果RSS源没有获取到足够数据，尝试API
        if len(news_list) < limit // 2:
            logger.info("RSS源数据不足，尝试财联社API")
            for category, config in CLS_API_CONFIG.items():
                try:
                    response = self.session.get(config["url"], params=config.get("params", {}), timeout=10)
                    response.raise_for_status()
                    response_json = response.json()
                    logger.info(f"财联社API({category})响应状态: {response.status_code}")
                    
                    # 处理API响应数据
                    data = response_json.get("data", [])
                    if isinstance(data, list) and data:
                        logger.info(f"财联社API({category})获取到{len(data)}条数据")
                        for item in data:
                            parsed_item = self._parse_cls_item(item, stock_codes, keywords)
                            if parsed_item:
                                news_list.append(parsed_item)
                    else:
                        logger.warning(f"财联社API({category})返回数据格式异常")
                        
                except Exception as e:
                    logger.warning(f"财联社API({category})请求失败: {e}")

        news_list = news_list[:limit]
        if self.cache:
            try:
                self.cache.set(cache_key, news_list)
            except Exception as e:
                logger.warning(f"缓存写入失败: {e}")
        elif hasattr(self, '_memory_cache'):
            self._memory_cache[cache_key] = news_list
        return news_list

    def fetch_xinhua_news(
        self,
        stock_codes: Optional[List[str]] = None,
        keywords: Optional[List[str]] = None,
        limit: int = 25,
    ) -> List[Dict[str, Any]]:
        """获取新华社RSS新闻"""
        cache_key = f"xinhua_news_{stock_codes}_{keywords}_{limit}"
        cached_news = None
        if self.cache:
            try:
                cached_news = self.cache.get(cache_key)
                if cached_news:
                    return cached_news
            except Exception as e:
                logger.warning(f"缓存读取失败: {e}")

        news_list = []
        for url in XINHUA_CONFIG["rss_urls"]:
            try:
                feed = feedparser.parse(url)
                for entry in feed.entries:
                    parsed_item = self._parse_rss_entry(entry, stock_codes, keywords)
                    if parsed_item:
                        news_list.append(parsed_item)
            except Exception as e:
                logger.error(f"获取新华社RSS源({url})失败: {e}")

        news_list = news_list[:limit]
        if self.cache:
            try:
                self.cache.set(cache_key, news_list)
            except Exception as e:
                logger.warning(f"缓存写入失败: {e}")
        return news_list

    def _parse_cls_item(
        self, item: Dict[str, Any], stock_codes: Optional[List[str]], keywords: Optional[List[str]]
    ) -> Optional[Dict[str, Any]]:
        """解析财联社新闻项"""
        try:
            title = item.get("title", "") or item.get("content", "")[:50]
            content = item.get("content", "")
            text_content = (title + content).lower()

            related_stocks = []
            if stock_codes:
                for code in stock_codes:
                    if code in text_content or self._get_stock_name(code).lower() in text_content:
                        related_stocks.append(code)
                if not related_stocks:
                    return None

            if keywords:
                if not any(keyword.lower() in text_content for keyword in keywords):
                    return None

            return {
                "title": title,
                "content": content,
                "date": datetime.datetime.fromtimestamp(item.get("ctime", 0)),
                "source": "财联社",
                "source_weight": 0.95,
                "link": f"https://www.cls.cn/detail/{item.get('id', '')}",
                "symbols": related_stocks,
                "category": item.get("category", "财经"),
                "importance": item.get("level", 1),
            }
        except Exception as e:
            logger.warning(f"解析财联社新闻项失败: {e}")
            return None

    def _fetch_people_news(
        self,
        rss_url: str,
        stock_codes: Optional[List[str]] = None,
        keywords: Optional[List[str]] = None,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        limit: int = 30,
    ) -> List[Dict[str, Any]]:
        """获取人民网权威新闻"""
        # This method seems to be a duplicate of fetch_xinhua_news logic.
        # I will assume it's for a different RSS feed.
        news_list = []
        try:
            feed = feedparser.parse(rss_url)
            for entry in feed.entries:
                parsed_item = self._parse_rss_entry(entry, stock_codes, keywords)
                if parsed_item:
                    news_list.append(parsed_item)
        except Exception as e:
            logger.error(f"获取人民网新闻失败: {e}")
        return news_list[:limit]

    def _parse_rss_entry(
        self, entry: Any, stock_codes: Optional[List[str]], keywords: Optional[List[str]]
    ) -> Optional[Dict[str, Any]]:
        """解析RSS新闻条目"""
        try:
            title = entry.title
            content = BeautifulSoup(entry.summary, "html.parser").get_text() if hasattr(entry, "summary") else ""
            text = (title + content).lower()

            pub_date_parsed = entry.get("published_parsed")
            if pub_date_parsed:
                pub_date = datetime.datetime(*pub_date_parsed[:6])
            else:
                pub_date = datetime.datetime.now()

            related_stocks = []
            if stock_codes:
                for code in stock_codes:
                    if code in text or self._get_stock_name(code).lower() in text:
                        related_stocks.append(code)
                if not related_stocks:
                    return None

            if keywords:
                if not any(keyword.lower() in text for keyword in keywords):
                    return None

            return {
                "date": pub_date,
                "title": title,
                "content": content,
                "source": "新华社/人民网",
                "source_weight": 0.98,
                "link": entry.link if hasattr(entry, "link") else "",
                "symbols": related_stocks,
                "category": "权威发布",
                "importance": 5,
            }
        except Exception as e:
            logger.warning(f"解析RSS条目失败: {e}")
            return None

    def _fallback_to_sina(self, stock_codes: List[str], keywords: List[str], limit: int) -> List[Dict[str, Any]]:
        """降级到新浪财经RSS"""
        # This method seems incomplete in the original file.
        # I will implement a basic version.
        logger.info("降级到新浪财经RSS")
        news_list = []
        try:
            # Example RSS, might need a proper one
            sina_rss_url = "http://rss.sina.com.cn/finance.xml"
            feed = feedparser.parse(sina_rss_url)
            for entry in feed.entries:
                parsed_item = self._parse_rss_entry(entry, stock_codes, keywords)
                if parsed_item:
                    news_list.append(parsed_item)
        except Exception as e:
            logger.error(f"降级到新浪财经RSS失败: {e}")
        return news_list[:limit]

    def _get_stock_name(self, stock_code: str) -> str:
        """获取股票名称 - 示例"""
        # This should ideally come from a proper data source
        stock_map = {
            "000001": "平安银行",
            "600519": "贵州茅台",
            "000858": "五粮液",
            "000002": "万科A",
            "600036": "招商银行",
            "601318": "中国平安",
            "600030": "中信证券",
            "000651": "格力电器",
            "002415": "海康威视",
            "000333": "美的集团",
            "600887": "伊利股份",
            "000725": "京东方A",
        }
        return stock_map.get(stock_code, "")

    def get_real_time_news(
        self, stock_codes: Optional[List[str]] = None, keywords: Optional[List[str]] = None, limit: int = 20
    ) -> List[Dict[str, Any]]:
        """获取实时权威新闻"""
        authoritative_keywords = [
            "证监会",
            "银保监会",
            "财政部",
            "发改委",
            "国务院",
            "A股",
            "股市",
            "政策",
            "监管",
            "降准",
            "降息",
            "IPO",
            "退市",
            "注册制",
        ]

        final_keywords = list(keywords) if keywords else []
        final_keywords.extend(authoritative_keywords)
        final_keywords = list(set(final_keywords))  # remove duplicates

        # Fetch news with the combined keywords
        all_news = self.fetch_news_data(
            stock_codes=stock_codes, keywords=final_keywords, limit=limit * 2
        )  # fetch more to sort and limit

        # Sort by date
        all_news.sort(key=lambda x: x.get("date", datetime.datetime.min), reverse=True)

        return all_news[:limit]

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
        stock_codes = kwargs.get('stock_codes')
        keywords = kwargs.get('keywords')
        
        return self.fetch_news_data(
            stock_codes=stock_codes,
            keywords=keywords,
            start_date=start_date,
            end_date=end_date,
            limit=limit
        )

    def test_connectivity(self) -> Dict[str, bool]:
        """测试权威新闻源连通性"""
        results: Dict[str, bool] = {}

        # 测试财联社
        try:
            response = self.session.post(
                CLS_API_CONFIG["telegraph"]["url"],
                json=CLS_API_CONFIG["telegraph"].get("params", {}),
                timeout=10,
            )
            results["财联社"] = response.status_code == 200 and "data" in response.json()
        except Exception as e:
            logger.warning(f"测试财联社连通性失败: {e}")
            results["财联社"] = False

        # 测试新华社/人民网
        try:
            response = requests.get(XINHUA_CONFIG["rss_urls"][0], timeout=10)
            results["新华社/人民网"] = response.status_code == 200
        except Exception as e:
            logger.warning(f"测试新华社/人民网连通性失败: {e}")
            results["新华社/人民网"] = False

        return results
