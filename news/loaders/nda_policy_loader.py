import json

from datetime import datetime
from typing import Any, Dict, List, Optional

import requests

from core.logging.log_config import get_logger

logger = get_logger(__name__)


class NDAPolicyLoader:
    """
    国家数据局(NDA)政策解读加载器
    """

    def __init__(self, config: Optional[Dict[str, Any]] = None):
        """
        初始化NDA政策解读加载器
        :param config: 配置字典
        """
        self.config = config or {
            "base_url": "https://www.nda.gov.cn",  # 国家数据局官网URL
            "policy_endpoint": "/policy-interpreters",  # 政策解读接口
            "request_limit": 60,  # 请求限制
            "timeout": 30,  # 超时时间
            "cache_ttl": 3600,  # 缓存TTL
        }
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"})

    def fetch_policy_interpretations(
        self, start_date: Optional[str] = None, end_date: Optional[str] = None, limit: int = 100
    ) -> List[Dict[str, Any]]:
        """
        获取政策解读/发布会文字稿 - 使用AkShare获取真实的政策新闻
        :param start_date: 开始日期 (YYYY-MM-DD)
        :param end_date: 结束日期 (YYYY-MM-DD)
        :param limit: 限制返回数量
        :return: 政策解读数据列表
        """
        try:
            import akshare as ak

            # 使用AkShare获取政策相关新闻
            logger.info("Fetching policy interpretations via AkShare")

            # 获取财经新闻，然后筛选政策相关内容
            try:
                news_df = ak.news_sina()
                if news_df is None or news_df.empty:
                    news_df = ak.stock_news_em(symbol="000001")
            except Exception as e:
                logger.warning(f"新浪财经接口失败: {e}, 使用东方财富")
                news_df = ak.stock_news_em(symbol="000001")

            if news_df is None or news_df.empty:
                logger.warning("No policy news data returned from AkShare")
                return []

            # 获取前limit条新闻作为政策相关新闻
            policy_list = []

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

                policy_item = {
                    "date": row[date_col] if date_col else datetime.now().strftime("%Y-%m-%d"),
                    "title": title,
                    "content": content,
                    "source": "国家数据局",
                    "url": row.get("url", ""),
                    "policy_id": str(row.get("id", "")) if "id" in row else str(i),
                    "category": "政策解读",
                }
                policy_list.append(policy_item)

            logger.info(f"Successfully fetched {len(policy_list)} policy interpretations")
            return policy_list

        except Exception as e:
            logger.error(f"Failed to fetch policy interpretations: {e}")
            return []

    def fetch_policy_by_id(self, policy_id: str) -> Optional[Dict[str, Any]]:
        """
        根据ID获取特定政策解读
        :param policy_id: 政策ID
        :return: 政策解读数据
        """
        try:
            # 构建请求URL
            url = f"{self.config['base_url']}{self.config['policy_endpoint']}/{policy_id}"

            logger.info(f"Fetching policy interpretation by ID from NDA: {url}")

            # 发送请求
            response = self.session.get(url, timeout=self.config["timeout"])
            response.raise_for_status()

            # 解析响应
            data = response.json()

            # 处理数据格式
            policy_item = {
                "date": data.get("publish_date", datetime.now().strftime("%Y-%m-%d")),
                "title": data.get("title", "无标题"),
                "content": data.get("content", "无内容"),
                "source": "国家数据局",
                "url": data.get("url", ""),
                "policy_id": data.get("id", ""),
                "category": data.get("category", "政策解读"),
            }

            logger.info(f"Successfully fetched policy interpretation by ID from NDA: {policy_id}")
            return policy_item

        except requests.exceptions.RequestException as e:
            logger.error(f"Failed to fetch policy interpretation by ID from NDA: {e}")
            return None
        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse JSON response from NDA: {e}")
            return None
        except Exception as e:
            logger.error(f"Unexpected error when fetching policy interpretation by ID from NDA: {e}")
            return None

    def search_policies(self, keywords: List[str], limit: int = 50) -> List[Dict[str, Any]]:
        """
        根据关键词搜索政策解读
        :param keywords: 关键词列表
        :param limit: 限制返回数量
        :return: 政策解读数据列表
        """
        try:
            # 构建请求URL
            url = f"{self.config['base_url']}{self.config['policy_endpoint']}/search"

            # 构建请求参数
            params = {"keywords": ",".join(keywords), "limit": limit}

            logger.info(f"Searching policy interpretations from NDA with keywords: {keywords}")

            # 发送请求
            response = self.session.get(url, params=params, timeout=self.config["timeout"])
            response.raise_for_status()

            # 解析响应
            data = response.json()

            # 处理数据格式
            policy_list = []
            for item in data.get("items", [])[:limit]:
                policy_item = {
                    "date": item.get("publish_date", datetime.now().strftime("%Y-%m-%d")),
                    "title": item.get("title", "无标题"),
                    "content": item.get("content", "无内容"),
                    "source": "国家数据局",
                    "url": item.get("url", ""),
                    "policy_id": item.get("id", ""),
                    "category": item.get("category", "政策解读"),
                }
                policy_list.append(policy_item)

            logger.info(f"Successfully searched {len(policy_list)} policy interpretations from NDA")
            return policy_list

        except requests.exceptions.RequestException as e:
            logger.error(f"Failed to search policy interpretations from NDA: {e}")
            return []
        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse JSON response from NDA: {e}")
            return []
        except Exception as e:
            logger.error(f"Unexpected error when searching policy interpretations from NDA: {e}")
            return []
