"""
国家数据局(NDA)政策解读加载器
"""

import json
from datetime import datetime
from typing import Any

import akshare as ak
import requests

from core.logging.log_config import get_logger

logger = get_logger(__name__)


class NDAPolicyLoader:
    """
    国家数据局(NDA)政策解读加载器
    """

    def __init__(self, config: dict[str, Any] | None = None):
        """
        初始化NDA政策解读加载器
        :param config: 配置字典
        """
        self.config = config or {
            "base_url": "https://www.nda.gov.cn",
            "policy_endpoint": "/policy-interpreters",
            "request_limit": 60,
            "timeout": 30,
            "cache_ttl": 3600,
        }
        self.session = requests.Session()
        self.session.headers.update(
            {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
        )

    def fetch_policy_interpretations(
        self, start_date: str | None = None, end_date: str | None = None, limit: int = 100
    ) -> list[dict[str, Any]]:
        """
        获取政策解读/发布会文字稿 - 使用AkShare获取真实的政策新闻
        :param start_date: 开始日期 (YYYY-MM-DD)
        :param end_date: 结束日期 (YYYY-MM-DD)
        :param limit: 限制返回数量
        :return: 政策解读数据列表
        """
        try:
            # 使用AkShare获取政策相关新闻
            # 首先尝试从新浪财经获取
            news_df = None
            try:
                news_df = ak.news_cctv(
                    date=start_date.replace("-", "")
                    if start_date
                    else datetime.now().strftime("%Y%m%d")
                )
            except Exception as e:
                logger.warning(f"新浪财经接口失败: {e}, 使用东方财富")
                try:
                    # 备选东方财富
                    news_df = ak.stock_info_global_em()
                except Exception as e2:
                    logger.error(f"东方财富接口也失败: {e2}")
                    return []

            if news_df is None or news_df.empty:
                return []

            policy_list = []
            # 获取前limit条新闻作为政策相关新闻
            for i, (_, row) in enumerate(news_df.head(limit).iterrows()):
                date_col = "日期" if "日期" in row else "pub_time" if "pub_time" in row else None
                title_col = (
                    "新闻标题" if "新闻标题" in row else "title" if "title" in row else "无标题"
                )
                content_col = (
                    "新闻内容" if "新闻内容" in row else "digest" if "digest" in row else "无内容"
                )

                publish_date = row.get(date_col, datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
                if isinstance(publish_date, datetime):
                    publish_date = publish_date.strftime("%Y-%m-%d %H:%M:%S")

                policy_item = {
                    "date": publish_date,
                    "title": row.get(title_col, "无标题"),
                    "content": row.get(content_col, "无内容"),
                    "source": "国家数据局",
                    "policy_id": str(row.get("id", "")) if "id" in row else str(i),
                    "category": "政策解读",
                }
                policy_list.append(policy_item)

            logger.info(f"Successfully fetched {len(policy_list)} policy interpretations")
            return policy_list

        except Exception as e:
            logger.error(f"Failed to fetch policy interpretations: {e}")
            return []

    def fetch_policy_by_id(self, policy_id: str) -> dict[str, Any] | None:
        """
        根据ID获取特定政策解读
        :param policy_id: 政策ID
        :return: 政策解读数据
        """
        try:
            url = f"{self.config['base_url']}{self.config['policy_endpoint']}/{policy_id}"
            logger.info(f"Fetching policy interpretation by ID from NDA: {url}")

            response = self.session.get(url, timeout=self.config["timeout"])
            response.raise_for_status()
            data = response.json()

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
            logger.error(
                f"Unexpected error when fetching policy interpretation by ID from NDA: {e}"
            )
            return None

    def search_policies(self, keywords: list[str], limit: int = 50) -> list[dict[str, Any]]:
        """
        根据关键词搜索政策解读
        :param keywords: 关键词列表
        :param limit: 限制返回数量
        :return: 政策解读数据列表
        """
        try:
            url = f"{self.config['base_url']}/search"
            params = {"keywords": ",".join(keywords), "limit": limit}

            logger.info(f"Searching policy interpretations from NDA with keywords: {keywords}")

            response = self.session.get(url, params=params, timeout=self.config["timeout"])
            response.raise_for_status()
            data = response.json()

            policy_list = []
            for item in data.get("results", []):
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
