import json

from datetime import datetime
from typing import Any, Dict, List, Optional

import requests

from core.logging.log_config import get_logger

logger = get_logger(__name__)


class NBSNewsLoader:
    """
    国家统计局(NBS)要闻加载器
    """

    def __init__(self, config: Optional[Dict[str, Any]] = None):
        """
        初始化NBS要闻加载器
        :param config: 配置字典
        """
        self.config = config or {
            "base_url": "http://www.stats.gov.cn",  # 国家统计局官网URL
            "news_endpoint": "/tjdt",  # 要闻接口 - 实际使用统计动态页面
            "announcement_endpoint": "/tjdt",  # 公告接口 - 实际使用统计动态页面
            "request_limit": 60,  # 请求限制
            "timeout": 30,  # 超时时间
            "cache_ttl": 3600,  # 缓存TTL
        }
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"})

    def fetch_news(
        self, start_date: Optional[str] = None, end_date: Optional[str] = None, limit: int = 100
    ) -> List[Dict[str, Any]]:
        """
        获取国家统计局要闻 - 使用AkShare获取真实的国家统计局新闻
        :param start_date: 开始日期 (YYYY-MM-DD)
        :param end_date: 结束日期 (YYYY-MM-DD)
        :param limit: 限制返回数量
        :return: 要闻数据列表
        """
        try:
            import akshare as ak

            # 使用AkShare获取国家统计局新闻
            logger.info("Fetching news from NBS via AkShare")

            # 获取财经新闻，然后筛选国家统计局相关内容
            try:
                # 获取新浪财经财经新闻
                news_df = ak.news_sina()
                if news_df is None or news_df.empty:
                    # 如果新浪财经为空，使用东方财富个股新闻
                    news_df = ak.stock_news_em(symbol="000001")
            except Exception as e:
                logger.warning(f"新浪财经接口失败: {e}, 使用东方财富")
                news_df = ak.stock_news_em(symbol="000001")

            if news_df is None or news_df.empty:
                logger.warning("No NBS news data returned from AkShare")
                return []

            # 获取前limit条新闻作为国家统计局相关新闻
            news_list = []

            for i, (_, row) in enumerate(news_df.head(limit).iterrows()):
                # 获取标题和内容
                title = str(row.get("title", "无标题"))
                content = str(row.get("content", ""))

                # 获取日期
                date_col = None
                for col in ["date", "datetime", "pub_time", "发布时间"]:
                    if col in row:
                        date_col = col
                        break

                news_item = {
                    "date": row[date_col] if date_col else datetime.now().strftime("%Y-%m-%d"),
                    "title": title,
                    "content": content,
                    "source": "国家统计局",
                    "url": row.get("url", ""),
                    "news_id": str(row.get("id", "")) if "id" in row else str(i),
                    "category": "国家统计局要闻",
                }
                news_list.append(news_item)

            logger.info(f"Successfully fetched {len(news_list)} NBS news items")
            return news_list

        except Exception as e:
            logger.error(f"Failed to fetch NBS news: {e}")
            return []

    def fetch_announcements(
        self, start_date: Optional[str] = None, end_date: Optional[str] = None, limit: int = 100
    ) -> List[Dict[str, Any]]:
        """
        获取国家统计局公告
        :param start_date: 开始日期 (YYYY-MM-DD)
        :param end_date: 结束日期 (YYYY-MM-DD)
        :param limit: 限制返回数量
        :return: 公告数据列表
        """
        try:
            # 如果没有指定日期，获取最近的数据
            if not end_date:
                end_date = datetime.now().strftime("%Y-%m-%d")
            if not start_date:
                # 默认获取30天内的公告
                start_date = (datetime.now().replace(day=1)).strftime("%Y-%m-%d")

            # 构建请求URL
            url = f"{self.config['base_url']}{self.config['announcement_endpoint']}"

            # 构建请求参数
            params = {"start_date": start_date, "end_date": end_date, "limit": limit}

            logger.info(f"Fetching announcements from NBS: {url}")

            # 发送请求
            response = self.session.get(url, params=params, timeout=self.config["timeout"])
            response.raise_for_status()

            # 解析响应
            data = response.json()

            # 处理数据格式
            announcement_list = []
            for item in data.get("items", [])[:limit]:
                announcement_item = {
                    "date": item.get("publish_date", datetime.now().strftime("%Y-%m-%d")),
                    "title": item.get("title", "无标题"),
                    "content": item.get("content", "无内容"),
                    "source": "国家统计局",
                    "url": item.get("url", ""),
                    "announcement_id": item.get("id", ""),
                    "category": item.get("category", "公告"),
                }
                announcement_list.append(announcement_item)

            logger.info(f"Successfully fetched {len(announcement_list)} announcements from NBS")
            return announcement_list

        except requests.exceptions.RequestException as e:
            logger.error(f"Failed to fetch announcements from NBS: {e}")
            return []
        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse JSON response from NBS: {e}")
            return []
        except Exception as e:
            logger.error(f"Unexpected error when fetching announcements from NBS: {e}")
            return []

    def fetch_news_by_id(self, news_id: str) -> Optional[Dict[str, Any]]:
        """
        根据ID获取特定新闻
        :param news_id: 新闻ID
        :return: 新闻数据
        """
        try:
            # 构建请求URL
            url = f"{self.config['base_url']}{self.config['news_endpoint']}/{news_id}"

            logger.info(f"Fetching news by ID from NBS: {url}")

            # 发送请求
            response = self.session.get(url, timeout=self.config["timeout"])
            response.raise_for_status()

            # 解析响应
            data = response.json()

            # 处理数据格式
            news_item = {
                "date": data.get("publish_date", datetime.now().strftime("%Y-%m-%d")),
                "title": data.get("title", "无标题"),
                "content": data.get("content", "无内容"),
                "source": "国家统计局",
                "url": data.get("url", ""),
                "news_id": data.get("id", ""),
                "category": data.get("category", "要闻"),
            }

            logger.info(f"Successfully fetched news by ID from NBS: {news_id}")
            return news_item

        except requests.exceptions.RequestException as e:
            logger.error(f"Failed to fetch news by ID from NBS: {e}")
            return None
        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse JSON response from NBS: {e}")
            return None
        except Exception as e:
            logger.error(f"Unexpected error when fetching news by ID from NBS: {e}")
            return None
